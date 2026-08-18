#!/usr/bin/env python3
"""kestra-stats — Kestra's running executions and upcoming schedule.

The wall's jobs card shows "now running" and "what fires next"; Kestra owns the
estate's cron-like flows (mailmesh, taskmesh, edgewalk archive), so its state
belongs there next to the systemd timers (Daniel, 2026-08-01). Read-only API
queries per minute, written as the usual
file contract: /var/lib/kestra-stats/latest.json — hoststats relays it into
its own snapshot (`kestra_jobs`), so the hub pod needs no new route.

(From 2026-08-02 to 2026-08-18 this collector also read the update train's KV
state for the wall's train card; both retired with the update machinery —
ADR-0073, docs/tasks/retire-renovate-and-train.md.)

Shells to curl rather than urllib (the omada snmpget precedent, documented):
estate hosts have NO mesh DNS, so the request pins kestra.manamesh.org to the
pod's mesh IP via --resolve — TLS/SNI stay intact and the in-house-issued LE
wildcard verifies against system CAs. Credentials travel via `curl -K -`
(a config doc on stdin), never argv: /proc/…/cmdline is world-readable and the
basicAuth password must not flash there twice a minute.

Failure shape: kestra down/unreachable -> a FRESH file with empty lists and a
degraded note (the wall shows no ghost jobs and hoststats' staleness check
never fires for a live collector). Only the collector itself dying leaves a
stale file — which hoststats reports.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

SCHEMA = "kestra-stats/v1"


class KestraError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def iso_to_epoch(s) -> int | None:
    """Kestra dates arrive as '2026-08-02T06:35:00+02:00' or '…Z' (fractional
    seconds included on executions) — normalize to epoch seconds, None on junk."""
    try:
        return int(datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError):
        return None


def parse_running(payload: dict) -> list[dict]:
    """executions/search?state=RUNNING -> [{flow, namespace, started_at}]."""
    out = []
    for r in payload.get("results", []):
        out.append({
            "flow": r.get("flowId"),
            "namespace": r.get("namespace"),
            "started_at": r.get("state", {}).get("startDate"),
        })
    return out


def parse_next(payload: dict) -> list[dict]:
    """triggers/search -> [{flow, trigger, at, cron}] (epoch s), soonest first.

    Only enabled triggers that actually carry a nextExecutionDate count —
    webhook/flow triggers have no schedule and disabled flows must not haunt
    the wall's queue. `cron` ships verbatim so the PAGE can filter by cadence
    (sub-daily sync lanes out, daily briefings in) — curation stays hub-side.
    """
    out = []
    for r in payload.get("results", []):
        ctx = r.get("triggerContext", {})
        at = iso_to_epoch(ctx.get("nextExecutionDate"))
        if ctx.get("disabled") or at is None:
            continue
        out.append({"flow": ctx.get("flowId"), "trigger": ctx.get("triggerId"),
                    "at": at, "cron": r.get("abstractTrigger", {}).get("cron")})
    return out


def _curl_quote(s: str) -> str:
    """Escape for a double-quoted curl-config string (\\ and \")."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _curl(base: str, resolve: str, user: str, password: str, path: str) -> tuple[int, str]:
    """GET {base}{path} with basicAuth via `curl -K -` (config on stdin) -> (code, body).

    No `-f`: the caller decides what a non-200 means.
    """
    cfg = f'user = "{_curl_quote(user)}:{_curl_quote(password)}"\n'
    try:
        out = subprocess.run(
            ["curl", "-sS", "-m", "10", "--resolve", resolve, "-K", "-",
             "-w", "\n%{http_code}", base + path],
            input=cfg, capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise KestraError(f"curl failed ({exc})") from exc
    if out.returncode != 0:
        raise KestraError(out.stderr.strip()[:120] or f"curl exit {out.returncode}")
    body, _, code = out.stdout.rpartition("\n")
    try:
        return int(code.strip()), body
    except ValueError:
        raise KestraError("curl produced no status code") from None


def fetch(base: str, resolve: str, user: str, password: str, path: str) -> dict:
    """GET expecting 200 + JSON; anything else is this collector's failure to report."""
    code, body = _curl(base, resolve, user, password, path)
    if code != 200:
        raise KestraError(f"HTTP {code} on {path}")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise KestraError(f"non-JSON response ({exc})") from exc


def load_env_file(path: str) -> None:
    """KEY=VALUE lines -> os.environ (values may hold any character but newline;
    parsed here, never `source`d — the omada-stats precedent)."""
    with open(path) as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ[key] = value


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
    base = os.environ["KESTRA_URL"]
    resolve = os.environ["KESTRA_RESOLVE"]
    user = os.environ["KESTRA_USER"]
    password = os.environ["KESTRA_PASSWORD"]

    snap: dict = {"schema": SCHEMA, "collected_at": _now(),
                  "running": [], "next": [], "degraded": []}
    try:
        snap["running"] = parse_running(
            fetch(base, resolve, user, password,
                  "/api/v1/executions/search?state=RUNNING&size=20"))
        nxt = parse_next(
            fetch(base, resolve, user, password, "/api/v1/triggers/search?size=100"))
        nxt.sort(key=lambda t: t["at"])
        snap["next"] = nxt
    except KestraError as exc:
        snap["degraded"].append(str(exc))
    return snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", metavar="PATH",
                    help="KEY=VALUE config (KESTRA_URL/RESOLVE/USER/PASSWORD)")
    ap.add_argument("--output", metavar="PATH",
                    help="write the snapshot to PATH atomically instead of stdout")
    args = ap.parse_args(argv)
    if args.env_file:
        load_env_file(args.env_file)
    emit(snapshot(), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
