# app/quartz/font-awesome.nix — the icons the published sites' maps draw their markers with: Font Awesome
# Free's stylesheet and fonts, which the map plugin carries (plugins/leaflet/, app/quartz/image.nix) and a
# page with a map loads from the site itself ([[quartz-v5-campaign-sites]]; app/quartz/README.md, "Maps").
# Obsidian's Leaflet plugin names a marker type's icon by its Font Awesome name — `iconName` in the vault's
# data.json, checked against Font Awesome Free's solid set when it is chosen — and the site draws the same
# name with the same set.
#
# From its release tag on the press's source route (Daniel, 2026-11-20, to Font Awesome from its release
# tag, moved by the press and never by hand: "as recommended"). The tag carries the built css/ and
# webfonts/ in git, so nothing is built here: the press moves the tag and its hash, and the gate draws a
# map's markers with what it carries. The line is the major Obsidian's Leaflet plugin draws with (its
# 6.0.5, in the avernus vault, bundles Font Awesome 6's icons); a 7.x shows in the press's receipt as a tag
# outside the shape, and that hop is a change of its own. The press writes the shape's numbers alone —
# `6.*.*` makes 6.7.2 "7.2" — so the version is spelled around them (update-guide.md, "Source pins move
# too").
#
# The licence travels beside the files (LICENSE.txt): the icons CC BY 4.0, the fonts SIL OFL 1.1, the
# stylesheet MIT.
{ pkgs }:
let
  fontAwesomeSource = {
    trackedSource = "github:FortAwesome/Font-Awesome";
    trackedRef = "tags:6.*.*";
    versionAttr = "fontAwesomeMinorPatch";
    hashAttr = "fontAwesomeHash";
  };
  fontAwesomeMinorPatch = "7.2";
  fontAwesomeHash = "sha256-MaJG96kYj8ukJVyqOTDpkHH/eWr/ZlbVKk9AvJM7ub4=";
  version = "6.${fontAwesomeMinorPatch}";

  src = pkgs.fetchFromGitHub {
    owner = "FortAwesome";
    repo = "Font-Awesome";
    rev = version;
    hash = fontAwesomeHash;
  };
in
pkgs.runCommand "font-awesome-${version}"
  {
    # The contract above is read by the press out of this file's text, never by nix — passthru carries it
    # so a rename cannot orphan it silently (app/craig/image.nix's rule).
    passthru = { source = fontAwesomeSource; inherit version; };
  } ''
  mkdir -p $out/css $out/webfonts
  cp ${src}/css/all.min.css $out/css/
  cp ${src}/webfonts/* $out/webfonts/
  cp ${src}/LICENSE.txt $out/
  # Every font the stylesheet names is carried, and the stylesheet sends a browser nowhere but beside it.
  names=$(grep -oE 'url\([^)]*\)' $out/css/all.min.css | sed -E 's#^url\(["'"'"']?##; s#["'"'"']?\)$##' | sort -u)
  [ -n "$names" ] || { echo "font-awesome: all.min.css names no font — the stylesheet changed shape" >&2; exit 1; }
  for u in $names; do
    case $u in
      ../webfonts/*) [ -f "$out/webfonts/''${u#../webfonts/}" ] || { echo "font-awesome: all.min.css names $u, which the tag does not carry" >&2; exit 1; } ;;
      *) echo "font-awesome: all.min.css names $u, which is not a font beside it" >&2; exit 1 ;;
    esac
  done
''
