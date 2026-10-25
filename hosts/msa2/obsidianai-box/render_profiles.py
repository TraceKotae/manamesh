#!/usr/bin/env python3
"""The box's static list of profiles, rendered at build from obsidianai's vault profiles (ADR-0095 §5).

    render_profiles.py <vault-profiles.yaml>  >  profiles.json

One entry a profile, by its id: the doors its box gets, and the tools a turn there may be offered. A
chat room — a profile with a Matrix room, `matrix_presence` unset or true — gets the way out (squid)
and the gateway; a headless lane gets the gateway alone (ADR-0095 §4, Daniel 2026-10-13). A profile
that names `todoist: true` gets a Todoist stand-in for each run besides ([[obsidianai-gateway-todoist]]).
The tools are the profile's own `tools` ([[obsidianai-lane-tools]]); the launcher refuses a turn that
asks for one the profile does not name (ADR-0095 §5). A chat room's `read_only_mounts` are `mounts`:
where in its box's tree each is mounted read-only — its `content_subdir`, then its `mount_into`, the
path the worker's own clone gives it — and the launcher takes a copy of each with every box of that
room and of no other (ADR-0095 §2, [[obsidianai-box-readonly-mounts]]). A headless lane's mounts are
not its box's: its job is handed the transcript as data (§2 as amended on 2026-10-25). The launcher
takes a profile from this list and no other, so a profile is a box's only when obsidianai's own file
names it. A file this cannot read whole fails the build, never a quiet skip.
"""

import json
import re
import sys

# A mount's path in the tree: plain names, the launcher's own rule for the folder a turn stands in.
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z")


def mount_paths(p):
    """A chat room's read-only mounts, each as the path in its box's tree where it is mounted."""
    mounts = p.get("read_only_mounts", [])
    sub = p.get("content_subdir", "") or ""
    if not isinstance(mounts, list) or not isinstance(sub, str):
        raise ValueError("%s: read_only_mounts is not a list, or content_subdir not a path" % p["id"])
    out = []
    for m in mounts:
        into = m.get("mount_into") if isinstance(m, dict) else None
        if not isinstance(into, str) or into.startswith("/") or not into.strip("/"):
            raise ValueError("%s: a read-only mount whose mount_into is not a folder of the vault: %r" % (p["id"], m))
        path = "/".join(x for x in (sub.strip("/"), into.strip("/")) if x)
        parts = path.split("/")
        if len(parts) > 8 or not all(PART.match(x) for x in parts):
            raise ValueError("%s: the mount %r is not a plain path of the tree" % (p["id"], path))
        out.append(path)
    for a in out:
        if out.count(a) > 1 or any(b != a and b.startswith(a + "/") for b in out):
            raise ValueError("%s: the mount %s is named twice, or holds another" % (p["id"], a))
    return out


def render(profiles):
    if not isinstance(profiles, list) or not profiles:
        raise ValueError("the vault profiles are not a list of profiles")
    out = {}
    for p in profiles:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not p["id"]:
            raise ValueError("a profile without an id: %r" % (p,))
        if p["id"] in out:
            raise ValueError("the profile %s is named twice" % p["id"])
        presence = p.get("matrix_presence", True)
        if not isinstance(presence, bool):
            raise ValueError("%s: matrix_presence is not true or false" % p["id"])
        tools = p.get("tools", [])
        if not isinstance(tools, list) or not all(isinstance(t, str) and t for t in tools):
            raise ValueError("%s: tools is not a list of names" % p["id"])
        todoist = p.get("todoist", False)
        if not isinstance(todoist, bool):
            raise ValueError("%s: todoist is not true or false" % p["id"])
        out[p["id"]] = {"way_out": presence, "tools": tools, "todoist": todoist,
                        "mounts": mount_paths(p) if presence else []}
    return out


def main(argv):
    import yaml
    with open(argv[0], encoding="utf-8") as fh:
        profiles = yaml.safe_load(fh)
    json.dump(render(profiles), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
