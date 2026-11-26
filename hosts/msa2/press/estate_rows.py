#!/usr/bin/env python3
"""press-estate-rows — the flake's check `press-estate-rows`: Gatus's config declares every row
the press's refusal on a red estate stands on (estate.py, WHAT IT STANDS ON — STANDS_ON). A
NetBird outage and a full disk on msa2 are red rows there and nothing else, so a refusal that
stands on rows goes blind where one goes, with nothing red (Daniel, 2026-11-26, D3 of
[[pi-consolidation]] #62: «as recommended»). The day Gatus is replaced ([[monitoring-stack]]) this
check goes with estate.py's read.

    estate_rows.py CONFIG      CONFIG: control/watchpi/gatus/config.yaml

It reads every endpoint and every external endpoint the config declares, keys each as Gatus
does — `<group>_<name>`, each part lower-cased with `/`, `_`, `.`, `,`, `#` and spaces made
dashes — and fails, naming what each missing row carries, when one of STANDS_ON is not among
them. Before it judges the real config it fires its own red once: the config with each of those
rows taken out in turn must be judged missing exactly that row. It needs PyYAML, which the
flake's check hands it; estate.py beside it is imported for STANDS_ON alone.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import estate  # noqa: E402 — the rows its read stands on

import yaml  # noqa: E402 — the check hands it PyYAML

LISTS = ("endpoints", "external-endpoints")


def gatus_key(group, name):
    """A row's key as Gatus makes it from its group and its name."""
    def part(text):
        text = str(text or "").strip().lower()
        for ch in "/_.,# ":
            text = text.replace(ch, "-")
        return text
    return "%s_%s" % (part(group), part(name))


def declared(config):
    """Every row the config declares, by key."""
    if not isinstance(config, dict):
        raise ValueError("the config is no mapping")
    keys = set()
    for name in LISTS:
        rows = config.get(name) or []
        if not isinstance(rows, list):
            raise ValueError("its %s is no list" % name)
        for row in rows:
            if isinstance(row, dict) and row.get("name"):
                keys.add(gatus_key(row.get("group"), row["name"]))
    return keys


def missing(config):
    """The rows of STANDS_ON the config does not declare, sorted."""
    return sorted(set(estate.STANDS_ON) - declared(config))


def without(config, key):
    """A copy of the config with the row of this key taken out."""
    out = copy.deepcopy(config)
    for name in LISTS:
        out[name] = [row for row in out.get(name) or []
                     if not (isinstance(row, dict) and gatus_key(row.get("group"), row.get("name")) == key)]
    return out


def main(argv):
    if len(argv) != 1:
        print("usage: estate_rows.py CONFIG", file=sys.stderr)
        return 2
    with open(argv[0]) as f:
        config = yaml.safe_load(f)
    gone = missing(config)
    if not gone:
        # Its own red, fired once on the real config: each row taken out is that row missing.
        for key in sorted(estate.STANDS_ON):
            seen = missing(without(config, key))
            if seen != [key]:
                print("press-estate-rows: RED — the check itself: the config without %s was judged "
                      "missing %s" % (key, seen or "nothing"), file=sys.stderr)
                return 1
        print("press-estate-rows: Gatus's config declares every row the press's refusal stands on "
              "— %s — and each taken out is seen missing"
              % "; ".join("%s (%s)" % (key, estate.STANDS_ON[key]) for key in sorted(estate.STANDS_ON)))
        return 0
    print("press-estate-rows: RED — Gatus's config no longer declares %s: the press's part 3 "
          "refuses on a red estate by reading these rows, and would not see what they carry "
          "(hosts/msa2/press/estate.py, WHAT IT STANDS ON)"
          % "; ".join("%s (%s)" % (key, estate.STANDS_ON[key]) for key in gone), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
