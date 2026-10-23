#!/usr/bin/env python3
"""obsidianai-squid-router — the router's own global addresses, as the list squid refuses.

ADR-0095 §4: squid refuses every address that is not globally routable, and the router's own
internet-side addresses are global — so squid would pass them, and only the router's rule against
TCP to itself stood behind (the rig, 2026-10-22). Daniel: "ideally we dont rely on the routers rule"
and "If we need to know the address we will get it from the router, not 3rd party." So every five
minutes (hosts/msa2/obsidianai-doors.nix) this reads them from the router's own SNMP, with the code
and the credential the gear watch reads them by (../lan-gear-doors/lan_gear_doors.py — imported,
never copied: one way to read the router), and writes the list squid's `routerwan` line reads.

  * A list that changed is written whole and renamed into place, root:<squid's gid> 0640, and squid
    is told (SIGHUP — it reads its configuration and its lists again). A list that did not change is
    left alone, and squid is not told.
  * A read that fails is tried again (--tries, --gap); one that still fails keeps the list there is
    (Daniel's D3: "as recommended") and says so in the state file, whose time of the last good read
    the doors' check holds to fifteen minutes. With no list at all squid's unit does not start.
  * When this writes the first list there has ever been and squid's pod failed for the want of one,
    it starts the pod — once, for that cause alone.
  * IPv4 alone: the router's table (IP-MIB ipAddrTable) is IPv4, and squid's network has no IPv6.
  * An address is said nowhere — not in the journal, not in the state file. Its interface names it
    (the gear watch's rule); the list file is the one place an address is written.
Exit 0 when the list is as fresh as the router lets it be, unread included; 1 when this could not
do its own part — write a file, ask docker, tell squid.
"""

import argparse
import json
import os
import subprocess
import sys
import time

from lan_gear_doors import Unread, load_env_file, snmp_addresses, wan_addresses

HEADER = ("# the router's own global addresses, from its SNMP — written by obsidianai-squid-router "
          "(hosts/msa2/obsidianai-doors.nix); squid refuses each\n")
ENV_KEYS = ("OMADA_SNMP_HOST", "OMADA_SNMP_USER", "OMADA_SNMP_AUTH_PASS")


def run(argv, timeout=60):
    """(exit status, stdout+stderr); (None, why) when it could not run."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, type(exc).__name__
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def read_router(env, tries, gap, addresses=snmp_addresses, sleep=time.sleep):
    """{interface: address} for every global address the router holds — or Unread after `tries`."""
    missing = [k for k in ENV_KEYS if not env.get(k)]
    if missing:
        raise Unread("no %s in the env file" % ", ".join(missing))
    last = Unread("never read")
    for i in range(max(1, tries)):
        try:
            return wan_addresses(addresses(env["OMADA_SNMP_HOST"], env["OMADA_SNMP_USER"],
                                           env["OMADA_SNMP_AUTH_PASS"]))
        except Unread as exc:
            last = exc
            if i + 1 < tries:
                sleep(gap)
    raise last


def render(found):
    return HEADER + "".join(addr + "\n" for addr in sorted(set(found.values())))


def read_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def write_list(path, text, gid, owner=0):
    """Whole, renamed into place, root:<squid's gid> 0640 (`owner` is root but in the gate's tests)."""
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, text.encode("utf-8"))
        os.fchown(fd, owner, gid)
        os.fchmod(fd, 0o640)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, sort_keys=True)
    os.replace(tmp, path)


def squid_state(container, run=run):
    """"running", "stopped", "absent" — or None when docker could not be asked."""
    rc, out = run(["docker", "container", "inspect", "-f", "{{.State.Running}}", container])
    if rc == 0 and out in ("true", "false"):
        return "running" if out == "true" else "stopped"
    if rc is not None and "no such container" in out.lower():
        return "absent"
    return None


def update(args, env, now=None, run=run, addresses=snmp_addresses, sleep=time.sleep):
    """One read of the router and what follows from it: (exit status, the journal's line)."""
    now = time.time() if now is None else now
    state = load_state(args.state)
    before = read_text(args.list)
    try:
        found = read_router(env, args.tries, args.gap, addresses=addresses, sleep=sleep)
    except Unread as exc:
        state.update({"tried_at": now, "unread": str(exc)})
        save_state(args.state, state)
        ok_at = state.get("ok_at")
        if before is None:
            held = "there is no list, and squid does not start without one"
        elif isinstance(ok_at, (int, float)):
            held = "the list of %d min ago stays" % ((now - ok_at) // 60)
        else:
            held = "the list there is stays, its age unknown"
        return 0, "obsidianai-squid-router: unread — %s; %s" % (exc, held)

    text = render(found)
    changed = text != before
    if changed:
        write_list(args.list, text, args.gid, getattr(args, "owner", 0))
    state.update({"tried_at": now, "ok_at": now, "unread": None, "names": sorted(found),
                  "count": len(set(found.values()))})
    if changed:
        state["changed_at"] = now
    save_state(args.state, state)
    line = "obsidianai-squid-router: %d address(es) on %s — %s" % (
        state["count"], ", ".join(state["names"]), "written" if changed else "unchanged")
    if not changed:
        return 0, line

    seat = squid_state(args.container, run=run)
    if seat == "running":
        rc, _ = run(["docker", "kill", "--signal", "HUP", args.container])
        if rc != 0:
            return 1, line + "; squid could NOT be told (docker kill answered %s)" % rc
        line += "; squid told"
    elif seat in ("stopped", "absent"):
        line += "; squid is %s and reads the list when it starts" % seat
    else:
        return 1, line + "; unread — docker could not say whether squid runs"

    if before is None:
        rc, _ = run(["systemctl", "is-failed", "--quiet", args.pod_unit])
        if rc == 0:
            rc, _ = run(["systemctl", "start", "--no-block", args.pod_unit])
            line += "; squid's pod had failed for want of a list — %s" % (
                "started" if rc == 0 else "its start was refused (%s)" % rc)
    return 0, line


def main(argv):
    ap = argparse.ArgumentParser(prog="obsidianai-squid-router")
    ap.add_argument("--env-file", required=True, help="omada-stats' env file: the router's SNMP")
    ap.add_argument("--list", required=True, help="the list squid's routerwan line reads")
    ap.add_argument("--gid", required=True, type=int, help="squid's gid, the list's group")
    ap.add_argument("--state", required=True, help="when the router was last read, and how")
    ap.add_argument("--container", required=True, help="squid's container, told on a change")
    ap.add_argument("--pod-unit", required=True, help="squid's pod unit")
    ap.add_argument("--tries", type=int, default=3)
    ap.add_argument("--gap", type=float, default=10.0, help="seconds between tries")
    args = ap.parse_args(argv)
    rc, line = update(args, load_env_file(args.env_file))
    print(line)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
