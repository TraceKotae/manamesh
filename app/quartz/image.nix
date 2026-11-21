# app/quartz/image.nix — the published sites' Quartz v5 image as a nix build ([[quartz-v5-pilot]], ADR-0075
# and its 2026-10-02 amendment). The front door is app/quartz/README.md.
#
# It builds all seven sites: hosts/msa2/ci-images.nix docker-loads it onto msa2's daemon at every converge
# under its fixed tag, and the publish jobs of ci/recording-{publish,pipeline,meetings}.yml name it as
# `image: { name: quartz:ci, pull_policy: never }` (Daniel, 2026-10-02: "quartz:ci is good"). It has a folder
# of its own because its vendored package.json and package-lock.json sit beside it.
#
# What it holds: Quartz v5's tree at ONE pinned commit with node_modules installed inside it, at
# /opt/quartz, and the estate's own Quartz plugins in it — plugins/bpmn/ (BPMN diagrams, with the viewer
# the sites serve: bpmn-js/default.nix) and plugins/leaflet/ (maps, with the Leaflet and Font Awesome the
# sites serve: site-libs.nix, font-awesome.nix); a local plugin must sit inside the tree to import Quartz's
# packages, and a site turns it on in its settings; slim node 22; the files Quartz's plugins would load
# from a CDN (site-libs.nix); and the publish — `quartz-publish` (publish.sh), its settings step
# (settings.mjs, also installed as `quartz-no-analytics`), `folder-redirects` (folder-redirects.mjs) and
# three guards: `lfs-pointer-guard` and `analytics-guard` (below) and `outside-guard` (outside-guard.sh).
# A publish job is the LFS pull and one line, `quartz-publish`; the gate's test runs the same script.
#
# THE BUILD, and why each line (measured on 2026-09-03, when the publish image was first built here, and on
# 2026-10-02 for v5):
#   * ONE derivation: node_modules is installed INSIDE the tree by importNpmLock's npmConfigHook. A separate
#     node_modules derivation copied in ships TWICE — autoPatchelf's run paths point back into the original
#     store path (sharp's .node) and nix follows the reference.
#   * The npm closure comes from package.json + package-lock.json VENDORED beside this file — the lockfile's
#     own integrity hashes fetch each package, so there is no npmDepsHash to recompute on a move — and cmp'd
#     against the source's in postPatch: a rev moved without the pair fails HERE, and the gate never imports
#     from a derivation.
#   * npm under the sandbox cannot tell which libc runs and installs BOTH the glibc and the musl variants of
#     the native packages; the musl ones never load and autoPatchelf refuses them, so they go before fixup.
#   * npm's hidden node_modules/.package-lock.json names every tarball by its store path — with it, every
#     tarball ships in the image, the musl ones included. Removed.
#   * sharp's prebuilt libvips is left as shipped: patchelf's rewrite corrupts sharp 0.35.4's bundled
#     libvips-cpp.so.8.18.6, and the tree then dies with a segfault at `import('sharp')` — so node_modules/@img
#     is not patched (its files load under the store's node, and carry their own $ORIGIN run paths) and
#     autoPatchelf runs on everything else. checks.quartz-fixture builds a site with this tree, which imports
#     sharp, on every rebuild.
#   * Runtime node is nodejs-slim_22; full node is a build input only — its npm drags python in through a
#     single patched shebang, which is why slim node comes FIRST in nativeBuildInputs (patchShebangs resolves
#     `node` through PATH) and disallowedReferences is the tooth.
#   * git, git-lfs and /etc/gitconfig's `[filter "lfs"]` block ([[publish-lfs-pointers]], 2026-09-24): the jobs
#     check out with GIT_LFS_SKIP_SMUDGE=1 (an unguarded checkout smudges every historical recording) and pull
#     vault/'s own LFS files through origin, the runner's job-token URL; without the block the pull fetches
#     nothing and exits 0 ([[dnd-worker-lfs-filter]]). `lfs-pointer-guard` is the failure signal: the publish
#     runs it on the built site before the rsync, so a pointer that survives any route fails the job and the
#     served site stays as it was. checks.quartz-fixture asserts the gitconfig against git-lfs and fires the
#     guard's every answer.
#   * root: the publish job writes the root-owned /var/lib/sites mount. No Entrypoint (the runner supplies the
#     command), no Healthcheck (nothing listens).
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
  quartzRev = "842a293ab1e409bd4abbfb1a616cd2acf8e9a481";
  quartzHash = "sha256-bo46P7SDI4XAS6v4exQ38/QANT0t9gCxybEVdBIFnas="; # lockstep: quartzRev, with the vendored package.json and package-lock.json — Quartz moves by hand (ADR-0075, 2026-11-21; README, "Versions")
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
  '';

  # root only: the job runs as root and nothing else resolves a uid here. /etc/gitconfig is what
  # `git lfs install --system` writes (header), plus safe.directory — parity with dnd-worker; the
  # job runs as root on the helper-populated /builds, so git has no ownership to doubt today.
  etc = pkgs.runCommand "quartz-etc" { } ''
    mkdir -p $out/etc
    printf 'root:x:0:0:root:/root:/bin/bash\n' > $out/etc/passwd
    printf 'root:x:0:\n' > $out/etc/group
    printf '[safe]\n\tdirectory = *\n[filter "lfs"]\n\tclean = git-lfs clean -- %%f\n\tsmudge = git-lfs smudge -- %%f\n\tprocess = git-lfs filter-process\n\trequired = true\n' > $out/etc/gitconfig
  '';

  # lfs-pointer-guard <dir>: exit 0 = no file under <dir> is a Git LFS pointer; 1 = some are
  # (named); 2 = could not look (not a directory, empty, or grep failed) — never read as clean.
  lfsPointerGuard = pkgs.writeShellApplication {
    name = "lfs-pointer-guard";
    runtimeInputs = [ pkgs.findutils pkgs.gnugrep pkgs.coreutils ];
    text = ''
      dir=''${1:?usage: lfs-pointer-guard <dir>}
      if [ ! -d "$dir" ] || [ -z "$(find "$dir" -type f -print -quit)" ]; then
        echo "lfs-pointer-guard: $dir is missing or empty — nothing read" >&2
        exit 2
      fi
      rc=0
      hits=$(grep -rlxF 'version https://git-lfs.github.com/spec/v1' "$dir") || rc=$?
      case $rc in
        0) echo "lfs-pointer-guard: $(printf '%s\n' "$hits" | wc -l) Git LFS pointer(s) under $dir, e.g.:" >&2
           printf '%s\n' "$hits" | sed -n 1,5p >&2
           exit 1 ;;
        1) echo "lfs-pointer-guard: no Git LFS pointer among $(find "$dir" -type f | wc -l) files under $dir" ;;
        *) echo "lfs-pointer-guard: grep failed (exit $rc) under $dir — nothing read" >&2
           exit 2 ;;
      esac
    '';
  };

  # NO ANALYTICS ([[meetings-site-analytics]], 2026-10-02): Quartz's stock settings switch Plausible on, and the
  # meetings site — the one repo with no settings of its own — made every reader's browser load plausible.io's
  # script. No published site loads analytics, and two tools are how: `quartz-no-analytics` switches the setting
  # off in the settings, in the settings and not in Quartz's code (Daniel, 2026-10-02: "lets do it in settings -
  # v5 proof"), and `analytics-guard` reads the built site.
  #
  # What an analytics loader looks like in a built site. Quartz writes every provider's loader into the site's
  # script files (static/scripts/, read 2026-10-02), and most providers take a host from the settings, so a
  # list of hosts alone would miss them: each provider is named here by its default host AND by a string its
  # loader carries on any host. checks.quartz-fixture builds one site per provider the tree's settings admit,
  # each on a host of its own, and requires this list to catch every one — a provider upstream adds later
  # fails the gate there until it has a line here.
  analyticsMarkers = pkgs.writeText "analytics-markers" ''
    plausible.io
    /js/script.manual.js
    googletagmanager.com
    analytics.umami.is
    data-website-id
    gc.zgo.at
    goatcounter
    posthog
    tinylytics
    withcabin.com
    /hello.js
    clarity.ms
    matomo.php
    _vercel/insights
    rybbit.io
    data-site-id
  '';

  # analytics-guard <dir>: exit 0 = no script file under <dir> carries an analytics loader;
  # 1 = some do (file and marker named); 2 = could not look (not a directory, no script file
  # at all — a Quartz site always has two — or grep failed) — never read as clean. It reads
  # script files only: a note that mentions plausible.io in its text is not a loader.
  analyticsGuard = pkgs.writeShellApplication {
    name = "analytics-guard";
    runtimeInputs = [ pkgs.findutils pkgs.gnugrep pkgs.coreutils pkgs.gnused ];
    text = ''
      dir=''${1:?usage: analytics-guard <dir>}
      if [ ! -d "$dir" ]; then
        echo "analytics-guard: $dir is not a directory — nothing read" >&2
        exit 2
      fi
      rc=0
      n=$(find "$dir" -type f \( -name '*.js' -o -name '*.mjs' \) | wc -l) || rc=$?
      if [ "$rc" != 0 ]; then
        echo "analytics-guard: could not list $dir (exit $rc) — nothing read" >&2
        exit 2
      fi
      if [ "$n" = 0 ]; then
        echo "analytics-guard: no script file under $dir — nothing read" >&2
        exit 2
      fi
      rc=0
      hits=$(grep -rHoF -f ${analyticsMarkers} --include='*.js' --include='*.mjs' -- "$dir") || rc=$?
      case $rc in
        0) echo "analytics-guard: an analytics loader in the built site under $dir (file:marker):" >&2
           printf '%s\n' "$hits" | sort -u | sed -n 1,10p >&2
           exit 1 ;;
        1) echo "analytics-guard: no analytics loader in $n script file(s) under $dir" ;;
        *) echo "analytics-guard: grep failed (exit $rc) under $dir — nothing read" >&2
           exit 2 ;;
      esac
    '';
  };

  # The settings step (settings.mjs), and its analytics switch as a tool of its own, which the publish runs
  # after it (NO ANALYTICS, above).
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
      pkgs.gitMinimal   # whether the repo is a shallow checkout (publish.sh, "Dates by git")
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
    inherit quartz tree bpmnViewer bpmnPlugin fontAwesome leafletPlugin nodejs etc siteLibs
      publish quartzSettings noAnalytics folderRedirects outsideGuard lfsPointerGuard analyticsGuard cdnHosts;
    probe = ./site-probe.mjs;
    caDeclared = builtins.elem pkgs.cacert contents
      && builtins.elem "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt" config.Env;
  };
}
