#!/usr/bin/env python3
"""hoststats — msa2's own vitals + job board as a stable JSON snapshot (hub dashboard).

Stdlib only (the omada-stats / games-control house style). The output file IS the
contract (schema `hoststats/v1`): /var/lib/hoststats/latest.json, refreshed by a
30 s timer and bind-mounted read-only into the hub pod — the same file-contract
pattern as /var/lib/omada-stats/latest.json (no mesh hop, no bearer plumbing).

What the hub's "msa2 job board" card renders from this:
  * vitals: cpu%, load, ram, swap, temperature, uptime, root + tank usage
  * the /tank NFS canary — a frozen NAS mount is ITS OWN signal here, not mystery
    load (a nas reboot freezes NC/Matrix/GitLab/Craig; stat-with-timeout catches it)
  * "running now": deploy loop, kopia backups, the nixcache builder, omada-stats age
  * containers: total/unhealthy + the top consumers by CPU right now

⭐ The tank probe MUST be an external subprocess with a timeout: os.statvfs() on a
frozen hard-NFS mount blocks the caller in D-state — in-process "timeouts" cannot
save you. `stat -f` in a killed-after-2s child can.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

SCHEMA = "hoststats/v1"
OMADA_LATEST = "/var/lib/omada-stats/latest.json"
TANK = "/tank"
TOP_N = 8

# The units the job board watches. Names, not patterns, so a rename shows up as a
# stale board (and gets fixed) instead of a silently empty one.
WATCHED_UNITS = {
    "deploy_pull": "manamesh-deploy-pull.service",
    "deploy_apply": "manamesh-deploy-apply.service",
    "nixcache_build": "nixcache-build.service",
    "omada_stats": "omada-stats.service",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _run(cmd: list[str], timeout: float = 10) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


# ---------------------------------------------------------------- /proc parsing


def parse_proc_stat(text: str) -> tuple[int, int]:
    """(busy, total) jiffies from the aggregate `cpu` line of /proc/stat."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            f = [int(x) for x in line.split()[1:]]
            idle = f[3] + (f[4] if len(f) > 4 else 0)  # idle + iowait
            total = sum(f)
            return total - idle, total
    raise ValueError("no aggregate cpu line in /proc/stat")


def cpu_pct(a: tuple[int, int], b: tuple[int, int]) -> float:
    """Busy percentage over the window between two parse_proc_stat() samples."""
    d_busy, d_total = b[0] - a[0], b[1] - a[1]
    return round(100.0 * d_busy / d_total, 1) if d_total > 0 else 0.0


def parse_meminfo(text: str) -> dict:
    kv = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            kv[parts[0][:-1]] = int(parts[1])  # kB
    total, avail = kv.get("MemTotal", 0), kv.get("MemAvailable", 0)
    return {
        "total_kb": total,
        "available_kb": avail,
        "used_pct": round(100.0 * (total - avail) / total, 1) if total else None,
        "swap_total_kb": kv.get("SwapTotal", 0),
        "swap_free_kb": kv.get("SwapFree", 0),
    }


def read_temp_c() -> float | None:
    """Package temperature via hwmon (k10temp Tctl on msa2's Ryzen); None if absent."""
    base = "/sys/class/hwmon"
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return None
    for hw in entries:
        try:
            name = open(f"{base}/{hw}/name").read().strip()
            if name in ("k10temp", "coretemp"):
                return round(int(open(f"{base}/{hw}/temp1_input").read()) / 1000, 1)
        except OSError:
            continue
    return None


# ---------------------------------------------------------------- disks + tank


def disk_usage(path: str) -> dict:
    st = os.statvfs(path)
    total = st.f_frsize * st.f_blocks
    free = st.f_frsize * st.f_bavail
    return {
        "total_b": total,
        "used_b": total - free,
        "used_pct": round(100.0 * (total - free) / total, 1) if total else None,
    }


def probe_tank(path: str = TANK, timeout: float = 2.0) -> dict:
    """stat-with-timeout in a CHILD process (see the module docstring for why).

    `%b %f %S` = total blocks, free blocks, block size — one call yields both the
    liveness verdict and the usage numbers, so a frozen mount can't half-answer.
    """
    t0 = time.monotonic()
    try:
        out = _run(["stat", "-f", "-c", "%b %f %S", path], timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"alive": False, "latency_ms": None}
    ms = round((time.monotonic() - t0) * 1000)
    if out.returncode != 0:
        return {"alive": False, "latency_ms": ms}
    try:
        blocks, free, bsize = (int(x) for x in out.stdout.split())
    except ValueError:
        return {"alive": False, "latency_ms": ms}
    total, used = blocks * bsize, (blocks - free) * bsize
    return {
        "alive": True,
        "latency_ms": ms,
        "total_b": total,
        "used_b": used,
        "used_pct": round(100.0 * used / total, 1) if total else None,
    }


# ---------------------------------------------------------------- docker


def parse_pct(s: str) -> float:
    """docker's '182.35%' -> 182.35 (0.0 on junk — a bad row must not kill the board)."""
    try:
        return float(s.strip().rstrip("%"))
    except (ValueError, AttributeError):
        return 0.0


_MEM_UNITS = {"B": 1, "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3, "TIB": 1024**4,
              "KB": 1000, "MB": 1000**2, "GB": 1000**3}


def parse_mem_mb(s: str) -> float:
    """docker's '6.145GiB / 62.71GiB' -> 6292.5 (the USED half, in MB)."""
    try:
        used = s.split("/")[0].strip()
        for unit in sorted(_MEM_UNITS, key=len, reverse=True):
            if used.upper().endswith(unit):
                return round(float(used[: -len(unit)]) * _MEM_UNITS[unit] / 1024**2, 1)
        return round(float(used) / 1024**2, 1)
    except (ValueError, IndexError):
        return 0.0


def container_health(status: str) -> str:
    """docker ps Status -> healthy | unhealthy | starting | running."""
    s = status.lower()
    if "unhealthy" in s:
        return "unhealthy"
    if "health: starting" in s:
        return "starting"
    if "healthy" in s:
        return "healthy"
    return "running"


def collect_containers(degraded: list[str]) -> dict:
    try:
        ps = _run(["docker", "ps", "--format", "{{json .}}"], timeout=10)
        rows = [json.loads(l) for l in ps.stdout.splitlines() if l.strip()]
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        degraded.append(f"docker ps unavailable ({exc})")
        return {"total": None, "unhealthy": None, "top": []}

    health = {r.get("Names"): container_health(r.get("Status", "")) for r in rows}

    # `stats --no-stream` samples for ~1.5 s — that IS the cpu measurement window.
    top = []
    try:
        st = _run(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=20)
        stats = [json.loads(l) for l in st.stdout.splitlines() if l.strip()]
        stats.sort(key=lambda r: parse_pct(r.get("CPUPerc", "0")), reverse=True)
        top = [{
            "name": r.get("Name"),
            "cpu_pct": parse_pct(r.get("CPUPerc", "0")),
            "mem_mb": parse_mem_mb(r.get("MemUsage", "0")),
            "health": health.get(r.get("Name"), "running"),
        } for r in stats[:TOP_N]]
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        degraded.append(f"docker stats unavailable ({exc})")

    return {
        "total": len(rows),
        "unhealthy": sum(1 for h in health.values() if h == "unhealthy"),
        "top": top,
    }


# ---------------------------------------------------------------- systemd


def unit_state(unit: str) -> str:
    try:
        out = _run(["systemctl", "is-active", unit], timeout=5)
        return out.stdout.strip() or "unknown"
    except (subprocess.TimeoutExpired, OSError):
        return "unknown"


def kopia_active() -> list[str]:
    try:
        out = _run(["systemctl", "list-units", "kopia-*", "--state=active,activating",
                    "--plain", "--no-legend"], timeout=5)
        return [l.split()[0] for l in out.stdout.splitlines() if l.strip()]
    except (subprocess.TimeoutExpired, OSError):
        return []


# ---------------------------------------------------------------- snapshot


def emit(payload: dict, output: str | None) -> None:
    """stdout, or an atomic replace so a reader never sees a half-written file."""
    text = json.dumps(payload, indent=2)
    if not output:
        print(text)
        return
    tmp = f"{output}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, output)


def snapshot() -> dict:
    degraded: list[str] = []

    a = parse_proc_stat(open("/proc/stat").read())
    time.sleep(1.0)  # the cpu% window
    b = parse_proc_stat(open("/proc/stat").read())

    mem = parse_meminfo(open("/proc/meminfo").read())
    load = [round(x, 2) for x in os.getloadavg()]
    with open("/proc/uptime") as fh:
        uptime_s = int(float(fh.read().split()[0]))

    units = {key: unit_state(unit) for key, unit in WATCHED_UNITS.items()}

    omada_age = None
    try:
        omada_age = int(time.time() - os.stat(OMADA_LATEST).st_mtime)
    except OSError:
        degraded.append("omada latest.json missing")

    return {
        "schema": SCHEMA,
        "collected_at": _now(),
        "host": "msa2",
        "degraded": degraded,  # mutated by collect_containers below; position is cosmetic
        "uptime_s": uptime_s,
        "cores": os.cpu_count(),
        "load": load,
        "cpu_pct": cpu_pct(a, b),
        "mem": mem,
        "temp_c": read_temp_c(),
        "disks": {"root": disk_usage("/")},
        "tank": probe_tank(),
        "units": units,
        "kopia_active": kopia_active(),
        "omada_age_s": omada_age,
        "containers": collect_containers(degraded),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    emit(snapshot(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
