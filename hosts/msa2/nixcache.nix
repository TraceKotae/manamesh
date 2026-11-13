# hosts/msa2/nixcache.nix — the estate nix build + binary cache (ADR-0060), since
# 2026-08-17 the estate's aarch64 build bench too (ADR-0074), and since 2026-11-13 the builder of
# probepi's systems, published in a manifest probepi reads (ADR-0078's amendment of that date).
#
# Two halves (a third file, nixcache-reporter.nix, is what makes their FAILURE visible —
# this unit exits 0 whatever happens, on purpose, so it can never be its own alarm):
#   1. `nixcache-build` — SUMMONED, never polled (ADR-0060 §Revision 2026-08-18): it
#      pre-builds each fleet machine's flake closure on msa2 (16C/32T vs the fleet's
#      weak/thermally-limited silicon; the Surface kernel is ~3 h on nixsurfer and ~20 min
#      here). The `targets` attrset below is the whole registry: ls-remote cheap-gate (the
#      deploy-pull idiom), clean checkout at the exact branch tip — same rev ⇒ same drv
#      hashes ⇒ the consumer's own build becomes pure substitution — then `nix build
#      --out-link` under roots/, which doubles as the GC root (estate-gc's weekly
#      Mon 02:30 run collects superseded paths; ADR-0079).
#      There is NO discovery poll, NO backoff and NO catch-up: after ADR-0073 every rev is
#      produced by the update press or by an attended hand-landing, so there is nothing to
#      discover — `nixcache-summon` (below) is the only entry point, called by the press,
#      by the `manamesh-builders` poke (nixcache-poke.nix), by hand, or by the one aimed
#      weekly clock (nixcache-renovate-summon, below). Failure is honest: a failed
#      summoned run stops the flow that summoned it, and the sticky `.failed` marker
#      keeps the tile red until a later summon succeeds.
#   2. `harmonia` — serves msa2's /nix/store over the mesh with on-the-fly narinfo
#      signing (socket-activated upstream unit, hardened + DynamicUser; the sign key
#      arrives via LoadCredential so the root-owned sops path just works). Whatever msa2
#      has built or substituted IS the cache — no push step, no second copy.
#
# Invariants (ADR-0060 — keep these true):
#   * NEVER a dependency — for every target but probepi: every consumer keeps a complete
#     standalone build path; cache unreachable ⇒ it builds locally exactly as before (5 s
#     connect-timeout fall-through). probepi is the stated exception since 2026-11-13 (ADR-0078's
#     amendment): a Pi 3 cannot evaluate its own config (watchpi docs/runbook.md, "the one
#     rule"), so this builder is the only producer of its systems, as buildpi was before it — a
#     dead builder holds probepi on the system it runs, and its `.failed` marker pages
#     (nixcache-reporter.nix). ADR-0074 §Consequences said it: "the builder is an accelerator
#     until it is used".
#   * NEVER a gate: nixsurfer's Renovate automerge, estate deploys and the laptops' login consent
#     neither wait for nor know about this builder. Best-effort accelerator, full stop.
#   * Fleet-machines-only ACL (srv_acc_nixcache): flake eval copies SOURCE TREES into the
#     store, so harmonia can serve the private repos' contents to anyone who reaches
#     :5000 — never grant friend devices.
#   * One writer/signer: msa2. A second producer is the moment to reconsider attic.
#
# Backup: EXEMPT, deliberately (onboarding §10) — /var/lib/nixcache holds only git
# clones of GitHub repos + rebuildable roots/state; a loss rebuilds itself on the next
# summoned run. Nothing here is a Kopia source.
#
# Resource containment: root `nix build` operates on the local store directly (no
# nix-daemon detour — the deploy-pull precedent), so the compilers land in THIS unit's
# cgroup and the CPUWeight/IOSchedulingClass/MemoryHigh caps below actually bind; pods
# (weight 100) always win contention. Verified at rollout via systemd-cgtop (ADR-0060);
# if a nix change ever routes builds via the daemon, move the caps to nix-daemon.service.
# ⚠ The MEMORY cap does not bound what a build demands — only how hard it is punished for
# exceeding it, and a cgroup with no reclaimable pages left is punished into a standstill
# rather than an error. What bounds the demand is `localBuildCores` (see below, 2026-09-20):
# peak is cores × per-translation-unit, so the cap and the parallelism must be sized
# together or the unit stalls silently at full CPU.
{ config, lib, pkgs, ... }:
let
  cfg = config.manamesh.nixcache;
  root = "/var/lib/nixcache";
  # The estate's bounded wait (modules/deploy-pull/forge-retry.sh), for the builder's reads of a
  # target's repo: below, in buildTarget.
  forgeRetry = import ../../modules/deploy-pull/retry-lib.nix { inherit pkgs; };

  # The build-target registry (the games-control allowlist shape): one entry per fleet
  # machine msa2 pre-builds. Adding one = an entry here + its read-only credential in
  # sops (+ sops.secrets below) — docs/runbook-nixcache.md has the recipe. Two auth
  # shapes: GITHUB-hosted repos (`keyFile`) MUST be ssh over :443 (ssh.github.com) —
  # the router only allows single-port outbound 443/3478 (ADR-0004), port-22 git is
  # unreachable; host keys pinned by THIS file (see programs.ssh.knownHosts below —
  # they used to live in modules/deploy-pull.nix and moved here when the deploy loop
  # left GitHub, ADR-0070). Repos on
  # msa2's OWN GitLab (`tokenUserFile` + `tokenFile`) ride https over the mesh with a
  # read-only project deploy token — the gitlab-mirror.nix credential-helper idiom.
  targets = {
    nixsurfer = {
      repo = "ssh://git@ssh.github.com:443/TraceKotae/nixsurfer.git";
      branch = "main";
      attr = "nixosConfigurations.nixsurfer.config.system.build.toplevel";
      keyFile = config.sops.secrets.nixcache_key_nixsurfer.path;
    };
    # The 2nd proving lane (2026-07-31): nixsurfer = manual-consent machinery, nixci =
    # UNATTENDED (its self-update switches every 15 min off its repo's main). Stock
    # kernel, so its closure is mostly upstream-cached — the wins are instant
    # self-updates + manamesh flake-checks substituting from this warm store.
    # Origin flipped 2026-08-08 (ADR-0070 §4, forge-nixci-repo): the CI box gates every
    # OTHER architecture repo, so msa2 hosts AND gates its config — and this prebuild
    # target follows the origin. Token pair: read_repository, no expiry, minted on
    # manamesh/nixci (app/gitlab/README.md's DB-side table).
    nixci = {
      repo = "https://gitlab.manamesh.org/manamesh/nixci.git";
      branch = "main";
      attr = "nixosConfigurations.nixci.config.system.build.toplevel";
      tokenUserFile = config.sops.secrets.nixcache_token_nixci_user.path;
      tokenFile = config.sops.secrets.nixcache_token_nixci.path;
    };
    # The two aarch64 targets (ADR-0074). msa2 builds these under binfmt
    # (`boot.binfmt.emulatedSystems` in configuration.nix) — not for speed and not for
    # trust, both of which the design round killed, but for the one thing missing: an
    # aarch64 host could previously use ONLY derivations someone else had already built.
    #
    # ⚠ THE ATTR IS THE KERNEL CONFIGFILE, NOT THE TOPLEVEL, AND THAT IS THE WHOLE DESIGN.
    # A toplevel was tried first and failed the same night (2026-08-18): binfmt builds
    # aarch64 derivations NATIVELY, so `doCheck` stays on and every package's test suite
    # runs under qemu — where `zram-generator`'s Rust tests die with "panic in a function
    # that cannot unwind". Both Pis failed on it identically. Disabling those tests per
    # package was tried and withdrawn: the class is unbounded, and each fix makes the Pi's
    # binaries LESS tested than they are today, since the Pi builds and tests them fine
    # natively (Daniel, 2026-08-18).
    #
    # So the Pis keep building their own toplevels — which is what they already do, at a
    # measured 13-16 glue derivations per converge over 30 days of forgepi's journal — and
    # msa2 supplies ONLY what no cache on earth has. Today that is exactly one derivation
    # per Pi: the vendor kernel's `configfile`, which is the estate's stdenv against the
    # vendor's kernel, a combination the vendor's CI never builds (wrong nixpkgs) and Hydra
    # never builds (does not know the vendor kernel exists). Verified 2026-08-18: built
    # emulated on msa2 in one pass, served by harmonia signed, 404 on BOTH public caches.
    #
    # Why this one path is worth a builder at all: [[pi-nixpkgs-decouple]] needs it, and a
    # Pi building it itself must first fetch a whole gcc/rustc/bindgen toolchain (+0.9 GiB,
    # every stdenv move) purely to generate a text file. Fetching the OUTPUT costs a few KB,
    # and the two other uncached paths in that closure — the ASLR sysctl conf (a grep over
    # this file) and raspberrypi-utils (a small C build) — are then cheap for the Pi itself.
    # Nothing here has a test suite, which is why emulation is adequate for it and was not
    # adequate for a toplevel.
    #
    # `substituters` is what keeps emulation cheap, and it is not optional. The Pis run
    # `trustCaches = true`, so their closures are largely nixos-raspberrypi.cachix.org's
    # work — the vendor kernel, its modules, and the jemalloc-16k/Rust chain that the
    # 16K-page overlay re-derives. Without this cache msa2 would build all of that under
    # qemu, which is precisely what ADR-0074 decision 2 does not want. Per-target rather
    # than in `nix.settings`: builds run as root (trusted, so `--option` binds), and this
    # repo declares no substituters anywhere at all.
    #
    # No Pi 5 target is left: forgepi's left with its box ([[forgepi-retired]]) and wallpi's, the
    # last, with its own ([[pi-consolidation]] #3). What served them — the `dispatch` flag below,
    # the dispatch lane to buildpi and `vendorCache` — stays, unused, until buildpi retires (#8).
    # `dispatch = true` (2026-08-21, ADR-0077): the target builds ON buildpi, natively,
    # over the ssh-ng lane below — the binfmt bench above is DEMOTED to backstop for
    # it, not retired. The flag is the lane record: with it the build runs
    # `--max-jobs 0`, which makes local building impossible — a dead builder FAILS the
    # target loudly (fail marker -> summon verdict), never silently falls back to
    # emulation. Extended builder downtime = delete the flag (one-line MR) and the
    # invocation is byte-identical to the binfmt era.
    #
    # probepi — the Pi 3 that routes to the printers — and the one aarch64 TOPLEVEL this builder
    # makes (ADR-0078's amendment of 2026-11-13, Daniel: "Lets go with A."). The ⚠ above is the
    # Pi 5s' and stays theirs: their vendor kernel and 16K-page overlay re-derived whole
    # toolchains, test suites and all. probepi is mainline, no vendor cache in its set
    # (probepi `modules/self-update.nix`), so everything with a test suite comes from
    # cache.nixos.org and msa2 builds only glue plus two compiles, neither of which runs a test
    # suite — U-Boot's tryboot fallback and sops-nix's `sops-install-secrets` (a dry run against
    # cache.nixos.org alone at probepi 78b276b, 2026-11-13: 350 derivations, those two the only
    # compiles). Measured 2026-11-08 on the same nixpkgs: a Pi 3 system of probepi's shape built
    # here from an empty store in 6 min 46 s, all 752 paths bit-identical to buildpi's native
    # build ([[pi3-without-buildpi]]). LOCAL lane — no `dispatch`, no `vendorCache`. Its
    # `manifest` flag publishes what it built for probepi's self-update to read (manifestWrite,
    # below). A build that dies under emulation fails here by name; probepi stays on the system
    # it runs.
    probepi = {
      repo = "https://forge.manamesh.org/architecture/probepi.git";
      branch = "main";
      attr = "nixosConfigurations.probepi.config.system.build.toplevel";
      # `msa2-nixcache-pull`, a read_repository deploy token on architecture/probepi (forge
      # project 6), no expiry — minted 2026-11-13 for this target.
      tokenUserFile = config.sops.secrets.nixcache_token_probepi_user.path;
      tokenFile = config.sops.secrets.nixcache_token_probepi.path;
      manifest = true;
    };
  };

  # The manifest (ADR-0078's amendment of 2026-11-13): for each target with `manifest`, the rev
  # this builder last built and the system it built, in buildpi's own `pibuilder/v1` shape — the
  # shape probepi's self-update reads (`.targets.<name>.built_rev`, `.served`, `.toplevel`) — so
  # moving probepi off buildpi changed one URL in its repo. Written from the state files at the
  # end of every run, renamed into place so a reader never sees half of it, and served read-only
  # on wt0:8732 (nixcache-manifest, below). `served` is true once the system is in msa2's store,
  # which harmonia serves whole. Fields buildpi's lane filled and this one has no source for —
  # build progress, a vendor pin's age, a probe of the source — are null, `building` and `stale`
  # false: a run is summoned, never polled (the header), so nothing here watches the tip between
  # runs, and a commit no summon reached waits for the next one (docs/runbook-nixcache.md).
  manifestTargets = lib.attrNames (lib.filterAttrs (_: t: t.manifest or false) targets);
  manifestWrite = pkgs.writeShellApplication {
    name = "nixcache-manifest-write";
    runtimeInputs = [ pkgs.jq pkgs.coreutils ];
    text = ''
      # nixcache-manifest-write <root> <target>... — one object per target, from
      # <root>/state/<target>.{wanted,rev,failed} and <root>/roots/<target>.
      root=$1
      shift
      mkdir -p "$root/manifest"
      for n in "$@"; do
        wanted=$(cat "$root/state/$n.wanted" 2>/dev/null || true)
        built=$(cat "$root/state/$n.rev" 2>/dev/null || true)
        top=$(readlink -f "$root/roots/$n" 2>/dev/null || true)
        served=false
        if [ -n "$built" ] && [ -n "$top" ] && [ -e "$top" ]; then served=true; else top=""; fi
        err=""
        if [ -e "$root/state/$n.failed" ]; then
          # The marker is "<rev> <first-failure-epoch> <reason>" (nixcache-build's fail()).
          err=$(cut -d' ' -f3- "$root/state/$n.failed")
          [ -n "$err" ] || err="failed (no reason recorded)"
        fi
        jq -n --arg n "$n" --arg wanted "$wanted" --arg built "$built" --arg top "$top" \
          --argjson served "$served" --arg err "$err" '
          def orNull: if . == "" then null else . end;
          {($n): {wanted_rev: ($wanted | orNull), built_rev: ($built | orNull),
                  toplevel: ($top | orNull), served: $served, building: false, stale: false,
                  vendor_locked: null, progress: null, build_cpu_s: null, probe_error: null,
                  unreachable_since: null, last_error: ($err | orNull),
                  updated_at: (now | todate)}}'
      done | jq -s '
        (add // {}) as $t
        | {schema: "pibuilder/v1", collected_at: (now | todate),
           all_ok: ([$t[] | .last_error] | all(. == null)),
           stale: false, probe_ok: true, targets: $t}' > "$root/manifest/.latest.json.tmp"
      mv "$root/manifest/.latest.json.tmp" "$root/manifest/latest.json"
    '';
  };
  manifestPort = 8732; # buildpi's port for the same document (ADR-0078)

  # The native aarch64 dispatch lane (ADR-0077): builds run on buildpi as `nixremote`
  # (a non-wheel user whose whole capability is feeding buildpi's nix daemon; the
  # matching pubkey is committed in architecture/buildpi keys/). ssh-ng because the
  # daemon-to-daemon protocol needs no shell on the far side. The trailing fields:
  # 2 parallel jobs (buildpi modules/builder.nix max-jobs), speed factor 1,
  # big-parallel so rustc-class drvs schedule there. By IP — estate hosts have no mesh
  # DNS (the whisper-IP precedent); the host key is pinned in knownHosts below, so a
  # swapped box fails closed. `builders-use-substitutes` rides each dispatch
  # invocation: buildpi pulls dependencies from ITS OWN substituters (vendor cachix +
  # harmonia + Hydra) instead of msa2 streaming NARs over the relay.
  builderSpec = "ssh-ng://nixremote@100.94.82.208 aarch64-linux ${config.sops.secrets.builder_dispatch_key.path} 2 1 big-parallel,benchmark";
  dispatchArgs = t:
    lib.optionalString (t.dispatch or false) (
      " --max-jobs 0 --builders ${lib.escapeShellArg builderSpec}"
      + " --option builders-use-substitutes true"
    );

  # Per-derivation parallelism, capped (2026-09-20, [[nixcache-build-memory-throttle]]).
  # msa2's nix runs `cores = 0`, i.e. NIX_BUILD_CORES = nproc = 32, so ONE heavy package
  # compiles 32 translation units at once. Measured on nixsurfer's bambu-studio, whose
  # largest TUs hold 3–4 GB each: the 32 of them pinned this unit's cgroup at its 32G
  # MemoryHigh, every reclaim went direct at ~20% steal efficiency against `anon: 44G` /
  # `file: 3.5M` (nothing left to free — msa2 has no swap), and 16 minutes passed with
  # ZERO of the 32 finishing. Raising the cap twice (44G, then 60G/72G by hand) moved the
  # wall without removing it, which is the proof that the cap was never the knob: peak
  # memory here is cores × per-TU, and no ceiling this box can offer fits 32 × 4 GB.
  #
  # CPU was never the constrained resource — the cgroup's `cpu.pressure` read 0.00
  # throughout while `memory.pressure` full sat at ~19%. So this is a memory fix wearing a
  # parallelism knob, and capping CPU instead (CPUQuota, taskset) would make it WORSE: the
  # same 32 compilers would live longer, holding their peak for more wall-clock.
  #
  # 16 is Daniel's sizing: one compiler per PHYSICAL core on this 16C/32T box, halving
  # worst-case memory for the cost of hyperthread throughput only. It is a cap, not a
  # reservation — a package whose TUs are small still runs 16 wide and pays nothing.
  #
  # ⚠ `--max-jobs` is NOT this knob and never was: it bounds concurrent DERIVATIONS, and
  # the stall was a single derivation building alone (all 32 `cc1plus` shared one cwd,
  # one `.drv` builder). Reaching for it first cost a detour; don't repeat it.
  #
  # ⚠ LOCAL LANE ONLY. The dispatch targets build on buildpi under ITS daemon's settings;
  # what `--cores` means across the ssh-ng lane is UNMEASURED, and a knob whose effect on
  # the far side is unread does not belong on that invocation.
  localBuildCores = 16;
  coresArgs = t:
    lib.optionalString (!(t.dispatch or false)) " --cores ${toString localBuildCores}";

  # The Pi vendor cache, declared once and shared by both aarch64 targets. Same URL and
  # key the Pi flakes carry in their own `nixConfig` — msa2 passes them explicitly rather
  # than relying on `--accept-flake-config`, so what this builder trusts is stated here
  # and not inherited from whatever a checked-out flake happens to ask for.
  vendorCache = {
    substituters = [ "https://nixos-raspberrypi.cachix.org" ];
    trustedPublicKeys = [
      "nixos-raspberrypi.cachix.org-1:4iMO9LXa8BqhU+Rpg6LQKiGa2lsNh/j2oiYLNOQ5sPI="
    ];
  };

  # Per-target build block: cheap ls-remote gate -> clean detach checkout at the exact
  # tip (clean tree ⇒ self.rev is set ⇒ configurationRevision and every drv hash match
  # the consumer's own clean clone) -> build + record. Each target runs in a subshell:
  # one failing target never blocks the rest, and the unit always exits 0
  # (transient-failure lesson, gitlab-mirror #47) — the VERDICT lives in the state files,
  # read by nixcache-summon (exit code) and nixcache-reporter (the tile).
  # The 6 h same-rev backoff was DELETED 2026-08-18 with the timer (ADR-0060 §Revision):
  # with no repeating schedule there is no repetition to dampen, every run is summoned by
  # someone who reads the verdict, and an attended retry after a fix must be immediate —
  # the backoff's parking of interrupted builds for 6 h was the sharp end of
  # [[nixcache-on-demand]], and it dissolves rather than needing an exemption.
  # ⚠ Both halves of that sentence were FALSE until 2026-08-17 for any network failure,
  # because the wrapper's `set -e` killed the run on the bare `remote_sha=$(…)` assignment
  # before its guard. See the `set +e` note in the script below; do not remove it.
  buildTarget = name: t: ''
    (
      name=${lib.escapeShellArg name}
      url=${lib.escapeShellArg t.repo}
      branch=${lib.escapeShellArg t.branch}
      attr=${lib.escapeShellArg t.attr}
      ${
        if t ? keyFile then ''
          export GIT_SSH_COMMAND="ssh -i ${t.keyFile} -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes"
          auth=()
        '' else ''
          # https + read-only deploy token (the gitlab-mirror.nix lazy-helper idiom):
          # git runs the helper and reads stdout, so the token stays out of argv and
          # the environment — only the secret PATHS appear in the process list. The
          # single quotes are the point: git expands $(cat …) lazily, not this shell.
          helper='!f() { echo "username=$(cat ${t.tokenUserFile})"; echo "password=$(cat ${t.tokenFile})"; }; f'
          auth=(-c credential.helper="$helper")
        ''
      }
      src="$ROOT/src/$name"

      if [ ! -d "$src/.git" ]; then
        log "$name: first run — cloning $url"
        rm -rf "$src"
        git "''${auth[@]}" clone --branch "$branch" --single-branch "$url" "$src" \
          || { fail "$name" - "clone failed (credential present? repo reachable?)"; exit 0; }
      fi
      git config --global --add safe.directory "$src" 2>/dev/null || true
      git -C "$src" remote set-url origin "$url"

      # ⭐ A READ OF THE REPO WAITS OUT A DARK FORGE ([[nixcache-summon-forge-away]]). A summon comes
      # with a Pi round's landings, and forgepi's own reboots the forge for ~4 min: an ls-remote
      # inside it latched the target failed, hosts_msa2 counted nixcache-summon's failed unit, and
      # the row stayed red until a hand re-ran the summon — in each Pi round of 10-26, 10-27 and
      # 10-31, once with the forge up (a blip). A summon has no next tick, so the read waits here:
      # forge_retry's 16 × 30 s, the bound the hosts' pulls wait a dark forge (Daniel, 2026-08-28).
      # Past it the target still fails by name, as before.
      remote_sha=$(forge_retry "$name ls-remote" git "''${auth[@]}" -C "$src" ls-remote origin "refs/heads/$branch" | cut -f1)
      [ -n "$remote_sha" ] || { fail "$name" - "ls-remote failed (offline? credential revoked?)"; exit 0; }
      # The tip this run saw, for the manifest's `wanted_rev` (manifestWrite).
      echo "$remote_sha" > "$ROOT/state/$name.wanted"

      built=$(cat "$ROOT/state/$name.rev" 2>/dev/null || echo "")
      if [ "$remote_sha" = "$built" ]; then
        # Up to date — the common quiet tick. Clear any marker: a rev that failed and was
        # then REVERTED lands here rather than on the success path, and would otherwise
        # leave this target red forever with nothing left to fix.
        rm -f "$ROOT/state/$name.failed"
        exit 0
      fi

      forge_retry "$name fetch" git "''${auth[@]}" -C "$src" fetch --force origin "$branch" || { fail "$name" "$remote_sha" "fetch failed"; exit 0; }
      git -C "$src" checkout --force --detach "$remote_sha" || { fail "$name" "$remote_sha" "checkout failed"; exit 0; }

      log "$name: building $remote_sha ($attr) [lane: ${if t.dispatch or false then "buildpi-native" else "local"}${lib.optionalString (!(t.dispatch or false)) ", cores: ${toString localBuildCores}"}]"
      if ${pkgs.nix}/bin/nix build "$src#$attr" --out-link "$ROOT/roots/$name" ${subArgs t}${dispatchArgs t}${coresArgs t}; then
        echo "$remote_sha" > "$ROOT/state/$name.rev"
        rm -f "$ROOT/state/$name.failed"
        log "$name: built + rooted $(readlink -f "$ROOT/roots/$name") [lane: ${if t.dispatch or false then "buildpi-native" else "local"}]"
      else
        fail "$name" "$remote_sha" ${lib.escapeShellArg (if t.manifest or false
          then "BUILD FAILED — the box stays on the system it runs; fix and re-summon"
          else "BUILD FAILED — consumers fall back to local builds; fix and re-summon")}
      fi
    )
  '';

  # Per-target substituters, passed explicitly to the build. Empty for the x86 targets, so
  # their invocation is byte-identical to before this change.
  subArgs = t:
    lib.optionalString (t ? substituters) (
      " --option extra-substituters ${lib.escapeShellArg (lib.concatStringsSep " " t.substituters)}"
      + " --option extra-trusted-public-keys ${lib.escapeShellArg (lib.concatStringsSep " " t.trustedPublicKeys)}"
    );
in
{
  options.manamesh.nixcache.enable = lib.mkEnableOption ''
    the estate nix build + binary cache (ADR-0060): msa2 pre-builds the fleet closures
    in `targets` and harmonia serves the store, signed, on :5000 (wt0-only)
  '';

  config = lib.mkIf cfg.enable {
    # GitHub's SSH host keys, pinned instead of TOFU so StrictHostKeyChecking=yes has an
    # authoritative match and a swapped key fails closed.
    #
    # These lived in modules/deploy-pull.nix until the ADR-0070 cutover, which deleted
    # them along with the deploy loop's SSH transport — and broke THIS unit, because the
    # `nixsurfer` target still dials ssh.github.com by design (§9: the estate stops
    # HOSTING on GitHub, it never stops CONSUMING it, and the two device repos stay).
    # Found the same day by `nixcache-build` failing "No ED25519 host key is known for
    # [ssh.github.com]:443", which reddened hosts/msa2 on Gatus.
    #
    # The lesson, and why they live here now: a pin belongs to the consumer that dials
    # the host, not to whichever module happened to need it first. This is the last
    # GitHub-SSH consumer on the estate — when `nixsurfer` stops being pre-built, this
    # block goes with it and nothing else has to be checked.
    programs.ssh.knownHosts = {
      # buildpi — the native aarch64 builder this unit dispatches to (ADR-0077).
      # The PLANTED host key (generated on nixmain 2026-08-20, staged into the NVMe
      # root pre-first-boot), pinned here because THIS module dials the box — the
      # github lesson below. A reprovisioned buildpi gets a new pin in the same MR
      # that reprovisions it, or dispatch fails closed.
      buildpi-ed25519 = {
        hostNames = [ "100.94.82.208" ];
        publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBtgbMkkNwZpNbsFTD0fztuswJEO17vtKCyB+VMMRY43";
      };
      github-ed25519 = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl";
      };
      github-ecdsa = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=";
      };
      github-rsa = {
        hostNames = [ "github.com" "ssh.github.com" "[ssh.github.com]:443" ];
        publicKey = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=";
      };
    };

    # Secrets (secrets/hosts/msa2-nixcache.yaml + its -nixci sibling; .sops.yaml scopes
    # both msa2+admin, NOT the Pi): the narinfo signing key + one read-only credential
    # per external target repo — GitHub deploy key or GitLab deploy-token pair.
    sops.secrets.nixcache_signing_key.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_key_nixsurfer.sopsFile = ../../secrets/hosts/msa2-nixcache.yaml;
    sops.secrets.nixcache_token_nixci_user.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;
    sops.secrets.nixcache_token_nixci.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;
    sops.secrets.nixcache_token_probepi_user.sopsFile = ../../secrets/hosts/msa2-nixcache-probepi.yaml;
    sops.secrets.nixcache_token_probepi.sopsFile = ../../secrets/hosts/msa2-nixcache-probepi.yaml;
    # The aarch64 targets' credentials (ADR-0074) had a file each, for the same reason as -nixci: a
    # NEW sops file is a pure encrypt (public keys suffice), so adding a target never needed an
    # attended YubiKey session to re-key an existing one. Both were deleted with their boxes —
    # forgepi's ([[forgepi-retired]]) and wallpi's ([[pi-consolidation]] #3).
    # The buildpi dispatch key (ADR-0077): root's ssh-ng identity for the builder lane
    # above. Own file so the builder's credential rotates without touching the cache
    # tokens.
    sops.secrets.builder_dispatch_key.sopsFile = ../../secrets/hosts/msa2-builder.yaml;

    # The cache server. Binds [::]:5000 (module default) on ALL interfaces — deliberately
    # NOT the wt0 IP, so the unit never races netbird-mesh at boot; the interface-scoped
    # firewall below is the boundary (the games-control/kopia/nfs idiom), and the mesh
    # policy (srv_acc_nixcache_tcp) names exactly who may connect. priority 30 beats
    # cache.nixos.org's 40 (lower wins), so consumers try the mesh first and generic
    # upstream paths msa2 already holds also arrive at mesh speed instead of WAN.
    services.harmonia.cache = {
      enable = true;
      signKeyPaths = [ config.sops.secrets.nixcache_signing_key.path ];
      settings.priority = 30;
    };
    networking.firewall.interfaces.wt0.allowedTCPPorts = [ 5000 manifestPort ];

    # The manifest's door (ADR-0078's amendment of 2026-11-13): buildpi's server for the same
    # document (architecture/buildpi modules/pibuilder.nix), copied — read-only, no state, a
    # dynamic user. All interfaces for harmonia's reason above, so it never races netbird-mesh
    # at boot; the wt0-only firewall line above is the boundary, and the mesh policy
    # (srv_acc_pibuilder_tcp) names who may connect.
    systemd.services.nixcache-manifest = {
      description = "Serve the Pi manifest read-only on wt0:${toString manifestPort} (ADR-0078's amendment)";
      after = [ "network.target" ];
      wantedBy = [ "multi-user.target" ];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python3 ${pkgs.writeText "nixcache-manifest.py" ''
          import functools
          from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


          class Handler(SimpleHTTPRequestHandler):
              def log_message(self, *args):
                  pass


          Handler.extensions_map[".json"] = "application/json"
          ThreadingHTTPServer(
              ("0.0.0.0", ${toString manifestPort}),
              functools.partial(Handler, directory="${root}/manifest")
          ).serve_forever()
        ''}";
        Restart = "always";
        RestartSec = 5;
        DynamicUser = true;
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
      };
    };

    systemd.tmpfiles.rules = [
      "d ${root} 0755 root root - -"
      "d ${root}/manifest 0755 root root - -" # nixcache-manifest serves it before the first run
    ];

    systemd.services.nixcache-build = {
      description = "nixcache — pre-build fleet closures for the binary cache (ADR-0060)";
      # Never let a switch kill a running kernel build mid-tick; changes to this unit
      # take effect on the next timer run (the deploy-pull precedent).
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      path = [ pkgs.git pkgs.openssh pkgs.nix pkgs.coreutils ];
      environment.HOME = "/root";
      serviceConfig = {
        Type = "oneshot";
        TimeoutStartSec = "infinity"; # a cold Surface-kernel build must never be timer-killed
        # Polite-batch caps — pods (default CPUWeight 100) always win. See the header
        # note: root builds run in THIS cgroup, which is what makes these effective.
        CPUWeight = 20;
        IOSchedulingClass = "idle";
        MemoryHigh = "32G";
        MemoryMax = "48G";
      };
      script = ''
        # ⚠ `set +e` FIRST, and it is load-bearing. NixOS prepends `set -e` to every
        # `script` block, so the `set -uo pipefail` below never governed alone — and this
        # script is written the other way round on purpose: every failure path is handled
        # explicitly with `|| { fail …; exit 0; }` so ONE broken target can never abort the
        # tick for the other three.
        #
        # With `set -e` still on, `remote_sha=$(git … | cut -f1)` aborted the whole run on
        # the ASSIGNMENT — one line before its own guard could fire. Measured 2026-08-17,
        # three consecutive ticks: a single unreachable repo (msa2 rebooting, then the forge
        # down) exited the unit 128, skipped every later target, wrote no `.failed` marker
        # and never reached `last-tick`. The header's "the unit always exits 0" was
        # therefore never true for a network failure, and the marker had its hole exactly
        # where it was needed most — an unreachable repo is the persistent failure it exists
        # to catch. A local repro that copied `set -uo pipefail` faithfully and the wrapper's
        # `set -e` not at all passed happily, which is the whole lesson: test a unit script
        # under the options systemd actually gives it, not the ones the file appears to set.
        set +e
        set -uo pipefail
        ROOT=${root}
        mkdir -p "$ROOT/src" "$ROOT/roots" "$ROOT/state"
        log() { echo "[nixcache-build] $*"; }
        # forge_retry, for each target's ls-remote and fetch (buildTarget). Its lines go to stderr
        # under this tag, so the captured sha stays clean.
        . ${forgeRetry}/forge-retry.sh
        export FORGE_RETRY_TAG=nixcache-build

        # Persistent-failure marker: <rev> <first-failure-epoch> <reason>. The FIRST
        # failure stamps the time and later ticks keep that stamp, so the marker's age is
        # how long this target has actually been broken — which is what lets
        # nixcache-reporter.nix defer on a blip and page on a fault instead of having to
        # choose one of the two. Cleared only by a successful build, or by the target
        # turning out to be up to date again.
        fail() { # <name> <rev> <reason>
          [ -e "$ROOT/state/$1.failed" ] || echo "$2 $(date +%s) $3" > "$ROOT/state/$1.failed"
          log "$1: $3"
        }

        ${lib.concatStrings (lib.mapAttrsToList buildTarget targets)}

        # The manifest, from the state files the targets above just wrote (manifestWrite). A
        # write that fails leaves the one before it in place and a marker of its own, which
        # nixcache-reporter.nix pushes red by name like any target's.
        if ${manifestWrite}/bin/nixcache-manifest-write "$ROOT" ${lib.escapeShellArgs manifestTargets}; then
          rm -f "$ROOT/state/manifest.failed"
        else
          fail manifest - "manifest write failed — probepi reads the one before it (nixcache-manifest-write)"
        fi

        # The run's completion stamp, written LAST and only here. INFORMATIONAL since the
        # 2026-08-18 revision: nothing alarms on its age, because an on-demand unit has no
        # cadence to be late against (CLAUDE.md's summonable-probe rule — Daniel rejected
        # sizing a heartbeat for it twice). The builder's death is discovered at the next
        # attended summon, which is exactly where a human is watching; this stamp just
        # answers "when did it last complete" in triage.
        date +%s > "$ROOT/state/last-tick"
        log "run done"
      '';
    };

    # The summon path (ADR-0060 §Revision 2026-08-18): the only thing that starts a build.
    # `systemctl start nixcache-summon` — from the update press, the manamesh-builders
    # poke (nixcache-poke.nix), or a hand — runs the builder once and exits with the
    # verdict: 0 = every target ok/current, 1 = a target failed (named, with reason).
    # Why a wrapper instead of starting nixcache-build directly: `start` on an already-
    # active oneshot is a silent no-op (the deploy-nudge trap, measured 2026-08-18), and a
    # summon that races a running build must queue behind it and then run FRESH — the
    # in-flight run read the revs of ITS start, not ours. nixcache-build keeps exiting 0
    # whatever happens (one broken target never blocks the rest); the verdict lives here,
    # read from the state files the build maintains.
    systemd.services.nixcache-summon = {
      description = "Run the nixcache builder now and report a per-target verdict (ADR-0060)";
      path = [ pkgs.systemd pkgs.coreutils ];
      serviceConfig = {
        Type = "oneshot";
        TimeoutStartSec = "infinity"; # a summoned Surface-kernel build is minutes-to-hours
      };
      script = ''
        # NixOS's default `set -e` is KEPT here, unlike nixcache-build: every command in
        # this script should abort the summon on failure — a verdict that could not be
        # computed must never read as green.
        set -u
        if systemctl is-active --quiet nixcache-build; then
          echo "[nixcache-summon] a build is already in flight — queueing behind it"
          while systemctl is-active --quiet nixcache-build; do sleep 10; done
        fi
        systemctl start --wait nixcache-build
        rc=0
        for name in ${lib.concatStringsSep " " (lib.attrNames targets)}; do
          if [ -e "${root}/state/$name.failed" ]; then
            echo "[nixcache-summon] $name: FAILED — $(cat "${root}/state/$name.failed")"
            rc=1
          else
            echo "[nixcache-summon] $name: ok at $(cat "${root}/state/$name.rev" 2>/dev/null || echo '<never built>')"
          fi
        done
        exit $rc
      '';
    };

    # The one SCHEDULED summon (Daniel, 2026-08-18) — an aimed clock, not a return of the
    # poll. nixsurfer's Renovate lockFileMaintenance is the last unattended rev producer
    # (verified from its renovate.json: "after 7am and before 1pm on friday",
    # Europe/Berlin, automerge on) and its GitHub-hosted repo cannot reach mesh ntfy to
    # poke.
    # ⚠ TWO CLOCKS, deliberately not confused (Daniel's catch, 2026-08-18): the schedule
    # WINDOW filter is Berlin (renovate.json), but WHEN the hosted app actually runs is
    # its own UTC cron — the runbook measured "crons are UTC; −1h shifts in winter", with
    # the merge observed at ~08:17 UTC (10:17 Berlin summer, 09:17 winter). So this
    # anchors UTC to keep the 20-min offset year-round; a Berlin anchor would silently
    # become 1h20m-after every winter. A merge landing later in Renovate's window simply
    # misses and falls back like any other unsummoned commit (poke by hand, or a local
    # build at login). This timer dies with the nixsurfer lane.
    systemd.timers.nixcache-renovate-summon = {
      description = "Weekly summon, 20 min after nixsurfer's usual Renovate automerge (ADR-0060)";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = "Fri 08:37 UTC";
        Unit = "nixcache-summon.service";
        # Persistent deliberately left false: a missed Friday (msa2 down) must not fire a
        # stale catch-up at boot — catch-up is exactly the machinery the 2026-08-18
        # revision deleted, and a missed summon has the same fallback as any other.
      };
    };
  };
}
