#!/usr/bin/env python3
"""The box's static list of profiles, rendered at build from obsidianai's vault profiles (ADR-0095 §5).

    render_profiles.py <vault-profiles.yaml>  >  profiles.json

One entry a profile, by its id: the doors its box gets, and the tools a turn there may be offered. A
chat room — a profile with a Matrix room, `matrix_presence` unset or true — gets the way out (squid)
and the gateway; a headless lane gets the gateway alone (ADR-0095 §4, Daniel 2026-10-13). A profile
that names `todoist: true` gets a Todoist stand-in for each run besides ([[obsidianai-gateway-todoist]]).
The tools are the profile's own `tools` ([[obsidianai-lane-tools]]); the launcher refuses a turn that
asks for one the profile does not name (ADR-0095 §5). The launcher takes a profile from this list and no
other, so a profile is a box's only when obsidianai's own file names it. A file this cannot read
whole fails the build, never a quiet skip.
"""

import json
import sys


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
        out[p["id"]] = {"way_out": presence, "tools": tools, "todoist": todoist}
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
