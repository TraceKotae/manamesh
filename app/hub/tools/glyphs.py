#!/usr/bin/env python3
"""glyphs — what the shipped Plex subsets carry, and what the wall would fall back for.

    python3 app/hub/tools/glyphs.py --verify <ibm-plex>   # gate: files == declaration
    python3 app/hub/tools/glyphs.py --audit docs/tasks    # report: what a corpus needs
    python3 app/hub/tools/glyphs.py --subset-command      # print the pyftsubset commands

⭐ WHY THIS EXISTS. The glyph set used to be a unicode range list pasted into
app/hub/README.md, and a pasted list is a second source of truth that nothing checks.
It drifted exactly as you would expect: the command in the README named U+25CF (●),
U+25B8 (▸) and U+25C2 (◂), none of which was in any shipped file — and could not have
been, because **IBM Plex contains none of those three in any face**. So the command
looked authoritative, would never have produced what it claimed, and the page quietly
drew tofu or a DejaVu glyph for three characters someone believed were covered
(measured 2026-09-06, [[hub-taskboard-page]]).

The declaration below is now the ONE home, `--verify` asserts the five woff2 files
agree with it (checks.hub-font-subsets), and the README points here instead of
carrying a copy. Enforce > default > document.

⚠ A subset can only ever contain what the SOURCE has. `--verify` therefore checks
files against the declaration, never against a wish: adding a codepoint here that IBM
Plex does not draw makes the next regeneration silently drop it, and this tool says so
(`--audit` prints the same verdict against a real corpus).
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
# Overridable, because the gate runs this file out of the nix store, where it has
# no sibling site/ tree to walk up into.
FONTS = os.path.join(HERE, "..", "site", "fonts")

# ── the declaration ─────────────────────────────────────────────────────────────
#
# Two sets, because two jobs. The proportional faces set text; Mono additionally sets
# the reader's <pre> blocks, which is where the task queue's ASCII diagrams live — 231
# box-drawing and block characters across the live files (measured 2026-09-06). Those
# belong in Mono ONLY: at a proportional advance they would not line up anyway, and a
# glyph nothing renders is bytes on every page load.
#
# Provenance of each group, so a future edit knows what it is touching:
#   latin + punctuation   the original set, unchanged
#   arrows, math          prose across the estate's own docs (≈ ≥ ≤ ≠ ⅓ − ∙)
#   ✓ U+2713              the ONLY status mark IBM Plex draws; ● ◌ ○ ✗ are absent
#   box + blocks          the reader's <pre> diagrams — Mono only
TEXT_RANGES = [
    ("0020", "007E"),   # ASCII
    ("00A0", "00FF"),   # latin-1 supplement
    ("0131", "0131"),   # dotless i
    ("2013", "2014"),   # en/em dash
    ("2018", "201D"),   # curly quotes
    ("2022", "2022"),   # bullet
    ("2026", "2026"),   # ellipsis
    ("2039", "203A"),   # guillemets
    ("2190", "2199"),   # arrows
    ("2212", "2212"),   # minus
    ("2219", "2219"),   # bullet operator
    ("2248", "2248"),   # ≈
    ("2260", "2260"),   # ≠
    ("2264", "2265"),   # ≤ ≥
    ("2153", "2153"),   # ⅓
    ("2713", "2713"),   # ✓
]
# Mono only. U+2500-257F is the box-drawing block; U+2580-259F the block elements.
MONO_EXTRA = [
    ("2500", "257F"),
    ("2580", "259F"),
]

# The marks NO text font supplies — IBM Plex has no emoji. board.js substitutes each of
# these with inline SVG (app.css §the board page), which is the panel's standing rule
# for pictographs: icons are inline SVG, never font glyphs.
SUBSTITUTED = {0x2B50: "⭐", 0x26A0: "⚠", 0x2705: "✅", 0x2B1C: "⬜",
               0x2753: "❓", 0x1F4CC: "📌", 0xFE0F: "(variation selector)"}

FACES = {
    "plex-sans-200.woff2": "text",
    "plex-sans-300.woff2": "text",
    "plex-sans-400.woff2": "text",
    "plex-cond-600.woff2": "text",
    "plex-mono-400.woff2": "mono",
}

SOURCES = {
    "plex-sans-200.woff2": "IBMPlexSans-ExtraLight.ttf",
    "plex-sans-300.woff2": "IBMPlexSans-Light.ttf",
    "plex-sans-400.woff2": "IBMPlexSans-Regular.ttf",
    "plex-cond-600.woff2": "IBMPlexSansCondensed-SemiBold.ttf",
    "plex-mono-400.woff2": "IBMPlexMono-Regular.ttf",
}

LAYOUT = "kern,liga,calt,tnum,zero,frac"


def expand(ranges):
    out = set()
    for lo, hi in ranges:
        out.update(range(int(lo, 16), int(hi, 16) + 1))
    return out


def declared(kind):
    s = expand(TEXT_RANGES)
    if kind == "mono":
        s |= expand(MONO_EXTRA)
    return s


def unicodes_arg(kind):
    rs = TEXT_RANGES + (MONO_EXTRA if kind == "mono" else [])
    return ",".join(f"U+{lo}" if lo == hi else f"U+{lo}-{hi}" for lo, hi in rs)


def cmap_of(path):
    from fontTools.ttLib import TTFont
    return set(TTFont(path).getBestCmap())


def name(cp):
    try:
        return unicodedata.name(chr(cp))
    except ValueError:
        return "?"


def source_path(root, stem):
    for dirpath, _, names in os.walk(root):
        if stem in names:
            return os.path.join(dirpath, stem)
    return None


def cmd_verify(sources, fonts) -> int:
    """The gate half: every shipped file carries exactly what is declared, intersected
    with what the SOURCE face actually draws.

    ⭐ The intersection is the whole trick, and it is what the old README command got
    wrong. A range declaration can never equal a file's cmap — pyftsubset silently
    drops every codepoint the source lacks, so `U+2018-201D` yields five glyphs from a
    font that has no U+201B, and `U+25CF` yields nothing at all. Comparing the file
    against `declared ∩ source` instead makes both halves checkable with no
    hand-maintained "what Plex has" list to go stale in its turn: a MISSING codepoint
    means the file was built from a different declaration, an EXTRA one means the same
    in the other direction, and a codepoint that is declared but absent from the source
    is reported as information rather than as a failure — because widening the range
    can never fix it.
    """
    problems, notes = [], []
    for f, kind in sorted(FACES.items()):
        path = os.path.join(fonts, f)
        if not os.path.exists(path):
            problems.append(f"{f}: missing")
            continue
        src = source_path(sources, SOURCES[f])
        if src is None:
            problems.append(f"{f}: source {SOURCES[f]} not found under {sources}")
            continue
        have = cmap_of(path)
        want = declared(kind)
        drawable = want & cmap_of(src)
        unavailable = want - drawable
        if unavailable:
            notes.append(f"{f}: {len(unavailable)} declared codepoints are not in "
                         f"{SOURCES[f]} at all (not an error — no subset can add them): "
                         + ", ".join(f"U+{c:04X}" for c in sorted(unavailable)[:6])
                         + (" …" if len(unavailable) > 6 else ""))
        missing = sorted(drawable - have)
        extra = sorted(have - drawable)
        if missing:
            problems.append(f"{f}: {len(missing)} codepoints the source HAS and the "
                            "declaration asks for are not in the shipped file — "
                            + ", ".join(f"U+{c:04X} ({name(c)})" for c in missing[:8])
                            + (" …" if len(missing) > 8 else ""))
        if extra:
            problems.append(f"{f}: {len(extra)} codepoints in the shipped file are NOT "
                            "declared — "
                            + ", ".join(f"U+{c:04X}" for c in extra[:8])
                            + (" …" if len(extra) > 8 else ""))
    for n in notes:
        print(f"note: {n}")
    if problems:
        print("", file=sys.stderr)
        print("the shipped Plex subsets DISAGREE with the declaration in "
              "app/hub/tools/glyphs.py:", file=sys.stderr)
        for pr in problems:
            print(f"  - {pr}", file=sys.stderr)
        print("", file=sys.stderr)
        print("Regenerate them: python3 app/hub/tools/glyphs.py --subset-command",
              file=sys.stderr)
        return 1
    for f, kind in sorted(FACES.items()):
        print(f"ok: {f} == declared ∩ {SOURCES[f]} "
              f"({len(cmap_of(os.path.join(fonts, f)))} codepoints)")
    return 0


def cmd_audit(tasks_dir) -> int:
    """The report half: what a corpus uses that nothing on this page can draw.

    Deliberately NOT a gate. docs/tasks/ changes every session, and a new character in
    a task file must never be able to red the estate's merge gate — the page falls back
    for it, which is a cosmetic outcome, not a broken one. What this does is make the
    fallback VISIBLE, so widening the subset is a decision somebody takes rather than a
    thing nobody notices.
    """
    files = [p for p in sorted(glob.glob(os.path.join(tasks_dir, "*.md")))
             if os.path.basename(p) != "README.md"]
    used = {}
    for p in files:
        with open(p, encoding="utf-8") as fh:
            for ch in fh.read():
                if ord(ch) > 0x7F:
                    used[ord(ch)] = used.get(ord(ch), 0) + 1

    text, mono = declared("text"), declared("mono")
    rows = []
    for cp, n in sorted(used.items(), key=lambda kv: -kv[1]):
        if cp in text:
            continue
        if cp in SUBSTITUTED:
            rows.append((cp, n, "SVG", "substituted by board.js"))
        elif cp in mono:
            rows.append((cp, n, "mono", "in the mono subset — <pre> only"))
        else:
            rows.append((cp, n, "FALLBACK", "no Plex face has it — the wall's own fonts decide"))

    print(f"{len(files)} files · {len(used)} distinct non-ASCII codepoints")
    print(f"{len(rows)} of them are outside the proportional subset:\n")
    for cp, n, how, why in rows:
        print(f"  U+{cp:04X}  {chr(cp) if cp != 0xFE0F else ' '}  {n:5d}x  {how:9s} {why}")
    fb = [r for r in rows if r[2] == "FALLBACK"]
    print(f"\n{sum(r[1] for r in fb)} occurrences of {len(fb)} characters fall back.")
    if fb:
        print("Each is either a diagram character inside a <pre> (where the mono "
              "fallback\nkeeps the advance width, so the diagram stays aligned) or "
              "rare enough that\nsubstituting it would cost more than the fallback.")
    return 0


def cmd_subset_command() -> int:
    print("# Regenerate the five subsets. Sources: nix build nixpkgs#ibm-plex\n"
          "# (share/fonts/truetype/). Re-run glyphs.py --verify afterwards.\n")
    for f, kind in sorted(FACES.items()):
        print(f"pyftsubset {SOURCES[f]} \\\n"
              f"  --output-file={f[:-6]}.ttf --flavor=woff2 \\\n"
              f"  --layout-features='{LAYOUT}' --notdef-outline \\\n"
              f"  --unicodes='{unicodes_arg(kind)}'")
        print(f"mv {f[:-6]}.ttf {f}\n")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--verify", metavar="SOURCES_DIR",
                   help="an ibm-plex tree (nix build nixpkgs#ibm-plex) to check against")
    g.add_argument("--audit", metavar="TASKS_DIR")
    g.add_argument("--subset-command", action="store_true")
    ap.add_argument("--fonts", default=FONTS,
                    help="the site/fonts directory to check (default: beside this file)")
    args = ap.parse_args(argv)
    if args.verify:
        return cmd_verify(args.verify, args.fonts)
    if args.audit:
        return cmd_audit(args.audit)
    return cmd_subset_command()


if __name__ == "__main__":
    sys.exit(main())
