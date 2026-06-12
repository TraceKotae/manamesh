#!/usr/bin/env python3
"""Render an umbrella landing page from a template + a list of cards.

Inputs:
    --template path/to/template.html   (uses string.Template, $cards + $timestamp)
    --profiles path/to/profiles.yaml   (list of card dicts)
    --assets   path/to/assets/         (any *.webp/*.svg/... files referenced by cards)
    --out      path/to/_build/         (output dir — creates index.html + _assets/)

Card schema (per list entry in profiles.yaml):
    display_name:   str     # card title
    quartz_slug:    str     # path component, link target is /{slug}/
    tagline:        str     # optional, falls back to display_name
    quartz_accent:  str     # optional CSS color, falls back to var(--text-muted)
    quartz_image:   str     # optional asset filename in --assets dir
"""
import argparse
import html
import shutil
import sys
from datetime import datetime
from pathlib import Path
from string import Template

import yaml


def render_card(profile: dict, index: int, assets_dir: Path) -> str:
    accent = profile.get("quartz_accent") or "var(--text-muted)"
    title = html.escape(profile["display_name"])
    tagline = html.escape(profile.get("tagline") or profile["display_name"])
    slug = html.escape(profile["quartz_slug"])
    delay_ms = index * 60

    hero = ""
    image = profile.get("quartz_image")
    if image and (assets_dir / image).is_file():
        img_src = html.escape(f"/_assets/{image}")
        hero = (
            f'<div class="hero">'
            f'<img src="{img_src}" alt="" loading="lazy" decoding="async">'
            f'</div>'
        )

    return (
        f'<a class="card" href="/{slug}/" '
        f'style="--accent: {accent}; --delay: {delay_ms}ms;">'
        f"{hero}"
        f'<div class="strip"></div>'
        f'<div class="body">'
        f'<div class="row"><h2>{title}</h2><span class="glyph">&rarr;</span></div>'
        f'<p class="tagline">{tagline}</p>'
        f"</div>"
        f"</a>"
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--template", required=True, type=Path)
    p.add_argument("--profiles", required=True, type=Path)
    p.add_argument("--assets",   required=True, type=Path)
    p.add_argument("--out",      required=True, type=Path)
    # Two sites, one template (Phase 8 item 2): the header is per-site.
    p.add_argument("--eyebrow",  default="Atlas")
    p.add_argument("--heading",  default="Daniel's notebooks")
    args = p.parse_args()

    profiles = yaml.safe_load(args.profiles.read_text())
    if not isinstance(profiles, list):
        sys.exit(f"profiles.yaml must be a YAML list of cards, got {type(profiles).__name__}")

    out_assets = args.out / "_assets"
    out_assets.mkdir(parents=True, exist_ok=True)
    copied = 0
    for src in args.assets.iterdir():
        if src.is_file():
            shutil.copy2(src, out_assets / src.name)
            copied += 1

    if profiles:
        cards_html = "\n            ".join(
            render_card(prof, i, args.assets) for i, prof in enumerate(profiles)
        )
    else:
        cards_html = '<p class="empty">No cards configured.</p>'

    template = Template(args.template.read_text())
    page = template.substitute(
        cards=cards_html,
        timestamp=datetime.now().strftime("%Y-%m-%d %H:%M"),
        eyebrow=html.escape(args.eyebrow),
        heading=html.escape(args.heading),
    )

    (args.out / "index.html").write_text(page)
    print(f"wrote {args.out/'index.html'} ({len(profiles)} card(s), {copied} asset(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
