#!/usr/bin/env python3
"""kestra-stats — Kestra's running executions, upcoming schedule, and the update train.

The wall's jobs card shows "now running" and "what fires next"; Kestra owns the
estate's cron-like flows (mailmesh, taskmesh, edgewalk archive, the update
train), so its state belongs there next to the systemd timers (Daniel,
2026-08-01). Read-only API queries per minute, written as the usual
file contract: /var/lib/kestra-stats/latest.json — hoststats relays it into
its own snapshot (`kestra_jobs`), so the hub pod needs no new route.

Since 2026-08-02 it also reads the **update train's KV state**, which is the estate's
longest-running job and had no window onto it short of opening Kestra: what is in
flight, how far through its soak, whether the train is stopped, and which pin debts
are outstanding (ADR-0049/0061/0065/0066). It lives here rather than in ci-stats
because this collector already holds the one credential it needs — and because the
train IS a Kestra flow. ⭐ The KV read is two cheap keys, NOT the executions API:
`/executions?...` returns an unsorted page and 8 MB of task outputs at size=20.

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


def parse_train(state_raw, draining_raw) -> dict | None:
    """The two update-train KV keys -> what a wall card can say about the train.

    `update-train-state` holds a JSON *string* inside a KV envelope; the flow writes it
    on every tick, so an absent key is a fresh train (404 upstream), not an error.
    `update-train-draining` is a separate STRING key ("true"/"false") because the 5-min
    drain trigger's kv() condition cannot cheaply parse json — and its envelope carries
    `updated`, which is the train's own last-tick receipt: the cheapest possible liveness
    signal for a flow whose whole job is to be patient.

    Only what a card can use: the queue depth and eligibility live in ci-stats' GitHub
    read, and the 20-entry `landed` history is trimmed to the last few.
    """
    if state_raw is None and draining_raw is None:
        return None
    state = {}
    if isinstance(state_raw, dict):
        try:
            state = json.loads(state_raw.get("value") or "{}")
        except (ValueError, TypeError):
            state = {}
    if not isinstance(state, dict):
        state = {}

    train: dict = {"stop": bool(state.get("stop"))}
    if isinstance(draining_raw, dict):
        train["draining"] = str(draining_raw.get("value")).lower() == "true"
        train["last_tick"] = iso_to_epoch(draining_raw.get("updated"))

    # converged_at ([[train-landing-evidence]]) is the flow's OWN soak anchor — the
    # confirmed-switch stamp. The wall keys its soak/verify clocks on it rather than
    # inventing a parallel estimate; absent (still converging) maps to None.
    infl = state.get("inflight")
    if isinstance(infl, dict):
        train["inflight"] = {"pr": infl.get("pr"), "title": infl.get("title"),
                             "at": iso_to_epoch(infl.get("at")),
                             "soak_min": infl.get("soak"),
                             "converged_at": iso_to_epoch(infl.get("converged_at"))}
    # A hand-merge the train is babysitting: same bar, no PR number to show.
    foreign = state.get("foreign")
    if isinstance(foreign, dict):
        train["foreign"] = {"at": iso_to_epoch(foreign.get("at")),
                            "converged_at": iso_to_epoch(foreign.get("converged_at"))}
    # ADR-0061 §1 — a build-input landing owes a pin/<svc>; nothing else in the estate
    # makes "repo updated, pod still on the old image" visible before the 30-min page.
    pins = [{"svc": w.get("svc"), "since": iso_to_epoch(w.get("since"))}
            for w in state.get("await_pins") or [] if isinstance(w, dict)]
    if pins:
        train["await_pins"] = pins
    if state.get("red_since"):
        train["red_since"] = iso_to_epoch(state["red_since"])
    landed = [l for l in state.get("landed") or [] if isinstance(l, dict)][-3:]
    if landed:
        train["landed"] = [{"pr": l.get("pr"), "title": l.get("title"),
                            "at": iso_to_epoch(l.get("at")), "min": l.get("min")}
                           for l in landed]
    return train


def _curl_quote(s: str) -> str:
    """Escape for a double-quoted curl-config string (\\ and \")."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _curl(base: str, resolve: str, user: str, password: str, path: str) -> tuple[int, str]:
    """GET {base}{path} with basicAuth via `curl -K -` (config on stdin) -> (code, body).

    No `-f`: the caller decides what a non-200 means. A KV key that has never been
    written answers 404, and for the update train that is the ordinary fresh-train
    case — not a failure worth greying a card over.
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


def fetch_kv(base: str, resolve: str, user: str, password: str, key: str) -> dict | None:
    """One KV key -> its envelope, or None when it has never been written (404).

    Namespace is fixed to `manamesh` (the estate's only one) by the caller's path.
    """
    code, body = _curl(base, resolve, user, password,
                       f"/api/v1/namespaces/manamesh/kv/{key}")
    if code == 404:
        return None
    if code != 200:
        raise KestraError(f"HTTP {code} on kv/{key}")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise KestraError(f"non-JSON kv/{key} ({exc})") from exc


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
                  "running": [], "next": [], "train": None, "degraded": []}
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
    # The train reads independently: a triggers/search hiccup must not blank the one
    # card that says whether updates are flowing, and vice versa.
    try:
        snap["train"] = parse_train(
            fetch_kv(base, resolve, user, password, "update-train-state"),
            fetch_kv(base, resolve, user, password, "update-train-draining"))
    except KestraError as exc:
        snap["degraded"].append(f"train: {exc}")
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
