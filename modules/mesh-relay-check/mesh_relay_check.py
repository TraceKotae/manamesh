#!/usr/bin/env python3
"""mesh-relay-check — the look behind the `mesh_relays` Gatus row ([[mesh-relay-row]]).

Run by hosts/msa2/mesh-relay-reporter.nix every ~5 min, and as `mesh-relay-check facts` by
modules/mesh-relay-facts.nix on each other box the row reads. A NetBird client is handed the URL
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
  * THE RELAYS. Every NetBird client on the box — the host's agent, each running pod's
    sidecar and each lane-1 container's client — is asked for its status as JSON; its own
    relay is the first `rels://` entry under `relays`. The relay's name carries its city
    (`streamline-de-fra1-8.relay.netbird.io` is Frankfurt, `de-fra`), and a client on any
    city but NEAR is `<box>-far-relay-<client>-<zone>`. A client that holds no relay yet —
    none listed, or the URL management hands out, not yet drawn — is not judged: it has
    nothing to be near or far. Nor is a pod's client that does not answer while its container
    is younger than STARTING_S: it is still logging in. The mesh canary is restarted every
    five minutes by a timer set as this look's is, and every switch re-arms both together, so
    without this the look met it logging in again and again (2026-11-30, 18:57Z).
  * THE LANE-1 CONTAINERS that run a resolver of their own ([[own-resolver-lane1]]), each
    asked both things from inside: its own lookup, as the box's is asked, and its client's
    relay. The host enters a container through the mount, network and PID namespaces of its
    leader process, as machined names it — resolved refuses an asker in another PID namespace
    (measured on msa2, 2026-11-30) — and starts no unit there, so a look writes no line into
    any container's journal. A shell inside prints the command's exit status on a line of its
    own after it, so a command that ran and failed is told from one that never ran in the
    container (the sentinel; no such line is unread). The containers are read side by side,
    so a lookup that hangs in one does not stretch the look past its unit's time.
  * THE OTHER BOXES — nas and kopia ([[own-resolver-nas-kopia]]). msa2 can neither ask their
    lookups nor their agents, so each box asks both of itself every five minutes, as the look
    asks msa2's (`facts`: the lookup and the host's agent; such a box runs no pods), and writes
    what it read with its `collected_at` where msa2 already reads its facts — the roads of
    `hosts_lan-accept`: `file:` nas's, on the tank msa2 mounts, read by a child killed after
    2 s, so a frozen hard mount costs the look 2 s and never hangs it; `url:` kopia's, from its
    server on wt0:8731. The look judges what they read exactly as it judges its own, under the
    box's name. A document that cannot be read, is not that box's, or is older than STALE_S is
    that box's `facts` unread.

THREE ANSWERS, never two (a probe that could not look reports unread, never fine). Each thing
read keeps its own unread clock: a read that could not be made — resolvectl did not run, the
sidecars could not be listed, a client's status could not be read, a container could not be
entered — pushes NOTHING while it is younger than DEFER_S, and red by name after
(`unread-<N>m-<box>-<subject>`). The row's own heartbeat (control/watchpi/gatus/config.yaml) is
the outer bound for a reporter that does not run at all; DEFER_S is sized so a held subject
reds by name before that heartbeat would.

Tokens, as Gatus shows them:
  <box>-resolver-silent                 the box's lookup answered none of the probe names
  <box>-<container>-resolver-silent     that lane-1 container's lookup answered none of them
  <box>-far-relay-<client>-<zone>       that client holds a relay outside NEAR (zone as named,
                                        e.g. es-mad1; the relay's own label when no zone reads);
                                        a lane-1 container's client goes by its container's name
  unread-<N>m-<box>-<subject>           that read has failed for N minutes: resolver, sidecars,
                                        a client by name, or <container>-resolver; on another
                                        box also `facts` — its document, by the why the
                                        journal line gives (file-hung, file-missing,
                                        fetch-failed, unparseable, other-box, stale-<N>m, …)

WHAT THIS CANNOT SEE, named: a lane-1 container without a resolver of its own is not read; a
pod that is not running is not read (its own row says so); a box whose facts are not read
(`--remote`) is not judged at all; and a client's relay is read as it is held, so a resolver
that would draw far now shows only once some client draws again — the mesh canary does every
five minutes on msa2; on the other boxes the agent draws at its start and when its relay
connection drops.
"""

import argparse
import calendar
import concurrent.futures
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
# The line a shell inside a container prints after the command it ran: the command's exit
# status. No such line means the command never ran there.
SENTINEL = "@mesh-relay-exit="
# Another box's facts: what it writes, and how old they may be before they are not that box's
# reads any more — each box writes every five minutes, so this is two writes missed, with the
# bounds `hosts_lan-accept` holds the same roads to. A box clock this far ahead of msa2's is no
# time to judge freshness by.
FACTS_SCHEMA = "mesh-relay-facts/v1"
STALE_S = 660
AHEAD_S = 300
MAX_BODY = 1 << 20


def run(argv, timeout):
    """(exit status, stdout) of a command; (None, "") when it could not be run or ran out
    of time — the caller turns None into `unread`, never into a pass."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def fetch(url):
    """The body a box's facts server answers; any way it fails raises."""
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.read(MAX_BODY).decode("utf-8")


def stamp(when):
    """`collected_at` as the facts carry it (UTC, second precision, `Z`) → epoch seconds, or
    None when it is no such time."""
    try:
        return float(calendar.timegm(time.strptime(when, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return None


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


def leader_of(container, run=run):
    """The pid of a lane-1 container's leader process as machined names it, or None when it
    names none: the container is not running, or machined did not answer."""
    rc, out = run(["machinectl", "show", container, "--property=Leader", "--value"], 30)
    pid = out.strip() if rc == 0 else ""
    return pid if pid.isdigit() and pid != "0" else None


def inside(leader, run=run):
    """A runner like `run` whose commands run inside the container that `leader` leads. Its
    exit status is the command's own, read from the sentinel line the shell prints after it,
    and its output the command's; (None, "") when the command never ran there — nsenter could
    not enter, the shell printed no line, or the shell could not find or run the command
    (126, 127), which is no answer of the command's."""
    def run_inside(argv, timeout):
        rc, out = run(["nsenter", "--target", leader, "--mount", "--net", "--pid", "--",
                       "bash", "-c", '"$@"; printf "\\n%s%%s\\n" "$?"' % SENTINEL, "-"]
                      + list(argv), timeout)
        body, _, last = out.rstrip("\n").rpartition("\n")
        if rc != 0 or not last.startswith(SENTINEL) or not last[len(SENTINEL):].isdigit():
            return None, ""
        status = int(last[len(SENTINEL):])
        return (None, "") if status in (126, 127) else (status, body)
    return run_inside


def read_container(container, cli, names, run=run, sleep=time.sleep):
    """What one look reads of a lane-1 container, from inside it: {"lookup": as ask_lookup
    reads the box's, "relay": as relay_host reads a client's, None for each read that could not
    be made} — both None when the container could not be entered at all."""
    leader = leader_of(container, run=run)
    if leader is None:
        return {"lookup": None, "relay": None}
    run_in = inside(leader, run=run)
    lookup = ask_lookup(names, run=run_in, sleep=sleep)
    rc, out = run_in([cli, "status", "--json"], 30)
    return {"lookup": lookup, "relay": relay_host(out) if rc == 0 else None}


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


def observe(names, host_client, containers=(), remotes=(), run=run, fetch=fetch,
            sleep=time.sleep):
    """Everything one look reads, as plain values — `verdict` below is a pure function of it.
    `clients` maps a client's name to its relay host ("" = none drawn, None = unread),
    `started` a pod's client to when its container started, where docker could say,
    `containers` each lane-1 container named in `containers` — (name, its client's CLI) pairs —
    to what read_container read of it, and `remotes` each other box named in `remotes` — (name,
    the road to its facts) pairs — to what read_facts read of it."""
    seen = {"lookup": None, "sidecars": None, "clients": {}, "started": {}, "containers": {},
            "remotes": {}}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(containers))) as pool:
        pending = [(name, pool.submit(read_container, name, cli, names, run, sleep))
                   for name, cli in containers]
        observe_box(seen, names, host_client, run, sleep)
        for name, future in pending:
            seen["containers"][name] = future.result()
    # Each bounded (a file read 2 s, a fetch 5 s), so they need no worker of their own.
    for name, road in remotes:
        seen["remotes"][name] = read_facts(name, road, run=run, fetch=fetch)
    return seen


def observe_box(seen, names, host_client, run, sleep, pods=True):
    """The box's own reads, into `seen`: its lookup, its agent and its pods' sidecars. A box
    that runs no pods lists none — an empty list, never an unread one."""
    seen["lookup"] = ask_lookup(names, run=run, sleep=sleep)
    rc, out = run([host_client, "status", "--json"], 30)
    seen["clients"]["host"] = relay_host(out) if rc == 0 else None
    if not pods:
        seen["sidecars"] = []
        return seen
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


WORD = {True: "answered", False: "SILENT", None: "unread"}


def facts(box, names, host_client, out_path, now=None, run=run, sleep=time.sleep):
    """`mesh-relay-check facts`, on a box msa2's look cannot ask: what the look would read of
    it — its lookup and its agent's relay, read as observe reads msa2's own — and when, written
    for the look to read. Such a box runs no pods. The document is written whole or not at all:
    a sibling file, renamed over it. Returns the line for the journal."""
    seen = {"lookup": None, "sidecars": None, "clients": {}, "started": {}, "containers": {}}
    observe_box(seen, names, host_client, run, sleep, pods=False)
    now = time.time() if now is None else now
    doc = {"schema": FACTS_SCHEMA, "box": box,
           "collected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "seen": seen}
    tmp = os.path.join(os.path.dirname(out_path), "." + os.path.basename(out_path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
        fh.write("\n")
    os.replace(tmp, out_path)
    host = seen["clients"]["host"]
    return "mesh-relay facts: lookup %s; the agent's relay %s" % (
        WORD[seen["lookup"]], "unread" if host is None else host or "not drawn yet")


class Unread(Exception):
    def __init__(self, why):
        super().__init__(why)
        self.why = why


def well_formed(seen):
    """True when a box's reads have the shape `verdict` judges, so no document another box
    writes can crash the look."""
    def answer(value):
        return value is None or isinstance(value, bool)

    def relay(value):
        return value is None or isinstance(value, str)

    if not isinstance(seen, dict) or not answer(seen.get("lookup")):
        return False
    sidecars, clients = seen.get("sidecars"), seen.get("clients")
    started, containers = seen.get("started", {}), seen.get("containers", {})
    return ((sidecars is None or (isinstance(sidecars, list)
                                  and all(isinstance(s, str) for s in sidecars)))
            and isinstance(clients, dict)
            and all(isinstance(k, str) and relay(v) for k, v in clients.items())
            and isinstance(started, dict)
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    for v in started.values())
            and isinstance(containers, dict)
            and all(isinstance(r, dict) and answer(r.get("lookup")) and relay(r.get("relay"))
                    for r in containers.values()))


def facts_of(text, box):
    """(what the box read of itself, when) from its facts document, or Unread."""
    try:
        doc = json.loads(text)
    except ValueError:
        raise Unread("unparseable") from None
    if not isinstance(doc, dict) or doc.get("schema") != FACTS_SCHEMA:
        raise Unread("unparseable")
    if doc.get("box") != box:
        raise Unread("other-box")
    at = stamp(doc.get("collected_at"))
    if at is None:
        raise Unread("no-collected-at")
    if not well_formed(doc.get("seen")):
        raise Unread("unparseable")
    return doc["seen"], at


def read_facts(box, road, run=run, fetch=fetch):
    """Another box's facts by its road: {"seen": what it read of itself, "at": when it read
    it}, or {"unread": why}. A file is read by a child killed after 2 s (`run` kills one that
    runs out of time, and an NFS wait is killable), so a frozen hard mount never hangs the look."""
    kind, _, where = road.partition(":")
    try:
        if kind == "file":
            rc, text = run(["cat", where], 2)
            if rc is None:
                raise Unread("file-hung")
            if rc != 0:
                raise Unread("file-missing")
        elif kind == "url":
            try:
                text = fetch(where)
            except Exception:  # noqa: BLE001 — any way a fetch fails is a fetch that failed
                raise Unread("fetch-failed") from None
        else:
            raise ValueError("unknown road %r" % road)
        seen, at = facts_of(text, box)
    except Unread as exc:
        return {"unread": exc.why}
    return {"seen": seen, "at": at}


def verdict(seen, box, near, state, now):
    """("ok" | "red" | "hold", text, summary) for one look; `state` is {subject: unread_since}
    and is updated in place — a subject read well this time is dropped from it. The look's own
    box keeps its subjects bare, as before other boxes joined; another box's are
    `<box>/<subject>`, so each box keeps its own clocks."""
    red, unread, held = findings(seen, box, near, now)
    subjects = [(box, s, s) for s in unread]  # (box, subject, its key in `state`)
    containers = seen.get("containers", {})
    summary = "lookup %s%s; %d near %s, %d not drawn yet, %d starting%s" % (
        WORD[seen["lookup"]],
        ", in %d of %d lane-1 containers" % (
            sum(1 for read in containers.values() if read["lookup"] is True), len(containers))
        if containers else "",
        held["near"], near, held["undrawn"], held["starting"],
        "; unread: " + ",".join(unread) if unread else "")

    for name, got in sorted(seen.get("remotes", {}).items()):
        why = got.get("unread")
        if why is None and now - got["at"] < -AHEAD_S:
            why = "clock-ahead-%dm" % ((got["at"] - now) // 60)
        elif why is None and now - got["at"] > STALE_S:
            why = "stale-%dm" % ((now - got["at"]) // 60)
        if why is not None:
            subjects.append((name, "facts", name + "/facts"))
            summary += "; %s: facts unread (%s)" % (name, why)
            continue
        theirs, their_unread, their_held = findings(got["seen"], name, near, now)
        red += theirs
        subjects += [(name, s, "%s/%s" % (name, s)) for s in their_unread]
        summary += "; %s: lookup %s, %d near, %d not drawn yet%s (read %dm ago)" % (
            name, WORD[got["seen"]["lookup"]], their_held["near"], their_held["undrawn"],
            ", unread: " + ",".join(their_unread) if their_unread else "",
            max(0, now - got["at"]) // 60)

    keys = {key for _, _, key in subjects}
    for key in list(state):
        if key not in keys:
            del state[key]
    for _, _, key in subjects:
        state.setdefault(key, now)
    late = ["unread-%dm-%s-%s" % (int(now - state[key]) // 60, b, s)
            for b, s, key in subjects if now - state[key] > DEFER_S]
    if red or late:
        return "red", ",".join(red + late), summary
    if subjects:
        return "hold", ",".join(key for _, _, key in subjects), summary
    return "ok", "", summary


def findings(seen, box, near, now):
    """What one box's reads say: ([red tokens], [unread subjects], {"near", "undrawn",
    "starting"} counts) — the same judgement for msa2's reads and for another box's."""
    red, unread, held = [], [], {"near": 0, "undrawn": 0, "starting": 0}

    if seen["lookup"] is False:
        red.append("%s-resolver-silent" % box)
    elif seen["lookup"] is None:
        unread.append("resolver")

    if seen["sidecars"] is None:
        unread.append("sidecars")

    def judge(client, host):
        """A relay that was read: not drawn yet, near, or red by client and zone."""
        if host == "" or host == UNDRAWN:
            held["undrawn"] += 1
            return
        zone, city = zone_of(host)
        if city == near:
            held["near"] += 1
        else:
            red.append("%s-far-relay-%s-%s" % (box, client, zone or host.split(".")[0]))

    for client, host in sorted(seen["clients"].items()):
        started = seen.get("started", {}).get(client)
        if host is None and started is not None and 0 <= now - started < STARTING_S:
            held["starting"] += 1
        elif host is None:
            unread.append(client)
        else:
            judge(client, host)

    containers = seen.get("containers", {})
    for name, read in sorted(containers.items()):
        if read["lookup"] is False:
            red.append("%s-%s-resolver-silent" % (box, name))
        elif read["lookup"] is None:
            unread.append(name + "-resolver")
        if read["relay"] is None:
            unread.append(name)
        else:
            judge(name, read["relay"])
    return red, unread, held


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


def look(box, near, names, host_client, state_path, push_url, token, containers=(), remotes=(),
         now=None, run=run, fetch=fetch, post=post, sleep=time.sleep):
    """One whole look: read, decide, remember, push. Returns the line for the journal."""
    seen = observe(names, host_client, containers=containers, remotes=remotes, run=run,
                   fetch=fetch, sleep=sleep)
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


NAME = re.compile(r"^[a-z][a-z0-9-]*$")
ROAD = re.compile(r"^(file:/\S+|url:https?://\S+)$")


def check_probes(ap, names):
    for name in names:
        bare = name.lower().rstrip(".")
        if any(bare == d or bare.endswith("." + d) for d in NOT_PROBES):
            ap.error("--probe-name %r would answer without the box's own resolver" % name)


def main_facts(argv):
    ap = argparse.ArgumentParser(prog="mesh-relay-check facts")
    ap.add_argument("--box", required=True, help="this box's name, as the row's tokens carry it")
    ap.add_argument("--probe-name", action="append", required=True,
                    help="a name the lookup is asked for; one answer of all is enough")
    ap.add_argument("--host-client", required=True, help="the host agent's CLI")
    ap.add_argument("--out", required=True, help="where the facts are written, whole")
    args = ap.parse_args(argv)
    if not NAME.match(args.box):
        ap.error("--box is a box's name, like nas, got %r" % args.box)
    check_probes(ap, args.probe_name)
    if not os.path.isabs(args.out):
        ap.error("--out is an absolute path, got %r" % args.out)
    print(facts(args.box, args.probe_name, args.host_client, args.out))
    return 0


def main(argv):
    if argv[:1] == ["facts"]:
        return main_facts(argv[1:])
    ap = argparse.ArgumentParser(prog="mesh-relay-check")
    ap.add_argument("--box", required=True, help="the box's name, as the row's tokens carry it")
    ap.add_argument("--near", required=True, help="the one city a relay may be in, e.g. de-fra")
    ap.add_argument("--probe-name", action="append", required=True,
                    help="a name the lookup is asked for; one answer of all is enough")
    ap.add_argument("--host-client", required=True, help="the host agent's CLI")
    ap.add_argument("--container", action="append", default=[], metavar="NAME=CLI",
                    help="a lane-1 container that runs a resolver of its own, and its client's "
                         "CLI as a path in the store")
    ap.add_argument("--remote", action="append", default=[], metavar="NAME=ROAD",
                    help="another box the row reads, and the road to its facts: file:PATH or "
                         "url:URL")
    ap.add_argument("--state", required=True, help="where the unread clocks are kept")
    ap.add_argument("--push-url", required=True, help="the row's external-endpoint URL")
    ap.add_argument("--token-file", required=True)
    args = ap.parse_args(argv)
    if not ZONE.match(args.near + "0"):
        ap.error("--near is a city as a relay's name carries it, like de-fra, got %r" % args.near)
    check_probes(ap, args.probe_name)
    remotes = []
    for spec in args.remote:
        name, _, road = spec.partition("=")
        if not NAME.match(name) or not ROAD.match(road):
            ap.error("--remote is a box's name and the road to its facts, like "
                     "nas=file:/tank/.hubstats/nas-mesh-relays.json, got %r" % spec)
        if name == args.box or name in (seen for seen, _ in remotes):
            ap.error("--remote %r is named twice" % name)
        remotes.append((name, road))
    containers = []
    for spec in args.container:
        name, _, cli = spec.partition("=")
        if not NAME.match(name) or not cli.startswith("/nix/store/"):
            ap.error("--container is a container's name and its client's CLI in the store, "
                     "like claudeusage=/nix/store/…/bin/netbird-claude-usage, got %r" % spec)
        if name in (seen for seen, _ in containers):
            ap.error("--container %r is named twice" % name)
        containers.append((name, cli))
    with open(args.token_file, encoding="utf-8") as fh:
        token = fh.read().strip()
    print(look(args.box, args.near, args.probe_name, args.host_client, args.state,
               args.push_url, token, containers=containers, remotes=remotes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
