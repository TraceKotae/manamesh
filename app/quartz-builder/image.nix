# app/quartz-builder/image.nix — the Quartz publish image as a nix build
# ([[ci-image-quartz-builder]], ADR-0075's 2026-09-02 amendment): the estate's second CI image
# on the loader mold. app/dnd-worker/image.nix is the first; hosts/msa2/ci-images.nix docker-loads
# both onto msa2's daemon at every converge under a FIXED tag, and the publish jobs of
# ci/recording-{publish,pipeline,meetings}.yml name it as `image: { name: quartz-builder:ci,
# pull_policy: never }`. It replaced two things at once on 2026-09-03: the in-job
# `git clone -b v4.5.2` + `npm ci` every publish ran against GitHub and npmjs (a mutable tag name,
# 17 s of a 22 s job, measured), and the parked Quartz v5 image the registry had built for a July
# cutover that was reverted the same day (v5 breaks subpath serving) and nothing consumed.
#
# What it holds: Quartz's source tree at ONE pinned commit with node_modules installed inside it,
# at /opt/quartz, and slim node 22. A publish job copies the tree — `cp -aL`, DEREFERENCING: the
# image's /opt/quartz is a symlink farm into the store and Quartz writes its transpile cache
# (quartz/.quartz-cache/) beside its own real files — overlays the content repo's quartz.config.ts
# / quartz.layout.ts / quartz-plugins/ exactly as before, and runs `node quartz/bootstrap-cli.mjs
# build` (upstream's own `quartz` script; slim node has no npx). No npm.
#
# GIT + GIT-LFS ([[publish-lfs-pointers]], 2026-09-24): the jobs check out with
# GIT_LFS_SKIP_SMUDGE=1 (an unguarded checkout smudges every historical recording), so every
# LFS-tracked image and PDF under vault/ reached the sites as pointer text until the jobs learned
# `git lfs pull --include="vault/**"` — which needs git, git-lfs and the `[filter "lfs"]` block in
# /etc/gitconfig, on app/dnd-worker/image.nix's mold (without the block the pull fetches nothing
# and exits 0 — [[dnd-worker-lfs-filter]]). The pull reads through origin, the runner's job-token
# URL. `lfs-pointer-guard` is the failure signal: the jobs run it on public/ before rsync, so a
# pointer that survives any route fails the job and the served site stays untouched;
# checks.quartz-builder-fixture fires it both ways and asserts the gitconfig against git-lfs.
# ⚠ "no network" holds for the five repos that ship their own config; meeting-minutes builds on
# the STOCK config, whose CustomOgImages emitter fetches two Google fonts at build time
# (quartz/util/og.tsx, cached only within the job). That ONE fetch is why the CA bundle is here:
# the first landing shipped without it and meeting-minutes' publish died in `fetchTtf` with
# `fetch failed` (2026-09-03 21:51Z, measured — the job failed before rsync, the served site
# untouched); nixpkgs' node uses OpenSSL's default store, so SSL_CERT_FILE names the bundle.
#
# THE VERSION RULE (Daniel, 2026-09-03; upstream verified the same day — the task's Log):
#   * "latest" in Quartz's own practice is the head of the major's BRANCH: `npx quartz update` is
#     a branch pull, tags are rare snapshots (v4.5.2 sits 46 commits behind the v4 head) and no
#     README or doc names a stable version. So `quartzSource` below is the declaration and the
#     press moves `quartzRev` + `quartzHash` (+ the vendored pair) to that branch's head — the
#     git-rev walker class, LIVE since session 33 ([[craig-upstream-on-press]]). The cutover
#     pinned the v4.5.2 tag's commit for byte-parity with the job it replaced, and the first
#     press after session 33 takes the 46 commits between it and the v4 head.
#   * A MAJOR is a hold with a re-checked reason, never an autonomous hop: checks.quartz-builder-
#     fixture must pass on the new major AND the six content repos must speak its config dialect.
#     v5 is that hold today — its explorer and search fetch an absolute /static/contentIndex.json
#     (404 under subpath serving; the 2026-07-16 revert), its config is YAML with a plugin
#     lockfile, and every content repo is v4-shaped. The flip is a session, like a postgres major.
#
# THE BUILD, and why each line (measured 2026-09-03 across five scratch iterations):
#   * ONE derivation: node_modules is installed INSIDE the tree by importNpmLock's npmConfigHook.
#     A separate node_modules derivation copied in ships TWICE — autoPatchelf's rpaths point back
#     into the original store path (sharp's .node) and nix follows the reference.
#   * The npm closure comes from package.json + package-lock.json VENDORED beside this file — the
#     lockfile's own integrity hashes fetch each package, no npmDepsHash to recompute on a move —
#     and cmp'd against the source's in postPatch: a rev bump without a lockfile refresh fails
#     HERE, and the gate never imports from a derivation. (Every tarball in the lockfile is
#     fetched, all platforms — 553 fixed-output fetches on a cold gate, cached after.)
#   * npm under the sandbox cannot tell which libc runs and installs BOTH the glibc and the musl
#     variants of the six native packages; the musl ones never load and autoPatchelf refuses
#     them, so they go before fixup. esbuild's binary is static; dart-sass, libvips, typst,
#     lightningcss and simple-git are patched to the store's glibc and gcc-lib.
#   * npm's hidden node_modules/.package-lock.json names every tarball by its store path — with
#     it, all 580 tarballs ship in the image (musl ones included). Removed.
#   * Runtime node is nodejs-slim_22 (upstream's .node-version is 22 on every branch; it moves
#     with the package set). Full node is a build input only — its npm drags python (200 MiB) in
#     through a single patched shebang, which is why slim node comes FIRST in nativeBuildInputs
#     (patchShebangs resolves `node` through PATH) and disallowedReferences is the tooth.
#   * root: the publish job writes the root-owned /var/lib/sites mount (the Dockerfile's reason,
#     kept). No Entrypoint (the runner supplies the command), no Healthcheck (nothing listens).
#   * cacert + SSL_CERT_FILE: for the stock config's font fetch (above) — the vendor node image
#     carried Debian's CA store, so this is parity, not a new reach.
#   At the cutover: 632 MiB as a tar, 62 layers, closure 558 MiB; the tree 335 MiB (node_modules
#   348 MiB on disk — pixi.js 69, mathjax-full 39, typst 37); a two-page fixture builds in 1.3 s.
{ pkgs }:

let
  # The source pin's contract, git-rev shape — live since session 33
  # ([[craig-upstream-on-press]]): the press resolves `trackedRef`, prefetches the tree and
  # rewrites `quartzRev` + `quartzHash` + `quartzVersion`, and refreshes the two vendored
  # `coupledFiles` FROM that tree in the same write (the postPatch below fails the build when
  # they differ from the rev's, so the trio moves together or not at all).
  #
  # `branch:v4` is the version rule above, in machine-readable form: upstream's own upgrade
  # path is a branch pull, so the branch head IS "latest" and tags are rare snapshots — the
  # pin has been 46 commits behind the head since 2026-04-20 while looking current.
  # `quartzVersion` therefore takes nixpkgs' own shape for a branch-tracked package,
  # `<base>-unstable-<commit date>`; it is a label, and nothing keys on it.
  #
  # `successorRef` is REPORTED in every receipt and never taken: v5 is the recorded hold —
  # its explorer and search fetch an absolute /static/contentIndex.json (404 under subpath
  # serving, the 2026-07-16 revert), its config is YAML with a plugin lockfile, and all six
  # content repos are v4-shaped. The flip is a session, like a postgres major.
  quartzSource = {
    trackedSource = "github:jackyzha0/quartz";
    trackedRef = "branch:v4";
    successorRef = "branch:v5";
    revAttr = "quartzRev";
    hashAttr = "quartzHash";
    versionAttr = "quartzVersion";
    coupledFiles = "package.json package-lock.json";
  };
  quartzRev = "d25a6eabf96751ffca56f8a8139272def7a65041";
  quartzHash = "sha256-eYSMjvo4pduIYQwY9lPBj19yzPJmE0j2xh7x/IHBm94=";
  quartzVersion = "4.5.2-unstable-2026-04-20";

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
    passthru = { source = quartzSource; rev = quartzRev; };

    npmDeps = pkgs.importNpmLock { npmRoot = ./.; };   # the vendored pair — never the derivation

    nativeBuildInputs = [ nodejs nodejsFull pkgs.importNpmLock.npmConfigHook pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ];

    postPatch = ''
      if ! cmp -s ${./package.json} package.json || ! cmp -s ${./package-lock.json} package-lock.json; then
        echo "app/quartz-builder: the vendored package.json / package-lock.json differ from ${quartzRev}'s — refresh them with the rev (the press does it in the same write)" >&2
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

    disallowedReferences = [ nodejsFull pkgs.python3 ];
  };

  # root only: the job runs as root and nothing else resolves a uid here. /etc/gitconfig is what
  # `git lfs install --system` writes (header), plus safe.directory — parity with dnd-worker; the
  # job runs as root on the helper-populated /builds, so git has no ownership to doubt today.
  etc = pkgs.runCommand "quartz-builder-etc" { } ''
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

  # NO ANALYTICS ([[meetings-site-analytics]], 2026-10-02): Quartz's stock settings switch
  # Plausible on, and the meetings site — the one repo with no settings of its own — made every
  # reader's browser load plausible.io's script. No published site loads analytics, and the two
  # tools below are how: one switches the setting off in the settings, one reads the built site.
  #
  # quartz-no-analytics <quartz tree>: appends ONE line to the tree's quartz.config.ts that sets
  # `analytics` to null after whatever the file said, so a repo's own value never reaches the
  # build. In the settings and not in Quartz's code (Daniel, 2026-10-02: "lets do it in settings
  # - v5 proof"): v5's settings are YAML, the image that bakes v5 ships this NAME for its own
  # dialect, and the publish jobs' line stays as it is. exit 0 = switched off; 2 = could not —
  # no settings file, or one that does not end in the single `export default config` every v4
  # config has (the stock one and all six repos', read 2026-10-02) — and then nothing is written.
  noAnalytics = pkgs.writeShellApplication {
    name = "quartz-no-analytics";
    runtimeInputs = [ pkgs.gnugrep pkgs.coreutils ];
    text = ''
      tree=''${1:?usage: quartz-no-analytics <quartz tree>}
      cfg=$tree/quartz.config.ts
      if [ ! -f "$cfg" ]; then
        echo "quartz-no-analytics: $cfg is missing — nothing switched off" >&2
        exit 2
      fi
      rc=0
      n=$(grep -c -E '^[[:space:]]*export[[:space:]]+default([[:space:]]|$)' "$cfg") || rc=$?
      if [ "$rc" -gt 1 ]; then
        echo "quartz-no-analytics: grep failed (exit $rc) on $cfg — nothing switched off" >&2
        exit 2
      fi
      if [ "$n" != 1 ] || ! grep -q -E '^export default config[[:space:]]*;?[[:space:]]*$' "$cfg"; then
        echo "quartz-no-analytics: $cfg does not end in exactly one 'export default config' ($n 'export default' line(s)) — nothing switched off" >&2
        exit 2
      fi
      printf '\n// quartz-no-analytics (manamesh, app/quartz-builder): no published site loads analytics, whatever the settings above say\nconfig.configuration.analytics = null\n' >> "$cfg"
      echo "quartz-no-analytics: analytics switched off in $cfg"
    '';
  };

  # What an analytics loader looks like in a built site. Quartz writes every provider's loader
  # into the site's script files (quartz/plugins/emitters/componentResources.ts — the chain is
  # byte-identical in the v4 pin and v5's head 97a2d05, read 2026-10-02), and seven of the eleven
  # providers take a host from the settings, so a list of hosts alone would miss them: each
  # provider is named here by its default host AND by a string its loader carries on any host.
  # checks.quartz-builder-fixture builds one site per provider the tree's settings admit, each on
  # a host of its own, and requires this list to catch every one — a provider upstream adds
  # later fails the gate there until it has a line here.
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

  contents = [
    nodejs
    pkgs.bashInteractive   # the runner's job shell
    pkgs.coreutils         # cp/mkdir/case in the publish script
    pkgs.gnused            # the baseUrl / pageTitle overlay
    pkgs.gnugrep
    pkgs.rsync             # public/ -> /var/lib/sites/<site>/<slug>/
    pkgs.cacert            # the stock config's Google-fonts fetch (header) — node reads SSL_CERT_FILE; git/git-lfs over https
    pkgs.gitMinimal        # the vault/ LFS pull (header) — no perl, no docs
    pkgs.git-lfs
    lfsPointerGuard
    noAnalytics
    analyticsGuard
    quartz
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
    # A bare `docker run` prints Quartz's usage; CI always supplies its own command.
    Cmd = [ "node" "quartz/bootstrap-cli.mjs" "--help" ];
  };

in pkgs.dockerTools.streamLayeredImage {
  name = "quartz-builder";
  tag = "ci";   # FIXED on purpose — hosts/msa2/ci-images.nix re-points it at every converge
  inherit contents config;

  # /tmp for the job's copy of the tree and root's home — dockerTools images ship neither.
  fakeRootCommands = ''
    mkdir -p tmp root
    chmod 1777 tmp
  '';

  # checks.quartz-builder-fixture builds with the same tree and node (flake.nix), and asserts
  # the CA declaration below at eval — the sandbox cannot make the fetch, so it checks that the
  # mechanism is DECLARED (the CLAUDE.md rule: assert existence where effect is unobservable).
  passthru = {
    inherit quartz nodejs etc lfsPointerGuard noAnalytics analyticsGuard;
    caDeclared = builtins.elem pkgs.cacert contents
      && builtins.elem "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt" config.Env;
  };
}
