#!/usr/bin/env python3
"""mesh-relay-check — the look behind the `mesh_relays` Gatus row ([[mesh-relay-row]]).

Run by hosts/msa2/mesh-relay-reporter.nix every ~5 min. A NetBird client is handed the URL
`rels://relay.netbird.io:443`, and which relay server that name gives it depends on the
resolver the box asks: from the house's own address Route 53 answers Frankfurt, through a
resolver that hides the house it now and then answers Madrid or Chicago, and the client keeps
what it drew until it connects again (netbird/README.md, «Relays»). So each look asks two
things:

  * THE LOOKUP. msa2's own lookup — resolved, as every NetBird client on msa2 outside lane 1
    and every pod meets it — is asked for each probe name with its cache bypassed
    (`resolvectl query --cache=no`), up to ROUNDS times, PAUSE_S apart. One answer is enough.
    None in any round is `<box>-resolver-silent`: the box cannot look names up. The probe
    names are never NetBird's (`netbird.io` keeps a public fallback, so it answers when the
    box's own resolver does not) and never the mesh's (resolved sends those to NetBird).
  * THE RELAYS. Every NetBird client on the box outside lane 1 — the host's agent and each
    running pod's sidecar — is asked for its status as JSON; its own relay is the first
    `rels://` entry under `relays`. The relay's name carries its city
    (`streamline-de-fra1-8.relay.netbird.io` is Frankfurt, `de-fra`), and a client on any
    city but NEAR is `<box>-far-relay-<client>-<zone>`. A client that holds no relay yet —
    none listed, or the URL management hands out, not yet drawn — is not judged: it has
    nothing to be near or far. Nor is a pod's client that does not answer while its container
    is younger than STARTING_S: it is still logging in. The mesh canary is restarted every
    five minutes by a timer set as this look's is, and every switch re-arms both together, so
    without this the look met it logging in again and again (2026-11-30, 18:57Z).

THREE ANSWERS, never two (a probe that could not look reports unread, never fine). Each thing
read keeps its own unread clock: a read that could not be made — resolvectl did not run, the
sidecars could not be listed, a client's status could not be read — pushes NOTHING while it is
younger than DEFER_S, and red by name after (`unread-<N>m-<box>-<subject>`). The row's own
heartbeat (control/watchpi/gatus/config.yaml) is the outer bound for a reporter that does not
run at all; DEFER_S is sized so a held subject reds by name before that heartbeat would.

Tokens, as Gatus shows them:
  <box>-resolver-silent                 the box's lookup answered none of the probe names
  <box>-far-relay-<client>-<zone>       that client holds a relay outside NEAR (zone as named,
                                        e.g. es-mad1; the relay's own label when no zone reads)
  unread-<N>m-<box>-<subject>           that read has failed for N minutes: resolver, sidecars,
                                        or a client by name

WHAT THIS CANNOT SEE, named: lane-1 containers run resolvers of their own and are not read
here until they get their own ([[own-resolver-lane1]]); a pod that is not running is not read
(its own row says so); and a client's relay is read as it is held, so a resolver that would
draw far now shows only once some client draws again — the mesh canary does every five
minutes.
"""

import argparse
import calendar
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

# How long a read may stay unreadable before the row says so: a subject first unread at one
# look is red at the third, two ticks later, which lands before the row's 20-minute heartbeat.
DEFER_S = 540
# The lookup's in-run retries: a resolver restarting under a switch answers again in seconds.
ROUNDS = 3
PAUSE_S = 10
# How long a pod's client may not answer after its container started: a sidecar logs in within
# seconds (the canary's own probe waits for that up to 120 s), so one still silent after three
# minutes is unread.
STARTING_S = 180
# Every NetBird client seat of a pod is the compose service `sidecar` (modules/service-pod.nix,
# `sidecarSeats`); the one other container on the sidecar's image, silverbullet-sync's fence,
# runs no client and is a service of another name.
SIDECAR_LABEL = "com.docker.compose.service=sidecar"
# The URL NetBird's management hands every client before it has drawn a server.
UNDRAWN = "relay.netbird.io"
# Names a probe may never be: NetBird's own keep a public fallback, so they answer while the
# box's own resolver does not, and resolved sends the mesh's to NetBird on wt0.
NOT_PROBES = ("netbird.io", "netbird.cloud", "manamesh.org")


def run(argv, timeout):
    """(exit status, stdout) of a command; (None, "") when it could not be run or ran out
    of time — the caller turns None into `unread`, never into a pass."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def relay_host(status_json):
    """The host of a client's own relay from `netbird status --json`: a name, "" when the
    client holds none yet, or None when the text is no status at all (unread)."""
    try:
        doc = json.loads(status_json)
        details = doc["relays"]["details"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(details, list):
        return None
    for entry in details:
        uri = entry.get("uri", "") if isinstance(entry, dict) else ""
        if isinstance(uri, str) and uri.startswith("rels://"):
            return uri[len("rels://"):].split("/")[0].rsplit(":", 1)[0].lower()
    return ""


ZONE = re.compile(r"^([a-z]{2})-([a-z]{3})\d*$")


def zone_of(host):
    """(zone, city) of a relay server's name — ("de-fra1", "de-fra") for
    streamline-de-fra1-8.relay.netbird.io — or (None, None) when its name says no city."""
    labels = host.split(".")[0].split("-")
    for i in range(len(labels) - 1):
        m = ZONE.match(labels[i] + "-" + labels[i + 1])
        if m:
            return labels[i] + "-" + labels[i + 1], m.group(1) + "-" + m.group(2)
    return None, None


def ask_lookup(names, run=run, sleep=time.sleep):
    """True when the box's lookup answered one of the names, False when it answered none in
    any round, None when resolvectl itself could not be run in any round (unread)."""
    asked = False
    for n in range(ROUNDS):
        for name in names:
            rc, _ = run(["resolvectl", "query", "--cache=no", "--search=no", "--legend=no",
                         "-t", "A", name], 20)
            if rc == 0:
                return True
            if rc is not None:
                asked = True
        if n + 1 < ROUNDS:
            sleep(PAUSE_S)
    return False if asked else None


def client_name(container):
    return container[:-len("-sidecar")] if container.endswith("-sidecar") else container


STARTED = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z$")


def started_at(text):
    """Seconds since the epoch of docker's `State.StartedAt` (RFC 3339 in UTC, nanoseconds),
    or None when the text is no such time."""
    m = STARTED.match(text.strip())
    if not m:
        return None
    try:
        whole = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None
    return whole + float("0." + (m.group(2) or "0")[:6])


def observe(names, host_client, run=run, sleep=time.sleep):
    """Everything one look reads, as plain values — `verdict` below is a pure function of it.
    `clients` maps a client's name to its relay host ("" = none drawn, None = unread), and
    `started` a pod's client to when its container started, where docker could say."""
    seen = {"lookup": ask_lookup(names, run=run, sleep=sleep), "sidecars": None, "clients": {},
            "started": {}}
    rc, out = run([host_client, "status", "--json"], 30)
    seen["clients"]["host"] = relay_host(out) if rc == 0 else None
    rc, out = run(["docker", "ps", "--filter", "label=" + SIDECAR_LABEL,
                   "--format", "{{.Names}}"], 30)
    if rc == 0:
        seen["sidecars"] = sorted(line.strip() for line in out.splitlines() if line.strip())
        answering = True
        for container in seen["sidecars"]:
            # A docker that ran out of time once is not asked again in this look: every
            # sidecar left is unread, and the look stays inside its unit's time.
            rc, out = run(["docker", "exec", container, "netbird", "status", "--json"],
                          30) if answering else (None, "")
            answering = answering and rc is not None
            seen["clients"][client_name(container)] = relay_host(out) if rc == 0 else None
        # Read after the statuses, so a container that started again meanwhile shows it.
        if answering and seen["sidecars"]:
            rc, out = run(["docker", "inspect", "--format", "{{.Name}} {{.State.StartedAt}}"]
                          + seen["sidecars"], 30)
            for line in out.splitlines() if rc == 0 else []:
                name, _, when = line.strip().lstrip("/").partition(" ")
                if name in seen["sidecars"] and started_at(when) is not None:
                    seen["started"][client_name(name)] = started_at(when)
    return seen


def verdict(seen, box, near, state, now):
    """("ok" | "red" | "hold", text, summary) for one look; `state` is {subject: unread_since}
    and is updated in place — a subject read well this time is dropped from it."""
    red, unread, held = [], [], {"near": 0, "undrawn": 0, "starting": 0}

    if seen["lookup"] is False:
        red.append("%s-resolver-silent" % box)
    elif seen["lookup"] is None:
        unread.append("resolver")

    if seen["sidecars"] is None:
        unread.append("sidecars")

    for client, host in sorted(seen["clients"].items()):
        started = seen.get("started", {}).get(client)
        if host is None and started is not None and 0 <= now - started < STARTING_S:
            held["starting"] += 1
        elif host is None:
            unread.append(client)
        elif host == "" or host == UNDRAWN:
            held["undrawn"] += 1
        else:
            zone, city = zone_of(host)
            if city == near:
                held["near"] += 1
            else:
                red.append("%s-far-relay-%s-%s" % (box, client, zone or host.split(".")[0]))

    for subject in list(state):
        if subject not in unread:
            del state[subject]
    for subject in unread:
        state.setdefault(subject, now)
    late = ["unread-%dm-%s-%s" % (int(now - state[s]) // 60, box, s)
            for s in unread if now - state[s] > DEFER_S]

    summary = "lookup %s; %d near %s, %d not drawn yet, %d starting%s" % (
        {True: "answered", False: "SILENT", None: "unread"}[seen["lookup"]],
        held["near"], near, held["undrawn"], held["starting"],
        "; unread: " + ",".join(unread) if unread else "")
    if red or late:
        return "red", ",".join(red + late), summary
    if unread:
        return "hold", ",".join(unread), summary
    return "ok", "", summary


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    return {k: v for k, v in doc.items()
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def post(push_url, token, ok, error):
    """One push to the row. Best-effort: a push that fails is the heartbeat's to notice."""
    query = urllib.parse.urlencode({"success": "true" if ok else "false", "error": error})
    req = urllib.request.Request(push_url + "?" + query, method="POST",
                                 headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except (OSError, ValueError) as exc:
        sys.stderr.write("mesh-relay: push failed: %s\n" % type(exc).__name__)
        return False


def look(box, near, names, host_client, state_path, push_url, token, now=None, run=run,
         post=post, sleep=time.sleep):
    """One whole look: read, decide, remember, push. Returns the line for the journal."""
    seen = observe(names, host_client, run=run, sleep=sleep)
    now = time.time() if now is None else now
    state = load_state(state_path)
    kind, text, summary = verdict(seen, box, near, state, now)
    save_state(state_path, state)
    if kind == "ok":
        post(push_url, token, True, "")
    elif kind == "red":
        post(push_url, token, False, text)
    # "hold": nothing is pushed — unread is neither fine nor, yet, a finding.
    return "mesh-relay: %s%s — %s" % (kind, " " + text if text else "", summary)


def main(argv):
    ap = argparse.ArgumentParser(prog="mesh-relay-check")
    ap.add_argument("--box", required=True, help="the box's name, as the row's tokens carry it")
    ap.add_argument("--near", required=True, help="the one city a relay may be in, e.g. de-fra")
    ap.add_argument("--probe-name", action="append", required=True,
                    help="a name the lookup is asked for; one answer of all is enough")
    ap.add_argument("--host-client", required=True, help="the host agent's CLI")
    ap.add_argument("--state", required=True, help="where the unread clocks are kept")
    ap.add_argument("--push-url", required=True, help="the row's external-endpoint URL")
    ap.add_argument("--token-file", required=True)
    args = ap.parse_args(argv)
    if not ZONE.match(args.near + "0"):
        ap.error("--near is a city as a relay's name carries it, like de-fra, got %r" % args.near)
    for name in args.probe_name:
        bare = name.lower().rstrip(".")
        if any(bare == d or bare.endswith("." + d) for d in NOT_PROBES):
            ap.error("--probe-name %r would answer without the box's own resolver" % name)
    with open(args.token_file, encoding="utf-8") as fh:
        token = fh.read().strip()
    print(look(args.box, args.near, args.probe_name, args.host_client, args.state,
               args.push_url, token))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
