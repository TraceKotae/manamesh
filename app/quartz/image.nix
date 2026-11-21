# app/quartz/image.nix — the published sites' Quartz v5 image as a nix build ([[quartz-v5-pilot]], ADR-0075
# and its 2026-10-02 amendment). The front door is app/quartz/README.md.
#
# Beside v4's image (app/quartz-builder/, `quartz-builder:ci`) until the last of the seven sites has
# moved ([[quartz-v5]]): hosts/msa2/ci-images.nix docker-loads both onto msa2's daemon at every
# converge, each under its own fixed tag, and a site moves when its publish job names `quartz:ci`.
# The name is the one this image keeps when v4 has left (Daniel, 2026-10-02: "quartz:ci is good").
# It has a folder of its own because its vendored package.json and package-lock.json sit beside it,
# and v4's recipe has a pair of its own.
#
# What it holds: Quartz v5's tree at ONE pinned commit with node_modules installed inside it, at
# /opt/quartz, and the estate's own Quartz plugins in it — plugins/bpmn/ (BPMN diagrams, with the viewer
# the sites serve: bpmn-js/default.nix), plugins/leaflet/ (maps, with the Leaflet and Font Awesome the
# sites serve: site-libs.nix, font-awesome.nix) and plugins/link-text/ (a folder link shown by its note's
# name until jackyzha0/quartz#2643 is fixed); a local plugin must sit inside the tree to import Quartz's
# packages, and a site turns it on in its settings; slim node 22; the files Quartz's plugins would load
# from a CDN (site-libs.nix); and the publish — `quartz-publish` (publish.sh), its settings step
# (settings.mjs, also installed as `quartz-no-analytics`), `folder-redirects` (folder-redirects.mjs) and
# three guards: `lfs-pointer-guard` and `analytics-guard`, shared with v4's image (they live in its
# recipe until v4 leaves), and `outside-guard` (outside-guard.sh). A publish job is the LFS pull and one
# line, `quartz-publish`; the gate's test runs the same script.
#
# THE BUILD is v4's recipe (app/quartz-builder/image.nix, whose header says why each line), with one
# difference, measured on 2026-10-02: patchelf's rewrite corrupts sharp 0.35.4's bundled
# libvips-cpp.so.8.18.6, and the tree then dies with a segfault at `import('sharp')` — so
# node_modules/@img is left as shipped (its files load under the store's node, and carry their own
# $ORIGIN run paths) and autoPatchelf runs on everything else. checks.quartz-fixture builds a site with
# this tree, which imports sharp, on every rebuild.
#
# THE VERSION RULE: Quartz is pinned to one commit and moved by hand, by decision (Daniel, 2026-11-21:
# "lets pin quartz"; ADR-0075's amendment of that day; [[quartz-pinned]]). Three heads of its branch in
# thirteen days changed what the sites' settings must say or how Quartz reads a link, and each stopped a
# press at its gate. So nothing here declares a source contract and the press walks nothing in this
# file; the declared-pin lint reads the hash's `# lockstep:` marker instead. A move is a change of its
# own — the rev, its hash, the version and the vendored package.json and package-lock.json from that
# tree, which the build below refuses to have differ — gated by checks.quartz-fixture; the procedure,
# what prompts a move and how it is read back are app/quartz/README.md, "Versions". The plugins are npm
# packages in that lockfile, so they stand still with it. Nothing watches upstream for a reason to move:
# [[press-hand-moved-upstream]] would have the press's receipt say it.
{ pkgs }:

let
  quartzRev = "2e4ef40bc09cc7ba5b82d66fdff6188163fd68f5";
  quartzHash = "sha256-qMB9PbXx7vosRylxE2bWtZSbqvS2l9keranrYmlabP4="; # lockstep: quartzRev, with the vendored package.json and package-lock.json — Quartz moves by hand (ADR-0075, 2026-11-21; README, "Versions")
  quartzVersion = "5.1.0-unstable-2026-11-21";

  nodejs = pkgs.nodejs-slim_22;   # runtime: node only — no npm, no corepack, no python
  nodejsFull = pkgs.nodejs_22;    # build time: npm for the offline install

  src = pkgs.fetchFromGitHub {
    owner = "jackyzha0";
    repo = "quartz";
    rev = quartzRev;
    hash = quartzHash;
  };

  quartz = pkgs.stdenv.mkDerivation {
    pname = "quartz";
    inherit src;
    version = quartzVersion;
    passthru = { rev = quartzRev; };

    npmDeps = pkgs.importNpmLock { npmRoot = ./.; };   # the vendored pair — never the derivation

    nativeBuildInputs = [ nodejs nodejsFull pkgs.importNpmLock.npmConfigHook pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];

    postPatch = ''
      if ! cmp -s ${./package.json} package.json || ! cmp -s ${./package-lock.json} package-lock.json; then
        echo "app/quartz: the vendored package.json / package-lock.json differ from ${quartzRev}'s — refresh them with the rev (the press does it in the same write)" >&2
        exit 1
      fi
    '';

    dontBuild = true;

    preInstall = ''
      find node_modules -maxdepth 2 -type d \( -name '*-musl' -o -name '*-musl-*' -o -name '*musl-x64' \) -exec rm -rf {} +
      rm -f node_modules/.package-lock.json
      rm -rf docs content   # upstream's own site and sample content; the job supplies the vault
    '';

    installPhase = ''
      runHook preInstall
      mkdir -p $out/opt/quartz
      cp -a . $out/opt/quartz/
      runHook postInstall
    '';

    # Everything but sharp's prebuilt libvips (header): the hook's own pass is off, and the same tool
    # runs on each entry of node_modules but @img.
    dontAutoPatchelf = true;
    postFixup = ''
      autoPatchelf -- $(find $out/opt/quartz/node_modules -mindepth 1 -maxdepth 1 ! -name '@img')
    '';

    disallowedReferences = [ nodejsFull pkgs.python3 ];
  };

  siteLibs = import ./site-libs.nix { inherit pkgs; };

  # The BPMN plugin ([[bpmn-on-the-sites]]; README, "BPMN diagrams"): its four files and, in viewer/,
  # what Quartz copies into a site that turns it on (static/plugins/bpmn/). bpmn-js is a source pin of
  # its own, moved by the press (bpmn-js/default.nix).
  bpmnViewer = import ./bpmn-js { inherit pkgs; };
  bpmnPlugin = pkgs.runCommand "quartz-plugin-bpmn" { } ''
    mkdir -p $out/viewer
    cp ${./plugins/bpmn/package.json} $out/package.json
    cp ${./plugins/bpmn/index.js} $out/index.js
    cp ${./plugins/bpmn/loader.js} $out/loader.js
    cp ${./plugins/bpmn/bpmn.css} $out/bpmn.css
    cp ${bpmnViewer}/* $out/viewer/
  '';

  # The map plugin ([[quartz-v5-campaign-sites]]; README, "Maps"): its four files and, in assets/, what
  # Quartz copies into a site that turns it on (static/plugins/leaflet/) — Leaflet, an npm file pinned in
  # site-libs.nix and moved by hand, and Font Awesome, a source pin of its own the press moves
  # (font-awesome.nix).
  fontAwesome = import ./font-awesome.nix { inherit pkgs; };
  leafletPlugin = pkgs.runCommand "quartz-plugin-leaflet" { } ''
    mkdir -p $out/assets/leaflet $out/assets/fontawesome
    cp ${./plugins/leaflet/package.json} $out/package.json
    cp ${./plugins/leaflet/index.js} $out/index.js
    cp ${./plugins/leaflet/loader.js} $out/loader.js
    cp ${./plugins/leaflet/map.css} $out/map.css
    cp -r --no-preserve=mode ${siteLibs.leaflet}/. $out/assets/leaflet/
    cp -r --no-preserve=mode ${fontAwesome}/. $out/assets/fontawesome/
  '';

  # The link-text plugin (README, "Link text"): a link with a folder and no text of its own shown by its
  # note's name, until jackyzha0/quartz#2643 is fixed upstream.
  linkTextPlugin = pkgs.runCommand "quartz-plugin-link-text" { } ''
    mkdir -p $out
    cp ${./plugins/link-text/package.json} $out/package.json
    cp ${./plugins/link-text/index.js} $out/index.js
  '';

  # Quartz's tree with the estate's plugins in it, as links into their store paths: the publish copies
  # it dereferenced and writable before every build (publish.sh), and a change to a plugin leaves the
  # installed tree as it was. A settings entry names a plugin by its path from the tree,
  # `source: ./plugins/bpmn`.
  tree = pkgs.runCommand "quartz-tree-${quartzVersion}" { } ''
    if [ -e ${quartz}/opt/quartz/plugins ]; then
      echo "app/quartz: Quartz's own tree now has a plugins/ folder — the estate's plugins need a place of their own" >&2
      exit 1
    fi
    mkdir -p $out/opt/quartz/plugins
    for e in ${quartz}/opt/quartz/* ${quartz}/opt/quartz/.[!.]*; do
      if [ -e "$e" ]; then ln -s "$e" $out/opt/quartz/; fi
    done
    ln -s ${bpmnPlugin} $out/opt/quartz/plugins/bpmn
    ln -s ${leafletPlugin} $out/opt/quartz/plugins/leaflet
    ln -s ${linkTextPlugin} $out/opt/quartz/plugins/link-text
  '';

  # Shared with v4's image, so the two publish paths refuse the same things by the same code: the
  # LFS pointer guard, the analytics guard and its markers, and /etc (root, and the LFS filter for the
  # job's `git lfs pull`). They move here when v4 leaves ([[quartz-v4-leaves]]).
  v4 = (import ../quartz-builder/image.nix { inherit pkgs; }).passthru;
  inherit (v4) lfsPointerGuard analyticsGuard etc;

  # The settings step (settings.mjs), and the name the v4 image's analytics switch has.
  quartzSettings = pkgs.writeShellApplication {
    name = "quartz-settings";
    runtimeInputs = [ nodejs ];
    text = ''exec node ${./settings.mjs} "$@"'';
  };
  noAnalytics = pkgs.writeShellApplication {
    name = "quartz-no-analytics";
    runtimeInputs = [ nodejs ];
    text = ''
      if [ $# -ne 1 ]; then
        echo "usage: quartz-no-analytics <quartz tree>" >&2
        exit 2
      fi
      exec node ${./settings.mjs} "$1" --no-analytics
    '';
  };

  # The hosts a reader's browser must never be sent to by the site's own files — the CDNs Quartz's
  # code and its plugins name, and the usual others. A host that is not here is what the gate's
  # browser run finds (outside-guard.sh's header).
  cdnHosts = pkgs.writeText "cdn-hosts" ''
    cdn.jsdelivr.net
    cdnjs.cloudflare.com
    fonts.googleapis.com
    fonts.gstatic.com
    unpkg.com
    esm.sh
    cdn.skypack.dev
    ga.jspm.io
    code.jquery.com
    ajax.googleapis.com
    use.typekit.net
    kit.fontawesome.com
    use.fontawesome.com
    stackpath.bootstrapcdn.com
    maxcdn.bootstrapcdn.com
    giscus.app
    utteranc.es
    api.iconify.design
  '';
  outsideGuard = pkgs.writeShellApplication {
    name = "outside-guard";
    runtimeInputs = [ pkgs.coreutils pkgs.findutils pkgs.gawk pkgs.gnused ];
    text = builtins.replaceStrings [ "@cdnHosts@" ] [ "${cdnHosts}" ] (builtins.readFile ./outside-guard.sh);
  };

  # An old folder address opens its folder page (folder-redirects.mjs; README, "Addresses").
  folderRedirects = pkgs.writeShellApplication {
    name = "folder-redirects";
    runtimeInputs = [ nodejs ];
    text = ''exec node ${./folder-redirects.mjs} "$@"'';
  };

  publish = pkgs.writeShellApplication {
    name = "quartz-publish";
    runtimeInputs = [
      nodejs pkgs.coreutils pkgs.findutils pkgs.gnused pkgs.gnugrep pkgs.rsync
      quartzSettings noAnalytics folderRedirects lfsPointerGuard analyticsGuard outsideGuard
    ];
    text = builtins.replaceStrings
      [ "@quartzTree@" "@siteLibs@" "@siteFonts@" ]
      [ "${tree}/opt/quartz" "${siteLibs}" (pkgs.lib.escapeShellArg (builtins.concatStringsSep "," siteLibs.families)) ]
      (builtins.readFile ./publish.sh);
  };

  contents = [
    nodejs
    pkgs.bashInteractive   # the runner's job shell
    pkgs.coreutils
    pkgs.gnused
    pkgs.gnugrep
    pkgs.rsync
    pkgs.cacert            # git/git-lfs over https; the OG-image plugin's font fetch at build time
    pkgs.gitMinimal        # the vault/ LFS pull — no perl, no docs
    pkgs.git-lfs
    lfsPointerGuard
    analyticsGuard
    outsideGuard
    quartzSettings
    noAnalytics
    folderRedirects
    publish
    tree
    etc
  ];

  config = {
    WorkingDir = "/opt/quartz";
    Env = [
      "PATH=/bin"
      "HOME=/root"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "NIX_SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "GIT_SSL_CAINFO=/etc/ssl/certs/ca-bundle.crt"
    ];
    # A bare `docker run` prints the publish's usage; CI always supplies its own command.
    Cmd = [ "quartz-publish" "--help" ];
  };

in pkgs.dockerTools.streamLayeredImage {
  name = "quartz";
  tag = "ci";   # FIXED on purpose — hosts/msa2/ci-images.nix re-points it at every converge
  inherit contents config;

  # /tmp for the job's copy of the tree and root's home — dockerTools images ship neither.
  fakeRootCommands = ''
    mkdir -p tmp root
    chmod 1777 tmp
  '';

  passthru = {
    inherit quartz tree bpmnViewer bpmnPlugin fontAwesome leafletPlugin linkTextPlugin nodejs etc siteLibs
      publish quartzSettings noAnalytics folderRedirects outsideGuard lfsPointerGuard analyticsGuard cdnHosts;
    probe = ./site-probe.mjs;
    caDeclared = builtins.elem pkgs.cacert contents
      && builtins.elem "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt" config.Env;
  };
}
