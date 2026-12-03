#!/usr/bin/env python3
"""hoststats — msa2's own vitals + job board as a stable JSON snapshot (hub dashboard).

Stdlib only (the omada-stats / games-control house style). The output file IS the
contract (schema `hoststats/v11`): /var/lib/hoststats/latest.json, refreshed by a
~5 s timer and bind-mounted read-only into the hub pod — the same file-contract
pattern as /var/lib/omada-stats/latest.json (no mesh hop, no bearer plumbing).

v11 (2026-12-02) gives a running backup's `timers` row `backup`: what its job says about the run
— the step it is on, and for a snapshot where it is and how far, kopia's own files gone through
against the snapshot before ([[kopia-backup-progress]], backup_reading). A page from before it draws
the row as it did; a v10 capture on today's page draws a running backup with nothing measured.

v10 (2026-11-15) drops `update_press`, the OLD press's last record. Its units went that day
([[pi-consolidation]] #35) and nothing wrote the record any more; the wall's chip and band
drew it until they were built again on the rebuilt press's own entry, `press`
([[press-on-the-wall]]). Nothing reads the key, and a page from before reads its absence
as no press of the old kind running. /var/lib/manamesh-update/state.json stays on msa2,
read by nothing here.

v9 (2026-11-15) adds `press`: the rebuilt press's own entry — where it stands, the part in
flight, and each part's answer to "would you start now" — relayed whole from the file its
parts write ([[press-on-its-timer]], hosts/msa2/press/feed.py). A page that draws the
press's menu reads a capture from before it as an entry that was not read, which is what
the missing key is; the version says why.

v8 (2026-10-06) drops `kestra_jobs`: kestra-stats writes contract lanes now, a run past
the page's bar for load and one that has just ended, and they join `jobs`
([[timers-kestra-finished-work]]). The flows a tick caught and the schedule are on the
feed no more — nothing read the second. A page from before it reads the missing key as
no flows and draws the lanes through the contract, as it draws every other producer's.

v7 (2026-10-06) gives every `timers` row its unit's own record — `running` and `since`,
or `ended`, `ok` and `result`, and `took_s` — read from systemd in one call, and drops
`kopia_active`, which the backup rows now answer ([[timers-kestra-finished-work]],
[[expected-load-shows-load]]). A v6 capture on today's page draws its timer rows as it
did and holds no lap for them.

v5 (2026-08-24) renames the obsidianai rows' `id` to `key` and makes it the MESSAGE's
identity rather than the db job's ([[hub-oai-pipeline-split]], obsidianai_jobs below).
The version earns its bump on a captured fixture: a v4 capture fed to today's page
draws every bot lane under one `undefined` key, and the string is the only thing that
says which shape a saved latest.json is.

⭐ TWO LANES IN ONE FILE since v4 (Daniel 2026-08-12: "CPU and Memory stats should
refresh fast. Disk usage etc. can refresh very slowly"). Every tick reads /proc and
relays the sibling collectors' files — cheap. Everything that costs real I/O (the
statvfs, the tank child, the NFS read, the kopia and four Pi HTTP fetches, the stamp
dir) lives in heavy_lane() behind its own HEAVY_TTL_S clock and is CARRIED between
refreshes.
`heavy_at` is that lane's own staleness stamp (the omada inventory_at precedent):
`collected_at` now vouches only for the fast keys, and a page that greyed disk truth
on it would be claiming freshness the lane no longer has.

What the hub's "msa2 job board" card renders from this:
  * vitals: cpu%, load, ram, swap, temperature, uptime, root + tank usage
  * the /tank NFS canary — a frozen NAS mount is ITS OWN signal here, not mystery
    load (a nas reboot freezes NC/Matrix/GitLab/Craig; stat-with-timeout catches it)
  * "running now": the deploy loop and the other watched units
    (`units`), omada-stats age
  * the FULL systemd timer inventory, each row with its unit's last run — mid-run, or
    ended and how, and how long it took (the page curates what counts as load, so
    curation changes ride the site's ETag reload instead of a host switch)
  * delivery: this host's GitOps position (applied / staged / quarantined shas) and a
    relay of ci-stats — the forge gate and the GitLab pipelines. Both ride /api/host
    because they belong beside the running jobs at the same 5 s cadence.
  * storage truth relayed from the other boxes: nas_pool (nas writes it onto the
    tank it exports) and kopia_box (polled over the mesh, cached across its sleep)
  * fleet: nas's and kopia's own GitOps positions (applied/staged/quarantined),
    named out of those same two blobs for the wall's convergence rows
    ([[hub-fleet-convergence]]); msa2 stays off it — its walk is the delivery strip
  * backups: per-job last-success stamps (the home screen's "oldest backup" line)
  * jobs: the estate's job contract (ADR-0081) — records the wall draws as lanes with
    no code that knows what they are; the queued collectors (kopia, nix builds)
    append here the same way and need no hub change at all. `statuspage_jobs`,
    `kestra_jobs` and `bambu_jobs` relay collectors whose records are lanes already: a
    vendor's open incidents, named by the vendor as their host ([[netbird-status-on-wall]]),
    Kestra's runs past the bar for load ([[timers-kestra-finished-work]]), and the 3D
    printers' prints, each printer their host ([[probepi-wall]]).
  * finished work ([[hoststats-finished-work]]): what has just ENDED stays on the feed
    FINISHED_KEEP_S with `ended` and its verdict in its acts, so the wall holds every lane
    three minutes, green or red — obsidianai's messages, the speech portal's renders, a
    whisper job that was nobody's ([[recording-finished-work]]),
    msa2's timer units, the backups among them, whose `ended` and `ok` ride their
    `timers` row, and a Kestra run, which kestra-stats keeps on its own wire
    ([[timers-kestra-finished-work]]).

The `containers` section (docker ps + a ~1.5 s docker-stats sample) is NOT collected
since v4: nothing on the wall has read it since the ranking left on 2026-08-11, and
it was the single most expensive subcollector. The code and its tests stay (Daniel
2026-08-12: "disable the poll, dont delete the code") — re-enabling is one line in
snapshot(), and it belongs in the heavy lane when it returns.

⭐ The tank probe MUST be an external subprocess with a timeout: os.statvfs() on a
frozen hard-NFS mount blocks the caller in D-state — in-process "timeouts" cannot
save you. `stat -f` in a killed-after-2s child can. The nas_pool read obeys the
same rule (it lives on that same mount).
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import glob
import http.client
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

SCHEMA = "hoststats/v11"
# How long the heavy lane's answer stays good. Disk and pool numbers move on the
# scale of backups and downloads, not seconds — and the expensive probes (the kopia
# box's 2 s timeout when it sleeps, a frozen tank's 2 s child) must not ride a 5 s
# beat. The stamp is heavy_at; the page greys the storage dial on ~3x this.
HEAVY_TTL_S = 60
# The keys the heavy lane owns — carried verbatim from the previous snapshot while
# the TTL holds, refreshed together when it expires.
HEAVY_KEYS = ("disks", "tank", "nas_pool", "kopia_box", "backups", "pis")
OMADA_LATEST = "/var/lib/omada-stats/latest.json"
TANK = "/tank"
# Pool truth written by nas itself (hosts/nas/hubstats.nix): statvfs through the
# NFSv4 pseudo-root sees only the root dataset (near-zero used + pool free), so
# the real numbers ride the mount as a file instead.
NAS_STATS = "/tank/.hubstats/nas.json"
# The backup box's own stats server (hosts/kopia/hubstats.nix). Mesh IP pinned
# like the kopia client's (modules/kopia-client.nix pins the same peer); re-pin
# both if kopia ever re-enrolls.
KOPIA_STATS_URL = "http://100.94.4.51:8731/latest.json"
KOPIA_CACHE = "/var/lib/hoststats/kopia-cache.json"
# Each Pi's OWN booted-vs-current facts, served read-only on its wt0:8733
# ([[pi-kernel-lag-visibility]], ADR-0078; srv_acc_pihealth_tcp). The kopia hubstats
# mold for the third time — 8731 kopia, 8732 the Pi lane's build manifest, 8733 here.
# What only the BOX can know: which system it booted versus which one it has since
# switched to. Mesh IPs pinned, not names: not every box resolves mesh names, though msa2,
# where this runs, does — why this pin stays is [[investigate-host-mesh-dns]]'s to say.
# Re-pin here if a Pi ever re-enrolls. watchpi left this list when Gatus moved to wallbee and
# took its address along: the address every health publisher pushes to is a pod now, which
# serves no facts ([[watchtower-on-beelink]]); wallpi and buildpi left it when they retired
# ([[pi-consolidation]] #3, #8).
PIHEALTH_URLS = {
    "probepi": "http://100.94.130.54:8733/latest.json",
}
PIHEALTH_CACHE = "/var/lib/hoststats/pihealth-cache.json"
# Kestra's runs, written by the kestra-stats collector (1-min timer) as contract lanes —
# relayed into `jobs`, so the wall has ONE source and the hub pod keeps its route allowlist.
KESTRA_STATS = "/var/lib/kestra-stats/latest.json"
# Forge gate + GitLab pipelines (hosts/msa2/ci-stats.nix, 1-min timer). Relayed
# for the same reason and on the same terms as kestra-stats above.
CI_STATS = "/var/lib/ci-stats/latest.json"
# The recording pipeline's story (hosts/msa2/recording-stats.nix, 1-min timer).
# Relayed for the same reason and on the same terms as kestra-stats above.
RECORDING_STATS = "/var/lib/recording-stats/latest.json"
# A vendor's status page (hosts/msa2/statuspage-stats.nix, 2-min timer, read only while
# Gatus is red). Relayed on the same terms as kestra-stats above; its records are contract
# lanes already, so they join `jobs` rather than earning a section of their own.
STATUSPAGE_STATS = "/var/lib/statuspage-stats/latest.json"
# The 3D printers' prints (hosts/msa2/bambu-stats.nix, 30-s timer), which probepi reads from the
# printers' own MQTT ([[probepi-wall]]). Relayed on the same terms as statuspage-stats above:
# contract lanes already, each naming its printer as the host.
BAMBU_STATS = "/var/lib/bambu-stats/latest.json"
# The speech portal's queue DB and the card engine's progress file (ADR-0085 §7) — the tts
# lanes ([[gpu-work-on-the-wall]]). Both are the tts pod's host binds (app/tts/compose.yaml).
TTS_DB = "/var/lib/tts/db/tts.db"
TTS_ENGINE_STATE = "/var/lib/tts/state/engine.json"
# A progress file this quiet while a render is in flight belongs to an engine that stopped:
# pieces force a write and a wait re-announces every 60 s. The lane alarm's own NO_CHUNK_S.
TTS_STALE_S = 600

# The discrete GPU (ADR-0082, ADR-0083 §5). Named by PCI ADDRESS, never by renderD<n>:
# the numbering swapped between two boots of 2026-09-05 on its own — and fdinfo publishes
# `drm-pdev`, so the holder walk below filters on the address rather than on a node name.
GPU_BDF = "0000:06:00.0"
GPU_SYS = f"/sys/bus/pci/devices/{GPU_BDF}"
# WHAT A READ COSTS THE CARD, read in the source of the kernel msa2 runs (v6.18.49) and
# measured on it ([[gpu-work-on-the-wall]], 2026-09-13):
#   * power/*            PM-core state. Safe on a sleeping card, which is why it is read FIRST.
#   * mem_info_vram_*    no runtime-PM reference at all (amdgpu_vram_mgr.c) — the first version
#                        of this comment filed it with the next line, and it never belonged there.
#   * gpu_busy_percent, hwmon temp*_input
#                        `amdgpu_pm_get_access_if_active`: a SUSPENDED card refuses (EBUSY,
#                        measured: runtime_status, runtime_active_time and the SMU resume count
#                        all unchanged) and is never woken — but a read that SUCCEEDS marks the
#                        device busy and re-arms its 5 s autosuspend. So a 5 s poll of an awake
#                        card nobody holds would keep it awake for ever and spend the fan
#                        posture ADR-0082 bought. Those two are read only while a holder keeps
#                        the card awake anyway (gpu_vitals).
# So: runtime_status first, nothing until it says active, and the load readings only while held.
GPU_PM = f"{GPU_SYS}/power"
# The card queue every consumer takes its turn through (modules/gpu.nix `queueDir`), rendered
# into the unit's environment from the one declaration (hoststats.nix) rather than spelled here.
# Empty = no queue handed to this collector: the `queue` field is null, never an empty list.
GPU_QUEUE_DIR = os.environ.get("MANAMESH_GPU_QUEUE_DIR", "")

# estate-gc's receipt (estate-lib's estate-gc.nix, ADR-0079) — this host's own copy;
# nas's and kopia's ride their hubstats blobs, already in the heavy lane.
GC_RECEIPT = "/var/lib/estate-gc/receipt.json"
# obsidianai's job queue, read DIRECTLY (no collector module): a local read-only
# SQLite peek is exactly the class of fact hoststats already collects every tick —
# ladder rung 3, decided at [[obsidianai-wall-card]]. The pod bind-mounts this path.
OBSIDIANAI_DB = "/var/lib/obsidianai/assistant.db"
# The usage gate's last VERDICT, written by the worker's own UsageGate (the code
# that enforces it — no thresholds re-derived here; override and fail-open
# included). Written only while claude-lane work is pending, so staleness means
# "no verdict", never "not gated".
OBSIDIANAI_GATE = "/var/lib/obsidianai/usage-gate.json"
# The speech lane's record of each rewrite for listening, written by the worker's own handler
# (app/obsidianai/src/worker/rewrite_record.py, schema speech-rewrites/v1, /data in the
# container): when each rewrite began and ended, and which text its job read
# ([[hub-oai-listening-stage]]). The same direct-read mold as the verdict above; the gate
# writes a record through obsidianai's own module and reads it back here.
OBSIDIANAI_REWRITES = "/var/lib/obsidianai/speech-rewrites.json"
# whisper's running-job file (app/whisper/app/main.py, schema whisper-job/v1), written
# by the pod over its bind mount — the same direct-read mold as the db above
# ([[whisper-progress-any-caller]]). Read ONCE per tick: obsidianai's voice lane fills
# from it, recording-stats does its own attribution, and a job nobody claims still
# reaches the wall as `whisper.job` so it can draw a lane of its own.
WHISPER_STATE = "/var/lib/whisper/state/job.json"
# A job file that stops moving for this long belongs to a whisper that died mid-job
# (its clearing `finally` never ran) — the relay's own 600 s stale rule.
WHISPER_STALE_S = 600

# ⭐ FINISHED WORK ([[hoststats-finished-work]], ADR-0081's amendment). A producer keeps what
# has just finished on the feed, saying when it ended (`ended`, epoch seconds) and how (its
# acts: a `bad` one failed it), and the WALL owns how long it draws — its DONE_LAP_S, three
# minutes, timed on this payload's clock. So this is only how long finished work stays ON THE
# WIRE: the lap plus room for a tick, never the lap itself. Every producer in this file reads
# the end from what the work itself wrote (a `completed_at`, the round's verdict stamp), so
# a message that finished while nobody watched still shows its lap to a
# wall opened inside it. The gate holds this above the page's own constant ($HUB_APP_JS,
# test_hoststats.TestFinishedWork): raised there and not here, every lap would end early
# with nothing red.
FINISHED_KEEP_S = 300
# Finished work is bounded by TIME: every row that ended inside FINISHED_KEEP_S is on the
# feed. This is only the guard against a queue that closes rows by the hundred — past it the
# oldest are left out and `degraded` says so. A bound by COUNT alone dropped lanes in silence:
# a render that failed two minutes ago vanished behind twelve quick ones that finished after
# it (found in review, 2026-10-01; the wall's own law is that nothing is counted and dropped).
FINISHED_GUARD = 50


def _finished_since(now: float) -> str:
    """The text every `completed_at` inside the wire window compares at or above. Both queues
    stamp `datetime.isoformat()` in UTC, which orders as text. Two seconds early on purpose:
    SQL only narrows the read, and the exact cut is made on the parsed stamp."""
    return datetime.fromtimestamp(now - FINISHED_KEEP_S - 2, timezone.utc).isoformat()

# WAN latency + jitter (hosts/msa2/netlat.nix, ~1 min while the home screen is up).
# Relayed rather than given a route: eight numbers belong beside the vitals at the same
# 5 s cadence, and the pod's /api allowlist stays at four.
NETLAT = "/var/lib/netlat/latest.json"
# The GitOps loop's own state (modules/deploy-pull.nix): which sha this host has
# APPLIED, what is staged behind a reboot, what was quarantined. Plain local files on
# NVMe — none of the frozen-NFS discipline the /tank reads need.
DEPLOY_STATE = "/var/lib/manamesh/state"
# The rebuilt press's entry on this feed (hosts/msa2/press/feed.py, schema press-feed/v1),
# by the path the press's own module declares (hosts/msa2/press.nix `feedFile`), baked into
# the wrapper: a name that lives in the nix and in the collector is resolved there, once.
# Empty on a host with no press, which this collector reports as no entry at all.
PRESS_FEED = os.environ.get("MANAMESH_PRESS_FEED", "")
PRESS_FEED_SCHEMA = "press-feed/v1"
# The press's reporter writes the entry anew every thirty minutes, whatever happened
# (hosts/msa2/press.nix, `manamesh-press-report.timer`); an entry older than that and a
# half is one its writers have left behind.
PRESS_FEED_STALE_S = 45 * 60
# Per-job last-success stamps, touched by the kopia-backup-<svc> units on a clean
# window (hosts/msa2/backups.nix; mtime IS the record, and survives reboots the way
# ExecMainExitTimestamp does not). The job list arrives baked into the wrapper from
# modules/backup-jobs.nix (MANAMESH_BACKUP_JOBS) so it can never drift from the table.
BACKUP_STAMPS = "/var/lib/kopia-backup-stamps"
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


# ⭐ What systemd keeps about a unit's LAST RUN, asked for by name
# ([[timers-kestra-finished-work]]). The two stamps are when the unit last left `inactive`
# (the run began) and when it came back to it (the run ended, its stop commands included),
# and `Result` is how that run ended. `--timestamp=unix` prints them as `@<epoch>`; without
# it they are local-time prose. A hand start, a poke and a press leave the same record a
# timer does, because the record is the unit's and not the trigger's (measured on msa2,
# 2026-10-06: a backup started by hand at 10:38Z under a timer that last fired at 03:52Z).
_RUN_PROPS = ("Id", "LoadState", "ActiveState", "SubState", "Result",
              "InactiveExitTimestamp", "InactiveEnterTimestamp")
# A run that has begun and not ended. A oneshot is `activating` for the whole of its run;
# `active` with `exited` is a unit at rest that asked to stay listed, not one at work.
_RUN_GOING = ("activating", "deactivating", "reloading")
# This collector reads the system from inside its own run, so its own unit is mid-run at
# every read — the wall showed "vitals refresh" pulsing around the clock (Daniel,
# 2026-08-01). It is never asked about.
_SELF_UNIT = "hoststats.service"


def _unit_stamp(value: str | None) -> int | None:
    """`@1791300000` -> 1791300000. systemd prints nothing for a stamp it never set."""
    value = (value or "").strip()
    return int(value[1:]) if value.startswith("@") and value[1:].isdigit() else None


def parse_unit_runs(text: str) -> dict[str, dict]:
    """`systemctl show <units> -p … --timestamp=unix` -> {unit: its last run}.

    One block per unit, a blank line between. For each unit systemd KNOWS, one of:

      {"running": True, "since": epoch}            a run that has begun and not ended
      {"running": False, "ended": epoch, "ok": bool,
       "result": "success" | "exit-code" | …,
       "took_s": seconds}                          its last run, ended — `ok` is the unit's
                                                   own exit, nothing this collector judged
      {"running": False, "skipped": epoch}         its last attempt was a skip, and when
      {"running": False}                           no run to speak of: never started since
                                                   boot

    ⭐ A name systemd does not know answers `LoadState=not-found` WITH `Result=success` — a
    guessed name reads as a clean run — so a block that is not `loaded` yields nothing.

    ⭐ A skipped attempt is not a run. A unit whose own `ExecCondition` turned the start
    away records `Result=exec-condition` with fresh stamps and no work behind them: the
    demand-gated collectors leave one at every tick while nobody is looking (measured the
    same day: two of them, each three seconds old). It ends nothing and has no length, so
    a timer row carries nothing of it; it is kept as `skipped` because it is what tells a
    collector its demand gate is resting from one that has stopped (collector_resting).
    """
    runs: dict[str, dict] = {}
    for block in text.split("\n\n"):
        props = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        unit = props.get("Id")
        if not unit or props.get("LoadState") != "loaded":
            continue
        state, sub = props.get("ActiveState"), props.get("SubState")
        began = _unit_stamp(props.get("InactiveExitTimestamp"))
        if state in _RUN_GOING or (state == "active" and sub != "exited"):
            runs[unit] = {"running": True, "since": began}
            continue
        ended = _unit_stamp(props.get("InactiveEnterTimestamp"))
        result = props.get("Result") or None
        if result == "exec-condition" and state != "active" and ended is not None:
            runs[unit] = {"running": False, "skipped": ended}
            continue
        if state == "active" or ended is None or result == "exec-condition":
            runs[unit] = {"running": False}
            continue
        runs[unit] = {"running": False, "ended": ended, "ok": result == "success",
                      "result": result,
                      "took_s": ended - began if began is not None and ended >= began else None}
    return runs


def unit_runs(units: list, degraded: list[str]) -> dict[str, dict] | None:
    """The last run of each named unit, in ONE systemctl call (0.1 s for msa2's 54 timer
    units, measured 2026-10-06).

    One call is the point: a row's `running` and its `ended` are two readings of ONE record,
    so the feed's rule — what a tick ships as walking it does not also ship as ended — holds
    by construction. Two calls are two snapshots, and a job closes between them.

    None when systemd could not be asked. The rows then claim nothing about any run, and
    `degraded` says so: a probe that could not look reports unread, never "not running".
    """
    names = sorted({u for u in units if isinstance(u, str) and u and u != _SELF_UNIT})
    if not names:
        return {}
    try:
        out = _run(["systemctl", "show", *names, "--timestamp=unix",
                    "-p", ",".join(_RUN_PROPS)], timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        degraded.append("timer run records unavailable")
        return None
    runs = parse_unit_runs(out.stdout)
    if not runs:
        # Asked about units a timer names, and systemd described none of them: the call
        # failed, or this systemd does not print what was asked for.
        degraded.append("timer run records unavailable")
        return None
    return runs


def parse_timers(text: str, runs: dict[str, dict] | None = None,
                 now: float | None = None) -> list[dict]:
    """`systemctl list-timers --output=json` -> [{unit, activates, next, last, running, …}].

    systemd reports realtime µs; a timer with nothing scheduled yields null/0 -> None.
    Epochs stay epochs (seconds): rendering, curation and what counts as load are the
    PAGE's job, so the full inventory ships as data.

    What the activated unit's own record adds (`runs`, from unit_runs):

      running   its service is mid-run right now; None when systemd could not be asked
      since     …and when that run began
      ended, ok, result
                when its last run ended and how — for FINISHED_KEEP_S after it, the window
                every finished thing gets on this feed. The wall holds the row three
                minutes, green or red (ADR-0081's amendment); `ok` is the unit's own exit.
                A run that ended while nobody watched still shows, because the end is
                systemd's record of the run and not something a tick saw
      took_s    how long its last finished run took — whenever that is known, in the
                window or long after: it is what tells load from noise on the wall
                ([[expected-load-shows-load]])

    A timer whose unit systemd does not know, has not run since boot, or only skipped,
    carries none of them.
    """
    def s(v):
        return int(v / 1_000_000) if isinstance(v, (int, float)) and v > 0 else None
    now = time.time() if now is None else now
    rows = []
    for t in json.loads(text):
        row = {"unit": t.get("unit"), "activates": t.get("activates"),
               "next": s(t.get("next")), "last": s(t.get("last")),
               "running": None if runs is None else False}
        run = (runs or {}).get(t.get("activates"))
        if run and run["running"]:
            row["running"] = True
            if run.get("since") is not None:
                row["since"] = run["since"]
        elif run and run.get("ended") is not None:
            if run.get("took_s") is not None:
                row["took_s"] = run["took_s"]
            if now - run["ended"] < FINISHED_KEEP_S:
                row.update(ended=run["ended"], ok=run["ok"], result=run["result"])
        rows.append(row)
    return rows


def timer_records(degraded: list[str]) -> tuple[list[dict], dict[str, dict] | None]:
    """The timer inventory as `timers` ships it, and the record of each unit a timer starts
    (unit_runs) — read once a tick, ahead of the relays, which ask the records whether a
    stale file is a collector at rest (collector_resting). The records are None when systemd
    could not be asked, and `degraded` says which read failed."""
    try:
        out = _run(["systemctl", "list-timers", "--all", "--output=json"], timeout=5)
        units = [t.get("activates") for t in json.loads(out.stdout)]
    except (subprocess.TimeoutExpired, OSError, ValueError):
        degraded.append("timer inventory unavailable")
        return [], None
    runs = unit_runs(units, degraded)
    return parse_timers(out.stdout, runs), runs


def list_timers(degraded: list[str]) -> list[dict]:
    return timer_records(degraded)[0]


# ---------------------------------------------------------------- how far a backup is

# ⭐ HOW FAR A BACKUP IS ([[kopia-backup-progress]], ADR-0011's amendment of 2026-12-02 and its
# addition of 2026-12-03). Every backup job writes the step it is on, and every snapshot kopia's own
# progress beside it, through `kopia-snapshot` (estate-lib's kopia-snapshot.sh, whose header has the
# file shapes): msa2's here, in RAM; nas's on the tank's root dataset, read over the mount the pool's
# numbers travel on (read_nas_pool); forgebee's — the forge's job, which forgebee's own unit takes —
# in RAM on forgebee, which serves them read-only to msa2 alone on its wt0: the job's state whole, the
# last 4 KiB of kopia's log, a file not there 404 (forgebee repo modules/kopia-progress-server.py,
# netbird srv_acc_forgebee_backup_tcp; Daniel, 2026-12-03: "D1 A"). While a job's unit runs, its
# timer row carries what they say as `backup`.
KOPIA_PROGRESS = "/run/kopia-progress"
NAS_KOPIA_PROGRESS = "/tank/.hubstats/kopia-progress"
# forgebee's door: the address hosts/msa2/backups.nix pins for the box (forgebeeMeshIp), and the port
# its netbird policy opens — the suite holds both equal. A read is bounded like the tank's.
FORGEBEE_KOPIA_PROGRESS = "http://100.94.200.1:8736"
BOX_READ_TIMEOUT_S = 2.0
# What one answer of the door is read up to: a state is a few hundred bytes, a log's tail 4 KiB.
BOX_READ_MAX_B = 64 * 1024
KOPIA_PROGRESS_SCHEMA = "kopia-progress/v1"
KOPIA_STEPS = ("ask", "stop", "snapshot", "away", "start")
# A word written before its run began is an earlier run's. Two boxes' clocks meet in one
# comparison — nas's snapshot against msa2's step — both kept by NTP; the slack covers them.
KOPIA_SKEW_S = 5
# kopia rewrites its line once a second while it works (kopia-snapshot's
# --progress-update-interval). A snapshot this old that has left no line this collector reads is
# unread: the gate's kopia-progress check holds KOPIA_LINE to the line the hosts' own kopia prints,
# and this is the half of that guard that runs on the box.
KOPIA_SILENT_S = 60
# Enough of the log's end to hold its last whole line, at ~120 bytes a line.
KOPIA_TAIL_B = 4096
# kopia's progress line (kopia 0.23.1, cli/cli_progress.go), from its start: the files it is
# hashing, has hashed and found cached — a symlink counts among them — then the bytes uploaded. A
# log line kopia writes to the same stderr can arrive glued to the line's end, which a match from
# the start leaves alone. kopia-snapshot's replay holds the same line, whole, as `line_re`.
KOPIA_LINE = re.compile(
    r"^ \S (\d+) hashing, (\d+) hashed \([^()]*\), (\d+) cached \([^()]*\), uploaded \S+ [^\s,(]+")


def kopia_done(tail: str) -> int | None:
    """The files and links kopia's last whole progress line in `tail` says it has gone through —
    hashed plus found cached — or None where `tail` holds no such line. `tail` may begin in the
    middle of a line; that piece matches nothing."""
    for seg in reversed(re.split(r"[\r\n]", tail)):
        m = KOPIA_LINE.match(seg)
        if m:
            return int(m.group(2)) + int(m.group(3))
    return None


def _run_bytes(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    """_run for a file whose text is not ours: kopia's lines carry the paths it read, and a tail
    can begin inside a character, so the bytes are decoded by the reader, never by subprocess."""
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def _read_local(path: str, tail: int | None = None) -> tuple[str | None, str | None]:
    """A file on this box -> (text, None); (None, None) for a file that is not there; (None, why)
    for one that could not be read — a probe that could not look says so."""
    try:
        with open(path, "rb") as fh:
            if tail:
                fh.seek(0, os.SEEK_END)
                fh.seek(max(0, fh.tell() - tail))
            return fh.read().decode("utf-8", "replace"), None
    except FileNotFoundError:
        return None, None
    except OSError as exc:
        return None, f"unreadable ({exc.strerror or exc})"


def _read_nas(path: str, tail: int | None = None) -> tuple[str | None, str | None]:
    """The same, off the NFS mount, under read_nas_pool's discipline: a killed-after-2s child,
    never open() in-process, where a hard-NFS hang would D-state the collector."""
    cmd = ["tail", "-c", str(tail), path] if tail else ["cat", path]
    try:
        out = _run_bytes(cmd, timeout=2.0)
    except (subprocess.TimeoutExpired, OSError):
        return None, "unreadable (tank frozen?)"
    if out.returncode != 0:
        if b"No such file or directory" in (out.stderr or b""):
            return None, None
        return None, "unreadable"
    return out.stdout.decode("utf-8", "replace"), None


def _read_forgebee(url: str, tail: int | None = None) -> tuple[str | None, str | None]:
    """The same, over forgebee's door: (text, None); (None, None) for a file forgebee says is not there
    (404); (None, why) for an answer that could not be had — none within the bound, a refused or broken
    connection, any other status. `tail` is the door's to apply — it sends a log's last 4 KiB — and an
    answer larger than any the door sends is refused, never read from its head, where a long log's
    oldest lines would count as how far the snapshot is now."""
    try:
        with urllib.request.urlopen(url, timeout=BOX_READ_TIMEOUT_S) as r:
            body = r.read(BOX_READ_MAX_B + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None, None
        return None, f"unreadable (HTTP {exc.code})"
    except (OSError, ValueError, http.client.HTTPException):
        return None, "unreadable (forgebee did not answer)"
    if len(body) > BOX_READ_MAX_B:
        return None, "unreadable (an answer larger than any the door sends)"
    return body.decode("utf-8", "replace"), None


def _box_progress(box: str | None):
    """The way to a box's own half of a backup, and where it lies there — or None for a box whose half
    msa2 does not read: wallbee's snapshot of the watch-tower's identity takes under a second."""
    if box == "nas":
        return _read_nas, NAS_KOPIA_PROGRESS
    if box == "forgebee":
        return _read_forgebee, FORGEBEE_KOPIA_PROGRESS
    return None


def _kopia_state(text: str, job: str) -> tuple[dict | None, str | None]:
    """A job's state as kopia-snapshot writes it -> (state, None), or (None, why it is not one)."""
    try:
        state = json.loads(text)
    except ValueError:
        return None, "not JSON"
    if (not isinstance(state, dict) or state.get("schema") != KOPIA_PROGRESS_SCHEMA
            or state.get("job") != job or state.get("step") not in KOPIA_STEPS
            or not isinstance(state.get("at"), int) or isinstance(state.get("at"), bool)):
        return None, "not a state this collector reads"
    return state, None


def _snapshot_reading(job: str, state: dict, read, directory: str, degraded: list[str],
                      now: float) -> dict:
    """A snapshot's own words -> where it is, and how far once kopia's line is read: `done`, the
    files and links gone through, and `p`, that over `before` — the files and links of the
    source's snapshot before (Daniel, 2026-12-02: "2. ok")."""
    def num(v):
        return v if isinstance(v, int) and not isinstance(v, bool) else None
    out = {"step": "snapshot",
           "host": state.get("host") if isinstance(state.get("host"), str) else None,
           "path": state.get("path") if isinstance(state.get("path"), str) else None,
           "part": num(state.get("part")), "parts": num(state.get("parts")),
           "before": num(state.get("before"))}
    if isinstance(state.get("unread"), str):
        # The count before could not be had, or kopia's progress could not be written: the
        # snapshot runs as it would have, and the wall has nothing to measure.
        degraded.append(f"backup {job}: {state['unread']}")
        out["unread"] = state["unread"]
        return out
    text, why = read(f"{directory}/{job}.log", tail=KOPIA_TAIL_B)
    if why:
        degraded.append(f"backup {job}: kopia's progress {why}")
        out["unread"] = f"progress {why}"
        return out
    done = kopia_done(text) if text is not None else None
    if done is None:
        if now - state["at"] > KOPIA_SILENT_S:
            what = ("no progress written" if text is None
                    else "kopia's progress line not understood")
            degraded.append(f"backup {job}: {what} in {KOPIA_SILENT_S} s")
            out["unread"] = what
        return out
    out["done"] = done
    if out["before"]:
        out["p"] = round(min(1.0, done / out["before"]), 4)
    return out


def backup_reading(job: str, since: int | None, degraded: list[str],
                   now: float | None = None) -> dict:
    """What a running backup job's own words say about this run: {} while it has said nothing
    (its first moment, or a word older than the run); otherwise `step`, and for a snapshot where it
    is and how far (_snapshot_reading); for `away`, the box whose own unit takes its snapshot now —
    read through to that box's own word where msa2 reads it (_box_progress): nas's snapshot, and
    forgebee's snapshot, stop and start. `unread`, with a `degraded` note, where a read could not look
    or what it found is not understood."""
    now = time.time() if now is None else now
    if not isinstance(since, int):
        return {}
    text, why = _read_local(f"{KOPIA_PROGRESS}/{job}.json")
    if why:
        degraded.append(f"backup {job}: its step is {why}")
        return {"unread": f"step {why}"}
    if text is None:
        return {}
    state, why = _kopia_state(text, job)
    if why:
        degraded.append(f"backup {job}: its step is {why}")
        return {"unread": f"step {why}"}
    if state["at"] < since - KOPIA_SKEW_S:
        return {}
    if state["step"] == "snapshot":
        return _snapshot_reading(job, state, _read_local, KOPIA_PROGRESS, degraded, now)
    if state["step"] != "away":
        return {"step": state["step"]}
    box = state.get("box") if isinstance(state.get("box"), str) else None
    out = {"step": "away", "host": box}
    way = _box_progress(box)
    if way is None:
        return out
    read, where = way
    text, why = read(f"{where}/{job}.json")
    if why:
        degraded.append(f"backup {job}: {box}'s step is {why}")
        out["unread"] = f"{box}'s step {why}"
        return out
    # Not there: the box has not begun — or, on nas, on a job's FIRST run, nas has made the file since
    # an earlier tick found it missing, and msa2's NFS client answers from its memory of that miss until
    # it checks the folder again (45–61 s, measured 2026-12-02). Later runs rewrite a file that exists,
    # read fresh at every open. Documented and kept, at Daniel's call (docs/runbook-backups.md).
    if text is None:
        return out
    theirs, why = _kopia_state(text, job)
    if why:
        degraded.append(f"backup {job}: {box}'s step is {why}")
        out["unread"] = f"{box}'s step {why}"
        return out
    if theirs["at"] < state["at"] - KOPIA_SKEW_S:
        return out
    if theirs["step"] == "snapshot":
        return _snapshot_reading(job, theirs, read, where, degraded, now)
    # The box's own stop and start: forgebee stops and starts the forge itself, and the row says so as
    # it says msa2's (Daniel, 2026-12-03: "D2 yes"). nas stops nothing, so says neither.
    if theirs["step"] in ("stop", "start"):
        return {"step": theirs["step"], "host": box}
    return out


def backup_progress(timers: list[dict], degraded: list[str], now: float | None = None) -> None:
    """Hand each running backup's timer row what its job says about this run, as `backup`
    (backup_reading). Only a row whose unit runs: a job that has ended has said its last."""
    for row in timers:
        unit = row.get("activates")
        if (row.get("running") is True and isinstance(unit, str)
                and unit.startswith("kopia-backup-") and unit.endswith(".service")):
            reading = backup_reading(unit[len("kopia-backup-"):-len(".service")],
                                     row.get("since"), degraded, now)
            if reading:
                row["backup"] = reading


# ⭐ IDLE IS NOT DEAD ([[hoststats-idle-collectors-read-dead]]). These collectors carry the
# demand gate (hub-demand's `due host`, hosts/msa2/hub-demand.nix) and run only while someone
# looks at the wall, so after a dark spell their files are old by design — and until
# 2026-11-30 the wall's first look after one named all four dead, for the minute until each
# had ticked once. A stale file alone cannot tell the two apart; the collector's unit can: its
# demand gate turning a start away leaves a skip (parse_unit_runs). The name each relay goes
# by, and the unit that writes its file.
COLLECTOR_UNITS = {
    "kestra": "kestra-stats.service",
    "ci": "ci-stats.service",
    "recording": "recording-stats.service",
    "statuspage": "statuspage-stats.service",
    "netlat": "netlat.service",
}


def collector_resting(unit: str, timers: list[dict], runs: dict[str, dict] | None) -> bool:
    """Whether a collector whose file is stale is at rest rather than dead, in systemd's
    own words: its last attempt was a skip, or it has not had its first since boot, and its
    timer will ask again — or its run is under way. Anything else leaves a stale file a
    fault, named on the wall: a run that ended, well or not, and left the file old (a live
    collector writes a fresh file every run, its source down or not); a timer no longer
    scheduled — stopped, failed or gone; a unit systemd does not know; and records systemd
    could not give, which claim nothing (`degraded` says so beside it).

    What it cannot see: a gate that turns a collector away while the wall IS looked at.
    Those skips read as rest. hoststats rides the same gate on the same feed, so that fault
    shows as its own payload falling back to the two-minute floor, and the page greys msa2's
    rings once its payload is 30 s old (`setAge` in app/hub/site/app.js).
    """
    if runs is None:
        return False
    run = runs.get(unit)
    timer = next((t for t in timers if t.get("activates") == unit), None)
    if run is None or timer is None:
        return False
    if run["running"]:
        return True
    if timer.get("next") is None:
        return False
    return "skipped" in run or "ended" not in run


def read_nas_pool(degraded: list[str]) -> dict | None:
    """The nas-written pool truth, read off the NFS mount it travels on.

    Same frozen-mount discipline as probe_tank: a killed-after-2s child, never
    open() in-process (a hard-NFS hang would D-state the collector). Absent or
    garbled -> a degraded note; the page shows "pool stats pending".
    """
    try:
        out = _run(["cat", NAS_STATS], timeout=2.0)
    except (subprocess.TimeoutExpired, OSError):
        degraded.append("nas pool stats unreadable (tank frozen?)")
        return None
    if out.returncode != 0:
        degraded.append("nas pool stats missing")
        return None
    try:
        return json.loads(out.stdout)
    except ValueError:
        degraded.append("nas pool stats unparseable")
        return None


def _relay_lanes(path: str, name: str, degraded: list[str],
                 resting: bool = False) -> list[dict]:
    """A sibling collector's contract lanes, for `jobs` — the relay `kestra_jobs` and
    `statuspage_jobs` share. The records are ADR-0081 lanes already and pass through as
    records. What is not a record is a payload this relay does not understand, and it
    says so rather than quietly drawing less. A stale file is dropped, and named unless
    its collector is at rest (`resting`, collector_resting)."""
    try:
        if time.time() - os.stat(path).st_mtime > 600:
            if not resting:
                degraded.append(f"{name} stats stale (collector dead?)")
            return []
        with open(path) as fh:
            data = json.load(fh)
    except OSError:
        return []
    except ValueError:
        degraded.append(f"{name} stats unparseable")
        return []
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        degraded.append(f"{name} stats: no jobs list")
        return []
    notes = data.get("degraded")
    for note in notes if isinstance(notes, list) else []:
        degraded.append(f"{name}: {note}")
    records = [j for j in data["jobs"] if isinstance(j, dict)]
    if len(records) != len(data["jobs"]):
        degraded.append(f"{name} stats: an entry that is not a record was dropped")
    return records


def kestra_jobs(degraded: list[str], resting: bool = False) -> list[dict]:
    """Relay kestra-stats' lanes into `jobs` ([[timers-kestra-finished-work]]).

    A live collector always writes FRESH files (kestra-down = no lanes +
    its own degraded note), so a stale mtime here means the COLLECTOR died —
    report and drop rather than show ghost runs on the wall — unless its demand
    gate is resting it (`resting`, collector_resting): then drop it in silence.
    Absent = not deployed / first boot: silent.

    Which runs are lanes is kestra-stats' to say — past the bar for load, or just ended
    having passed it — and how long an ended one draws is the wall's: this only carries
    them. Until hoststats/v8 it relayed `running` and `next` as a section of their own.
    A file from that collector has no `jobs` list and is named as one, for the one tick
    between this relay landing and the collector's first run.
    """
    return _relay_lanes(KESTRA_STATS, "kestra", degraded, resting)


def ci_stats(degraded: list[str], resting: bool = False) -> dict | None:
    """Relay the ci-stats snapshot (the forge gate + in-house GitLab pipelines).

    Same contract as kestra_jobs above: a live collector always writes FRESH files, so
    a stale mtime means the COLLECTOR died — report and drop rather than pulse a run
    that finished twenty minutes ago — unless it is at rest (`resting`): dropped in
    silence. Absent = not deployed yet: silent.

    ⭐ The relay NAMES its keys rather than forwarding the blob, so a section the
    collector stops emitting has to be dropped here too. `github` went that way on
    2026-08-09 (ci-stats/v2): re-injecting an empty `{}` for it would have been a
    section the wall could read forever from a producer that no longer exists.
    """
    try:
        if time.time() - os.stat(CI_STATS).st_mtime > 600:
            if not resting:
                degraded.append("ci stats stale (collector dead?)")
            return None
        with open(CI_STATS) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("ci stats unparseable")
        return None
    for note in data.get("degraded", []):
        degraded.append(f"ci: {note}")
    return {"gitlab": data.get("gitlab", [])}


def recording_stats(degraded: list[str], resting: bool = False) -> dict | None:
    """Relay the recording-story snapshot (the in-flight zone's session strips).

    Same contract as kestra_jobs above: a live collector always writes FRESH files, so
    a stale mtime means the COLLECTOR died — report and drop rather than leave a
    session strip walking acts that finished half an hour ago — unless it is at rest
    (`resting`): dropped in silence. Absent = not deployed yet: silent. The relay NAMES
    its keys rather than forwarding the blob — the collector's `repos` carry-forward
    cache and `timing` are its own business. Beside
    `sessions` it names the two things `claim_last` asks before it calls a finished
    whisper job nobody's: when the collector looked (`collected_at`) and whether it could
    read every pipelines page that tick (`pipelines_read`).
    """
    try:
        if time.time() - os.stat(RECORDING_STATS).st_mtime > 600:
            if not resting:
                degraded.append("recording stats stale (collector dead?)")
            return None
        with open(RECORDING_STATS) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("recording stats unparseable")
        return None
    for note in data.get("degraded", []):
        degraded.append(f"recordings: {note}")
    return {"sessions": data.get("sessions", []),
            "collected_at": data.get("collected_at"),
            "pipelines_read": data.get("pipelines_read") is True}


def statuspage_jobs(degraded: list[str], resting: bool = False) -> list[dict]:
    """Relay a vendor's status-page lanes into `jobs` ([[netbird-status-on-wall]]).

    Same contract as kestra_jobs above: the collector writes a FRESH file every run — a
    green one too, which sent nothing to the vendor and says `skipped` — so a stale mtime
    means the COLLECTOR died: report and drop rather than keep an incident walking on the
    wall after it resolved — unless it is at rest (`resting`): dropped in silence. Absent
    = not deployed yet: silent.
    """
    return _relay_lanes(STATUSPAGE_STATS, "statuspage", degraded, resting)


def bambu_jobs(degraded: list[str]) -> list[dict]:
    """Relay the 3D printers' lanes into `jobs` ([[probepi-wall]]).

    Same contract as kestra_jobs above: the collector writes a FRESH file every run — probepi
    unread too, as no lanes and a degraded note of its own — so a stale mtime means the
    COLLECTOR died: report and drop rather than keep a print walking that has ended. It has no
    demand gate and is never at rest, so a stale file is always named. Absent = not deployed
    yet: silent.
    """
    return _relay_lanes(BAMBU_STATS, "bambu", degraded)


# The message-bot kinds; recording_* jobs are deliberately EXCLUDED here — they are
# the story strip's `notes` act (recording-stats), and one fact gets one instrument.
#
# The worker's two opt-in lanes (app/obsidianai/src/worker/lanes.py); every other type is the
# claude lane there by construction, and here too. A copy, because this reader runs on the host
# and not in the pod — and a checked one: the gate reads lanes.py and fails when a type has
# moved lanes over there and not here ($OBSIDIANAI_LANES_PY).
_OAI_TRANSCRIBE_LANE = ("transcribe", "create_room")
_OAI_SPEECH_LANE = ("speak_reply",)
_OAI_KIND = {"transcribe": "voice", "ask_claude": "chat", "create_room": "room",
             "email_digest": "digest", "briefing_assemble": "briefing", "speak_reply": "speech"}
_OAI_ACT = {"ask_claude": "reply", "create_room": "room",
            "email_digest": "digest", "briefing_assemble": "briefing", "speak_reply": "speak"}
# The names obsidianai gives its renders at the speech portal — RENDER_FILENAME in
# app/obsidianai/src/worker/handlers/speak_reply.py (an answer read aloud, per job) and in
# briefing.py (the morning report, per DATE): the join from a strip's `speak` station to the
# portal row it waits on ([[hub-oai-speak-stage]], [[hub-briefing-speak-stage]]). The gate
# reads both literals and fails when a copy here differs ($OBSIDIANAI_SPEAK_REPLY_PY,
# $OBSIDIANAI_BRIEFING_PY).
_OAI_SPEAK_RENDER = "speak_reply-{job_id}"
_OAI_BRIEFING_RENDER = "{date}_morning-briefing"
# The kind a message keeps for its WHOLE walk, named by the station its first link
# engraved — never by the type of whichever job happens to be open, which is what
# made a typed `!new` read `room` and then `chat` halfway through.
_OAI_FIRST_KIND = {"transcribe": "voice", "room": "room"}
# A chain's links in the order the backend writes them (src/api/router.py): the first job
# (transcribe or create_room), the reply its completion chains, the speech that reply's
# completion chains in a room reading aloud. The furthest one is where a message ended.
_OAI_LINK = {"ask_claude": 1, "speak_reply": 2}
# How long a message may sit with its first job DONE and its reply row not yet
# written. The backend completes the first job, talks to Matrix, and only then
# inserts the reply (src/api/router.py) — measured on msa2 2026-08-24 across 24 live
# chains: transcribe hands off in 0.10-0.18 s, create_room (a Matrix room to make
# first) in 0.44-1.07 s. This bound is ~50x the worst of those, and it exists for the
# one case a result cannot rule out — a backend that dies mid-handoff, or a room that
# never gets created. Past it the row drops rather than lingering forever.
_OAI_HANDOFF_S = 60
# A speech job walks two stations of its own ([[hub-oai-listening-stage]]): `rewrite`, the one
# model turn that rewrites the answer for listening (Daniel, 2026-12-01: "rewrite"), and `speak`,
# its render. The rewrite's station is the worker's own record of it (OBSIDIANAI_REWRITES), and
# these are the record's words for which text the job read — its result's `read` carries the
# same. The gate writes a record through obsidianai's own module and reads it back here.
_OAI_LISTENING = "listening version"
_OAI_AS_WRITTEN = "as written"
# How long a claimed speech job may have no rewrite on record before `degraded` says the station
# is drawn from the claim. The handler writes the entry before its model turn, milliseconds after
# the claim; the turn itself ran 2 to 50 s on msa2 (260 jobs, 2026-10-29 to 2026-11-30).
_OAI_REWRITE_GRACE_S = 30


def _oai_engraved_speech() -> list[dict]:
    """A message's speech stations as engraved from arrival in a room that reads aloud — new
    dicts at every call, because tts_jobs fills a walk's stations in place."""
    return [{"name": "rewrite", "st": "wait"}, {"name": "speak", "st": "wait"}]


def _oai_rewrites(degraded: list[str]) -> dict:
    """The speech lane's record of its rewrites, by job (OBSIDIANAI_REWRITES). Absent: nothing has
    been read aloud since the worker began writing it — empty, and silent. Unreadable: empty, and
    said in `degraded`, since every `rewrite` station is then drawn from its job's claim, which is
    not the work's word."""
    try:
        with open(OBSIDIANAI_REWRITES) as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        degraded.append(f"obsidianai rewrite record unreadable ({type(exc).__name__})")
        return {}
    rewrites = doc.get("rewrites") if isinstance(doc, dict) else None
    if not isinstance(rewrites, dict):
        degraded.append("obsidianai rewrite record unreadable (no rewrites)")
        return {}
    return rewrites


def _oai_rewrite_of(rewrites: dict, jid, claimed) -> dict | None:
    """This attempt's entry for a speech job, or None. A retried job begins its entry again, so an
    entry that began before the attempt's claim is an earlier attempt's (a second of slack: the
    claim is the backend's stamp and the entry the worker's, on msa2's one clock)."""
    entry = rewrites.get(jid)
    if not isinstance(entry, dict) or not isinstance(entry.get("began"), (int, float)):
        return None
    if claimed is not None and entry["began"] < claimed - 1:
        return None
    return entry


def _oai_rewritten(read) -> dict:
    """The `rewrite` station once the turn has ended: ticked — and `warn`, the yellow tick, when
    the job went on to read the answer as written (Daniel, 2026-12-01: "perhaps a yellow
    checkmark"; it happened four times in October, each a rewrite the model refused)."""
    act = {"name": "rewrite", "st": "done"}
    if read == _OAI_AS_WRITTEN:
        act["warn"] = "read as written"
    return act


def _oai_speech_walk(jid, status, created, claimed, rewrites, now, degraded) -> list[dict]:
    """A speech job's own two stations while it walks ([[hub-oai-listening-stage]]).

    Pending, it waits at `rewrite` from when the router wrote it. Claimed, `rewrite` is on from
    the moment the worker's record says the turn began and ends as the record says, ticked or
    yellow; `speak` then waits until tts_jobs fills it from the render. No entry for this attempt
    is read as its claim — the handler writes one before its model turn, milliseconds after the
    claim — and once the claim is _OAI_REWRITE_GRACE_S old with still none, `degraded` says the
    station is the claim's and not the work's word. `rewrites` is called, never held: the file is
    read once a tick, and only when a speech job asks.
    """
    if status != "processing":
        return [{"name": "rewrite", "st": "wait", "since": created}, {"name": "speak", "st": "wait"}]
    entry = _oai_rewrite_of(rewrites(), jid, claimed)
    if entry is None:
        if claimed is not None and now - claimed >= _OAI_REWRITE_GRACE_S:
            degraded.append("obsidianai: a speech job has no rewrite on record — its rewrite "
                            "station is drawn from its claim")
        return [{"name": "rewrite", "st": "on", "since": claimed}, {"name": "speak", "st": "wait"}]
    if not isinstance(entry.get("ended"), (int, float)):
        return [{"name": "rewrite", "st": "on", "since": int(entry["began"])},
                {"name": "speak", "st": "wait"}]
    return [_oai_rewritten(entry.get("read")),
            {"name": "speak", "st": "wait", "since": int(entry["ended"])}]


def _oai_speech_end(con, jid, status, rewrites) -> list[dict]:
    """A speech job's two stations once it has closed — the worker's word on each, never worked
    out here.

    Done, its result is the receipt: `read` says the rewrite gave the listening version (ticked)
    or failed so the answer was read as written (yellow), and `skipped` that there was nothing to
    say, so nothing was rewritten or rendered (both passed over). A result that says neither
    leaves `rewrite` unlit — unread — and `speak` ticked.

    Failed, it has no result, and the record says how far it got. A rewrite that ended is ticked
    and the job failed at `speak` — how all three speech jobs that failed on msa2 failed, at the
    portal; one that began and never ended is where it stopped, `speak` unlit. With nothing on
    record for this attempt, it failed before its rewrite began (no portal address) or the record
    was lost: `rewrite` stays unlit, and the failure is `speak`'s, the job's own station as it was.
    """
    row = con.execute(
        "SELECT picked_up_at, "
        "CASE WHEN json_valid(result) THEN json_extract(result, '$.read') END, "
        "CASE WHEN json_valid(result) THEN json_extract(result, '$.skipped') END "
        "FROM jobs WHERE id = ?", (jid,)).fetchone()
    picked, read, skipped = row if row else (None, None, None)
    if status == "done":
        if read in (_OAI_LISTENING, _OAI_AS_WRITTEN):
            return [_oai_rewritten(read), {"name": "speak", "st": "done"}]
        if skipped is not None:
            return [{"name": "rewrite", "st": "skip"}, {"name": "speak", "st": "skip"}]
        return [{"name": "rewrite", "st": "wait"}, {"name": "speak", "st": "done"}]
    try:
        claimed = datetime.fromisoformat(str(picked)).timestamp()
    except (TypeError, ValueError):
        claimed = None
    entry = _oai_rewrite_of(rewrites(), jid, claimed)
    if entry is None:
        return [{"name": "rewrite", "st": "wait"}, {"name": "speak", "st": "bad"}]
    if not isinstance(entry.get("ended"), (int, float)):
        return [{"name": "rewrite", "st": "bad"}, {"name": "speak", "st": "wait"}]
    return [_oai_rewritten(entry.get("read")), {"name": "speak", "st": "bad"}]


def _oai_key(jid, conv, msg) -> str:
    """A row's identity: the MESSAGE, so the strip survives the job handoff.

    A message-bot job always carries a message_id — the bot writes the message row
    first, then the job (src/bot/matrix_bot.py) — while briefings and digests carry
    none, and each of those IS its own row, so they fall back to the job.
    """
    return f"{conv}:{msg}" if msg else f"job:{jid}"


def _oai_reply_coming(con, jid, jtype) -> bool | None:
    """Does a DONE first link's own result say the backend chains a reply behind it?

    The tests are the backend's own branches (src/api/router.py `_complete_transcribe` /
    `_complete_create_room`): a rejected voice note, an empty transcription, a room whose
    sender is unknown chain NOTHING. True = a reply follows; False = the worker's result says
    none will; None = the result could not be read as one, which is not an answer either way.
    """
    row = con.execute("SELECT result FROM jobs WHERE id = ?", (jid,)).fetchone()
    try:
        result = json.loads((row[0] if row else None) or "null")
    except ValueError:
        return None
    if not isinstance(result, dict):
        return None
    if result.get("rejected"):
        return False
    if jtype == "transcribe":
        return bool(result.get("transcription"))
    if jtype == "create_room":
        return bool(result.get("sender"))
    return True


def _oai_handoff(con, first_of, chained, gapped) -> dict:
    """Messages caught mid-handoff: first job done, reply row not written yet.

    Without this the split that `key` closes reopens for 0.1-1.1 s per message: the
    first link leaves the open set before its successor exists, so a tick landing in
    the gap draws nothing and the strip despawns and respawns anyway.

    The candidates are already narrow — a first link finished inside _OAI_HANDOFF_S
    with no `ask_claude` beside it — so this is one of the two places that pay to read a
    `result` (`_oai_finished` is the other), and on almost every tick it reads none. Held
    only while the first job's own result says a reply is coming (`_oai_reply_coming`): a
    row promising a reply nobody will write is the wall lying.
    """
    out = {}
    for mid, (jid, jtype, vault, title, done_at, speaks) in gapped.items():
        if mid in chained:
            continue
        if _oai_reply_coming(con, jid, jtype) is not True:
            continue
        first = first_of[mid]
        out[mid] = {"key": f"{mid[0]}:{mid[1]}", "kind": _OAI_FIRST_KIND[first],
                    "vault": vault, "room": title, "lane": "claude",
                    "acts": [{"name": first, "st": "done"},
                             {"name": "reply", "st": "wait", "since": done_at},
                             *(_oai_engraved_speech() if speaks else [])]}
    return out


def _oai_speak_handoff(con, first_of, spoken, answered) -> dict:
    """Messages caught between their answer and its reading: the reply job done in a room
    that reads answers aloud, the `speak_reply` row not written yet.

    The same gap `_oai_handoff` holds, one link later ([[hub-oai-speak-stage]]): the backend
    marks the reply done, posts the answer to Matrix and only THEN writes the speech job
    (src/api/router.py `complete_job` → `_complete_ask_claude`), so a tick in between saw a
    message whose walk had ended and the next tick respawned it as a strip of its own.

    Held only while the router will really write that job — it queues nothing for an answer
    with no text, so the reply's own `response_text` is asked, in SQL, for the few candidates
    inside the bound: that column is the whole answer, and this runs on the 5 s lane.

    A turn that answered while its run was held open (ADR-0095 §7) has a speech job already
    when its run ends — its first answer's ([[hub-oai-two-answers-one-turn]]) — so what is asked
    is whether one was written for THIS reply's end: `spoken` holds when a message's newest speech
    job was created, and only one created at or after the reply closed counts. The router writes
    it after marking the reply done, so the order of the two stamps is the order of the writes.
    """
    out = {}
    for mid, (jid, vault, title, done_at, closed) in answered.items():
        if spoken.get(mid, float("-inf")) >= closed:
            continue
        row = con.execute(
            "SELECT CASE WHEN json_valid(result) THEN "
            "coalesce(length(json_extract(result, '$.response_text')), 0) > 0 ELSE 0 END "
            "FROM jobs WHERE id = ?", (jid,)).fetchone()
        if not row or not row[0]:
            continue
        first = first_of.get(mid)
        out[mid] = {"key": f"{mid[0]}:{mid[1]}",
                    "kind": _OAI_FIRST_KIND[first] if first else _OAI_KIND["ask_claude"],
                    "vault": vault, "room": title, "lane": "speech",
                    "acts": [*([{"name": first, "st": "done"}] if first else []),
                             {"name": "reply", "st": "done"},
                             {"name": "rewrite", "st": "wait", "since": done_at},
                             {"name": "speak", "st": "wait"}]}
    return out


def _oai_finished(con, now, ends, first_of, chained, read, heard, rewrites) -> list[tuple]:
    """The messages whose chain has just ENDED, as rows that still carry their walk and say
    when it ended ([[hoststats-finished-work]]) — so the wall holds each lane three minutes,
    green or red, instead of losing it the moment its last job closes.

    A chain has ended when its furthest link has closed with its end stamped, and `ends` holds
    the link that closed LAST of each such chain; it is drawn when that link closed inside
    FINISHED_KEEP_S — and the chain is not still walking: a message with a link open, or held
    mid-handoff, already has a row this tick, and obsidianai_jobs ships one row per key. The
    last to close is the furthest link, except in a turn that answered while its run was held
    open: its first answer's reading can end before the reply does
    ([[hub-oai-two-answers-one-turn]]), and the end drawn from that reading made a reply ended at
    its backstop green, or drew nothing at all. Such a reply's speech stations keep what its
    reading did (`read`, the newest speech job's status, and `heard`, its id — read through
    `_oai_speech_end`), and stay as engraved when nothing was read. The verdict is the WORKER's,
    never
    worked out here: a `failed` job reds its own station, and so does a first link whose
    result says no reply will come — a voice note it could not make out, nothing heard, a
    room with no sender (Daniel, 2026-10-01: red, on the wall's ordinary three minutes; the
    room has already been told). Stations the walk never reached stay as they were engraved,
    unlit: the row keeps the shape its lane had, so it completes in place.

    What draws nothing, as before: a first link that promised a reply which never came inside
    the handoff bound, and one whose result cannot be read. How those ended is unread, and a
    verdict made up here would be the wall lying. Measured on msa2 2026-10-01: neither has
    occurred in 139 chains; one first link was rejected, none failed.
    """
    rows = []
    for mid, (_closed, jtype, status, at, jid, vault, title, tts, audio) in ends.items():
        if now - at >= FINISHED_KEEP_S:
            continue
        first = first_of.get(mid)
        end = "bad" if status == "failed" else "done"
        # Engraved from arrival in a room that reads aloud — the rule the open rows follow.
        speak = _oai_engraved_speech() if tts else []
        if jtype == "speak_reply":
            lane, kind = "speech", _OAI_KIND["speak_reply"]
            acts = _oai_speech_end(con, jid, status, rewrites)
            if mid in chained:
                kind = _OAI_FIRST_KIND[first] if first else _OAI_KIND["ask_claude"]
                acts = [*([{"name": first, "st": "done"}] if first else []),
                        {"name": "reply", "st": "done"}, *acts]
        elif jtype == "ask_claude":
            lane = "claude"
            kind = _OAI_FIRST_KIND[first] if first else _OAI_KIND["ask_claude"]
            if read.get(mid) in ("done", "failed"):
                speak = _oai_speech_end(con, heard[mid], read[mid], rewrites)
            acts = [*([{"name": first, "st": "done"}] if first else []),
                    {"name": "reply", "st": end}, *speak]
        else:
            # The first link is as far as the message got. Failed, it is red by its own
            # status; done with nothing behind it, its result decides.
            if status == "done" and _oai_reply_coming(con, jid, jtype) is not False:
                continue
            head = "transcribe" if jtype == "transcribe" or audio else "room"
            lane, kind = "transcribe", _OAI_FIRST_KIND[head]
            acts = [{"name": head, "st": "bad"}, {"name": "reply", "st": "wait"}, *speak]
        rows.append((mid, {"key": f"{mid[0]}:{mid[1]}", "kind": kind, "vault": vault,
                           "room": title, "lane": lane, "acts": acts, "ended": at}))
    return rows


def _oai_finished_solo(con, now, ep, degraded) -> list[tuple]:
    """The jobs that are each their own row — briefings and digests carry no message — and
    have just ended, on the same terms as `_oai_finished`.

    The morning briefing's reading is BEST-EFFORT inside its one job (briefing.py): a render
    that fails does not fail the job, and the worker says so in its result (`audio`). So a
    done briefing whose `audio` is false ends red at `speak` — the room was told "audio
    unavailable this morning" — and one that says nothing about audio (a no-op re-run) leaves
    the station unlit. A FAILED briefing failed before its reading began: every raise in the
    handler sits above it.
    """
    closed = con.execute(
        "SELECT j.id, j.type, j.status, j.conversation_id, j.message_id, j.vault_id, "
        "j.created_at, j.completed_at, c.room_title, "
        "CASE WHEN json_valid(j.result) THEN json_extract(j.result, '$.audio') END "
        "FROM jobs j LEFT JOIN conversations c ON c.id = j.conversation_id "
        "WHERE j.status IN ('done', 'failed') AND j.completed_at >= ? "
        "AND j.type NOT LIKE 'recording_%' AND (j.message_id IS NULL OR j.type NOT IN "
        "('transcribe', 'create_room', 'ask_claude', 'speak_reply')) "
        "ORDER BY j.completed_at DESC LIMIT ?",
        (_finished_since(now), FINISHED_GUARD + 1)).fetchall()
    if len(closed) > FINISHED_GUARD:
        degraded.append(f"obsidianai: over {FINISHED_GUARD} jobs ended inside "
                        f"{FINISHED_KEEP_S // 60} min — the oldest are not drawn")
    rows = []
    for jid, jtype, status, conv, msg, vault, created, done_at, title, audio in \
            closed[:FINISHED_GUARD]:
        at = ep(done_at)
        if at is None or now - at >= FINISHED_KEEP_S:
            continue
        kind = _OAI_KIND.get(jtype, jtype)
        end = "bad" if status == "failed" else "done"
        if jtype == "briefing_assemble":
            spoke = "wait" if status == "failed" or audio is None else "done" if audio else "bad"
            acts = [{"name": "briefing", "st": end}, {"name": "speak", "st": spoke}]
        else:
            acts = [{"name": _OAI_ACT.get(jtype, kind), "st": end}]
        lane = ("transcribe" if jtype in _OAI_TRANSCRIBE_LANE
                else "speech" if jtype in _OAI_SPEECH_LANE else "claude")
        rows.append((ep(created), {"key": _oai_key(jid, conv, msg), "kind": kind,
                                   "vault": vault, "room": title, "lane": lane,
                                   "acts": acts, "ended": at}))
    return rows


# How lit a station is, for the one row a message ships while two of its jobs are open.
_OAI_LIVE = {"on": 2, "wait": 1}
# Which stations a row's job OWNS, by its lane: the reply its `reply`, a reading its `rewrite`
# and `speak`, a first link its own. Every other station in a row is a copy or engraved.
_OAI_OWNS = {"claude": ("reply",), "speech": ("rewrite", "speak"),
             "transcribe": ("transcribe", "room")}


def _oai_one_row_per_message(rows: list[tuple], claimed: set[int] = frozenset()) -> list[tuple]:
    """The walking rows, one per message even while two of its jobs are open.

    A boxed room's turn can answer twice (ADR-0095 §7): the answer it has while a command the
    agent left running holds the run open, and the reply at the run's end — and in a room that
    reads aloud each answer gets a speech job of its own. So a message can have its reply and
    its first reading open at once, or both readings, and a row per open job put it on the wire
    twice under one key, which the wall cannot draw ([[hub-oai-two-answers-one-turn]]). Here the
    message's rows become one, in the place of its first: each station is the act of the job
    that owns it (`_OAI_OWNS`), of a claimed job before a queued one (`claimed`, the rows' ids),
    and of the job that has it most lit — `on`, then `wait`, then `done` — so the reply stays lit
    while the run is open and `rewrite` and `speak` are each reading's own in turn (Daniel,
    2026-10-24: *"D1 a) as recommended"*), and the lane is that of the job the walk is on.
    Owner first since [[hub-oai-listening-stage]]: a reading's `speak` waits while its rewrite
    runs, level with the reply's engraved one, and the row must hold the reading's own.

    ⭐ Each station IS its job's own act, never a copy. tts_jobs fills a reading's `speak` in
    place, and marks every station before it done in that job's own walk (`renders`): through a
    copy the fill would never reach the row, and through the row's own list a reading would
    tick the reply of a run that is still open.
    """
    groups: dict[str, list[dict]] = {}
    for _, row in rows:
        groups.setdefault(row["key"], []).append(row)
    out = []
    for order, row in rows:
        group = groups.pop(row["key"], None)
        if group is None:
            continue                     # a later row of a message already shipped
        if len(group) == 1:
            out.append((order, row))
            continue
        acts, lanes = [], []
        for name in (a["name"] for a in max((r["acts"] for r in group), key=len)):
            act, lane = max(((a, r["lane"], name in _OAI_OWNS.get(r["lane"], ()), id(r) in claimed)
                             for r in group for a in r["acts"] if a["name"] == name),
                            key=lambda c: (c[2], c[3], _OAI_LIVE.get(c[0]["st"], 0)))[:2]
            acts.append(act)
            lanes.append(lane)
        on = next((i for i, a in enumerate(acts) if a["st"] != "done"), len(acts) - 1)
        out.append((order, {**row, "acts": acts, "lane": lanes[on]}))
    return out


def whisper_job(degraded: list[str]) -> dict | None:
    """whisper's own pointer for the ONE transcription it is decoding: `{job, last}`.

    `job` is `{file, size_b, started, queued_s, duration_s, processed_s, segments,
    language}` or null when idle; `processed_s / duration_s` is the honest fraction
    (the file's seconds decoded against its length), `segments` a count with no total.
    `file` is the CALLER's filename — whisper knows nothing about sessions or messages,
    so who owns the job is decided here (obsidianai) and in recording-stats (sessions),
    and recorded on the job as `claimed_by` so the wall draws it exactly once.

    Absent = whisper not deployed with the file, or never started: silent (the
    kestra_jobs contract). Stale = whisper died mid-job: a note, and the job dropped —
    a probe that could not look learned nothing, never a fill.
    """
    try:
        with open(WHISPER_STATE) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("whisper job file unparseable")
        return None
    if not isinstance(data, dict):
        return None
    job = data.get("job") if isinstance(data.get("job"), dict) else None
    if job is not None:
        updated = data.get("updated")
        if not isinstance(updated, int) or time.time() - updated > WHISPER_STALE_S:
            degraded.append("whisper job state stale (whisper died mid-job?)")
            job = None
        else:
            job = {**job, "claimed_by": None}
    last = data.get("last") if isinstance(data.get("last"), dict) else None
    # The engine block (additive since 2026-09-09, [[whisper-card-lane]]): which lane the
    # pod is on, the child holding the model, and a LATCHED card refusal — whisper fell
    # back to the CPU and stays there until its next start. That is the loud half of
    # ADR-0083 §3's "never degrade silently": a note on the wall, not a silent slowdown.
    engine = data.get("engine") if isinstance(data.get("engine"), dict) else None
    refused = (engine or {}).get("card_refused")
    if isinstance(refused, dict):
        degraded.append("whisper: card refused, on the CPU since %s — %s"
                        % (time.strftime("%H:%MZ", time.gmtime(refused.get("at") or 0)),
                           str(refused.get("reason") or "?")[:160]))
    return {"job": job, "last": last, "engine": engine}


def _session_tracks(recordings: dict | None):
    """Every transcription the feed carries — one a session is in, or one that has just
    ended — as `(act, files)`, `files` being the track names it holds or None when the
    collector could not list them."""
    for session in (recordings or {}).get("sessions") or []:
        for act in session.get("acts") or []:
            if act.get("name") != "transcribe":
                continue
            if act.get("st") != "on" and act.get("ended") is None:
                continue
            tracks = act.get("tracks")
            yield act, ({t.get("file") for t in tracks} if isinstance(tracks, list) else None)


def claim_by_recordings(whisper: dict | None, recordings: dict | None) -> None:
    """Stamp whisper's job `claimed_by = "recordings"` when a session being transcribed
    holds that file among its tracks.

    ⭐ The claim is the session's TRACK LIST (`tracks[].file`), which recording-stats ships
    from the first tick it sees the pipeline — not its own attribution (`cur`), which it
    can only renew on its 55 s tick: read from `cur`, every change of track left the new
    one unclaimed for up to a tick, and the wall drew it a second time as a
    `whisper · <file>` lane beside the strip that owns it ([[recording-finished-work]]).
    `cur` still claims for a session whose track list could not be read.

    Its own function ON PURPOSE: the first cut inlined this loop in
    snapshot() as `for a in acts`, and Python's loop variable leaked over the CPU sample
    `a` taken at the top of snapshot() — every tick with a whisper job AND a session on
    the feed died in cpu_pct with `KeyError: 0`, and the hub served a stale snapshot
    for exactly the seconds the wall was meant to show (measured 2026-08-26 21:59Z,
    six ticks). A scope of its own makes that class impossible here.
    """
    job = (whisper or {}).get("job")
    if not job or job.get("claimed_by") is not None:
        return
    for act, files in _session_tracks(recordings):
        if act.get("st") == "on" and (job.get("file") in (files or ())
                                      or (act.get("cur") or {}).get("file") == job.get("file")):
            job["claimed_by"] = "recordings"
            return


def oai_owned(started: int, finished: int) -> bool | None:
    """Whether obsidianai was transcribing across `started`–`finished`: a `transcribe` job,
    or a `create_room` (its handler transcribes a first voice message), claimed before
    the span began and not closed before it ended. The worker runs one such job at a
    time and whisper one job at a time, so a span inside that window was its upload.

    None when the queue could not be asked — unread, never "no". Absent db = obsidianai is
    not on this box: no. Two seconds of slack either side: whisper stamps whole seconds.
    """
    if not os.path.exists(OBSIDIANAI_DB):
        return False
    lo = datetime.fromtimestamp(started + 2, timezone.utc).isoformat()
    hi = datetime.fromtimestamp(finished - 2, timezone.utc).isoformat()
    try:
        con = sqlite3.connect(f"file:{OBSIDIANAI_DB}?mode=ro", uri=True, timeout=2)
        try:
            return con.execute(
                "SELECT 1 FROM jobs WHERE type IN ('transcribe', 'create_room') "
                "AND picked_up_at IS NOT NULL AND picked_up_at <= ? "
                "AND (completed_at IS NULL OR completed_at >= ?) LIMIT 1",
                (lo, hi)).fetchone() is not None
        finally:
            con.close()
    except sqlite3.Error:
        return None


def claim_last(whisper: dict | None, recordings: dict | None,
               now: float | None = None) -> None:
    """Say whose whisper's LAST job was, on the job: `claimed_by` — `"recordings"`,
    `"obsidianai"`, or None for nobody's — and `unread` when that could not be told.

    whisper says how its last job ended (`finished`, `ok`) and nothing about who sent it,
    and the wall may draw a finished job as a lane of its own only when it is nobody's:
    a session's track ends on the session's own strip, a voice note on its message's.
    A lap for "the job last seen unclaimed" was built once and taken out — both claims
    used to land late, so most short jobs ended unclaimed and drew twice
    ([[hoststats-finished-work]]). So the question is asked of records that cover the
    job's own start to finish, never of what a tick happened to see:

      * obsidianai's — `audio.wav`, and its queue holds a transcribing job across the
        span (`oai_owned`);
      * a session's — a transcription on the feed, running or just ended, holds the file
        among its tracks. recording-stats keeps an ended one on the wire five minutes
        with its tracks, longer than the three this lap can run;
      * nobody's — only when that could have been seen. A track's job runs INSIDE its
        session's pipeline, so a recording-stats snapshot collected after the job began,
        with every pipelines page read, shows the session if there is one. An older
        snapshot, an unread page, a transcription whose track list could not be listed,
        a queue that could not be asked: `unread`, and the wall draws nothing. The defer
        is bounded by recording-stats' tick — a hand-run job shorter than that gets its
        lap up to a tick late, and never a second lane.

    Stamped only inside the wire window: older than that the wall draws nothing anyway.
    """
    last = (whisper or {}).get("last")
    if not isinstance(last, dict):
        return
    started, finished = last.get("started"), last.get("finished")
    now = time.time() if now is None else now
    if not isinstance(finished, int) or now - finished >= FINISHED_KEEP_S:
        return
    last["claimed_by"] = None
    if not isinstance(started, int):
        last["unread"] = True       # no span to ask about
        return
    unread = False
    if last.get("file") == "audio.wav":
        owned = oai_owned(started, finished)
        if owned:
            last["claimed_by"] = "obsidianai"
            return
        unread = owned is None
    for _act, files in _session_tracks(recordings):
        if files is None:
            unread = True           # a transcription whose tracks nobody could list
        elif last.get("file") in files:
            last["claimed_by"] = "recordings"
            return
    looked = _iso_epoch(str((recordings or {}).get("collected_at") or "").replace("Z", "+00:00"))
    if not (recordings or {}).get("pipelines_read") or looked is None or looked <= started:
        unread = True
    if unread:
        last["unread"] = True


def obsidianai_jobs(degraded: list[str], whisper: dict | None = None,
                    renders: dict[str, dict] | None = None) -> dict | None:
    """obsidianai's message jobs as pre-walked stage rows — the open ones, and the ones
    that have just ended — plus lane depth.

    A row carrying `ended` is FINISHED ([[hoststats-finished-work]]): its message's chain, or
    its one job, closed at that epoch, and its acts say how — every reached station `done`, or
    the one that failed `bad`. It stays on the feed FINISHED_KEEP_S under the key its walk
    had, so the wall completes the lane in place and drops it three minutes after the end
    (`_oai_finished`, `_oai_finished_solo`). A row without `ended` is still walking.

    [[obsidianai-wall-card]] (Daniel: the bots "can have a differing amount of
    stages"): a VOICE message is two chained db jobs — `transcribe`, whose completion
    creates the `ask_claude` reply with the SAME conversation_id + message_id
    (src/api/router.py `_complete_transcribe`; `_complete_create_room` chains
    identically) — so its row walks transcribe -> reply, while a text message walks
    reply alone. The voice/text call is that (conversation_id, message_id) join
    against a DONE first link, never a heuristic.

    ⭐ That pair is also the row's IDENTITY, and shipping the job id instead drew ONE
    message as TWO pipelines ([[hub-oai-pipeline-split]], Daniel 2026-08-24): the
    strip despawned when the transcribe row left the open set and a second spawned
    beside it with its first station already full. Three things follow, all decided
    here because the renderer only draws what this ships:

      * `key` is the message, so the strip lives from arrival to answer;
      * the walk and the `kind` belong to the MESSAGE, so a chained reply keeps the
        station its first link engraved (transcribe for audio, room for a typed
        `!new`) instead of shrinking to a bare reply mid-flight;
      * a message between its first job completing and its reply row existing has NO
        open job at all — a real gap, measured — so it is HELD (`_oai_handoff`).

    A room that reads its answers aloud (`conversations.tts`, ADR-0087) adds a third link:
    the reply's completion writes `speak_reply` under the same message
    ([[hub-oai-speak-stage]]), so the walk ends in that job's two stations — `rewrite`, the model
    turn that rewrites the answer for listening, drawn from the worker's own record of it
    ([[hub-oai-listening-stage]], `_oai_speech_walk`), and `speak`, its render — engraved from
    arrival, held across the reply → speech gap (`_oai_speak_handoff`), `speak` filled from its
    render. The morning briefing ends in a `speak` station inside its ONE job
    ([[hub-briefing-speak-stage]]):
    `briefing` is the Claude work, `speak` the reading. Each walk waiting on a render is handed
    out in `renders` — keyed by the name the render goes by at the portal, with the time this
    attempt was claimed — and tts_jobs fills it from the read that draws the card's lanes.

    A boxed room's turn can ANSWER TWICE (ADR-0095 §7, [[hub-oai-two-answers-one-turn]]): what
    it has while a command it left running holds the run open, posted at once, and the rest
    at the run's end, each read aloud in such a room. So two of a message's jobs can be open at
    once — the reply and its first reading, or both readings — and the message still ships one
    row, each station its own job's (`_oai_one_row_per_message`); the gap after the run's end
    is held until its second reading is written; and its lap is read from the link that closed
    last, which the first reading is not.

    Absent db = not deployed: silent (the kestra_jobs contract); unreadable =
    degraded. Read-only URI open; the pod owns the file.
    """
    if not os.path.exists(OBSIDIANAI_DB):
        return None

    def _ts(v):
        try:
            return datetime.fromisoformat(str(v)).timestamp()
        except (ValueError, TypeError):
            return None

    def _ep(v):
        t = _ts(v)
        return None if t is None else int(t)

    now = time.time()
    # The speech lane's record of its rewrites, read once a tick and only when a speech job asks.
    memo: dict = {}

    def rewrites() -> dict:
        if "r" not in memo:
            memo["r"] = _oai_rewrites(degraded)
        return memo["r"]

    try:
        con = sqlite3.connect(f"file:{OBSIDIANAI_DB}?mode=ro", uri=True, timeout=2)
        try:
            # room_title joins along so the wall speaks the ROOM's name, never an
            # id (Daniel 2026-08-12: "ids are not for the wall").
            open_rows = list(con.execute(
                "SELECT j.id, j.type, j.status, j.conversation_id, j.message_id, "
                "j.vault_id, j.created_at, j.picked_up_at, j.payload, c.room_title, c.tts "
                "FROM jobs j LEFT JOIN conversations c ON c.id = j.conversation_id "
                "WHERE j.status IN ('pending', 'processing') "
                "AND j.type NOT LIKE 'recording_%' ORDER BY j.created_at"))
            # One pass over the CHAIN — a message's first job, the reply its
            # completion writes, and the speech that reply's completion writes in a
            # room reading aloud — in cheap columns only: no payload and no result (a
            # done reply's result is the whole Claude answer, and this runs on the
            # 5 s lane). `audio` is pushed into SQL for the same reason; a
            # create_room counts as a transcription only when it actually carried
            # audio, because its handler transcribes exactly then. `instr`, the exact
            # test the open rows make in Python — never LIKE, where `_` matches any
            # character and case is ignored, so a typed command that merely mentions
            # an "audio filename" read as audio and its walk changed station at the
            # handoff.
            first_of, chained, start_of, gapped = {}, set(), {}, {}
            # `spoken`: when a message's newest speech job was created, `read` that job's status
            # and `heard` its id — a held turn has one before its reply ends (`_oai_speak_handoff`).
            spoken, read, heard, answered = {}, {}, {}, {}
            # ...and, for the messages that have just finished, two readings of each chain: its
            # FURTHEST link, which says whether the chain has ended with its end stamped, and the
            # link that closed LAST, which its end is drawn from (`_oai_finished`).
            tails, lasts = {}, {}
            for (jid, jtype, status, conv, msg, vault, created, done_at, audio,
                 title, tts) in con.execute(
                    "SELECT j.id, j.type, j.status, j.conversation_id, "
                    "j.message_id, j.vault_id, j.created_at, j.completed_at, "
                    "instr(j.payload, 'audio_filename') > 0, c.room_title, c.tts FROM jobs j "
                    "LEFT JOIN conversations c ON c.id = j.conversation_id "
                    "WHERE j.message_id IS NOT NULL AND j.type IN "
                    "('transcribe', 'create_room', 'ask_claude', 'speak_reply')"):
                mid = (conv, msg)
                began = _ep(created)
                if began is not None and (mid not in start_of
                                          or began < start_of[mid]):
                    start_of[mid] = began    # the MESSAGE arrived with its first job
                at = _ep(done_at)
                order = (_OAI_LINK.get(jtype, 0), began or 0)
                link = (jtype, status, at, jid, vault, title, tts, audio)
                if mid not in tails or order >= tails[mid][0]:
                    tails[mid] = (order, *link)
                closed = _ts(done_at) if status in ("done", "failed") else None
                if closed is not None and (mid not in lasts or closed >= lasts[mid][0]):
                    lasts[mid] = (closed, *link)
                if jtype == "speak_reply":
                    made = _ts(created) or 0.0
                    if made >= spoken.get(mid, float("-inf")):
                        spoken[mid], read[mid], heard[mid] = made, status, jid
                elif jtype == "ask_claude":
                    chained.add(mid)
                    if status == "done" and tts and at is not None \
                            and now - at < _OAI_HANDOFF_S:
                        answered[mid] = (jid, vault, title, at, closed)
                elif status == "done":
                    first_of[mid] = ("transcribe" if jtype == "transcribe" or audio
                                     else "room")
                    if at is not None and now - at < _OAI_HANDOFF_S:
                        gapped[mid] = (jid, jtype, vault, title, at, bool(tts))
            held = _oai_handoff(con, first_of, chained, gapped)
            held.update(_oai_speak_handoff(con, first_of, spoken, answered))
            # A chain has ended when its furthest link has closed with its end stamped, and its
            # end is the link that closed last — another link in a turn that answered while its
            # run was held open, whose first reading can end before its reply does.
            ends = {mid: lasts[mid] for mid, (_order, _jtype, status, at, *_) in tails.items()
                    if status in ("done", "failed") and at is not None}
            finished = _oai_finished(con, now, ends, first_of, chained, read, heard, rewrites)
            solo = _oai_finished_solo(con, now, _ep, degraded)
        finally:
            con.close()
    except sqlite3.Error as exc:
        degraded.append(f"obsidianai queue unreadable ({str(exc)[:60]})")
        return None

    rows, queue = [], {"claude": 0, "transcribe": 0, "speech": 0}
    claimed: set[int] = set()      # the rows of claimed jobs, for the one row per message
    for jid, jtype, status, conv, msg, vault, created, picked, payload, title, tts in open_rows:
        lane = ("transcribe" if jtype in _OAI_TRANSCRIBE_LANE
                else "speech" if jtype in _OAI_SPEECH_LANE else "claude")
        if status == "pending":
            queue[lane] += 1
        st = "on" if status == "processing" else "wait"
        since = _ep(picked if status == "processing" else created)
        kind = _OAI_KIND.get(jtype, jtype)
        first = first_of.get((conv, msg))
        # A message in a room that reads its answers aloud ends in `rewrite` and `speak`,
        # engraved from arrival so the strip never grows a station mid-walk. Only a message's
        # own chain speaks: the router writes the speech job behind that message's answer.
        speak = _oai_engraved_speech() if tts and msg else []
        if jtype == "transcribe":
            acts = [{"name": "transcribe", "st": st, "since": since},
                    {"name": "reply", "st": "wait"}, *speak]
        elif jtype == "create_room":
            # Voice command or text command — either way the chained reply
            # follows, so the walk is two wagons; the first names what the
            # handler is actually doing.
            head = "transcribe" if "audio_filename" in (payload or "") else "room"
            acts = [{"name": head, "st": st, "since": since},
                    {"name": "reply", "st": "wait"}, *speak]
        elif jtype == "ask_claude" and first:
            # The chained reply inherits the message's engraved first station and
            # its kind, so neither changes under the reader at the handoff.
            kind = _OAI_FIRST_KIND[first]
            acts = [{"name": first, "st": "done"},
                    {"name": "reply", "st": st, "since": since}, *speak]
        elif jtype == "speak_reply":
            # The message's last link: its walk before it is done, then the job's own two
            # stations — `rewrite` from the worker's record of it, `speak` filled from its render
            # (tts_jobs, via `renders`) ([[hub-oai-listening-stage]]). A speech job with no chain
            # behind it — one written before it carried its message — keeps its own two alone.
            own = _oai_speech_walk(jid, status, _ep(created), _ep(picked), rewrites, now,
                                   degraded)
            if (conv, msg) in chained:
                kind = _OAI_FIRST_KIND[first] if first else _OAI_KIND["ask_claude"]
                acts = [*([{"name": first, "st": "done"}] if first else []),
                        {"name": "reply", "st": "done"}, *own]
            else:
                acts = own
            if status == "processing" and renders is not None:
                renders[_OAI_SPEAK_RENDER.format(job_id=jid)] = (since, acts)
        elif jtype == "briefing_assemble":
            # The morning report and its reading, in one job (ADR-0046): `briefing` covers the
            # Claude work — sections, the note, the spoken script — and hands over to `speak`
            # when this attempt's render exists at the portal (tts_jobs, via `renders`). The
            # render is named by the report's DATE, from the job's own payload.
            acts = [{"name": "briefing", "st": st, "since": since}, {"name": "speak", "st": "wait"}]
            try:
                date = json.loads(payload or "{}").get("date")
            except (ValueError, AttributeError):
                date = None
            if status == "processing" and renders is not None and isinstance(date, str):
                renders[_OAI_BRIEFING_RENDER.format(date=date)] = (since, acts)
        else:
            acts = [{"name": _OAI_ACT.get(jtype, kind), "st": st, "since": since}, *speak]
        row = {"key": _oai_key(jid, conv, msg), "kind": kind, "vault": vault,
               "room": title, "lane": lane, "acts": acts}
        if status == "processing":
            claimed.add(id(row))
        rows.append((start_of.get((conv, msg), _ep(created)), row))
    for mid, row in held.items():
        rows.append((start_of.get(mid), row))
    # The messages and jobs that have just ended ride the same list, each with `ended`, so
    # the sort below leaves a finished strip in the slot its walk had.
    # ⭐ One row per key, and these lines are the ONE place that rule is kept. A message walks
    # as one row even while two of its jobs are open — a turn that answered while its run was
    # held open ([[hub-oai-two-answers-one-turn]]) — and what this tick already ships as walking
    # — a message with a link open, or held mid-handoff — is never also shipped as ended.
    # The second covers the race as well: each SELECT above reads its own
    # snapshot of the queue (a read opens no transaction), so a job the backend closes
    # between the open-rows read and the chain scan is open in one and ended in the other;
    # it ends on the next tick (found in review, 2026-10-01, by committing a completion
    # between the two reads).
    rows = _oai_one_row_per_message(rows, claimed)
    walking = {row["key"] for _, row in rows}
    rows.extend((start_of.get(mid), row) for mid, row in finished if row["key"] not in walking)
    rows.extend(entry for entry in solo if entry[1]["key"] not in walking)
    # Oldest first, by the MESSAGE's own arrival — so a strip keeps its slot from
    # arrival to answer instead of sliding down the zone each time the walk moves on.
    rows.sort(key=lambda r: r[0] or 0)

    out = {"jobs": [row for _, row in rows], "queue": queue}

    # Within-message progress ([[whisper-progress-any-caller]], Daniel: "transcription
    # of ANY kind in whisper -> show progress"). obsidianai always uploads as
    # `audio.wav` (src/worker/handlers/transcribe.py) and runs one transcribe job at a
    # time, so the rule is exact: whisper's job is `audio.wav` AND exactly one
    # transcribe act here is `on`. Two on (impossible today, but a rule must say what
    # it does) or a different filename: no fill, no guess. The act's `k`/`n` are
    # seconds — counted work with a real denominator, the contract's shape.
    job = (whisper or {}).get("job")
    lit = [a for row in out["jobs"] for a in row["acts"]
           if a["name"] == "transcribe" and a["st"] == "on"]
    waiting = False
    if job and job.get("file") == "audio.wav" and job.get("claimed_by") is None:
        dur = job.get("duration_s")
        if len(lit) == 1 and job.get("waiting_for_card"):
            # whisper has the message and is WAITING for the card ([[gpu-work-on-the-wall]]):
            # the act waits too, from the wait's own start, and says how many are ahead. A
            # voice note behind a long render must not read as a transcription in progress —
            # nor as two lanes, which is why the wait claims the job as the fill does.
            lit[0].update({"st": "wait", "since": job.get("waiting_since") or lit[0].get("since"),
                           "card_wait": job.get("card_queue_ahead")})
            job["claimed_by"] = "obsidianai"
            waiting = True
        elif len(lit) == 1:
            # ⭐ The claim does not wait for the audio's length. whisper learns that only
            # once the model has loaded — four seconds of a six-second voice note,
            # measured 2026-09-30 — and a claim that waited for it left most of a short
            # note's life unclaimed, drawn a second time as `whisper · audio.wav`
            # ([[recording-finished-work]]). The FILL still needs the length; until then
            # the station is on with nothing to count.
            job["claimed_by"] = "obsidianai"
            if isinstance(dur, (int, float)) and dur > 0:
                lit[0]["k"] = float(job.get("processed_s") or 0)
                lit[0]["n"] = float(dur)
    # After whisper returns, the act stays `on` for the handler's own tail — Haiku
    # cleanup, room creation — with no whisper job to fill from, and the cell fell
    # back to pulsing (Daniel, 2026-08-26: "switched to a spinner mid-transcription").
    # The audio IS fully decoded by then: whisper's `last` names this message's upload
    # and finished inside this act's window, so the bar reads FULL and the note says
    # what is left. The one-at-a-time invariant makes "inside the window" exact.
    last = (whisper or {}).get("last")
    if last and last.get("file") == "audio.wav" and last.get("ok") and len(lit) == 1 \
            and "k" not in lit[0] and not waiting:
        dur, fin, since = last.get("duration_s"), last.get("finished"), lit[0].get("since")
        if isinstance(dur, (int, float)) and dur > 0 and isinstance(fin, int) \
                and isinstance(since, int) and fin >= since:
            lit[0]["k"] = lit[0]["n"] = float(dur)
            lit[0]["post"] = "cleanup"
    # The gate verdict rides along only while FRESH (the worker rewrites it at
    # least per minute while claude-lane work is pending — the one time it
    # matters). A stale file is an idle queue's residue, not a gate state.
    try:
        with open(OBSIDIANAI_GATE) as fh:
            gate = json.load(fh)
        if isinstance(gate, dict) and time.time() - gate.get("checked_at", 0) < 600:
            out["gate"] = {k: gate.get(k) for k in
                           ("gated", "tripped", "resets_at", "override",
                            "fail_open", "u5h", "u7d")}
    except (OSError, ValueError):
        pass    # absent/unreadable verdict = no verdict; jobs still ship
    return out


def _iso_epoch(stamp) -> int | None:
    """The portal's ISO-8601 stamps (`datetime.isoformat`, UTC) as epoch seconds; None when
    the field is empty or not a stamp — a lane then has no `since`, never a made-up one."""
    try:
        return int(datetime.fromisoformat(stamp).timestamp())
    except (TypeError, ValueError):
        return None


def _higgs_acts(state: dict | None, picked: int | None, now: float,
                degraded: list[str]) -> list[dict]:
    """The stations of a Higgs render in flight, from the engine's own progress file."""
    if state is None:
        # The file that says where the render is could not be read (already a degraded
        # note): the render station orbits rather than claiming a place it cannot see.
        return [{"name": "queue", "st": "done"}, {"name": "card", "st": "done"},
                {"name": "render", "st": "on", "since": picked}]
    job = state.get("job")
    if isinstance(job, dict):
        updated = state.get("updated")
        if isinstance(updated, (int, float)) and now - updated > TTS_STALE_S:
            # Pieces force a write and a wait re-announces on the queue's heartbeat, so a
            # file this quiet belongs to an engine that stopped. The lane alarm reds on it;
            # the wall says so in words.
            degraded.append("tts engine progress stale (engine died mid-render?)")
        if job.get("waiting_for_card"):
            return [{"name": "queue", "st": "done"},
                    {"name": "card", "st": "wait", "since": job.get("waiting_since") or picked,
                     "ahead": job.get("card_queue_ahead")},
                    {"name": "render", "st": "wait"}]
        render = {"name": "render", "st": "on", "since": job.get("running_since") or picked}
        if isinstance(job.get("chunks"), int) and job["chunks"] > 0:
            render.update({"k": int(job.get("chunk") or 0), "n": job["chunks"]})
        return [{"name": "queue", "st": "done"}, {"name": "card", "st": "done"}, render]
    last = state.get("last")
    if isinstance(last, dict) and isinstance(last.get("finished"), int) and picked is not None \
            and last["finished"] >= picked:
        # The engine has answered THIS row's render (it finished after the claim) and the
        # portal is shaping the artifact — every piece is done, so the bar is full.
        n = last.get("chunks") if isinstance(last.get("chunks"), int) and last["chunks"] > 0 else 1
        return [{"name": "queue", "st": "done"}, {"name": "card", "st": "done"},
                {"name": "render", "st": "on", "k": n, "n": n, "since": last.get("running_since") or picked}]
    # Claimed, and the request has not reached the engine's door yet: waiting for the card.
    return [{"name": "queue", "st": "done"}, {"name": "card", "st": "wait", "since": picked},
            {"name": "render", "st": "wait"}]


def _tts_acts(row: tuple, state: dict | None, now: float, degraded: list[str]) -> list[dict]:
    """One open portal row's stations, fixed per engine from arrival to answer (tts_jobs)."""
    _jid, status, _target, engine, model, created, picked = row
    shape = engine or model or "higgs"
    if status == "pending":
        return [{"name": "queue", "st": "wait", "since": _iso_epoch(created)},
                *([{"name": "card", "st": "wait"}] if shape == "higgs" else []),
                {"name": "render", "st": "wait"}]
    if shape == "higgs":
        return _higgs_acts(state, _iso_epoch(picked), now, degraded)
    return [{"name": "queue", "st": "done"},
            {"name": "render", "st": "on", "since": _iso_epoch(picked)}]


def _speak_from_render(act: dict, render: list[dict]) -> None:
    """An obsidianai `speak` station, read off its render's stations ([[hub-oai-speak-stage]]).

    The station WAITS while the render does — in the portal's queue, or for the card with how
    many are ahead — and is ON once the render runs, filling with the render's own pieces as
    the engine counts them: the engine's k of n, the numbers the card's lane draws. A render
    the engine has answered is full, and `post` says that what is left is the audio reaching
    the room. The state is set both ways, because a walk can hand its station over still
    waiting (the briefing's does)."""
    cur = next((a for a in render if a.get("st") != "done"), None)
    if cur is None:
        return
    since = cur.get("since")
    if cur.get("st") == "wait":
        act.update(st="wait", since=since if since is not None else act.get("since"))
        if cur.get("name") == "card":
            act["card_wait"] = cur.get("ahead")
        return
    act["st"] = "on"
    if since is not None:
        act["since"] = since
    k, n = cur.get("k"), cur.get("n")
    if isinstance(k, int) and isinstance(n, int) and n > 0:
        act.update(k=k, n=n)
        if k >= n:
            act["post"] = "posting"


def tts_jobs(degraded: list[str], now: float | None = None,
             renders: dict[str, dict] | None = None) -> list[dict]:
    """The speech portal's jobs as contract lanes (ADR-0081, [[gpu-work-on-the-wall]]): what
    is being spoken, on which engine, how far — when it is only waiting, and, for
    FINISHED_KEEP_S after the portal closes a row, that it ended and how (`ended`).

    TWO FILES the tts pod writes on msa2's own disk (the obsidianai direct-read mold):
      * the portal's queue DB — every `pending` and `processing` row, its target, the model
        it asked for, and (migration 002) the `engine` the claim resolved — and the rows it
        has just closed, `done` or `failed`, with their `completed_at`;
      * the card engine's progress file (`tts-engine/v1`) — a Higgs render's wait for the
        card, its load, and piece k of n.

    THE JOIN IS BY CONSTRUCTION, never by clock: the portal is ONE serial lane
    (app/tts/app/worker.py), so at most one row is `processing` and a non-null `job` in the
    progress file is that row's render — the fact hosts/msa2/tts-lane-check stands on too.

    STATIONS ARE FIXED PER ENGINE from arrival to answer, so a lane never reshapes mid-flight:
    Higgs `queue → card → render` (render counted in pieces); Kokoro `queue → render`, where
    render has no numerator at all — a vendor server answering one POST writes no progress —
    so it orbits and the wall draws elapsed time: honest ignorance, the contract's last rule.
    A pending row asking for no model takes the Higgs shape, the portal's default.

    Absent DB = the portal never ran: no lanes, silent. Unreadable DB, or a progress file that
    cannot be read while a Higgs row is in flight = a `degraded` note. The job TEXT is never
    selected — the lane names the target, and nothing a person said reaches the wall.

    `renders` ([[hub-oai-speak-stage]], [[hub-briefing-speak-stage]]) maps the name a render
    goes by at the portal (the job's `filename`) to `(claimed, walk)`: the epoch its obsidianai
    job was claimed, and the walk whose last station is `speak` — obsidianai_jobs builds it.
    Each walk is filled HERE, from the rows and the progress file these lanes are drawn from,
    so a strip's station and the card's lane cannot disagree; the lane still draws, because the
    card's own view of its work stays whole. A name is looked up whatever its row's status: a
    render already `done` is the tail the station still shows while the worker fetches the
    audio and the backend posts it. THIS ATTEMPT'S render is the newest row of the name created
    after the claim — a briefing's name is its date, so a retry must not read the render an
    earlier attempt left behind, and a restarted speech job must not read its first render
    (both stamps are msa2's one clock). Once that render exists, every station before `speak`
    is done: the job has handed its work to the card — a spoken answer's `rewrite` among them,
    which keeps its `warn` when the answer was read as written ([[hub-oai-listening-stage]]). No
    row yet and a `failed` one (the worker ends its job on the next poll) leave the walk as built.
    """
    now = time.time() if now is None else now
    if not os.path.exists(TTS_DB):
        return []
    names = sorted(renders or ())
    try:
        con = sqlite3.connect(f"file:{TTS_DB}?mode=ro", uri=True, timeout=2)
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(jobs)")}
            engine_col = "engine" if "engine" in cols else "NULL"
            fields = (f"id, status, target, {engine_col}, json_extract(payload, '$.model'), "
                      "created_at, picked_up_at")
            rows = con.execute(
                f"SELECT {fields} FROM jobs WHERE status IN ('processing', 'pending') "
                "ORDER BY created_at ASC LIMIT 12").fetchall()
            closed = con.execute(
                f"SELECT {fields}, completed_at FROM jobs WHERE status IN ('done', 'failed') "
                "AND completed_at >= ? ORDER BY completed_at DESC LIMIT ?",
                (_finished_since(now), FINISHED_GUARD + 1)).fetchall()
            named: dict[str, list[tuple]] = {}
            if names:
                for name, *row in con.execute(
                        f"SELECT json_extract(payload, '$.filename'), {fields} FROM jobs "
                        f"WHERE json_extract(payload, '$.filename') IN ({','.join('?' * len(names))}) "
                        "ORDER BY created_at ASC", names):
                    named.setdefault(name, []).append(tuple(row))      # oldest first
        finally:
            con.close()
    except sqlite3.Error as exc:
        degraded.append(f"tts queue unreadable ({type(exc).__name__})")
        return []

    state = None
    if any(r[1] == "processing" and (r[3] or r[4] or "higgs") == "higgs"
           for r in (*rows, *(r for group in named.values() for r in group))):
        try:
            with open(TTS_ENGINE_STATE) as fh:
                state = json.load(fh)
            if not isinstance(state, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:
            degraded.append(f"tts engine progress unreadable ({type(exc).__name__})")
            state = None

    # A row's stations are worked out ONCE and shared by its lane and any station waiting on
    # it: `_higgs_acts` names a stale progress file in `degraded`, and twice is noise.
    lanes: list[tuple] = []
    acts_of: dict[str, list[dict]] = {}

    def lane(row: tuple, acts: list[dict]) -> dict:
        jid, _status, target, engine = row[:4]
        return {"id": f"tts/{str(jid)[:8]}", "host": "msa2",
                "label": f"tts · {target}" + (f" · {engine}" if engine else ""), "acts": acts}

    for row in rows:
        acts_of[row[0]] = _tts_acts(row, state, now, degraded)
        lanes.append((str(row[5] or ""), lane(row, acts_of[row[0]])))
    # The renders that have just ENDED ([[hoststats-finished-work]]): the same lane under the
    # same id, every station of its engine's walk done, with when the portal closed the row —
    # the wall holds it three minutes and then drops it. A FAILED row reds `render`, the
    # station whose audio never came: the row says whose fault it was (`fault`), not where in
    # the walk it stopped, and the lane alarm (tts-lane-check) is where that is told.
    if len(closed) > FINISHED_GUARD:
        degraded.append(f"tts: over {FINISHED_GUARD} renders ended inside "
                        f"{FINISHED_KEEP_S // 60} min — the oldest are not drawn")
    for *row, completed in closed[:FINISHED_GUARD]:
        ended = _iso_epoch(completed)
        if ended is None or now - ended >= FINISHED_KEEP_S:
            continue
        if row[0] in acts_of:
            # Each SELECT above reads its own snapshot of the queue, so a row the portal
            # closed between the two is open in one and ended in the other. What this tick
            # already ships as walking is not also shipped as ended; it ends on the next.
            continue
        shape = row[3] or row[4] or "higgs"
        acts = [{"name": name, "st": "done"}
                for name in (("queue", "card", "render") if shape == "higgs" else ("queue", "render"))]
        if row[1] == "failed":
            acts[-1]["st"] = "bad"
        lanes.append((str(row[5] or ""), {**lane(tuple(row), acts), "ended": ended}))
    # In the order the jobs ARRIVED, so a render that ends keeps the slot it walked in. The
    # key is `created_at` as TEXT — what the query above orders the open rows by — and the
    # sort is stable, so the open lanes stay exactly where the database put them, whatever a
    # stamp looks like; parsed to epochs, one that would not parse jumped to the front.
    lanes.sort(key=lambda entry: entry[0])
    out = [rec for _, rec in lanes]
    for name, (claimed, walk) in (renders or {}).items():
        mine = [r for r in named.get(name, ())
                if claimed is None or (_iso_epoch(r[5]) or 0) >= claimed]
        if not mine or mine[-1][1] not in ("pending", "processing", "done"):
            continue
        row = mine[-1]
        for station in walk[:-1]:
            station["st"] = "done"          # a yellow rewrite stays yellow: its `warn` is kept
        if row[1] == "done":
            walk[-1].update(st="on", p=1.0, post="posting")
        else:
            _speak_from_render(walk[-1],
                               acts_of.get(row[0]) or _tts_acts(row, state, now, degraded))
    return out


def parse_fdinfo_vram(text: str) -> dict | None:
    """The VRAM facts out of one /proc/<pid>/fdinfo/<fd> of a DRM client.

    Values come as "12 KiB" or as a bare "0" — both are KiB (the DRM fdinfo default
    unit), so a parser that only handled the suffixed form would read every zero-shaped
    field as unknown. Returns None when the fd is not an amdgpu client at all.
    """
    out: dict = {}
    for line in text.splitlines():
        key, _, val = line.partition(":")
        val = val.strip()
        if key in ("drm-driver", "drm-pdev", "drm-client-id"):
            out[key] = val
        elif key in ("drm-resident-vram", "drm-total-vram"):
            num = val.split()[0] if val else ""
            try:
                out[key] = int(num) * 1024
            except ValueError:
                out[key] = None
    if out.get("drm-driver") != "amdgpu" or "drm-pdev" not in out:
        return None
    return out


def gpu_holders(bdf: str | None = None) -> list[dict]:
    """Who holds the card, and how much VRAM each one has resident.

    /proc only — no amdgpu sysfs — so this CANNOT wake the card (ADR-0083 §5). Callers
    run it only when runtime_status already says `active`, which also makes it cheap:
    `suspended` MEANS no handle is open (BACO enters ~5 s after the last close), so there
    is nothing to enumerate on the 97 % of ticks that find the card asleep.

    One DRM client can be open on several fds; `drm-client-id` dedupes them, or a process
    that dup()ed its fd would be counted twice.
    """
    # Resolved at CALL time, never as a default argument: python binds a default once, at
    # def time, so `bdf: str = GPU_BDF` would freeze a copy of the constant and let the two
    # drift apart in silence — the walk would keep matching the old address while every
    # other read used the new one. Caught on msa2 while proving this walk against the iGPU.
    bdf = GPU_BDF if bdf is None else bdf
    seen: set[tuple[str, str]] = set()
    by_pid: dict[int, dict] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        fddir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fddir)
        except OSError:
            continue  # the process exited under us, or is not ours to read
        for fd in fds:
            try:
                target = os.readlink(f"{fddir}/{fd}")
            except OSError:
                continue
            if not target.startswith("/dev/dri/"):
                continue
            try:
                with open(f"/proc/{pid}/fdinfo/{fd}") as fh:
                    info = parse_fdinfo_vram(fh.read())
            except OSError:
                continue
            if not info or info.get("drm-pdev") != bdf:
                continue
            client = (entry, str(info.get("drm-client-id")))
            if client in seen:
                continue
            seen.add(client)
            rec = by_pid.setdefault(pid, {"pid": pid, "who": _holder_name(pid),
                                          "vram_b": 0})
            rec["vram_b"] += info.get("drm-resident-vram") or 0
    return sorted(by_pid.values(), key=lambda h: -h["vram_b"])


def _holder_name(pid: int) -> str:
    """A name a person can read: the container, else the unit, else the command.

    The cgroup line is the cheap half and needs no subprocess; a docker container id is
    resolved to its name by the caller of this module's `gpu()` in one `docker ps`, not
    once per holder.
    """
    try:
        with open(f"/proc/{pid}/cgroup") as fh:
            cg = fh.read().strip().rsplit(":", 1)[-1]
    except OSError:
        cg = ""
    marker = "docker-"
    if marker in cg and cg.endswith(".scope"):
        return "docker:" + cg.rsplit(marker, 1)[-1][: -len(".scope")]
    for part in reversed(cg.split("/")):
        if part.endswith(".service"):
            return part
    try:
        with open(f"/proc/{pid}/comm") as fh:
            return fh.read().strip()
    except OSError:
        return f"pid {pid}"


def _docker_names() -> dict:
    """container id -> name, for the holder walk. One call, only when someone holds."""
    r = _run(["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"], timeout=5)
    if r.returncode != 0:
        return {}
    out = {}
    for line in r.stdout.splitlines():
        cid, _, name = line.partition(" ")
        if cid and name:
            out[cid] = name
    return out


def _read_int(path: str) -> int | None:
    try:
        with open(path) as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


GPU_VITALS_UNREAD = {"temp_c": None, "temp_crit_c": None, "busy_pct": None}


def gpu_vitals(sys_dir: str | None = None) -> dict:
    """The card's temperature and load — Daniel, 2026-09-13: *"While the GPU memory bar is
    active I would like to see the GPU temperature and usage percentage next to the vram bar."*

    CALL THIS ONLY WHILE A CONSUMER HOLDS THE CARD. Both reads go through amdgpu's
    access-if-active path (the note at GPU_SYS): a sleeping card refuses them without waking,
    but a read that succeeds re-arms the card's 5 s autosuspend — so reading an awake card
    that nobody holds would keep it awake as long as the wall is watched. While a holder has
    it open the card is awake on the holder's own reference, and the read costs nothing.

    `temp_c` is the EDGE sensor (hwmon temp1, the one the vendor's own tools call "GPU
    temperature"), `temp_crit_c` its critical limit — a cached driver value, 110 °C on this
    card [measured 2026-09-13] — so the wall can grade the reading against the card's own
    limit instead of a number typed into app.js. A refused or absent read is None: unread,
    never a zero.
    """
    sys_dir = GPU_SYS if sys_dir is None else sys_dir
    hw = sorted(glob.glob(f"{sys_dir}/hwmon/hwmon*"))

    def milli_c(name: str) -> float | None:
        v = _read_int(f"{hw[0]}/{name}") if hw else None
        return round(v / 1000, 1) if v is not None else None

    return {"temp_c": milli_c("temp1_input"), "temp_crit_c": milli_c("temp1_crit"),
            "busy_pct": _read_int(f"{sys_dir}/gpu_busy_percent")}


def parse_ticket(raw: str) -> tuple[str, int | None]:
    """A queue ticket's body, as app/*/gpuqueue.py `Turn.take()` writes it:
    `<who> pid=<pid> at=<epoch>`. The pid is the consumer's OWN namespace's and means nothing
    here, so only who and when are kept."""
    parts = raw.split()
    who = parts[0] if parts else "?"
    at = None
    for p in parts[1:]:
        if p.startswith("at="):
            try:
                at = int(p[3:])
            except ValueError:
                at = None
    return who, at


def gpu_queue(qdir: str, degraded: list[str]) -> list[dict] | None:
    """The card queue in arrival order: one `{ticket, who, at}` per LIVE ticket.

    The first entry is the job that has the card (or is taking it this instant); the rest are
    waiting, and `at` is when each one arrived. The liveness test is the queue's own
    (gpuqueue.py `ahead()`): a ticket whose owner is alive is flock-ed, so a non-blocking lock
    that SUCCEEDS means the owner died, and that corpse is skipped exactly the way every
    consumer steps past it. The probe reads files and takes no lock a live job holds; it
    cannot touch the card.

    None = no queue was handed to this collector, or the directory does not exist (a host
    without a card): silent. A directory that exists and cannot be read lands in `degraded`
    and is also None — never an empty list, which would read as "nothing waiting".
    """
    if not qdir:
        return None
    tdir = os.path.join(qdir, "queue")
    try:
        names = sorted(n for n in os.listdir(tdir) if not n.startswith("."))
    except FileNotFoundError:
        return None
    except OSError as exc:
        degraded.append(f"gpu queue unreadable ({type(exc).__name__})")
        return None
    out: list[dict] = []
    for name in names:          # fixed-width numbers: a name sort is arrival order
        try:
            fd = os.open(os.path.join(tdir, name), os.O_RDONLY)
        except OSError:
            continue            # the job left between the listing and the open
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                continue        # lockable: its owner is gone (closing below releases it)
            except OSError as exc:
                if exc.errno not in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
                    degraded.append(f"gpu queue ticket {name} unreadable ({exc.errno})")
                    continue
            raw = os.read(fd, 256).decode("utf-8", "replace")
        finally:
            os.close(fd)
        who, at = parse_ticket(raw)
        out.append({"ticket": int(name) if name.isdigit() else None, "who": who, "at": at})
    return out


def gpu(prev: dict | None, degraded: list[str]) -> dict:
    """The discrete GPU as the wall reads it — and the read never wakes the card.

    THREE STATES, never two (ADR-0083 §5): `asleep` (verified suspended), `loaded` (the
    bar, and who holds it), and `unread` (this could not look). An empty bar that also
    means "the collector died" is indistinguishable from a quiet card, which is the
    failure this estate keeps re-learning — so an unreadable runtime_status is `unread`
    and lands in `degraded`, never a zero.

    `awake_s` is CONTINUOUS awake time, carried across ticks (`active_since`): the alarm
    wants "held for 40 minutes", which the kernel's cumulative runtime_active_time cannot
    answer. The cumulative pair rides along as the boot's own awake fraction — both are
    power/ files, safe on a sleeping card.
    """
    state = None
    try:
        with open(f"{GPU_PM}/runtime_status") as fh:
            state = fh.read().strip()
    except OSError:
        degraded.append("gpu runtime_status unreadable")
        return {"state": "unread", "bdf": GPU_BDF, "holders": [],
                "vram_total_b": None, "vram_used_b": None, "awake_s": None,
                "active_ms": None, "suspended_ms": None, "active_since": None,
                **GPU_VITALS_UNREAD, "queue": gpu_queue(GPU_QUEUE_DIR, degraded)}

    out = {
        "state": {"suspended": "asleep", "active": "loaded"}.get(state, state),
        "bdf": GPU_BDF,
        "holders": [],
        "vram_total_b": None,
        "vram_used_b": None,
        "active_ms": _read_int(f"{GPU_PM}/runtime_active_time"),
        "suspended_ms": _read_int(f"{GPU_PM}/runtime_suspended_time"),
        **GPU_VITALS_UNREAD,
        # The queue is files the consumers keep, never the driver: read on every tick, asleep
        # or not, because a job waiting for the card is exactly what the wall is asked about.
        "queue": gpu_queue(GPU_QUEUE_DIR, degraded),
    }
    if state == "error":
        # The dock-unpowered wedge (hosts/msa2/dgpu.md rule 3): loud, and NOT a hole.
        degraded.append("gpu runtime_status=error — wake failed; see dgpu.md rules 3-4")

    now = time.time()
    prev_gpu = (prev or {}).get("gpu") or {}
    if state == "active":
        since = prev_gpu.get("active_since") if prev_gpu.get("state") == "loaded" else None
        out["active_since"] = since or now
        out["awake_s"] = int(now - out["active_since"])
        # Only NOW are the driver's own files safe to read.
        out["vram_total_b"] = _read_int(f"{GPU_SYS}/mem_info_vram_total")
        out["vram_used_b"] = _read_int(f"{GPU_SYS}/mem_info_vram_used")
        holders = gpu_holders()
        if holders:
            names = _docker_names()
            for h in holders:
                if h["who"].startswith("docker:"):
                    h["who"] = names.get(h["who"][len("docker:"):], h["who"])
        out["holders"] = holders
        # Temperature and load ONLY while something holds the card: it is awake on the
        # holder's own reference, so the reads cannot keep it awake past the release
        # (gpu_vitals). Awake with nobody holding it — the state the hold alarm exists for —
        # is exactly when a read would be the thing holding it, so those stay unread.
        if holders:
            out.update(gpu_vitals())
    else:
        out["active_since"] = None
        out["awake_s"] = 0
    return out


def netlat(degraded: list[str], resting: bool = False) -> dict | None:
    """Relay the WAN latency sample (the home screen's third internet dial).

    A stale sample is dropped: the dial must never show a stale latency as if it were
    now. This collector is demand-gated on the same feed hoststats itself is, so when
    nobody is looking it stops, and the first run after the wall wakes is legitimately a
    minute behind. Until 2026-11-30 that kept this relay silent about a stale sample
    altogether — calling it "collector dead?" would have put a false fault on the panel
    every morning — so a netlat that had really died was never named. Now it says what
    its siblings say, and holds its peace for the same reason they do: while its unit is
    at rest (`resting`, collector_resting).
    """
    try:
        if time.time() - os.stat(NETLAT).st_mtime > 300:
            if not resting:
                degraded.append("netlat stale (collector dead?)")
            return None
        with open(NETLAT) as fh:
            data = json.load(fh)
    except OSError:
        return None
    except ValueError:
        degraded.append("netlat unparseable")
        return None
    for note in data.get("degraded", []):
        degraded.append(f"net: {note}")
    return {"internet": data.get("internet"), "lan": data.get("lan"),
            "collected_at": data.get("collected_at")}


def _state_file(name: str) -> str | None:
    """One deploy-loop state file's contents, or None when it does not exist."""
    try:
        with open(f"{DEPLOY_STATE}/{name}") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def deploy_state() -> dict:
    """This host's position in the GitOps loop (modules/deploy-pull.nix's state dir).

    The page pairs `applied` with the deploy tip that ci-stats reads off the forge to
    answer the only question a wall asks about a merge: has it reached the estate yet.
    The rest are the loop's exception states — `quarantined` is a sha that built and
    then failed (deploy_<host> is already red on the spine, but the sha itself is
    here), and `staged`/`staged_since` is ADR-0021 reboot debt, which is deliberately
    NOT a failure and therefore invisible in a green estate until it ages.

    ⭐ Shas are reported in full and compared in full. Never hand-expand a short sha:
    a staged-watcher once looped forever on a guessed long form.
    """
    since = _state_file("staged_since")
    return {"applied": _state_file("applied"),
            "staged": _state_file("staged"),
            "staged_since": int(since) if since and since.isdigit() else None,
            "quarantined": _state_file("quarantined")}


def press_feed(degraded: list[str]) -> dict | None:
    """The rebuilt press's own entry: where it stands, the part in flight or the last that
    ended, and each part's answer ([[press-on-its-timer]]; ADR-0102's amendment of
    2026-11-15). Relayed WHOLE and never re-judged: the parts write what the wall's menu
    shows, and neither this relay nor the page keeps a copy of their rules.

    An entry that could not be read is None AND a line in `degraded` — the menu and
    tools/estate-sync.sh both read a missing entry as "not read", never as "no press
    running", and the line says why. A stale one is still relayed, with a line: its
    `written` says how old it is, and the press's row on Gatus is what pages for a writer
    that stopped.
    """
    if not PRESS_FEED:
        return None
    try:
        age = time.time() - os.stat(PRESS_FEED).st_mtime
        with open(PRESS_FEED) as fh:
            data = json.load(fh)
    except OSError as exc:
        degraded.append(f"press entry not read ({exc.strerror or exc})")
        return None
    except ValueError:
        degraded.append("press entry unparseable")
        return None
    if not isinstance(data, dict) or data.get("schema") != PRESS_FEED_SCHEMA:
        degraded.append(f"press entry is not a {PRESS_FEED_SCHEMA}")
        return None
    if age > PRESS_FEED_STALE_S:
        degraded.append("press entry stale (its reporter dead?)")
    return data


def backup_stamps(degraded: list[str]) -> dict | None:
    """Last-success epoch per backup job from the stamp files; null = no stamp yet.

    Every table job appears, stamped or not — a job that never succeeds since stamps
    began (or a brand-new job) stays visibly null instead of silently absent. Epochs
    stay epochs: naming the oldest, the hue, the wording are the page's job. The
    Gatus seam (backups_nightly + its heartbeat) stays the pager; this is the wall's
    read of the same night.
    """
    names = os.environ.get("MANAMESH_BACKUP_JOBS", "").split()
    if not names:
        degraded.append("backup job list unbaked (MANAMESH_BACKUP_JOBS empty)")
        return None
    jobs: dict[str, int | None] = {}
    for name in names:
        try:
            jobs[name] = int(os.stat(f"{BACKUP_STAMPS}/{name}").st_mtime)
        except OSError:
            jobs[name] = None
    return {"jobs": jobs}


def kopia_box(degraded: list[str]) -> dict | None:
    """The backup box's disk numbers: live when awake, cached while it sleeps.

    The box may legitimately be off (RTC-wake nightly window; idle-shutdown is
    the acknowledged future — ADR-0011 Phase 10) and its disk only changes
    during backups, so last-known + fetched_at is the honest answer the rest of
    the day. Cache write is best-effort: a hand-run without the state dir still
    reports the live fetch.
    """
    now = _now()
    try:
        with urllib.request.urlopen(KOPIA_STATS_URL, timeout=2) as r:
            data = json.loads(r.read().decode())
        try:
            emit({"fetched_at": now, "data": data}, KOPIA_CACHE)
        except OSError:
            pass
        return {"live": True, "fetched_at": now, **data}
    except (OSError, ValueError):
        pass
    try:
        with open(KOPIA_CACHE) as fh:
            env = json.load(fh)
        return {"live": False, "fetched_at": env.get("fetched_at"), **env.get("data", {})}
    except (OSError, ValueError):
        degraded.append("kopia box unreachable, no cached stats")
        return None


def version_date(version: object) -> datetime | None:
    """The build date baked into a nixos version string (`26.05.20260820.5880666`).

    Found by SHAPE, never by position: the release field itself contains a dot, and
    a tagged release carries no date suffix at all — so "the third component" is a
    rule that breaks on the exact inputs it would matter for.
    """
    for part in str(version or "").split("."):
        if len(part) == 8 and part.isdigit() and part.startswith("20"):
            try:
                return datetime.strptime(part, "%Y%m%d").replace(tzinfo=timezone.utc)
            except ValueError:
                return None
    return None


def pi_facts(data: object, live: bool, fetched_at: object) -> dict | None:
    """One Pi's booted-vs-current facts, NAMED down to what the wall says.

    The relay names its keys (the ci_stats github lesson): a producer that stops
    emitting `booted_rev` drops the field here instead of ghosting on the wall
    forever. `booted_age_days` is derived HERE and not on the Pi — the box emits the
    two baked version strings as raw facts, and the arithmetic lands where the test
    suite is. It is a floor of 0, never negative: a booted system NEWER than the
    current one means a rollback, which is a real state and not a negative age.
    """
    if not isinstance(data, dict) or not data.get("current_system"):
        return None
    cur_d, boot_d = version_date(data.get("current_version")), version_date(data.get("booted_version"))
    age = max(0, (cur_d - boot_d).days) if cur_d and boot_d else None
    return {
        "live": live, "fetched_at": fetched_at, "at": data.get("collected_at"),
        "rev": data.get("rev"), "booted_rev": data.get("booted_rev"),
        "current_system": data.get("current_system"), "booted_system": data.get("booted_system"),
        "current_version": data.get("current_version"), "booted_version": data.get("booted_version"),
        "current_kernel": data.get("current_kernel"), "booted_kernel": data.get("booted_kernel"),
        "reboot_pending": data.get("reboot_pending"), "kernel_pending": data.get("kernel_pending"),
        # tryboot ([[pi-tryboot-fallback]]): the firmware default is the COMMITTED system,
        # which a box on the tryboot module reports; boxes without it emit nothing here.
        "committed_system": data.get("committed_system"),
        "commit_pending": data.get("commit_pending"),
        "booted_via_tryboot": data.get("booted_via_tryboot"),
        # the self-reboot ([[pi-reboot-round]]): `self_reboot` is the box's own promise
        # that it reboots after every landing (sessions 3/5 add the module), and
        # `tried_systems` the toplevels its one-try marker has armed. The press's round 2
        # read both until it retired ([[pi-consolidation]] #11); they stay relayed as the
        # box publishes them.
        "self_reboot": data.get("self_reboot"),
        "tried_systems": data.get("tried_systems"),
        "booted_at": data.get("booted_at"), "booted_age_days": age,
    }


def pihealth(degraded: list[str]) -> dict | None:
    """Every Pi's booted-vs-current facts: live when the box answers, cached when dark.

    ⭐ A DARK PI IS NOT DEGRADED, and this is the whole reason the collector is not
    just copies of kopia_box. A Pi may be switched off for long stretches BY DESIGN —
    wallpi was, until it retired, which is why its Gatus row carried no heartbeat
    ([[wallpi-health-publisher]]: "wallpi is offline" must never redden, "wallpi
    failed an update" must be loud). So an unanswered poll holds the last known
    facts with their age, and a box that has NEVER answered is simply absent. None
    of that belongs in `degraded`, which the wall renders as a fault — during a
    rollout it would put four standing warnings on the screen for boxes behaving
    correctly.

    Cost: one sequential 2 s fetch per entry in PIHEALTH_URLS, so a heavy tick with
    every Pi dark grows by 2 s a Pi. Against the unit's 45 s TimeoutStartSec
    (hoststats.nix), with the tank frozen and kopia asleep on the same tick, the worst
    case was ~15 s with four Pis — still clear with each one added since.
    Measured 2026-08-25 across 2595 ticks of one boot, a window that includes hours
    with every Pi unreachable: median 1.27 s, p95 1.41 s, max 9.3 s.
    """
    now = _now()
    try:
        with open(PIHEALTH_CACHE) as fh:
            cache = json.load(fh)
        if not isinstance(cache, dict):
            cache = {}
    except (OSError, ValueError):
        cache = {}

    out = {}
    for host, url in PIHEALTH_URLS.items():
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                data = json.loads(r.read().decode())
            cache[host] = {"fetched_at": now, "data": data}
            entry = pi_facts(data, True, now)
        except (OSError, ValueError):
            env = cache.get(host)
            env = env if isinstance(env, dict) else {}
            entry = pi_facts(env.get("data"), False, env.get("fetched_at"))
        if entry:
            out[host] = entry

    try:
        emit(cache, PIHEALTH_CACHE)
    except OSError:
        pass
    return out or None


def fleet_host(src: dict | None, live: bool = True) -> dict | None:
    """One fleet host's GitOps position, named out of its hubstats blob.

    [[hub-fleet-convergence]]: nas and kopia write modules/deploy-pull.nix's
    verdict files (applied / staged / quarantined shas) into the stats channels
    this collector already reads, and the relay NAMES its keys (the ci_stats
    github lesson) — a producer that stops emitting `deploy` drops out here
    instead of ghosting on the wall forever. `at` is the producer's own stamp;
    `live` says whether the blob is a live read or kopia's sleep cache, because
    a sleeping box is not out of step, it is asleep — that call is the page's,
    made on these two fields.
    """
    dep = src.get("deploy") if isinstance(src, dict) else None
    if not isinstance(dep, dict):
        return None
    return {"applied": dep.get("applied"), "staged": dep.get("staged"),
            "staged_since": dep.get("staged_since"),
            "quarantined": dep.get("quarantined"),
            "at": src.get("collected_at"), "live": live}


def fleet_block(nas_pool: dict | None, kopia_box: dict | None) -> dict | None:
    """The fleet's deploy positions for /api/host; absent producers stay absent.

    Derived every tick from the heavy lane's carried blobs — pure computation,
    no I/O, so it does not join HEAVY_KEYS. None (not {}) when neither producer
    speaks yet: a key the wall could read forever from producers that don't
    exist is the section-ghost class the ci_stats relay names.
    """
    out = {}
    nas = fleet_host(nas_pool)
    if nas:
        out["nas"] = nas
    kop = fleet_host(kopia_box, live=bool(kopia_box and kopia_box.get("live")))
    if kop:
        out["kopia"] = kop
    return out or None


def gc_host(src: dict | None) -> dict | None:
    """One host's estate-gc receipt, NAMED down to what the wall says.

    (ADR-0079.) The relay names its keys (the ci_stats github lesson): the wall
    reads status/at/freed_b/counts, never the raw receipt — a phase the
    collector stops emitting drops out here. `freed_b` folds the nix MiB and
    docker bytes into one number because the row says one thing: space back.
    A receipt whose any phase held reports "held" with the first reason —
    overdue-ness is the page's call, made on `at`.
    """
    if not isinstance(src, dict) or not isinstance(src.get("nix"), dict):
        return None
    nix = src["nix"]
    docker = src.get("docker") if isinstance(src.get("docker"), dict) else None
    statuses = [nix.get("status")] + ([docker.get("status")] if docker else [])
    reasons = list(nix.get("reasons") or []) + (docker.get("reasons") or [] if docker else [])
    freed = 0
    if isinstance(nix.get("freed_mib"), (int, float)):
        freed += int(nix["freed_mib"] * 1048576)
    if docker and isinstance(docker.get("freed_b"), (int, float)):
        freed += int(docker["freed_b"])
    return {"at": src.get("finished_at"),
            "status": "ok" if all(s == "ok" for s in statuses) else "held",
            "dry_run": bool(src.get("dry_run")),
            "freed_b": freed,
            "gens_deleted": nix.get("generations_deleted"),
            "images_deleted": docker.get("deleted") if docker else None,
            "reason": reasons[0] if reasons else None}


def gc_block(degraded: list[str], nas_pool: dict | None,
             kopia_box: dict | None) -> dict | None:
    """The fleet's GC receipts for /api/host (ADR-0079's visibility half).

    msa2's from its own state dir; nas's and kopia's out of the hubstats blobs
    the heavy lane already carries (kopia's survives the box's sleep in the
    cache, like everything else in that blob). Absent receipt = the host never
    ran — that host simply has no key, and the page's fixed three slots render
    "no run yet"; only an unparseable local receipt is a degraded note.
    """
    try:
        with open(GC_RECEIPT) as fh:
            own = json.load(fh)
    except OSError:
        own = None
    except ValueError:
        own = None
        degraded.append("estate-gc receipt unparseable")
    out = {}
    for host, src in (("msa2", own),
                      ("nas", nas_pool.get("gc") if isinstance(nas_pool, dict) else None),
                      ("kopia", kopia_box.get("gc") if isinstance(kopia_box, dict) else None)):
        row = gc_host(src)
        if row:
            out[host] = row
    return out or None


# ---------------------------------------------------------------- the heavy lane


def read_prev(output: str | None) -> dict | None:
    """Our own previous snapshot — what the heavy lane carries between refreshes."""
    if not output:
        return None
    try:
        with open(output) as fh:
            prev = json.load(fh)
    except (OSError, ValueError):
        return None
    return prev if isinstance(prev, dict) else None


def heavy_due(prev: dict | None, now_s: float) -> bool:
    """Refresh when the previous heavy_at is absent, unparseable, from the future
    (a clock step must not freeze the lane), or older than HEAVY_TTL_S."""
    try:
        at = datetime.fromisoformat(str(prev["heavy_at"]).replace("Z", "+00:00"))
    except (TypeError, KeyError, ValueError):
        return True
    age = now_s - at.timestamp()
    return not 0 <= age <= HEAVY_TTL_S


def heavy_lane(prev: dict | None, degraded: list[str]) -> dict:
    """The slow half of the snapshot: disk / pool / backup truth on its own clock.

    Carried runs RE-EMIT the refresh's notes (heavy_degraded rides the file for
    exactly this): "nas pool stats unreadable" surfaced by a 60 s refresh must not
    flap off the wall for the eleven fast ticks in between.
    """
    if not heavy_due(prev, time.time()):
        out = {k: prev.get(k) for k in HEAVY_KEYS}                # type: ignore[union-attr]
        out["heavy_at"] = prev["heavy_at"]                        # type: ignore[index]
        out["heavy_degraded"] = list(prev.get("heavy_degraded") or [])  # type: ignore[union-attr]
        degraded.extend(out["heavy_degraded"])
        return out
    hdeg: list[str] = []
    out = {
        "disks": {"root": disk_usage("/")},
        "tank": probe_tank(),
        "nas_pool": read_nas_pool(hdeg),
        "kopia_box": kopia_box(hdeg),
        "backups": backup_stamps(hdeg),
        "pis": pihealth(hdeg),
        "heavy_at": _now(),
        "heavy_degraded": hdeg,
    }
    degraded.extend(hdeg)
    return out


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


def snapshot(output: str | None = None) -> dict:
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

    prev_snapshot = read_prev(output)
    heavy = heavy_lane(prev_snapshot, degraded)
    # The timer units' records, read ahead of the relays: a collector whose file is stale
    # because its demand gate is resting it is not named dead (collector_resting).
    timers, runs = timer_records(degraded)
    # A running backup's row says how far its job is ([[kopia-backup-progress]]).
    backup_progress(timers, degraded)

    def resting(name: str) -> bool:
        return collector_resting(COLLECTOR_UNITS[name], timers, runs)

    # whisper's job, read once; claims are recorded on it by the lanes that own it
    # (obsidianai below; a recording session by its track list) — and on its LAST job,
    # which draws a lap of its own only when it was nobody's (claim_last).
    whisper = whisper_job(degraded)
    recordings = recording_stats(degraded, resting("recording"))
    claim_by_recordings(whisper, recordings)
    claim_last(whisper, recordings)

    # A `speak` station fills from its render ([[hub-oai-speak-stage]],
    # [[hub-briefing-speak-stage]]): obsidianai_jobs hands out each walk waiting on a render,
    # keyed by the render's name at the portal, and tts_jobs fills them from the read that
    # draws the card's lanes. The ORDER is the join, so it is spelled here rather than left to
    # the dict below.
    renders: dict[str, dict] = {}
    oai = obsidianai_jobs(degraded, whisper, renders)
    tts = tts_jobs(degraded, renders=renders)

    # `containers` (collect_containers) is deliberately NOT collected — see the
    # module docstring. Nothing re-injects an empty section: a key the wall could
    # read forever from a producer that no longer runs (the ci_stats github lesson).
    return {
        "schema": SCHEMA,
        "collected_at": _now(),
        "host": "msa2",
        "degraded": degraded,
        "uptime_s": uptime_s,
        "cores": os.cpu_count(),
        "load": load,
        "cpu_pct": cpu_pct(a, b),
        "mem": mem,
        "temp_c": read_temp_c(),
        **heavy,
        "fleet": fleet_block(heavy.get("nas_pool"), heavy.get("kopia_box")),
        "gc": gc_block(degraded, heavy.get("nas_pool"), heavy.get("kopia_box")),
        "ci": ci_stats(degraded, resting("ci")),
        "recordings": recordings,
        "obsidianai": oai,
        "whisper": whisper,
        # The card, read so that reading it cannot wake it (ADR-0083 §5). Fast lane: one
        # sysfs read while it sleeps, which is ~97 % of ticks.
        "gpu": gpu(prev_snapshot, degraded),
        "netlat": netlat(degraded, resting("netlat")),
        "deploy": deploy_state(),
        "press": press_feed(degraded),
        # ADR-0081's generic lane path. The speech portal produces here
        # ([[gpu-work-on-the-wall]]); a vendor's status page ([[netbird-status-on-wall]]),
        # Kestra's runs ([[timers-kestra-finished-work]]) and the 3D printers' prints
        # ([[probepi-wall]]) are relayed in; the queued collectors (kopia, nix builds) append
        # the same way and need no hub change at all. The Pi round produced here too until it
        # retired with round 2 ([[pi-consolidation]] #11).
        "jobs": (tts + statuspage_jobs(degraded, resting("statuspage"))
                 + kestra_jobs(degraded, resting("kestra")) + bambu_jobs(degraded)),
        "units": units,
        # No `kopia_active` since v7: a backup is a timer's unit like any other, and the
        # rows below carry each one's own record — running, and how its last run ended.
        "timers": timers,
        "omada_age_s": omada_age,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    emit(snapshot(args.output), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
