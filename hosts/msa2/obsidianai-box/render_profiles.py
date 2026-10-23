#!/usr/bin/env python3
"""The box's static list of profiles, rendered at build from obsidianai's vault profiles (ADR-0095 §5).

    render_profiles.py <vault-profiles.yaml>  >  profiles.json

One entry a profile, by its id: the doors its box gets. A chat room — a profile with a Matrix room,
`matrix_presence` unset or true — gets the way out (squid) and the gateway; a headless lane gets the
gateway alone (ADR-0095 §4, Daniel 2026-10-13). The launcher takes a profile from this list and no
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
        out[p["id"]] = {"way_out": presence}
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
