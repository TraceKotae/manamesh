# app/quartz/site-libs.nix — what Quartz v5's plugins would make a reader's browser fetch from a CDN,
# carried by the image so the site serves it itself (app/quartz/README.md, "Served from the site").
#
# Daniel, 2026-10-02: "i actually prefer of having the dependancies loaded from inside the mesh" —
# "we host the stuff fetched in-mesh (font/graph etc.)". Measured on the pinned tree (97a2d05,
# plugins 1.0.0) with a headless browser on a site that has no network: every page asked
# cdn.jsdelivr.net for KaTeX's stylesheet and copy script, d3 and pixi.js (the graph), and
# fonts.googleapis.com for the fonts; a page with a diagram asked cdnjs.cloudflare.com for Mermaid.
#
# Each library sits below lib/ at the path its CDN serves it from — lib/npm/<what jsDelivr's
# /npm/ path names>, lib/cdnjs/<what cdnjs's /ajax/libs/ path names> — so the publish's rewrite is a
# prefix swap and the address a plugin asks for is the file carried here; outside-guard refuses a
# site that names an address this set does not carry. The fonts are the three families of Quartz's
# own typography (upstream's quartz.config.default.yaml), in the weights its Google Fonts link asks
# for, with the @font-face rules the site's stylesheet takes (fonts.scss).
#
# VERSIONS. Each is a file on npm, checked against the `dist.integrity` npm publishes for it. KaTeX
# and Mermaid are the exact versions the plugins name (katex@0.16.11 in @quartz-community/latex,
# mermaid/11.4.0 in @quartz-community/obsidian-flavored-markdown); d3 and pixi.js the newest of the
# major the graph plugin names (d3@7, pixi.js@8), on 2026-10-02 the same files jsDelivr served for
# those addresses. The press has no route for an npm file: these move by hand (Daniel, 2026-10-03:
# "yes, move them by hand and open the press task" — [[press-npm-pins]]), and the gate's test
# (checks.quartz-fixture) turns red when a Quartz move makes a plugin ask for an address this set
# does not carry. The Fontsource packages carry the fonts as Google Fonts serves them (woff2 + woff,
# per Unicode subset). Leaflet, the eighth file, is the estate's map plugin's and not a CDN copy — its
# own comment below says why it is here (2026-11-20, [[quartz-v5-campaign-sites]]).
{ pkgs }:

let
  npm = { url, hash }: pkgs.fetchurl { inherit url hash; };

  katex = npm {
    url = "https://registry.npmjs.org/katex/-/katex-0.16.11.tgz";
    hash = "sha512-RQrI8rlHY92OLf3rho/Ts8i/XvjgguEjOkO1BEXcU3N8BqPpSzBNwV/G0Ukr+P/l3ivvJUE/Fa/CwbS6HesGNQ=="; # lockstep: katex@0.16.11, the version @quartz-community/latex links (moved by hand)
  };
  mermaid = npm {
    url = "https://registry.npmjs.org/mermaid/-/mermaid-11.4.0.tgz";
    hash = "sha512-mxCfEYvADJqOiHfGpJXLs4/fAjHz448rH0pfY5fAoxiz70rQiDSzUUy4dNET2T08i46IVpjohPd6WWbzmRHiPA=="; # lockstep: mermaid 11.4.0, the version @quartz-community/obsidian-flavored-markdown imports (moved by hand)
  };
  d3 = npm {
    url = "https://registry.npmjs.org/d3/-/d3-7.9.0.tgz";
    hash = "sha512-e1U46jVP+w7Iut8Jt8ri1YsPOvFpg46k+K8TpCb0P+zjCkjkPnV7WzfDJzMHy1LnA+wj5pLT1wjO901gLXeEhA=="; # lockstep: d3@7, the major @quartz-community/graph loads (moved by hand)
  };
  pixi = npm {
    url = "https://registry.npmjs.org/pixi.js/-/pixi.js-8.22.0.tgz";
    hash = "sha512-QbTANHMZ751MIjLiLSUSM8a7LNMWwMIf0KbRCqlW+SPS9hNLfSVS+cl1O2SEp9g1K/wyLzj/OJHv+1TUfiPr/w=="; # lockstep: pixi.js@8, the major @quartz-community/graph loads (moved by hand)
  };
  fontSchibsted = npm {
    url = "https://registry.npmjs.org/@fontsource/schibsted-grotesk/-/schibsted-grotesk-5.3.0.tgz";
    hash = "sha512-9k+Fd2eg7umKxI2JV2HtDcOkXEM0iJx0u4Iu1b+QHikVU8Sl/MtozJ/mtZfsltR6xnVGSQjpcxXQeJPW0KGpIA=="; # lockstep: Schibsted Grotesk, the header font of Quartz's own typography (moved by hand)
  };
  fontSourceSans = npm {
    url = "https://registry.npmjs.org/@fontsource/source-sans-pro/-/source-sans-pro-5.3.0.tgz";
    hash = "sha512-nd96qXI4stbyRPNEygS2cNhMkAc1kkW9+ORmIOK0oelPTyiitRPk/+9+HUuUYuEjwRRkK/+Gat2J9/NMJest/A=="; # lockstep: Source Sans Pro, the body font of Quartz's own typography (moved by hand)
  };
  fontPlexMono = npm {
    url = "https://registry.npmjs.org/@fontsource/ibm-plex-mono/-/ibm-plex-mono-5.3.0.tgz";
    hash = "sha512-eTgnZjZEGk1QtD3ZstF+Vclo2HLAni8YMy34/DxllwZvyz1lR/1RF/xTiAquOBO7MvqBx8D2Ig2WCPMVfdZu7Q=="; # lockstep: IBM Plex Mono, the code font of Quartz's own typography (moved by hand)
  };

  # The families the site can serve — the settings step refuses settings that name any other
  # (settings.mjs), because a font the site does not carry would silently fall back to the
  # reader's system font.
  families = [ "Schibsted Grotesk" "Source Sans Pro" "IBM Plex Mono" ];

  # Leaflet, which draws the maps (plugins/leaflet/, [[quartz-v5-campaign-sites]]) — not a CDN copy like
  # the files above, since no Quartz plugin of upstream's names it: the estate's own map plugin carries it
  # and serves it at static/plugins/leaflet/ (app/quartz/image.nix). It is here because it is a file from
  # npm, moved by hand like the others until the press learns that route (Daniel, 2026-11-20: "as
  # recommended" — [[press-npm-pins]]). 1.9.4 is the version the avernus map was drawn with under v4,
  # and the last of the 1.x line; 2.0, in beta since 2025, is a hop of its own. The release tag carries
  # no built script, so npm's file is the one upstream tests.
  leafletTgz = npm {
    url = "https://registry.npmjs.org/leaflet/-/leaflet-1.9.4.tgz";
    hash = "sha512-nxS1ynzJOmOlHp+iL3FyWqK89GtNL8U8rvlMOsQdTTssxZwCXh8N2NB3GDQOL+YR3XnWyZAxwQixURb+FA74PA=="; # lockstep: leaflet 1.9.4, the line the estate's map plugin is written for (moved by hand)
  };
  # Its script, stylesheet and the stylesheet's images, with its licence.
  leaflet = pkgs.runCommand "leaflet-1.9.4" { } ''
    mkdir -p $TMPDIR/l $out
    tar xzf ${leafletTgz} -C $TMPDIR/l --strip-components=1
    cp $TMPDIR/l/dist/leaflet.js $TMPDIR/l/dist/leaflet.css $TMPDIR/l/LICENSE $out/
    cp -r $TMPDIR/l/dist/images $out/
    for u in $(grep -oE 'url\([^)]*\)' $out/leaflet.css | sed -E 's#^url\(["'"'"']?##; s#["'"'"']?\)$##' | sort -u); do
      case $u in
        images/*) [ -f "$out/$u" ] || { echo "site-libs: leaflet.css names $u, which the package does not carry" >&2; exit 1; } ;;
        data:*|"#"*) ;;   # an inline image, and old IE's `behavior: url(#default#VML)` — neither is fetched
        *) echo "site-libs: leaflet.css names $u, which is not an image beside it" >&2; exit 1 ;;
      esac
    done
  '';
in
pkgs.runCommand "quartz-site-libs"
  {
    passthru = { inherit families leaflet; };
  }
  ''
    x() { mkdir -p "$TMPDIR/$1" && tar xzf "$2" -C "$TMPDIR/$1" --strip-components=1; }
    x katex ${katex}
    x mermaid ${mermaid}
    x d3 ${d3}
    x pixi ${pixi}
    x schibsted ${fontSchibsted}
    x sourcesans ${fontSourceSans}
    x plexmono ${fontPlexMono}

    # jsDelivr's /npm/<package>@<version or major>/… and cdnjs's /ajax/libs/<library>/<version>/…
    k="$out/lib/npm/katex@0.16.11/dist"
    mkdir -p "$k/contrib"
    cp "$TMPDIR/katex/dist/katex.min.css" "$k/"
    cp -r "$TMPDIR/katex/dist/fonts" "$k/"
    cp "$TMPDIR/katex/dist/contrib/copy-tex.min.js" "$k/contrib/"
    install -Dm444 "$TMPDIR/d3/dist/d3.min.js" "$out/lib/npm/d3@7/dist/d3.min.js"
    install -Dm444 "$TMPDIR/pixi/dist/pixi.js" "$out/lib/npm/pixi.js@8/dist/pixi.js"
    m="$out/lib/cdnjs/mermaid/11.4.0"
    mkdir -p "$m/chunks"
    cp "$TMPDIR/mermaid/dist/mermaid.esm.min.mjs" "$m/"
    cp -r "$TMPDIR/mermaid/dist/chunks/mermaid.esm.min" "$m/chunks/"

    # The fonts, in the weights Quartz's Google Fonts link asks for (Schibsted Grotesk 400 and 700,
    # Source Sans Pro 400 and 600 upright and italic, IBM Plex Mono 400 and 600), and their rules,
    # pointed at static/fonts/ — relative to the site's stylesheet, which sits at the site's root.
    mkdir -p "$out/fonts"
    : > "$out/fonts.scss"
    for spec in schibsted/400 schibsted/700 sourcesans/400 sourcesans/600 sourcesans/400-italic sourcesans/600-italic plexmono/400 plexmono/600; do
      pkg=''${spec%/*}
      css="$TMPDIR/$pkg/''${spec#*/}.css"
      [ -s "$css" ] || { echo "site-libs: $css is missing — the font package changed shape" >&2; exit 1; }
      sed -E 's#url\(\./files/([^)]+)\)#url("static/fonts/\1")#g' "$css" >> "$out/fonts.scss"
      for f in $(grep -oE 'files/[^)]+' "$css" | sed 's#^files/##'); do
        cp "$TMPDIR/$pkg/files/$f" "$out/fonts/"
      done
    done

    # Each family's rules are in, and nothing the rules name is missing.
    for fam in ${pkgs.lib.escapeShellArgs families}; do
      grep -q "font-family: '$fam'" "$out/fonts.scss" || { echo "site-libs: no @font-face for $fam" >&2; exit 1; }
    done
    for f in $(grep -oE 'static/fonts/[^")]+' "$out/fonts.scss" | sed 's#^static/fonts/##' | sort -u); do
      [ -f "$out/fonts/$f" ] || { echo "site-libs: fonts.scss names $f, which is not carried" >&2; exit 1; }
    done
  ''
