# app/craig/image.nix — Craig (CraigChat/craig, the Discord voice recorder) as a
# store-built image (ADR-0075; lane 2 per ADR-0080 — the app is vendor server code
# with no nixpkgs path, so the pod takes the lane of its least nix-native member).
# dockerTools.streamLayeredImage: the drv output is a stream script, the tag is
# content-derived (the tag IS the pin), and the pod unit docker-loads it in
# ExecStartPre (modules/service-pod.nix `images`) — no registry, no CI lane, no
# deploy token. Replaces app/craig/Dockerfile (registry-built, retired with this
# file; [[service-shape-migrate-craig]]).
#
# THE MIGRATION was byte-faithful (the ADR-0075 sweep discipline): same upstream
# rev, same Node 18.18.2 — the SAME official dist tarball the Dockerfile fetched,
# upstream install.sh's exact artifact (nixpkgs dropped nodejs_18 at EOL, so the
# binary is patchelf'd against nix's loader instead) — same yarn 1.22.22 (nixpkgs
# carries it exactly), same pm2 5.4.3 (./pm2/yarn.lock, our own lock: the upstream
# lockfile does not cover the supervisor), same two flock patches under the same
# grep guards. What CANNOT stay identical: the audio toolchain moves from apt
# (ubuntu 24.04: ffmpeg 6.1) to nixpkgs (ffmpeg-headless 8.x) — named in the
# migration MR and covered by the real-recording e2e, plus fdkaac becomes a local
# build of nu774's CLI over pkgs.fdk_aac (free at this pin: fraunhofer-fdk).
#
# SINCE SESSION 33 THE VERSION MOVES: the two source pins below (this tree, and the
# fdkaac helper) each declare a tracked ref, and the press resolves them on every
# run — rev + hash together, plus the yarn offline cache's hash for this one
# ([[craig-upstream-on-press]]). Node, yarn, pm2 and the prisma engines stay LOCKSTEP
# with the rev by upstream's own install.config / yarn.lock, and their lines say so.
#
# Upstream now publishes ghcr.io/craigchat/craig (first pushed 2026-06-07, AFTER
# this estate's Dockerfile was written). Deliberately NOT taken, and the reason grew
# since: those images are built off `master`, which became **v3** on 2026-08-30 — a
# different build system and a different container contract, with our NFS flock
# patches having no target left in it. That hop is a migration with its own session
# ([[craig-v3-hop]]); the press reports the drift at every run.
{ pkgs }:

let
  lib = pkgs.lib;

  # ---- the source pin's contract (the press's git-rev shape, session 33 —
  # [[craig-upstream-on-press]]). The press resolves `trackedRef`, prefetches the tree and
  # rewrites the three lines below it — the rev, the tree's hash, and the yarn offline
  # cache's hash, which is computed from the yarn.lock INSIDE that tree (they are one move:
  # craig's lock changed +107 −1 across its 3-commit v2 hop).
  #
  # `branch:v2` is not a fallback — it is the only kind of target this upstream has.
  # Measured 2026-09-04: CraigChat/craig publishes **no version at all** — 0 releases
  # (`releases/latest` → 404), 0 tags ever, `package.json` version absent here and `0.0.0`
  # on master, no OCI labels on `ghcr.io/craigchat/craig` (its identity is a build-arg
  # `CRAIG_VERSION=<sha>`), images tagged by BRANCH NAME, and the `:latest` its own
  # docker-compose.yml tells self-hosters to run has never been pushed (404).
  #
  # `successorRef` is REPORTED in every receipt and never taken: `master` became **v3** on
  # 2026-08-30 (`feat!: v3` #328 — 650 files, yarn → pnpm+turbo, `cook.sh` and
  # `apps/download` GONE, which are both flock-patch targets below), so the hop is a service
  # migration with its own session ([[craig-v3-hop]]), not an update. Upstream froze the v2
  # branch when it merged v3; this pin therefore reaches its head and stays there.
  craigSource = {
    trackedSource = "github:CraigChat/craig";
    trackedRef = "branch:v2";
    successorRef = "branch:master";
    revAttr = "craigRev";
    hashAttr = "craigHash";
    yarnHashAttr = "craigYarnHash";
    submodules = "true";
  };
  craigRev = "1bad4848990914f2c6a132900191559a352c25c8";
  craigHash = "sha256-H/uT9GGWpHw8uzgPWP3BnShJDAVPgMkJ/AQ9ezwbLrI=";
  craigYarnHash = "sha256-VwyfjVV635wMRlT8EZOngPZEljdPbltaqzUzgz+Fz1M=";
  craigSrc = pkgs.fetchFromGitHub {
    owner = "CraigChat";
    repo = "craig";
    rev = craigRev;
    fetchSubmodules = true; # locale/ — the bot's i18n tree, read at runtime; `submodules`
    hash = craigHash;       # above keeps the press's prefetch on the same flag
  };

  # ---- Node 18.18.2: upstream's toolchain pin, moved only when the SHA moves
  # (update-mechanism.md §5). Official dist tarball = the Dockerfile's exact
  # artifact; autoPatchelf rebinds it to nix's glibc so gyp-built native modules
  # (compiled below against the same glibc) load coherently.
  node = pkgs.stdenv.mkDerivation {
    pname = "nodejs-craig";
    version = "18.18.2";
    src = pkgs.fetchurl {
      url = "https://nodejs.org/dist/v18.18.2/node-v18.18.2-linux-x64.tar.xz";
      hash = "sha256-dauiWudpmTCfxsWY7+Vs5T+/wiE4GkSoQIZCdiZKuKw="; # lockstep: craigRev (install.config.example NODE_VERSION)
    };
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.stdenv.cc.cc.lib ]; # libstdc++
    installPhase = ''
      runHook preInstall
      mkdir -p $out
      cp -a bin include lib share $out/
      runHook postInstall
    '';
    # npm/npx ship `#!/usr/bin/env node` — absent in the build sandbox where the
    # craig tree builds, so point them at this very Node (the image also gets a
    # /usr/bin/env symlink for everything patchShebangs never saw).
    postFixup = ''
      PATH=$out/bin:$PATH patchShebangs $out/bin $out/lib/node_modules/npm/bin
    '';
    dontStrip = true;
  };

  # yarn 1.22.22 — nixpkgs' version equals upstream's packageManager pin exactly
  # (measured at this flake.lock); rewired onto the Node above so runtime `yarn
  # run sync` (the entrypoint's slash-command registration) runs on 18.18.2.
  yarn = pkgs.yarn.override { nodejs = node; };

  # ---- prisma engines, pinned to the CLIENT's engine commit — @prisma/engines-version
  # 5.12.0-21.<commit> in upstream's yarn.lock. nixpkgs' prisma-engines (7.x at this
  # pin) can never match a 5.12 client; the official per-commit binaries are the
  # upstream-faithful artifact (debian-openssl-3.0.x flavor, patchelf'd like Node).
  # @prisma/engines' postinstall download never runs (yarnConfigHook installs
  # --ignore-scripts); these env-pinned paths replace it at build AND at runtime.
  prismaEnginesCommit = "473ed3124229e22d881cb7addf559799debae1ab";
  prismaQueryEngine = pkgs.stdenv.mkDerivation {
    pname = "prisma-query-engine-craig";
    version = "5.12.0-21";
    src = pkgs.fetchurl {
      url = "https://binaries.prisma.sh/all_commits/${prismaEnginesCommit}/debian-openssl-3.0.x/libquery_engine.so.node.gz";
      hash = "sha256-x+guqB3A1nWzc9Deao7SG99sFlJTT1k94FcRlIgWGYU="; # lockstep: craigRev (yarn.lock @prisma/engines-version)
    };
    dontUnpack = true;
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.openssl pkgs.stdenv.cc.cc.lib ];
    installPhase = ''
      runHook preInstall
      install -d $out/lib
      ${pkgs.gzip}/bin/gunzip -c $src > $out/lib/libquery_engine.so.node
      chmod 755 $out/lib/libquery_engine.so.node
      runHook postInstall
    '';
  };
  prismaSchemaEngine = pkgs.stdenv.mkDerivation {
    pname = "prisma-schema-engine-craig";
    version = "5.12.0-21";
    src = pkgs.fetchurl {
      url = "https://binaries.prisma.sh/all_commits/${prismaEnginesCommit}/debian-openssl-3.0.x/schema-engine.gz";
      hash = "sha256-gLoV0393fhJY39FoF2bycKSC/76SUTB9pLM/zHXx548="; # lockstep: craigRev (yarn.lock @prisma/engines-version)
    };
    dontUnpack = true;
    nativeBuildInputs = [ pkgs.autoPatchelfHook ];
    buildInputs = [ pkgs.openssl pkgs.stdenv.cc.cc.lib ];
    installPhase = ''
      runHook preInstall
      install -d $out/bin
      ${pkgs.gzip}/bin/gunzip -c $src > $out/bin/schema-engine
      chmod 755 $out/bin/schema-engine
      runHook postInstall
    '';
  };

  # ---- pm2 5.4.3 (upstream install.config lockstep, §5) from our own lock pair
  # (./pm2/) — pure JS, no gyp. patchShebangs (in yarnConfigHook) points its bin
  # scripts at the Node above.
  pm2 = pkgs.stdenv.mkDerivation {
    pname = "craig-pm2";
    version = "5.4.3";
    src = ./pm2;
    yarnOfflineCache = pkgs.fetchYarnDeps {
      yarnLock = ./pm2/yarn.lock;
      hash = "sha256-89D4BvQSMy4iaEkKqBbsUlxBatIkc4YcuEDmjh9asCs="; # lockstep: ./pm2/yarn.lock (the estate's own lock, not upstream's)
    };
    nativeBuildInputs = [ pkgs.yarnConfigHook pkgs.fixup-yarn-lock node yarn ];
    installPhase = ''
      runHook preInstall
      mkdir -p $out/lib $out/bin
      cp -r node_modules $out/lib/node_modules
      for b in pm2 pm2-runtime pm2-dev; do
        ln -s $out/lib/node_modules/pm2/bin/$b $out/bin/$b
      done
      runHook postInstall
    '';
  };

  # ---- fdkaac: nu774's CLI over pkgs.fdk_aac — cook.sh's AAC encoder. Not in
  # nixpkgs at this pin (only the library is); ~the smallest derivation that
  # keeps the download page's AAC option working.
  # Its own source pin, and the other route: nu774 publishes TAGS and no releases at all
  # (measured 2026-09-04 — `master` is byte-identical to `v1.0.9`, 0 ahead), so the press
  # picks the highest tag matching the shape IN FULL, exactly as a version-tag recipe does.
  fdkaacSource = {
    trackedSource = "github:nu774/fdkaac";
    trackedRef = "tags:v*.*.*";
    versionAttr = "fdkaacVersion";
    hashAttr = "fdkaacHash";
  };
  fdkaacVersion = "1.0.9";
  fdkaacHash = "sha256-JEgjiY0i/c7MWEpc61BUmQsoV3FtvGMjMkRdbMkIpfo=";
  fdkaac = pkgs.stdenv.mkDerivation {
    pname = "fdkaac";
    version = fdkaacVersion;
    src = pkgs.fetchFromGitHub {
      owner = "nu774";
      repo = "fdkaac";
      rev = "v${fdkaacVersion}";
      hash = fdkaacHash;
    };
    nativeBuildInputs = [ pkgs.autoreconfHook pkgs.pkg-config ];
    buildInputs = [ pkgs.fdk_aac ];
  };

  # ---- the built /app tree: everything the Dockerfile's two stages produced,
  # as one sandboxed derivation. Network-touching steps are FODs (src, the yarn
  # offline cache, the engines above); the build itself is offline.
  craigTree = pkgs.stdenv.mkDerivation {
    pname = "craig-tree";
    version = builtins.substring 0 8 craigRev;
    src = craigSrc;

    yarnOfflineCache = pkgs.fetchYarnDeps {
      yarnLock = "${craigSrc}/yarn.lock";
      hash = craigYarnHash; # declared as `yarnHashAttr` above — moves with the rev
    };

    nativeBuildInputs = [
      pkgs.yarnConfigHook # offline install (--ignore-scripts) + patchShebangs
      pkgs.fixup-yarn-lock
      node
      yarn
      # node-gyp (@discordjs/opus): node 18's bundled gyp still imports distutils,
      # gone from python 3.12+ — setuptools' shim restores the module.
      (pkgs.python3.withPackages (ps: [ ps.setuptools ]))
      pkgs.pkg-config
      pkgs.patchelf # shrink-rpath below
      pkgs.inkscape # cook SVG->PNG rasters (buildCook.sh)
      # buildCook.sh wraps inkscape in dbus-run-session (a GUI-era need);
      # inkscape 1.4 exports headless with no bus (verified on these SVGs) —
      # the shim keeps upstream's script untouched where a real daemon cannot
      # start in the sandbox (no machine-id).
      (pkgs.writeShellScriptBin "dbus-run-session" ''exec "$@"'')
    ];

    # Substrate-only patch (NOT a redesign), carried from the Dockerfile verbatim:
    # the rec dir lives on NFS, where an exclusive flock() on a READ-ONLY fd
    # returns EBADF — so the cook-ready probe in the download API (getReady) and
    # the identical idiom in cook.sh itself would reject every cook ("already
    # being processed") / produce 0-byte cooks. Open both probe fds read-write
    # (9< -> 9<>); a no-op on local disk. The greps FAIL the build if upstream
    # ever changes the idiom (forces re-review, never a silent no-op).
    postPatch = ''
      grep -q 'exec 9< "' apps/download/api/src/util/cook.ts
      sed -i 's/exec 9< "/exec 9<> "/' apps/download/api/src/util/cook.ts
      grep -q 'exec 9<> "' apps/download/api/src/util/cook.ts
      grep -q 'exec 9< "' cook.sh
      sed -i 's/exec 9< "/exec 9<> "/' cook.sh
      grep -q 'exec 9<> "' cook.sh
    '';

    # The hook's own yarn (and its node) may sit earlier on PATH; every yarn/node
    # this build runs must be the 18.18.2 pair above.
    preConfigure = ''
      export PATH="${yarn}/bin:${node}/bin:$PATH"
    '';

    buildPhase = ''
      runHook preBuild

      # yarnConfigHook patches only the ROOT node_modules; yarn nests
      # conflicting versions under each workspace (three typescripts in this
      # lock), and their bins keep `#!/usr/bin/env node` — ENOENT in the
      # sandbox, which sh reports as the misleading "tsc: not found".
      patchShebangs apps/*/node_modules

      # @discordjs/opus: its install script is node-pre-gyp with a prebuilt-
      # download first — forced to the gyp build (no network; NAPI v3, headers
      # from the Node above). sodium-native needs nothing: its npm tarball
      # bundles the linux-x64 prebuild.
      (
        cd node_modules/@discordjs/opus
        export npm_config_nodedir=${node}
        export npm_config_build_from_source=true
        npm run install
      )

      # prisma client generation against the env-pinned engines (never a download).
      export PRISMA_QUERY_ENGINE_LIBRARY=${prismaQueryEngine}/lib/libquery_engine.so.node
      export PRISMA_SCHEMA_ENGINE_BINARY=${prismaSchemaEngine}/bin/schema-engine
      export PRISMA_HIDE_UPDATE_MESSAGE=1
      export CHECKPOINT_DISABLE=1
      yarn --offline prisma:generate

      # Everything below is config-independent — with ONE asterisk: `next build`'s
      # page-data collection EXECUTES the dashboard's module graph, whose
      # validateEnv (utils/config.ts) throws if the env keys are absent. Both pages
      # are getServerSideProps (nothing is baked); at `next start` the config
      # re-initializes from the runtime .env the entrypoint renders — so the build
      # gets THROWAWAY values, deleted right after. bot/tasks (tsc) and download
      # (rollup) only compile, no execution — no env needed.
      printf '%s\n' \
        'CLIENT_ID=build-dummy' 'CLIENT_SECRET=build-dummy' \
        'PATREON_CLIENT_ID=build-dummy' 'PATREON_CLIENT_SECRET=build-dummy' \
        'PATRON_TIER_MAP={"00001":2,"0002":3}' 'PATREON_WEBHOOK_SECRET=build-dummy' \
        'GOOGLE_CLIENT_ID=build-dummy' 'GOOGLE_CLIENT_SECRET=build-dummy' \
        'MICROSOFT_CLIENT_ID=build-dummy' 'MICROSOFT_CLIENT_SECRET=build-dummy' \
        'DROPBOX_CLIENT_ID=build-dummy' 'DROPBOX_CLIENT_SECRET=build-dummy' \
        'APP_URI=http://localhost:3000' 'JWT_SECRET=build-dummy' \
        > apps/dashboard/.env
      export NEXT_TELEMETRY_DISABLED=1
      yarn --offline run build
      rm apps/dashboard/.env

      # node-config: ship upstream's _default.js as the live default.js (the
      # Dockerfile's cp; deploy values land in config/local.js at boot).
      cp apps/bot/config/_default.js apps/bot/config/default.js
      cp apps/tasks/config/_default.js apps/tasks/config/default.js

      # cook helpers: LOCAL gcc build of cook/*.c + inkscape SVG->PNG rasters.
      # Deliberately NOT scripts/downloadCookBuilds.sh (fetches prebuilt binaries
      # from an external blob host — non-deterministic, unauditable).
      bash scripts/buildCook.sh
      mkdir -p rec

      # nix's ld wrapper bakes `-rpath $out/lib` into every link; the dir never
      # exists, and the SELF-reference would ship the whole tree in the image a
      # SECOND time (the copied layer is reference-scanned — measured: 7 cook
      # binaries + opus.node each carried it). shrink-rpath keeps only entries
      # DT_NEEDED resolves through (glibc's stays). The opus build-tmp residue
      # goes entirely — it also symlinks the build python into the image.
      for c in cook/*.c; do patchelf --shrink-rpath "''${c%.c}"; done
      rm -rf node_modules/@discordjs/opus/build-tmp-napi-v3
      patchelf --shrink-rpath node_modules/@discordjs/opus/prebuild/*/opus.node

      # Foreign-platform swc/esbuild blobs: yarnConfigHook installs with
      # --ignore-platform, which unpacks every @next/swc-* variant the lock
      # names. Today's yarn install (no such flag) skips them; prune to parity —
      # next resolves the platform triple at require time.
      rm -rf node_modules/@next/swc-android-* node_modules/@next/swc-darwin-* \
             node_modules/@next/swc-win32-* node_modules/@next/swc-linux-arm* \
             node_modules/@next/swc-linux-x64-musl

      runHook postBuild
    '';

    installPhase = ''
      runHook preInstall
      mkdir -p $out/app
      cp -a . $out/app/
      install -Dm755 ${./entrypoint.sh} $out/entrypoint.sh
      install -Dm644 ${./ecosystem.docker.config.js} $out/app/ecosystem.docker.config.js
      runHook postInstall
    '';

    # Keep the tree byte-faithful to what the build produced: no stripping a
    # ~1 GB node_modules, and no shebang rewrite of upstream's cook scripts —
    # the image provides /bin/sh and /bin/bash (node_modules/.bin was already
    # pointed at the Node above by yarnConfigHook's patchShebangs, which is
    # wanted).
    dontFixup = true;
  };

in
pkgs.dockerTools.streamLayeredImage {
  name = "craig";
  # tag: omitted on purpose — content-derived (ADR-0075). Renders CRAIG_IMAGE for compose.

  # The two contracts above are read by the press (and the declared-pin lint) out of this
  # file's text, never by nix — passthru carries them so a rename cannot orphan one silently.
  passthru = { sources = [ craigSource fdkaacSource ]; };

  contents = [
    node # node + npm (the pm2 dashboard entry is `npm start`)
    yarn # entrypoint: `yarn run sync` (slash-command registration)
    pm2 # pm2-runtime is PID 1 (the entrypoint's exec)
    pkgs.bashInteractive # entrypoint #!/bin/bash; docker exec shell
    pkgs.dash # /bin/sh for cook.sh + helpers (ubuntu's sh is dash)
    pkgs.coreutils # timeout/nice/mktemp/realpath/… (cook scripts)
    pkgs.util-linux # ionice (cook.sh)
    pkgs.findutils
    pkgs.gnused
    pkgs.gnugrep
    # cook.sh's runtime toolchain (the bee1-proven set; 'at' is deliberately
    # absent there and here — cook.sh's `| at 'now + 2 hours'` tmp-sweep degrades
    # to its own end-of-run rm, proven on bee1) + curl for the healthcheck.
    pkgs.ffmpeg-headless
    pkgs.flac
    pkgs.vorbis-tools # oggenc
    pkgs.opus-tools # opusenc
    fdkaac
    pkgs.lame
    pkgs.zip
    pkgs.unzip
    pkgs.curl
    pkgs.cacert
    pkgs.dockerTools.fakeNss # /etc/passwd root entry (getpwuid callers)
  ];

  # The app tree is a REAL, WRITABLE copy — the entrypoint renders five .env
  # files and two config/local.js overlays INTO it at boot, which a store
  # symlink (read-only) can never take. Runtime store references inside the
  # copy (node_modules/.bin shebangs -> Node, the prisma engines) resolve to
  # packages this image carries via `contents`/config Env.
  extraCommands = ''
    cp -a ${craigTree}/app app
    chmod -R u+w app
    cp -a ${craigTree}/entrypoint.sh entrypoint.sh
    mkdir -p tmp root usr/bin
    chmod 1777 tmp
    chmod 700 root
    # cook.sh and five cook/ helpers hardcode /usr/bin/timeout (ubuntu heritage);
    # node_modules shebangs upstream didn't route through patchShebangs expect
    # /usr/bin/env.
    ln -s /bin/env usr/bin/env
    ln -s /bin/timeout usr/bin/timeout
  '';

  config = {
    Entrypoint = [ "/entrypoint.sh" ];
    WorkingDir = "/app";
    Env = [
      "PATH=/bin:/usr/bin"
      "NODE_ENV=production"
      "TZ=UTC"
      "LANG=C.UTF-8"
      "HOME=/root" # pm2's runtime state ($HOME/.pm2)
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      # The client and the CLI resolve engines from env FIRST — platform
      # detection (built for debian) never runs against this image.
      "PRISMA_QUERY_ENGINE_LIBRARY=${prismaQueryEngine}/lib/libquery_engine.so.node"
      "PRISMA_SCHEMA_ENGINE_BINARY=${prismaSchemaEngine}/bin/schema-engine"
      "PRISMA_HIDE_UPDATE_MESSAGE=1"
      "CHECKPOINT_DISABLE=1"
    ];
    # dashboard :3000 + download API :5029 — pod-internal only; the pod's nginx
    # terminates :443 (ADR-0012) and is the sole mesh-facing surface.
    ExposedPorts = {
      "3000/tcp" = { };
      "5029/tcp" = { };
    };
    # /health is the download app (Fastify). The bot has no HTTP surface — its
    # Discord presence is verified manually after every deploy (the loop is blind
    # to post-start app health; see app/craig/README.md). Durations in ns.
    Healthcheck = {
      Test = [ "CMD-SHELL" "curl -fsS http://127.0.0.1:5029/health || exit 1" ];
      Interval = 30000000000;
      Timeout = 5000000000;
      StartPeriod = 120000000000;
      Retries = 3;
    };
  };
}
