#!/usr/bin/env python3
"""container-fence-check — the look behind the `mesh_container-fence` Gatus row (ADR-0068).

Run by hosts/msa2/container-fence-reporter.nix every ~5 min. msa2's container fence is four
chains of firewall rules (hosts/msa2/container-egress.nix), and until this file nothing read
whether one of them was in place: a hand stop of docker unhooks two of them until the next
boot ([[container-fence-docker-stop]]), and the mesh canary was answered through msa2 for
eight weeks without a line anywhere (hosts/msa2/meshcanary-probe.nix has that measurement).
So each look asks three things, and fires one real packet:

  * THE HOOKS. Every chain the fence's module declares is asked for by name in the chain it
    hangs from (`iptables -C`). The list arrives as arguments, rendered from the module's own
    evaluation, so a chain added there is watched here without an edit.
  * THE KNOCK. A throwaway container on docker's default bridge — a seat with no mesh
    interface of its own, the plain case of the class — asks Gatus on the Pi for /health by
    its mesh address. msa2's own peer may reach that address, so an ANSWER means a container
    reached the mesh as msa2: the fence is open. The request must go unanswered.
  * THE CONTROL. msa2 itself asks the same address at the same moment. Unanswered for the
    container and answered for the host is the fence holding; unanswered for both says
    nothing about the fence, only that the far end is away.
  * IPv6 FORWARDING. The fence's forwarding chains are IPv4, complete only while msa2
    forwards no IPv6. That is read here on every look, so the day it is switched on is a red
    row and not a line in a header.

THREE ANSWERS, never two (CLAUDE.md: a probe that could not look reports unread, never
fine). A look that could not be made — docker did not run the knock, the far end answered
nobody, iptables could not be asked — pushes NOTHING while it is younger than DEFER_S, and
red by name after. The row's own heartbeat (control/watchpi/gatus/config.yaml) is the outer
bound for a reporter that does not run at all.

WHAT THE KNOCK'S EXIT STATUS CANNOT SAY. `docker run` exits 1 when the request inside
failed — and also when the docker CLI could not reach its daemon. So the request's own
status is printed by the container as `knock-rc=<n>`, and a run without that line was not
a knock: unread, whatever docker's exit status was.

Tokens, as Gatus shows them:
  reached-as-host            a container's request to a mesh address was ANSWERED
  not-hooked-<CHAIN>[-v6]    a declared chain is not hooked where the module hooks it
  ipv6-forwarding-on         msa2 forwards IPv6, which the forwarding chains do not cover
  unread-<N>m-<why,…>        nothing above, and the look has been unreadable for N minutes:
                             hooks-unread, forwarding-unread, knock-not-run, far-end-unanswered

WHAT THIS CANNOT SEE, named: the LAN chain and the cable chain are watched by their hooks
alone — no packet is fired at the LAN or into a cable. And the knock goes out from docker's
default bridge: a street the rules somehow missed would not be seen from there (the gate's
rule walk, hosts/msa2/container-egress/, is what covers every kind of source).
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

# How long a look may stay unreadable before the row says so. Two ticks of the reporter: one
# missed look is a pod restarting or the Pi rebooting, a third is a finding.
DEFER_S = 600
KNOCK_NAME = "container-fence-knock"
# What `iptables -C <parent> -j <chain>` exits with when the hook is not there, measured with
# iptables 1.8.13 (nf_tables), 2026-10-05: 1 when the jump is missing or the parent is, 2 when
# the chain itself does not exist — which is what the fence's own stop leaves behind, since it
# deletes its chains. Anything else (4 is a lock that was not given in time) is no answer.
NOT_HOOKED = (1, 2)
FORWARDING = "/proc/sys/net/ipv6/conf/all/forwarding"


def run(argv, timeout):
    """(exit status, stdout) of a command; (None, "") when it could not be run or ran out
    of time — the caller turns None into `unread`, never into a pass."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


def knock_argv(image, url):
    """The throwaway seat: docker's default bridge, the sidecar's own image (already in
    docker, never pulled), nothing it could do but one request, and the request's status
    printed by the seat itself."""
    return [
        "docker", "run", "--rm", "--pull", "never", "--network", "bridge",
        "--name", KNOCK_NAME, "--read-only", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--user", "65534:65534",
        "--memory", "64m", "--pids-limit", "16", "--entrypoint", "sh", image,
        "-c", 'wget -q -O /dev/null -T 5 "$1"; echo "knock-rc=$?"', "knock", url,
    ]


def knock_status(out):
    """The request's own exit status from the seat's `knock-rc=<n>` line, or None when the
    seat never printed one."""
    for line in out.splitlines():
        if line.startswith("knock-rc="):
            try:
                return int(line[len("knock-rc="):])
            except ValueError:
                return None
    return None


def observe(hooks, image, url, forwarding_path=FORWARDING, run=run):
    """Everything one look reads, as plain values — `verdict` below is a pure function of it."""
    seen = {"hooks": [], "forwarding": None, "knock": None, "control": None}
    for family, parent, chain in hooks:
        rc, _ = run([family, "-w", "5", "-C", parent, "-j", chain], 20)
        seen["hooks"].append((family, parent, chain, rc))
    try:
        with open(forwarding_path, encoding="ascii") as fh:
            seen["forwarding"] = fh.read().strip()
    except (OSError, ValueError):
        seen["forwarding"] = None
    # A seat left over from a look that was killed would make this one a name clash.
    run(["docker", "rm", "-f", KNOCK_NAME], 30)
    _, out = run(knock_argv(image, url), 90)
    seen["knock"] = knock_status(out)
    rc, _ = run(["curl", "-fsS", "-m", "5", "-o", "/dev/null", url], 20)
    seen["control"] = rc
    return seen


def verdict(seen, unread_since, now):
    """("ok" | "red" | "hold", text, unread_since') for one look.

    `unread_since` is when the look first could not be made (None = the last one could)."""
    red, unread = [], []

    for family, _parent, chain, rc in seen["hooks"]:
        if rc == 0:
            continue
        if rc in NOT_HOOKED:
            red.append("not-hooked-%s%s" % (chain, "-v6" if family == "ip6tables" else ""))
        elif "hooks-unread" not in unread:
            unread.append("hooks-unread")

    if seen["forwarding"] == "1":
        red.append("ipv6-forwarding-on")
    elif seen["forwarding"] != "0":
        unread.append("forwarding-unread")

    if seen["knock"] == 0:
        red.append("reached-as-host")
    elif seen["knock"] is None:
        unread.append("knock-not-run")
    elif seen["control"] != 0:
        # Unanswered for the container AND for msa2 itself: the far end is away, and that
        # says nothing about the fence.
        unread.append("far-end-unanswered")

    if not unread:
        unread_since = None
    elif unread_since is None:
        unread_since = now

    if red:
        return "red", ",".join(red), unread_since
    if unread:
        age = int(now - unread_since)
        if age > DEFER_S:
            return "red", "unread-%dm-%s" % (age // 60, ",".join(unread)), unread_since
        return "hold", ",".join(unread), unread_since
    return "ok", "", None


def load_state(path):
    try:
        with open(path, encoding="utf-8") as fh:
            since = json.load(fh).get("unread_since")
    except (OSError, ValueError, AttributeError):
        return None
    return since if isinstance(since, (int, float)) and not isinstance(since, bool) else None


def save_state(path, unread_since):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"unread_since": unread_since}, fh)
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
        sys.stderr.write("container-fence: push failed: %s\n" % type(exc).__name__)
        return False


def look(hooks, image, url, state_path, push_url, token, now=None, run=run, post=post,
         forwarding_path=FORWARDING):
    """One whole look: read, decide, remember, push. Returns the line for the journal."""
    now = time.time() if now is None else now
    seen = observe(hooks, image, url, forwarding_path=forwarding_path, run=run)
    kind, text, unread_since = verdict(seen, load_state(state_path), now)
    save_state(state_path, unread_since)
    if kind == "ok":
        post(push_url, token, True, "")
    elif kind == "red":
        post(push_url, token, False, text)
    # "hold": nothing is pushed — unread is neither fine nor, yet, a finding.
    return ("container-fence: %s %s" % (kind, text)).rstrip()


def parse_hook(text):
    parts = text.split(":")
    if len(parts) != 3 or parts[0] not in ("iptables", "ip6tables") or not all(parts):
        raise argparse.ArgumentTypeError("a hook is FAMILY:PARENT:CHAIN, got %r" % text)
    return tuple(parts)


def main(argv):
    ap = argparse.ArgumentParser(prog="container-fence-check")
    ap.add_argument("--hook", action="append", type=parse_hook, default=[],
                    help="FAMILY:PARENT:CHAIN, once per chain the fence declares; none when "
                         "the fence is switched off, and the knock then says what that means")
    ap.add_argument("--image", required=True, help="the image the knock runs, name:tag")
    ap.add_argument("--url", required=True, help="what the knock and the control ask")
    ap.add_argument("--state", required=True, help="where the unread clock is kept")
    ap.add_argument("--push-url", required=True, help="the row's external-endpoint URL")
    ap.add_argument("--token-file", required=True)
    args = ap.parse_args(argv)
    with open(args.token_file, encoding="utf-8") as fh:
        token = fh.read().strip()
    print(look(args.hook, args.image, args.url, args.state, args.push_url, token))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
