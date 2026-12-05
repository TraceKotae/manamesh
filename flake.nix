{
  description = "manamesh — NetBird meshnet of self-hosted services on NixOS (GitOps)";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";
    # Independent (no `follows`) — pulls `netbird` from unstable to keep it current:
    # any frozen release lags fast-moving netbird within weeks (26.05 ships 0.71.4 but
    # then freezes it). The permanent pattern behind ADR-0019. See netbirdFromUnstable.
    #
    # ⚠ THIS INPUT IS WHY A LOCKFILE BUMP CAN BE A MESH BUMP ([[nixpkgs-lane]], 2026-08-16).
    # Its consumer is fromUnstable below, so moving it moves the netbird HOST AGENT on
    # every host — and the fleet's canary-ahead precondition cannot see that, because it
    # reads `app/*/compose.yaml` image lines and a lockfile has none. Since 2026-08-26 it
    # also moves `claude-code` (msa2's claude-usage container — ADR-0019 amended), and
    # since 2026-08-31 `ntfy-sh` (the subscribe CLI on msa2/nas/kopia, and until 2026-11-23
    # the pager server in the ntfy container — [[service-shape-migrate-ntfy]],
    # [[ntfy-docker]]); the extra consumers change
    # nothing about the mesh coupling below, they only mean "this input moved" no longer
    # implies "only netbird moved".
    # The update train handles this at the LANDING, not at admission: when a lockfile moves
    # this input it sets the `netbird-fleet` probe key, so the landing demands fresh
    # `mesh_handshake-canary` greens — the mesh must still broker NEW connections (ADR-0072),
    # which `systemctl is-active netbird-mesh` cannot tell you. (An earlier version refused
    # such lockfiles outright; that was reverted the same day — this input moves in ~10 of
    # every 11 lockfile commits, so refusing on it automated nothing.)
    # If you ever move netbird back to stable, revisit whether the update tooling needs
    # the `LOCK_MESH_INPUT`-style coupling the retired train carried (git history:
    # app/kestra-flows/update-train.yaml).
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    # The images' own NixOS release ([[images-own-pin]], ADR-0080's amendment of 2026-11-23): every
    # image recipe, the store paths a pod binds, obsidianai's app and the checks of all of them build
    # from this input (`imagePkgs` below), never from the hosts' `nixpkgs`, so a release bump of the
    # hosts leaves the services where they are. While both ask for one branch the press decides them
    # as one input and they hold one revision (hosts/msa2/press/prepare.py, `gather`); it never moves
    # either onto another release. The hosts move first, a session per repo, and this input follows
    # in one change by hand once they have landed (update-guide.md, «Moved by hand») — onto 26.11 at
    # the hosts' revision on 2026-12-05 ([[images-follow-release]]).
    nixpkgs-images.url = "github:NixOS/nixpkgs/nixos-26.11";
    disko = { url = "github:nix-community/disko"; inputs.nixpkgs.follows = "nixpkgs"; };
    sops-nix = { url = "github:Mic92/sops-nix"; inputs.nixpkgs.follows = "nixpkgs"; };
    # The code this repo shares with the boxes in repos of their own — one copy, on the forge,
    # public (code only), its files read with this repo's own nixpkgs (ADR-0096). The press
    # moves it with every other input.
    estate-lib = { url = "git+https://forge.manamesh.org/architecture/estate-lib?ref=main"; flake = false; };
  };
  outputs = { self, nixpkgs, nixpkgs-unstable, nixpkgs-images, disko, sops-nix, estate-lib, ... }:
    let
      # Overlay from unstable, by NAME and nothing else (ADR-0019): `netbird` (not
      # netbird-ui — the stable module is kept; netbird-host.nix sets ui.enable = false so
      # the GUI wrapper, which breaks against unstable netbird-ui, is never built) and,
      # since 2026-08-26, `claude-code` (ADR-0019 amendment, [[service-shape-migrate-
      # claude-usage]]): a frozen release lags fast-moving tools within weeks — at the same
      # lockfile 26.05 shipped 2.1.223 against unstable's 2.1.238 — and the three
      # Claude-CLI services (claude-usage now; claude, obsidianai next) need the current
      # CLI, so they take unstable's cadence on every press rather than a typed npm pin.
      # And, since 2026-08-31, `ntfy-sh` ([[service-shape-migrate-ntfy]], Daniel's call):
      # 26.05 froze it at 2.26.0 while the pod ran v2.27.0, so the lane-1 cutover from
      # stable would have been a minor DOWNGRADE of the estate's pager against DBs the
      # newer version wrote. Since 2026-11-23 the pager runs ntfy's official image again
      # ([[ntfy-docker]]; app/ntfy/image.nix, moved by the press's walker), and this line
      # carries the subscribe CLI on every flake host alone (deploy-poke, ci-stats): it
      # follows upstream at lockfile cadence, as the server's recipe follows its tags.
      # `config` is inherited from the host's nixpkgs.config, so msa2's allowUnfreePredicate
      # (claude-code is unfree) applies to this import too.
      # And, since 2026-09-09, `ctranslate2` — the whisper pod's decoder, WITH HIP for the
      # R9700 ([[whisper-card-lane]], ADR-0084): 26.05's 4.7.2 has no `rocmSupport` at all,
      # unstable's 4.8.2 does, and stable's python binding follows this one attribute because
      # it inherits pname/version/src from `ctranslate2-cpp = pkgs.ctranslate2`. gfx1201 only:
      # rocmSupport otherwise multiplies the compile by the whole gfx list. The override is
      # the one the engine search's rig built on msa2 (`fw-rocm.nix`). CUDA off explicitly:
      # the package marks CUDA+ROCm together as broken. ⚠ No public cache carries this
      # variant — the forge gate compiles it (ci/forge-gate.yml, flake-check's timeout).
      #
      # ⚠ A LIBRARY CROSSES AS A RECIPE, NEVER AS A BUILT PACKAGE (ADR-0019, amended
      # 2026-10-07). The three programs above are taken BUILT from unstable: each runs as its
      # own process, on its own libc. `ctranslate2` is loaded INTO the release's python, so it
      # is unstable's recipe built in THIS package set — the release's compiler, glibc and
      # ROCm. Until 2026-10-07 it was `unstable.ctranslate2.override { … }`, unstable's own
      # build linked into the release's python, and that held only while both sets shared a
      # glibc: unstable went to 2.44 with the release on 2.42, the binding's import check
      # failed (`GLIBC_2.43' not found`), and a press stopped at its gate with nothing touched
      # ([[whisper-decoder-release-set]]). That import check is this line's failure signal;
      # a recipe the release set cannot evaluate or compile reds the gate the same way.
      fromUnstable = _final: prev:
        let
          unstable = import nixpkgs-unstable { system = prev.stdenv.hostPlatform.system; inherit (prev) config; };
        in
        {
          inherit (unstable) netbird claude-code ntfy-sh;
          ctranslate2 = prev.callPackage "${nixpkgs-unstable}/pkgs/by-name/ct/ctranslate2/package.nix" {
            rocmSupport = true;
            withCUDA = false;
            rocmGpuTargets = [ "gfx1201" ];
          };
        };
      # The images' package set ([[images-own-pin]], ADR-0080's amendment of 2026-11-23): the
      # `nixpkgs-images` input with fromUnstable as the hosts take it (whisper's decoder is
      # unstable's recipe built in the set it is loaded into, above) and the overlay that marks
      # every image it builds (modules/images-overlay.nix). Every image recipe, the store paths a
      # pod binds, obsidianai's app and the checks of all of them take this set; the hosts get it as
      # an argument (specialArgs below). Its `config` is the default: no image takes an unfree
      # package, and one that did would be refused here by name.
      imagePkgs = import nixpkgs-images {
        system = "x86_64-linux";
        overlays = [ fromUnstable (import ./modules/images-overlay.nix) ];
      };
      mkHost = name: nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        # sops-nix reaches host modules as an ARGUMENT, not only as an import, because a
        # lane-1 container evaluates its own NixOS system and cannot see this module list:
        # app/claude/container.nix imports sops-nix.nixosModules.sops INSIDE the container so
        # it decrypts its own secret with its own age identity — the shape vaultwarden's
        # container built first ([[service-shape-migrate-vaultwarden]]; it left lane 1 on
        # 2026-11-25). estate-lib likewise: the publishers import
        # the restart check from it (ADR-0096); and imagePkgs, the set every image recipe takes
        # (above).
        specialArgs = { inherit sops-nix estate-lib imagePkgs; };
        modules = [
          { nixpkgs.overlays = [ fromUnstable ]; }
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
          ./modules/base.nix
          ./modules/disko.nix
          ./modules/service-pod.nix
          ./modules/identity-carry.nix
          ./modules/stop-pods.nix
          ./modules/safe-stop.nix
          ./modules/netbird-host.nix
          # A resolver of each box's own and the facts the row mesh_relays reads, estate-lib's
          # (ADR-0105, ADR-0096); this repo's addresses for the first (./modules/own-resolver.nix).
          "${estate-lib}/own-resolver.nix"
          ./modules/own-resolver.nix
          "${estate-lib}/mesh-relay-facts.nix"
          ./modules/deploy-pull.nix
          ./modules/deploy-poke.nix
          ./modules/estate-off.nix
          ./modules/kopia-client.nix
          ./modules/backup-jobs.nix
          ./modules/gear-doors.nix
          ./hosts/${name}/configuration.nix
        ];
      };
      # The checks of the shell the units run — the errexit lint and the PATH check — live in
      # estate-lib with their fixtures (ADR-0096, amended 2026-10-29); this gate runs them over the
      # three hosts, under this repo's pins.
      unitChecks = import "${estate-lib}/unit-checks.nix" { pkgs = nixpkgs.legacyPackages.x86_64-linux; };
    in {
      # NixOS VM tests. Deliberately NOT `checks` — the forge runner is a docker executor
      # with a 3 GiB per-job cap and no /dev/kvm, so building these in the gate would OOM
      # or fall back to software emulation, and a red gate pauses every estate deploy.
      # `nix flake check` skips unknown outputs, so this costs the gate nothing.
      #   nix build .#vmTests.x86_64-linux.sops-in-container
      # See tests/README.md; each test's pure-eval half runs in a check its comment names.
      vmTests.x86_64-linux =
        let pkgs = nixpkgs.legacyPackages.x86_64-linux;
        in {
          sops-in-container =
            pkgs.testers.runNixOSTest (import ./tests/sops-in-container.nix {
              sopsNix = sops-nix;
            });
          obsidianai-unit-tie =
            pkgs.testers.runNixOSTest (import ./tests/obsidianai-unit-tie.nix);
          # Three VMs on real WireGuard links: the exit node's tunnel, steering, SNAT, kill
          # switch and watchdog (app/exit/egress.nix) — [[service-shape-migrate-exit]].
          exit-egress =
            pkgs.testers.runNixOSTest (import ./tests/exit-egress.nix);
          # manamesh-safe-stop's ONE promise, forced on a machine that may be
          # destroyed: the verb is reached on the happy path, with a survivor, and
          # with the body SIGKILLed mid-flight — plus the empty nas/kopia shape.
          # The declaration half is checks.safe-stop-invariants.
          safe-stop =
            pkgs.testers.runNixOSTest (import ./tests/safe-stop.nix);
          # The estate's shutdown onto a box (estate-lib's estate-off.nix) under real sshd, sudo and
          # systemd: the reaper's lingering user taken off a box in one switch, `ready` changing
          # nothing, any other word refused, and `off` taking a box down — through its unit where
          # it has one. The declaration half is checks.estate-off-invariants.
          estate-off =
            pkgs.testers.runNixOSTest (import ./tests/estate-off.nix { inherit estate-lib; });
          # Pods sharing an image take turns loading it (modules/service-pod.nix `loadImages`):
          # a load in flight is waited for, pods started together load each image once, and a
          # failed load releases its lock — forced against docker's containerd image store.
          # No eval half: every pod unit runs the one loader the module writes.
          pod-image-load =
            pkgs.testers.runNixOSTest (import ./tests/pod-image-load.nix);
          # The CI tool images' loader (hosts/msa2/ci-images.nix) loads only what docker lacks:
          # a converge that moves no image loads none, a moved image under its fixed tag loads
          # alone and the tag follows, the daemon and not the receipt decides, and a failed load
          # fails the switch and leaves no receipt — through real switches, against docker's
          # containerd image store. The declaration half is the module's own assertion.
          ci-images-load =
            pkgs.testers.runNixOSTest (import ./tests/ci-images-load.nix);
        };

      nixosConfigurations = {
        msa2  = mkHost "msa2";
        nas   = mkHost "nas";
        kopia = mkHost "kopia";
      };

      # CI build gate (ADR-0018): `nix flake check` BUILDS each host's toplevel, not
      # just evaluates it — so a commit that evaluates but fails to build (e.g. a sops
      # manifest referencing a missing key) never fast-forwards `deploy`. Plain flake
      # check only eval-checks nixosConfigurations, which is not enough.
      # The three names are read once more, off flake-check's log: tools/merge-watch.sh
      # takes `checking derivation checks.x86_64-linux.<box>...` and the path nix prints
      # after it as the box's system at that commit ([[merge-watch-no-eval]]). A renamed
      # check is a box the tool awaits on every landing, its record unread.
      checks.x86_64-linux = {
        msa2  = self.nixosConfigurations.msa2.config.system.build.toplevel;
        nas   = self.nixosConfigurations.nas.config.system.build.toplevel;
        kopia = self.nixosConfigurations.kopia.config.system.build.toplevel;

        # The errexit lint ([[unit-script-set-e-lint]], estate-lib's errexit-lint.py): every unit
        # script the hosts run, their lane-1 containers' included, and every tracked .sh file, read
        # for a guard errexit never lets run, an errexit that never fires, a count it could not
        # read that passes as fine, and a pipe whose reader leaves before it has read everything
        # (`grep -q`, `head`), which under pipefail reads a match as none ([[grep-q-under-pipefail]])
        # — and the .nix source, for the second and the last as text — clean, and red as the seed
        # alone with one seeded unit beside them. errexit-lint-seeds fires the lint's own fixture:
        # six unit hits of errexit's shapes, two of them the count's, and one quit; of its two .sh
        # files only the one that turns errexit on itself; and one quit in its .nix file — or the
        # gate lost its teeth.
        errexit-lint = unitChecks.errexit { configurations = self.nixosConfigurations; source = self; };
        errexit-lint-seeds = unitChecks.errexitTeeth;

        # Each unit the 2026-10-08 sweep found, and msa2's publisher, from its own evaluated text
        # under the unit's `set -e`, driven into the failure its guard was written for
        # (ci/errexit-branches.nix).
        errexit-branches = import ./ci/errexit-branches.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
          inherit (nixpkgs) lib;
          inherit (self) nixosConfigurations;
        };

        # The switch refusal (modules/deploy-pull.nix): seeded changes to one host, asked of the
        # pin's own pre-switch check, so a nixpkgs that moves that check reds here first.
        deploy-switch-guard = import ./ci/switch-guard.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
          inherit (nixpkgs) lib;
          inherit (self) nixosConfigurations;
        };

        # A box pokes its own pull once after a boot (modules/deploy-poke.nix): both units read on
        # every host, and the script run inside and outside the quiet hours.
        deploy-boot-poke = import ./ci/boot-poke.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
          inherit (nixpkgs) lib;
          inherit (self) nixosConfigurations;
        };

        # The forge gate's flake-check roots every check it built, read from its own log
        # (ci/gate-roots.sh): the script on a log cut from a real pipeline and on that log broken
        # each way it refuses, so a read that finds nothing is red here, never an empty root
        # (ci/gate-roots.nix).
        gate-roots = import ./ci/gate-roots.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The PATH tooth ([[unit-script-set-e-lint]], estate-lib's unit-path-lint.py): every shell
        # text a declared service runs — the script NixOS wraps from `script`, an ExecStart script,
        # a shell's -c string — read from the built systems of the three hosts and their lane-1
        # containers, each command word resolved on the PATH its unit runs with; those systems are
        # the three checks above. unit-path-seeds proves its teeth without them: the self-test,
        # and estate-lib's seed services in a system of their own, red as six hits by name.
        unit-path = unitChecks.path { configurations = self.nixosConfigurations; };
        unit-path-seeds = unitChecks.pathTeeth;

        # The Env-only overlay's gate tooth ([[service-shape-migrate-nextcloud]], the
        # quarantined 093d015 landing): a derived image inherits ONLY Env from its base
        # (ADR-0075 §Config overlay is Env-only, sharpened 2026-09-01), so a vendor-base
        # recipe restates the base's ENTIRE non-Env config — and a dropped field fails
        # HERE instead of as a 600 s activation timeout on the estate (WorkingDir was the
        # measured one: every `docker exec … php occ` reconciler died in cwd `/` while the
        # front door served green). The check streams the built image once to disk and
        # demands `.config | del(.Env)` EQUAL to the base tar's. A DELIBERATE divergence
        # (say, overriding Cmd on purpose someday) edits this check in the same MR — the
        # point is that divergence is a visible decision, never an accident. Generalize to
        # a helper at the second vendor-base image, not before (craig, once named for it,
        # runs upstream's image unchanged since v3).
        nextcloud-image-config-parity =
          let
            pkgs = imagePkgs;
            stream = import ./app/nextcloud/image.nix { inherit pkgs; };
          in
          pkgs.runCommand "nextcloud-image-config-parity"
            { nativeBuildInputs = [ pkgs.jq ]; } ''
            bcfg=$(tar -xOf ${stream.base} manifest.json | jq -r '.[0].Config')
            tar -xOf ${stream.base} "$bcfg" | jq -S '.config | del(.Env)' > base.json
            ${stream} > img.tar
            fcfg=$(tar -xOf img.tar manifest.json | jq -r '.[0].Config')
            tar -xOf img.tar "$fcfg" | jq -S '.config | del(.Env)' > final.json
            diff -u base.json final.json || {
              echo "nextcloud image config DIVERGES from its base (fields above):" >&2
              echo "restate the base's non-Env config in app/nextcloud/image.nix" >&2
              echo "(or, for a deliberate divergence, edit this check in the same MR)" >&2
              exit 1
            }
            touch $out
          '';

        # SilverBullet's Git LFS ([[silverbullet-git-lfs]], ADR-0091 amended 2026-10-04) — the other
        # answer to "the estate adds something to a vendor's image": the image stays verbatim and the
        # pod binds one static file, so there is no config to restate and no parity to hold. What the
        # check holds instead is in its file's header. The file to test is read from msa2's own unit,
        # so this is what the pod binds; a unit that stops setting it fails here, by name.
        silverbullet-git-lfs = import ./app/silverbullet/git-lfs-check.nix {
          pkgs = imagePkgs;
          gitLfs =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS
              or (throw "checks.silverbullet-git-lfs: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_GIT_LFS, which app/silverbullet/compose.yaml binds into two seats (hosts/msa2/services.nix)");
          compose = ./app/silverbullet/compose.yaml;
        };

        # SilverBullet's /.proxy refusal ([[silverbullet-gitlab-route]], ADR-0091 amended 2026-10-05):
        # what a writer's fetch through the server is never handed — a plain-http target, and the
        # names of a mesh service the pod reaches for its own work. Its first form was a `location`
        # that a `..` walked past; this one is fired at a real nginx, shape by shape, and takes the
        # names from netbird/dns.tf. What it holds is in its file's header.
        silverbullet-proxy-refusal = import ./app/silverbullet/proxy-refusal-check.nix {
          pkgs = imagePkgs;
          conf = ./app/silverbullet/config/nginx.conf;
          test = ./app/silverbullet/tools/proxy-refusal-test.sh;
          readme = ./app/silverbullet/README.md;
          dns = ./netbird/dns.tf;
        };

        # Matrix's door ([[nginx-path-rules-estate]]): Synapse's admin API stays off the mesh however
        # its path is written — the walk-arounds fired at the pod's own config, on both nginx lines.
        matrix-route-refusal = import ./app/matrix/route-refusal-check.nix {
          pkgs = imagePkgs;
          conf = ./app/matrix/config/nginx.conf;
          test = ./app/matrix/tools/route-refusal-test.sh;
        };

        # SilverBullet's /.fs refusal ([[silverbullet-file-api-write-fence]], ADR-0091): what a member's
        # file API is never handed — a path opening a hidden (dot) segment, where a write member could
        # otherwise plant a git driver the server's own sync runs as the token-holding seat. Fired at a
        # real nginx with the pod's own config, every method and spelling, with a no-fence contrast that
        # must open the hole. What it holds is in its file's header.
        silverbullet-fs-refusal = import ./app/silverbullet/fs-refusal-check.nix {
          pkgs = imagePkgs;
          conf = ./app/silverbullet/config/nginx.conf;
          test = ./app/silverbullet/tools/fs-refusal-test.sh;
        };

        # Which of the pod's answers leave as a page that is shown and runs nothing
        # ([[silverbullet-html-file-runs-as-page]], ADR-0091 amended 2026-10-12): a space's `.html` file and
        # nothing else — never the app's own pages. Fired at the config the pod mounts, both nginx lines,
        # with two contrasts; what it holds is in app/silverbullet/tools/page-policy-test.sh.
        silverbullet-page-policy = import ./app/silverbullet/page-policy-check.nix {
          pkgs = imagePkgs;
          conf = ./app/silverbullet/config/nginx.conf;
          test = ./app/silverbullet/tools/page-policy-test.sh;
        };

        # SilverBullet's own image, run ([[silverbullet-image-in-gate]], ADR-0091 amended 2026-10-11): the
        # press takes every release, and msa2's accounts check and its look rest on how one behaves — so
        # both run whole here against the server the recipe ships, on the build's loopback, with the pod's
        # own setup script, nginx config and git settings in front of a bare twin. A release that breaks
        # either reds the press's MR at its gate with nothing touched. The image is the recipe's own
        # derivation (nothing copied, nothing to rewrite), and the pod's unit is held to it by name. What
        # it holds is in its file's header and in tools/image-check.sh.
        silverbullet-image = import ./app/silverbullet/image-check.nix {
          pkgs = imagePkgs;
          image = import ./app/silverbullet/image.nix { pkgs = imagePkgs; };
          podImage =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_IMAGE
              or (throw "checks.silverbullet-image: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_IMAGE, which app/silverbullet/compose.yaml runs two seats from (hosts/msa2/services.nix)");
          gitLfs =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS
              or (throw "checks.silverbullet-image: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_GIT_LFS, which app/silverbullet/compose.yaml binds into two seats (hosts/msa2/services.nix)");
          compose = ./app/silverbullet/compose.yaml;
          conf = ./app/silverbullet/config/nginx.conf;
          rig = ./app/silverbullet/tools/image-rig.sh;
          test = ./app/silverbullet/tools/image-check.sh;
          checkScript = ./hosts/msa2/silverbullet-users/check.py;
          watchScript = ./hosts/msa2/silverbullet-users/watch.py;
        };

        # obsidianai's addresses into a space, in the client the image ships ([[silverbullet-image-in-gate]],
        # [[obsidianai-silverbullet-links]]): `space_url` is SilverBullet's address rule ported to Python, and
        # this is the one thing that holds the port to the release the recipe pins — a headless Chromium on
        # the rig's server opens each address and the page says which file it shows, as checks.quartz-fixture
        # holds the site's addresses to Quartz. What it holds is in its file's header.
        silverbullet-addresses = import ./app/silverbullet/address-check.nix {
          pkgs = imagePkgs;
          image = import ./app/silverbullet/image.nix { pkgs = imagePkgs; };
          podImage =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_IMAGE
              or (throw "checks.silverbullet-addresses: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_IMAGE (hosts/msa2/services.nix)");
          gitLfs =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS
              or (throw "checks.silverbullet-addresses: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_GIT_LFS (hosts/msa2/services.nix)");
          compose = ./app/silverbullet/compose.yaml;
          conf = ./app/silverbullet/config/nginx.conf;
          rig = ./app/silverbullet/tools/image-rig.sh;
          test = ./app/silverbullet/tools/address-check.sh;
          probe = ./app/silverbullet/tools/address-check.py;
          cdp = ./app/obsidianai/tools/obsidian-probe/cdp.py;
          noteLinks = ./app/obsidianai/src/note_links.py;
        };

        # What that client runs out of a space's files, held against what silverbullet-sync turns away
        # ([[silverbullet-sync-space-lua-fence]], ADR-0092 decision 5 as amended): the worker's reading of
        # what is code — a `space-lua` or `space-style` block, an inline `${…}`, a `*.plug.js` file — was
        # written from one release's source, and this is the one thing that holds it to the release the
        # recipe pins: the same rig and browser, a space with one file per spelling, and a file that ran
        # and that the worker would have carried into a twin fails the check. What it holds, and what
        # it cannot see, is in its file's header.
        silverbullet-code = import ./app/silverbullet/code-check.nix {
          pkgs = imagePkgs;
          image = import ./app/silverbullet/image.nix { pkgs = imagePkgs; };
          podImage =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_IMAGE
              or (throw "checks.silverbullet-code: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_IMAGE (hosts/msa2/services.nix)");
          gitLfs =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS
              or (throw "checks.silverbullet-code: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_GIT_LFS (hosts/msa2/services.nix)");
          compose = ./app/silverbullet/compose.yaml;
          conf = ./app/silverbullet/config/nginx.conf;
          rig = ./app/silverbullet/tools/image-rig.sh;
          test = ./app/silverbullet/tools/code-check.sh;
          probe = ./app/silverbullet/tools/code-check.py;
          cdp = ./app/obsidianai/tools/obsidian-probe/cdp.py;
          content = ./app/silverbullet-sync/src/sbsync/content.py;
        };

        # Its sibling for what makes that client fetch an address or take a command out of a note — a
        # `share` header, a library, repository or template-command tag, a `uri:` link
        # ([[silverbullet-sync-fetch-mark-fence]], ADR-0092 decision 5 as amended 2026-11-14): the same rig
        # and browser run a member's actions over one note per spelling, and a note that fetched or gave a
        # command and that the worker would have carried into a twin fails the check.
        silverbullet-fetch = import ./app/silverbullet/fetch-check.nix {
          pkgs = imagePkgs;
          image = import ./app/silverbullet/image.nix { pkgs = imagePkgs; };
          podImage =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_IMAGE
              or (throw "checks.silverbullet-fetch: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_IMAGE (hosts/msa2/services.nix)");
          gitLfs =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS
              or (throw "checks.silverbullet-fetch: msa2's manamesh-pod-silverbullet unit sets no SILVERBULLET_GIT_LFS (hosts/msa2/services.nix)");
          compose = ./app/silverbullet/compose.yaml;
          conf = ./app/silverbullet/config/nginx.conf;
          rig = ./app/silverbullet/tools/image-rig.sh;
          test = ./app/silverbullet/tools/fetch-check.sh;
          probe = ./app/silverbullet/tools/fetch-check.py;
          cdp = ./app/obsidianai/tools/obsidian-probe/cdp.py;
          content = ./app/silverbullet-sync/src/sbsync/content.py;
        };

        # silverbullet-sync ([[silverbullet-sync]], ADR-0092) — the worker that keeps a vault repo
        # and its SilverBullet twin equal: its suite on throwaway repositories with real git and
        # git-lfs, run against the package its image ships; what the check adds to "the tests
        # pass" is in its file's header. The settings it reads are the file msa2's own unit hands
        # the pod (the silverbullet-git-lfs shape above): a unit that stops setting it fails
        # here, by name.
        silverbullet-sync = import ./app/silverbullet-sync/check.nix {
          pkgs = imagePkgs;
          shippedConfig =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet-sync.environment.SILVERBULLET_SYNC_CONFIG
              or (throw "checks.silverbullet-sync: msa2's manamesh-pod-silverbullet-sync unit sets no SILVERBULLET_SYNC_CONFIG, which app/silverbullet-sync/compose.yaml binds into the worker seat (hosts/msa2/services.nix)");
          # the script of the worker's fence, the same way: without it the pod's `fence` seat has
          # nothing to run, compose refuses the pod, and the worker never starts
          shippedFence =
            self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-silverbullet-sync.environment.SILVERBULLET_SYNC_FENCE
              or (throw "checks.silverbullet-sync: msa2's manamesh-pod-silverbullet-sync unit sets no SILVERBULLET_SYNC_FENCE, which app/silverbullet-sync/compose.yaml binds into the fence seat (hosts/msa2/services.nix)");
        };

        # vaultwarden's pod invariants, by pure evaluation and the pod's own text (ADR-0080's "assert the
        # configuration exists" rule; [[vaultwarden-docker]]) — the gate can run this where it cannot run a VM.
        # What the move must not lose is pinned where it is DECLARED: the one peer (no container beside the
        # pod, no key, the carry wired for this pod — modules/identity-carry.nix, whose assertions refuse a key
        # and a container at eval); the tree at the image's /data under uid 1300, in lockstep with tmpfiles (an
        # unpinned or root app would leave the vault's db and JWT key under another owner); the one secret
        # from the env file msa2 renders and nothing else in it (ADR-0080's lane-2 rule: never a bind of a
        # path sops manages, and no ADMIN_TOKEN — /admin stays off); the container's settings carried whole;
        # the recipe on its tracked shape; the proxy contract (the loopback port, the WebSocket upgrade, the
        # body limit, no buffering); the image's health check, which took over from the container's
        # inner-unit sweep; the backup stopping the POD (the wrapper calls a missing unit a "cold snapshot",
        # which for a running vault would snapshot a live WAL-mode SQLite and stay green); and the cert
        # reload. Sad paths forced once before landing: the app's uid changed, the carry dropped, the health
        # check removed, a second key in the env file — each redded this check.
        vaultwarden-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            pod = host.manamesh.pods.vaultwarden or { enable = false; };
            unit = host.systemd.services.manamesh-pod-vaultwarden or { };
            carry = host.systemd.services.vaultwarden-identity-carry or { };
            backupScript = host.systemd.services."kopia-backup-vaultwarden".script or "";
            certReload = host.systemd.services.vaultwarden-cert-reload.script or "";
            envTemplate = host.sops.templates."vaultwarden-app.env" or { };
            smtpSecret = host.sops.secrets.vaultwarden_smtp_password or { };
            # The pod's own files, read as text the way ntfy-invariants reads its own: path
            # concatenation, never interpolation.
            compose = builtins.readFile ./app/vaultwarden/compose.yaml;
            nginx = builtins.readFile ./app/vaultwarden/config/nginx.conf;
            recipe = builtins.readFile ./app/vaultwarden/image.nix;
            inCompose = s: lib.hasInfix s compose;
            inNginx = s: lib.hasInfix s nginx;
            problems =
              lib.optional (host.containers ? vaultwarden)
                "the lane-1 container is still declared — container and pod would run one peer twice and share one tree"
              ++ lib.optional (!(pod.enable or false))
                "the vaultwarden pod is not enabled"
              ++ lib.optional ((pod.netbird.keyFile or null) != null || host.sops.secrets ? vaultwarden_nb_setup_key)
                "a setup key is declared — the identity is carried, and a key could enrol a second peer"
              ++ lib.optional (!(host.manamesh.identityCarry ? vaultwarden)
                  || (unit.environment.NB_SETUP_KEY or "") != "none-the-identity-is-carried")
                "the identity carry is not declared for this pod — its sidecar could start on an empty volume with nothing to stop it enrolling (modules/identity-carry.nix)"
              ++ lib.optional (!(builtins.elem "manamesh-pod-vaultwarden.service" (carry.requiredBy or [ ]))
                  || !(lib.hasInfix "/var/lib/nixos-containers/vaultwarden/var/lib/netbird-vaultwarden/config.json manamesh-vaultwarden_nb-state manamesh-vaultwarden nb-state container@vaultwarden.service" (carry.serviceConfig.ExecStart or "")))
                "the carry does not take the container's identity into the volume compose names (project manamesh-vaultwarden, key nb-state) before the pod"
              ++ lib.optional (!(inCompose "hostname: vaultwarden") || !(inCompose "NB_HOSTNAME: vaultwarden")
                  || !(inCompose "- nb-state:/var/lib/netbird"))
                "the peer name or its state moved — the DNS record, the Gatus row and acc_vaultwarden's grant all key on `vaultwarden`"
              ++ lib.optional (!(lib.hasInfix ''trackedTag = "*.*.*";'' recipe)
                  || !(lib.hasInfix ''versionFrom = "tag";'' recipe))
                "the recipe left its tracked shape — the press would no longer move the vault (update-guide.md §Vendor recipes, the version-tag class)"
              ++ lib.optional (!(inCompose ''user: "1300:1300"''))
                "the app does not run as uid 1300 — the tree is 1300's, and the image's default is root"
              ++ lib.optional (!(builtins.elem "d /var/lib/vaultwarden 0700 1300 1300 -" host.systemd.tmpfiles.rules)
                  || !(builtins.elem "Z /var/lib/vaultwarden - 1300 1300 -" host.systemd.tmpfiles.rules))
                "the tree's tmpfiles owner is not 1300 (d and Z) — the uid lockstep with compose is broken"
              ++ lib.optional (!(inCompose "- /var/lib/vaultwarden:/data"))
                "the tree is not at the image's /data — the vault would start empty, on an anonymous volume"
              ++ lib.optional (!(lib.hasSuffix "/app/vaultwarden/secrets.yaml" (toString (smtpSecret.sopsFile or "")))
                  || (envTemplate.content or "") != "SMTP_PASSWORD=${host.sops.placeholder.vaultwarden_smtp_password or "?"}"
                  || pod.environmentFiles or [ ] != [ (envTemplate.path or "?") ])
                "the env file is not exactly the SMTP password from app/vaultwarden/secrets.yaml — mail would break, or another key (an ADMIN_TOKEN would open /admin) rides along"
              ++ lib.optional (!(inCompose "SMTP_PASSWORD: \${SMTP_PASSWORD:?") || inCompose "/run/secrets" || inCompose "ADMIN_TOKEN:")
                "compose does not take the password from the unit's env file, binds a path sops manages, or sets ADMIN_TOKEN"
              ++ lib.optional (!(inCompose "DOMAIN: https://vaultwarden.manamesh.org"))
                "DOMAIN is not the front door — WebAuthn/2FA origins and Send links would break"
              ++ lib.optional (!(inCompose ''SIGNUPS_ALLOWED: "false"'') || !(inCompose ''PUSH_ENABLED: "false"'')
                  || !(inCompose ''SHOW_PASSWORD_HINT: "false"''))
                "a closed setting opened — signups, the bitwarden.com push relay or password hints (ADR-0035)"
              ++ lib.optional (!(inCompose "SMTP_HOST: smtp.eu.mailgun.org") || !(inCompose ''SMTP_PORT: "587"'')
                  || !(inCompose "SMTP_SECURITY: starttls") || !(inCompose "SMTP_USERNAME: vaultwarden@mg.manamesh.org"))
                "the SMTP settings moved off the container's — new-device mail and Emergency Access invites would stop"
              ++ lib.optional (!(inCompose "ROCKET_ADDRESS: 127.0.0.1") || !(inCompose ''ROCKET_PORT: "8080"'')
                  || !(inNginx "upstream vaultwarden_app { server 127.0.0.1:8080; }"))
                "vaultwarden's bind and nginx's upstream disagree — the proxy would answer 502 with every container up"
              ++ lib.optional (!(inNginx "proxy_set_header Upgrade           $http_upgrade;")
                  || !(inNginx "proxy_set_header Connection        $connection_upgrade;")
                  || !(inNginx "proxy_buffering         off;"))
                "the live-sync WebSocket (/notifications/hub) is not upgraded and streamed — the apps would stop syncing live"
              ++ lib.optional (!(inNginx "client_max_body_size 525M;"))
                "the body limit is not 525M — attachments and Sends above nginx's 1M default would be refused"
              ++ lib.optional (!(inCompose ''test: ["CMD", "/healthcheck.sh"]''))
                "the app has no health check — a hung vault would stay `running` and hosts_msa2 green (container-health-check)"
              ++ lib.optional (!(lib.hasInfix ''units="manamesh-pod-vaultwarden.service"'' backupScript)
                  || lib.hasInfix "container@vaultwarden" backupScript)
                "the kopia job does not stop the POD — it would snapshot a live vault"
              ++ lib.optional (!(lib.hasInfix "docker exec vaultwarden-nginx nginx -s reload" certReload)
                  || !(host.systemd.paths ? vaultwarden-cert-reload))
                "the cert reload does not reach the pod's nginx — a renewed wildcard would not be served until a restart";
          in
          pkgs.runCommand "vaultwarden-invariants"
            { env.PROBLEMS = nixpkgs.lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "vaultwarden pod invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: one peer, carried; the tree at /data under 1300 in lockstep; the SMTP password alone from the host's env file; the container's settings, door and health check; the backup stops the pod"
            touch $out
          '';

        # The Kopia wrapper's SERVICE-DIALECT resolution (hosts/msa2/backups.nix,
        # ADR-0080 rule 4 + ADR-0011). The wrapper tolerates a missing unit and calls it a
        # "cold snapshot" — correct for an off-mode game pod, and a LIE for a lane-1
        # service whose container is running while its pod unit no longer exists: it would
        # snapshot a live SQLite mid-write, exit 0 and keep backups_nightly green.
        #
        # Both branches are proven here against the REAL module rather than a copy of its
        # logic, using extendModules to ask the same host the same question in three
        # shapes — because the container branch has no live caller (vaultwarden was its only
        # one, from 2026-08-29 until it left lane 1 on 2026-11-25), and a branch that has
        # never executed is unshipped code. The third shape forces the GUARD's sad path,
        # which is the half that actually prevents the next migration from reintroducing
        # this.
        backups-service-dialect-test =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            base = self.nixosConfigurations.msa2;

            # msa2 with a job naming a service this host does not run in EITHER dialect.
            stranded = base.extendModules {
              modules = [{
                manamesh.backups.jobs.nosuchservice = {
                  msa2Paths = [ "/var/lib/nosuchservice" ];
                  at = "03:59";
                };
              }];
            };

            # msa2 with a job for a service it runs as a lane-1 CONTAINER: no lane-1 service
            # holds a job since vaultwarden's move ([[vaultwarden-docker]]), so the branch is
            # asked through a stand-in, as before its first caller. exit stays in lane 1 by
            # decision (its NixOS integration is the service — ADR-0080) and has no job of its own.
            asContainer = base.extendModules {
              modules = [{
                manamesh.backups.jobs.exit = {
                  msa2Paths = [ "/var/lib/exit-standin" ];
                  at = "03:58";
                };
              }];
            };

            scriptOf = cfg: svc:
              pkgs.writeText "kopia-backup-${svc}.sh"
                cfg.config.systemd.services."kopia-backup-${svc}".script;

            # The guard's verdict, reduced to the one bit the test needs.
            guardFires = builtins.any
              (a: !a.assertion && builtins.match ".*nosuchservice.*" a.message != null)
              stranded.config.assertions;
          in
          pkgs.runCommand "backups-service-dialect-test"
            {
              # craig is lane-2 DESIGNATED, so it stays a pod for the life of the arc —
              # a stable stand-in. (vaultwarden was this example until it migrated to lane 1,
              # and this gate correctly reddened the moment it did.)
              env.AS_POD = scriptOf base "craig";
              # The container branch, through the stand-in job above.
              env.AS_CONTAINER = scriptOf asContainer "exit";
              env.GUARD_FIRES = if guardFires then "yes" else "no";
            } ''
            fail() { echo "FAIL: $*" >&2; exit 1; }

            # 1. lane 2: the pod dialect, unchanged.
            grep -q 'units="manamesh-pod-craig\.service"' "$AS_POD" \
              || fail "a pod service did not resolve to manamesh-pod-<svc>: $(grep -o 'units="[^"]*"' "$AS_POD")"

            # 2. lane 1: the container dialect, and NOT a stale pod unit alongside it.
            grep -q 'units="container@exit\.service"' "$AS_CONTAINER" \
              || fail "a container service did not resolve to container@<svc>: $(grep -o 'units="[^"]*"' "$AS_CONTAINER")"
            grep -q 'manamesh-pod-exit\.service' "$AS_CONTAINER" \
              && fail "a container service still names its retired pod unit — the stop would no-op and the snapshot would run LIVE"

            # 3. the guard's sad path: a stranded job must FAIL the build, not snapshot live.
            [ "$GUARD_FIRES" = yes ] \
              || fail "a job naming no declared pod or container did not trip the assertion"

            echo "ok: pod -> manamesh-pod-<svc>, container -> container@<svc>, stranded job -> build failure"
            touch $out
          '';

        # How far a backup is ([[kopia-backup-progress]], ADR-0011's amendment of 2026-12-02): estate-lib's
        # kopia-snapshot-check.nix — the hosts' own kopia through the helper every backup unit on msa2 and
        # nas snapshots with, measured against kopia's own summaries, and those units through it and none
        # around it — then hoststats' own reader over the files its runs left; so a press that moves kopia
        # to a progress line in other words reds here. What each half holds, and its teeth, are its file's
        # header.
        kopia-progress =
          let
            lib = nixpkgs.lib;
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            unitScripts = host: prefix: lib.mapAttrsToList
              (name: unit: { name = "${host}-${name}"; script = unit.script or ""; })
              (lib.filterAttrs (name: _: lib.hasPrefix prefix name)
                self.nixosConfigurations.${host}.config.systemd.services);
          in
          import ./modules/kopia-progress-check.nix {
            inherit pkgs;
            hoststats = ./hosts/msa2/hoststats/hoststats.py;
            helperCheck = import "${estate-lib}/kopia-snapshot-check.nix" {
              inherit pkgs;
              inherit (self.nixosConfigurations.msa2.pkgs) kopia;
              inherit (self.nixosConfigurations.msa2.config.manamesh.kopiaClient) snapshot;
              unitScripts = unitScripts "msa2" "kopia-backup-" ++ unitScripts "nas" "kopia-backup-nas-";
              minUnits = 20;
            };
          };

        # The page rule's refusals (modules/nginx-page-revalidate.nix, [[stale-page-shell]]).
        # The happy paths are the real estate: msa2's nginx seats and nginx containers evaluate
        # clean in `msa2` above, gitlab-runner's TCP-only forwarder among them. What is forced
        # here is each way a page could leave without the rule: a lane-2 seat that does not
        # mount it, a lane-2 seat whose whole nginx.conf serves HTTP, and a lane-1 container
        # whose nginx does not include it. Each must fail the build.
        nginx-page-revalidate-refusals =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            base = self.nixosConfigurations.msa2;
            forced = base.extendModules {
              modules = [{
                manamesh.pods.unruled-seat = {
                  enable = true;
                  dir = ./modules/nginx-page-revalidate/unruled-seat;
                };
                manamesh.pods.http-config-seat = {
                  enable = true;
                  dir = ./modules/nginx-page-revalidate/http-config-seat;
                };
                containers.unruled-nginx.config = {
                  nixpkgs.pkgs = base.pkgs; # the host's set, as every estate container does
                  system.stateVersion = "25.11";
                  services.nginx.enable = true;
                };
              }];
            };
            refused = prefix: lib.any
              (a: !a.assertion && lib.hasPrefix prefix a.message)
              forced.config.assertions;
            verdict = prefix: if refused prefix then "refused" else "PASSED";
          in
          pkgs.runCommand "nginx-page-revalidate-refusals"
            {
              env.SEAT = verdict "manamesh.pods.unruled-seat: compose.yaml has 1 nginx seat(s)";
              env.WHOLE = verdict "manamesh.pods.http-config-seat: compose.yaml has 1 nginx seat(s)";
              env.CTR = verdict "containers.unruled-nginx: its nginx does not load the estate's page rule";
            } ''
            echo "unruled lane-2 seat: $SEAT; lane-2 seat serving HTTP from a whole nginx.conf: $WHOLE; unruled lane-1 nginx: $CTR"
            [ "$SEAT" = refused ] && [ "$WHOLE" = refused ] && [ "$CTR" = refused ] || {
              echo "a page could leave an estate nginx without the page rule and the build would pass" >&2
              exit 1
            }
            touch $out
          '';

        # The ambiguous-path rule's refusals (modules/nginx-ambiguous-paths.nix,
        # [[nginx-ambiguous-paths-refused]]). The happy path is the real estate: every pod and
        # container msa2 runs evaluates clean in `msa2` above — the gateway's own image and
        # gitlab-runner's TCP-only forwarder among them. What is forced here is each way a server
        # could answer without the rule: a lane-2 server that does not open with it, a seat that does
        # not mount it, the rule after a server's own `return` or on a one-line server, an unruled
        # server in a folder a pod binds, and a lane-1 virtual host without it. Each must fail the
        # evaluation, and for its own reason: the refusal must name the server it found.
        nginx-ambiguous-paths-refusals =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            base = self.nixosConfigurations.msa2;
            forced = base.extendModules {
              modules = [{
                manamesh.pods.unruled-server = {
                  enable = true;
                  dir = ./modules/nginx-ambiguous-paths/unruled-server;
                };
                manamesh.pods.unmounted-rule = {
                  enable = true;
                  dir = ./modules/nginx-ambiguous-paths/unmounted-rule;
                };
                manamesh.pods.include-late = {
                  enable = true;
                  dir = ./modules/nginx-ambiguous-paths/include-late;
                };
                manamesh.pods.folder-server = {
                  enable = true;
                  dir = ./modules/nginx-ambiguous-paths/folder-server;
                };
                containers.unruled-vhost.config = {
                  nixpkgs.pkgs = base.pkgs; # the host's set, as every estate container does
                  system.stateVersion = "25.11";
                  services.nginx.enable = true;
                  services.nginx.appendHttpConfig = "include ${base.config.manamesh.nginxPageRevalidate};";
                  services.nginx.virtualHosts."unruled.example".extraConfig = "add_header X-Fixture yes;";
                };
              }];
            };
            refused = prefix: reason: lib.any
              (a: !a.assertion && lib.hasPrefix prefix a.message && lib.hasInfix reason a.message)
              forced.config.assertions;
            verdict = prefix: reason: if refused prefix reason then "refused" else "PASSED";
          in
          pkgs.runCommand "nginx-ambiguous-paths-refusals"
            {
              env.SERVER = verdict "manamesh.pods.unruled-server: 2 nginx server(s)"
                "do not open with the estate's ambiguous-path rule: config/nginx.conf:6.";
              env.MOUNT = verdict "manamesh.pods.unmounted-rule: 1 nginx server(s)"
                ", and its compose does not mount the rule.";
              env.LATE = verdict "manamesh.pods.include-late: 2 nginx server(s)"
                "do not open with the estate's ambiguous-path rule: config/nginx.conf:2, config/nginx.conf:7.";
              env.FOLDER = verdict "manamesh.pods.folder-server: 2 nginx server(s)"
                "do not open with the estate's ambiguous-path rule: config/sites/extra.conf:2.";
              env.VHOST = verdict "containers.unruled-vhost: its nginx virtual host \"unruled.example\""
                "does not open with the estate's";
            } ''
            echo "lane-2 server without the rule: $SERVER; seat that does not mount it: $MOUNT; rule after a return or on a one-line server: $LATE; unruled server in a bound folder: $FOLDER; lane-1 vhost without it: $VHOST"
            for v in "$SERVER" "$MOUNT" "$LATE" "$FOLDER" "$VHOST"; do
              [ "$v" = refused ] || {
                echo "an estate nginx could answer a path read two ways without the rule and the build would pass" >&2
                exit 1
              }
            done
            touch $out
          '';

        # The images' package set's refusals ([[images-own-pin]], ADR-0080's amendment of 2026-11-23;
        # modules/images-overlay.nix). The happy path is the real estate: every image msa2 loads is
        # marked, or `msa2` above would not evaluate. What is forced here is an image built from the
        # hosts' set — in a pod, and among the CI images — and each must be refused by name; without
        # the refusal a recipe called with `{ inherit pkgs; }` passes every gate, and no store path
        # shows it until the hosts' next release moves that image with them.
        image-set-refusals =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            base = self.nixosConfigurations.msa2;
            fromHostsSet = name: base.pkgs.dockerTools.streamLayeredImage {
              inherit name;
              tag = "ci";
              contents = [ base.pkgs.busybox ];
            };
            forced = base.extendModules {
              modules = [{
                manamesh.pods.hosts-set-image = {
                  enable = true;
                  dir = ./tests/pod-image-load/shared;
                  images = [ (fromHostsSet "t-shared") ];
                };
                manamesh.ciImages = [ (fromHostsSet "t-hosts-ci") ];
              }];
            };
            refused = prefix: lib.any
              (a: !a.assertion && lib.hasPrefix prefix a.message)
              forced.config.assertions;
            verdict = prefix: if refused prefix then "refused" else "PASSED";
          in
          pkgs.runCommand "image-set-refusals"
            {
              env.POD = verdict "manamesh.pods.hosts-set-image: image t-shared is not built from the images' package set";
              env.CI = verdict "manamesh.ciImages: t-hosts-ci:ci is not built from the images' package set";
            } ''
            echo "a pod's image from the hosts' set: $POD; a CI image from the hosts' set: $CI"
            [ "$POD" = refused ] && [ "$CI" = refused ] || {
              echo "an image built from the hosts' package set would pass the gate and move with their next release" >&2
              exit 1
            }
            touch $out
          '';

        # Every flake host's LAN side (modules/base.nix, ADR-0068 #6): the mesh's port and
        # nothing else. Walked over each host's RENDERED firewall, the egress test's way — the
        # accept set is what the firewall module emits, so a door another module opens (an
        # openFirewall, an extraCommands line, a chain hung off INPUT) reds here by host and
        # rule. The hosts are the flake's own, so a new one is walked the day it exists; the
        # mesh's port and interface are each host's agent as declared. A firewall this walk
        # cannot read is red, never green.
        host-lan-accept-test =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            hosts = pkgs.writeText "host-lan-accept.json" (builtins.toJSON (builtins.mapAttrs
              (_: host: {
                start = host.config.systemd.services.firewall.serviceConfig.ExecStart;
                meshPort = host.config.manamesh.netbirdHost.wireguardPort;
                meshIface = host.config.services.netbird.clients.mesh.interface;
              })
              self.nixosConfigurations));
          in pkgs.runCommand "host-lan-accept-test"
            { env.PYTHONDONTWRITEBYTECODE = "1"; env.HOSTS_JSON = hosts; } ''
            cd ${./modules/base}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The container->LAN policy (hosts/msa2/container-egress.nix, ADR-0068). Asserted
        # against the RENDERED unit script rather than the .nix source, and by WALKING
        # the rules for a table of destinations rather than checking that any particular
        # rule exists — because the failure this gate exists for was invisible to both
        # weaker forms. The file enumerated the gear from the controller's inventory,
        # implemented that list faithfully, and still left the switch's second management
        # leg reachable from every pod. What is pinned is the verdict for an address
        # nobody wrote down. The third chain (the host itself, ADR-0068 #3) is its own
        # unit, walked the same way — with the mesh port as evaluated, so the suite also
        # checks that the one door is the port the host's agent listens on. The fourth
        # (the mesh as msa2, #4) is walked with the mesh interface as evaluated, and the
        # unit's preStop is read too: a chain its stop leaves behind is red.
        container-egress-policy-test =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            msa2 = self.nixosConfigurations.msa2.config;
            rendered = pkgs.writeText "manamesh-container-egress-rules"
              msa2.systemd.services.manamesh-container-egress.script;
            hostRendered = pkgs.writeText "manamesh-host-doors-rules"
              msa2.systemd.services.manamesh-host-doors.script;
            stopRendered = pkgs.writeText "manamesh-container-egress-prestop"
              msa2.systemd.services.manamesh-container-egress.preStop;
          in pkgs.runCommand "container-egress-policy-test"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.EGRESS_RULES = rendered;
              env.EGRESS_PRESTOP = stopRendered;
              env.HOST_RULES = hostRendered;
              env.MESH_PORT = toString msa2.manamesh.netbirdHost.wireguardPort;
              # msa2's own mesh interface, as its NetBird client is declared: the fourth
              # chain keys on it, and the suite checks the rules name THIS one.
              env.MESH_IFACE = msa2.services.netbird.clients.mesh.interface;
              # The chains the module says it installs, as the fence's reporter is handed
              # them: the suite holds this list and the two scripts to each other.
              env.FENCE_HOOKS = nixpkgs.lib.concatMapStringsSep " "
                (h: "${h.family}:${h.parent}:${h.chain}") msa2.manamesh.containerEgress.hooks;
            } ''
            cd ${./hosts/msa2/container-egress}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The fence's own failure signal (the row mesh_container-fence, ADR-0068): every
        # answer of the look fired against a stand-in for msa2 — a container that reaches
        # the mesh as msa2, a chain that lost its hook, a docker that could not run the
        # knock, a far end that answers nobody, and the bound on a look that cannot be made.
        # None of it can be summoned on the estate without opening the fence.
        container-fence-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "container-fence-check-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/container-fence-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # ...and the one branch its reporter's shell adds: a checker that crashed is said on
        # the row at once, and the unit never fails over a push.
        container-fence-reporter-tests = import ./hosts/msa2/container-fence-reporter-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The relays and the lookup that draws them (the row mesh_relays, [[mesh-relay-row]]): every
        # answer of the look is fired against stand-ins by its suite in estate-lib's
        # mesh-relay-check/, which runs when msa2 builds the checker (ADR-0096) — so this gate runs
        # it in msa2's system. Here, the one branch its reporter's shell adds, as for the fence above.
        mesh-relay-reporter-tests = import ./hosts/msa2/mesh-relay-reporter-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The resolver lines in each host's deploy health check (estate-lib's own-resolver.nix,
        # ADR-0105), their failure fired at build: every host's own line — msa2, nas and kopia,
        # each taken from its configuration — and each of msa2's lane-1 containers', each the very
        # line its host runs, in the health check's own script (modules/deploy-pull/health.nix),
        # here where no resolver answers and no container runs, must fail — a host's as
        # resolvectl's own refusal, a container's as systemd-run's, each named by the script's
        # trap, never as a command that could not be found. That they pass where unbound answers
        # is read at each host's landing, and that they fail with unbound stopped is read by hand,
        # on msa2 (Daniel, 2026-11-30: "a") and on nas ([[own-resolver-nas-kopia]]) — a container's
        # on claudeusage ([[own-resolver-lane1]]).
        own-resolver-health-line =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
              lib = nixpkgs.lib;
              resolverOf = host: self.nixosConfigurations.${host}.config.manamesh.ownResolver;
              health = import ./modules/deploy-pull/health.nix { inherit pkgs; };
              lines = lib.concatMap (host:
                [{ what = host; script = health (resolverOf host).healthCheck; says = "/bin/resolvectl query"; }]
                ++ lib.mapAttrsToList (name: line: {
                  what = "the container ${name}";
                  script = health line;
                  says = "/bin/systemd-run --machine=${name} ";
                }) (resolverOf host).containerHealthChecks)
                (lib.attrNames self.nixosConfigurations);
          in
          assert lib.assertMsg (lib.all (host: (resolverOf host).enable) (lib.attrNames self.nixosConfigurations))
            "checks.own-resolver-health-line: a host runs no resolver of its own (modules/base.nix turns it on for every host), so its line would not be fired";
          assert lib.assertMsg ((resolverOf "msa2").containerHealthChecks != { })
            "checks.own-resolver-health-line: msa2 has no lane-1 container with a resolver of its own, so no container's line would be fired";
          pkgs.runCommand "own-resolver-health-line" { } ''
            fire() {  # what, its script, the command the script's trap must name
              rc=0; said=$("$2" 2>&1) || rc=$?
              printf '%s: %s\n' "$1" "$said"
              case "$rc" in
                0) echo "FAIL: $1's resolver line passed where no resolver answers"; exit 1 ;;
                126|127) echo "FAIL: $1's resolver line could not run its command (exit $rc)"; exit 1 ;;
              esac
              case "$said" in
                *"failed (exit $rc): "*"$3"*) ;;
                *) echo "FAIL: $1's script failed, but not on its resolver line"; exit 1 ;;
              esac
              echo "ok: $1's resolver line fails where no resolver answers (exit $rc)"
            }
            ${lib.concatMapStrings (l: ''
              fire ${lib.escapeShellArg l.what} ${l.script} ${lib.escapeShellArg l.says}
            '') lines}
            touch $out
          '';

        # The LAN-side read-back (the row hosts_lan-accept, ADR-0068 #9): every road to a box's
        # table read well and badly, a door red at once and remembered while its box is dark,
        # an unread box held and then red by name, the wall never red for being dark — and the
        # reporter's arguments as msa2 renders them, held to the estate's eight boxes. The walk
        # is the gate's own (modules/base/lan_accept.py, put on the path, never copied).
        lan-accept-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "lan-accept-check-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.PYTHONPATH = "${./modules/base}";
              env.LAN_ACCEPT_ARGS = self.nixosConfigurations.msa2.config.manamesh.lanAcceptReporter.args;
            } ''
            cd ${./hosts/msa2/lan-accept-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The doors watch on the network gear (LAN #21, ADR-0004 #7): every branch of the judge against
        # fakes, the estate's doors.nix as it loads, msa2's roads to every lookout — and the probe run
        # for real here, where no door answers, its keys held to the judge's, exactly.
        lan-gear-doors-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "lan-gear-doors-tests"
            {
              nativeBuildInputs = [ pkgs.bash pkgs.coreutils pkgs.gawk pkgs.jq pkgs.shellcheck ];
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.LAN_GEAR_DOORS_JSON = builtins.toFile "lan-gear-doors.json" (builtins.toJSON (import ./control/lan/doors.nix));
              env.LAN_GEAR_DOORS_ARGS = self.nixosConfigurations.msa2.config.manamesh.lanGearDoors.args;
              env.GEAR_DOORS_PROBE = "${./modules/gear-doors/probe.sh}";
            } ''
            shellcheck ${./modules/gear-doors/probe.sh}
            cd ${./hosts/msa2/lan-gear-doors}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # ...and the one branch its reporter's shell adds: a checker that crashed is said on
        # the row at once, and the unit never fails over a push.
        lan-accept-reporter-tests = import ./hosts/msa2/lan-accept-reporter-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The agent box's two doors (ADR-0095 §4; the row services_obsidianai-doors): squid and nginx,
        # msa2's own builds — the ones the doors' images carry — run here on the pods' own files
        # against a stand-in API behind TLS: every refusal before a connection, the router's list, a
        # name with a public and a loopback address, the token put in a stand-in's place, a reload's
        # new list, a certificate from the wrong CA. A press that moves either program into reading a
        # line differently reds its own merge request. Then the check's, the router reader's and the
        # credential files' every branch against fakes, and msa2's rendered arguments parsed by the
        # check's own parser. The router reader imports the gear watch's SNMP code, never a copy.
        obsidianai-doors =
          let pkgs = self.nixosConfigurations.msa2.pkgs;
          in pkgs.runCommand "obsidianai-doors-tests"
            {
              nativeBuildInputs = [ pkgs.bash pkgs.coreutils pkgs.gnugrep pkgs.gnused ];
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.PYTHONPATH = "${./hosts/msa2/lan-gear-doors}";
              env.OBSIDIANAI_DOORS_CHECK_ARGS = self.nixosConfigurations.msa2.config.manamesh.obsidianaiDoors.checkArgs;
              # the squid and the nginx the two doors' images ship, from the images' set like the
              # images themselves; the rest drives the test from the hosts' set
              env.SQUID_PKG = "${imagePkgs.squid}";
              env.NGINX_PKG = "${imagePkgs.nginx}";
              env.PYTHON_PKG = "${pkgs.python3}";
              env.OPENSSL_PKG = "${pkgs.openssl.bin}";
              env.CURL_PKG = "${pkgs.curl.bin}";
              env.SQUID_CONF = "${./app/obsidianai-squid/config/squid.conf}";
              env.NGINX_CONF = "${./app/obsidianai-gateway/config/nginx.conf}";
              env.FORWARD_CONF = "${./app/obsidianai-gateway/config/forward.conf}";
              env.TODOIST_CONF = "${./app/obsidianai-gateway/config/todoist.conf}";
              # what the gateway's pod makes before it starts, as msa2 renders it
              env.OBSIDIANAI_GATEWAY_PRESTART =
                self.nixosConfigurations.msa2.config.systemd.services.manamesh-pod-obsidianai-gateway.preStart;
              # the gateway's reload as msa2 renders it: what starts it, its limit, its run's own text
              env.OBSIDIANAI_RELOAD_PATH_UNIT =
                self.nixosConfigurations.msa2.config.systemd.units."obsidianai-gateway-standins.path".text;
              env.OBSIDIANAI_RELOAD_UNIT =
                self.nixosConfigurations.msa2.config.systemd.units."obsidianai-gateway-standins.service".text;
              env.OBSIDIANAI_RELOAD_SCRIPT =
                self.nixosConfigurations.msa2.config.systemd.services.obsidianai-gateway-standins.script;
              env.UPSTREAM_PY = "${./hosts/msa2/obsidianai-doors/stand_in_api.py}";
            } ''
            cd ${./hosts/msa2/obsidianai-doors}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            bash ./doors-configs-test.sh
            touch $out
          '';

        # ...and the one branch the doors check's shell adds: a checker that crashed is said on the
        # row at once, and the unit never fails over a push.
        obsidianai-doors-report = import ./hosts/msa2/obsidianai-doors-report-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The agent's box (ADR-0095 §1, §5, §9; the row services_obsidianai-box): the gate builds its guest
        # with msa2's toplevel and cannot boot it ([[gate-boots-a-vm]]), so this fires what can be fired
        # without one — the guest job's judges and stream; the launcher's every way a request can go,
        # against stand-ins for the monitor, the share daemons, the relays and the gateway; the self-test's
        # look and its profile list from obsidianai's own file; and msa2's rendered launcher configuration
        # and check arguments, read by the launcher's and the check's own code.
        obsidianai-box =
          let pkgs = self.nixosConfigurations.msa2.pkgs;
              box = self.nixosConfigurations.msa2.config.manamesh.obsidianaiBox;
              python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
          in pkgs.runCommand "obsidianai-box-tests"
            {
              nativeBuildInputs = [ pkgs.coreutils pkgs.findutils ];
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.VAULT_PROFILES = "${./app/obsidianai/config/vault-profiles.yaml}";
              env.OBSIDIANAI_BOX_CONFIG = "${box.launcherConfig}";
              env.OBSIDIANAI_BOX_CHECK_ARGS = box.checkArgs;
              # the launcher unit's writable paths, each a mount of its own: a tree parks by a rename
              env.OBSIDIANAI_BOX_RW_PATHS = toString
                self.nixosConfigurations.msa2.config.systemd.services."obsidianai-box@".serviceConfig.ReadWritePaths;
              # what starts the gateway's reload: the flag the launcher leaves must be the one it watches
              env.OBSIDIANAI_RELOAD_PATH_UNIT =
                self.nixosConfigurations.msa2.config.systemd.units."obsidianai-gateway-standins.path".text;
            } ''
            cd ${./app/obsidianai-box/job}
            ${python}/bin/python3 -W error::ResourceWarning -m unittest -v test_box_job
            cd ${./hosts/msa2/obsidianai-box}
            PYTHONPATH=${./hosts/msa2/obsidianai-doors} ${python}/bin/python3 -W error::ResourceWarning \
              -m unittest -v test_launcher test_box_check
            touch $out
          '';

        # ...and the one branch the box self-test's shell adds, as for the doors' above.
        obsidianai-box-report = import ./hosts/msa2/obsidianai-box-report-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # msa2's room-delete socket for obsidianai's ended workspaces, and the day-later wipe (ADR-0030, amended
        # 2026-12-02 and 2026-12-04; ADR-0068 #14; hosts/msa2/matrix-room-delete.nix). The handler's and the
        # driver's every way a close and a wipe can go, against a stand-in Synapse and a stand-in docker: each
        # room's outcome, the close without the purge, the wipe of a closed room only once a day has passed and
        # only of a room nobody is in, the refusals of what is no workspace, every failure and its exit, a wipe
        # that could not look failing, the token kept and replaced, the helper's older devices dropped, a request
        # of any other shape refused whole, the password never on a command line. Then, by evaluation of msa2's own
        # configuration, the path itself: the socket msa2 listens on is the one the api unit is handed, its folder is
        # bound read-only into obsidianai's container and no other, its group is the api unit's alone inside, by the
        # same number on both sides, and its folder exists before the container that binds it starts — made at
        # sysinit, and the socket pulled into the container's own start (1a73c905's landing rolled back without);
        # and the wipe runs: its timer is wanted, on a calendar, and runs the handler's wipe on the same configuration
        # after Synapse's pod, with a bound on its run.
        matrix-room-delete =
          let
            pkgs = self.nixosConfigurations.msa2.pkgs;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            rd = host.manamesh.matrixRoomDelete;
            sock = host.systemd.sockets.matrix-room-delete;
            ctr = host.containers.obsidianai;
            ctrUnit = host.systemd.services."container@obsidianai";
            api = ctr.config.systemd.services.obsidianai-api;
            worker = ctr.config.systemd.services.obsidianai-worker;
            bind = ctr.bindMounts.${rd.socketDir} or null;
            others = lib.attrNames (lib.filterAttrs
              (name: c: name != "obsidianai" && lib.any (b: (b.hostPath or null) == rd.socketDir) (lib.attrValues c.bindMounts))
              host.containers);
            groups = u: u.serviceConfig.SupplementaryGroups or [ ];
            wipe = host.systemd.services.matrix-room-wipe;
            wipeTimer = host.systemd.timers.matrix-room-wipe;
            problems =
              lib.optional (sock.socketConfig.ListenStream != rd.socket)
                "msa2's socket listens on ${sock.socketConfig.ListenStream}, not on ${rd.socket}"
              ++ lib.optional (sock.socketConfig.SocketGroup != rd.clientGroup || sock.socketConfig.SocketMode != "0660")
                "the socket admits more than root and ${rd.clientGroup}"
              ++ lib.optional (bind == null || (bind.hostPath or null) != rd.socketDir || !(bind.isReadOnly or false))
                "obsidianai's container does not bind ${rd.socketDir} read-only"
              ++ lib.optional (others != [ ])
                "${lib.concatStringsSep ", " others} bind the room-delete socket's folder too — obsidianai's alone"
              ++ lib.optional ((api.environment.MATRIX_ROOM_DELETE_SOCKET or "") != rd.socket)
                "the api unit is not handed ${rd.socket} (MATRIX_ROOM_DELETE_SOCKET)"
              ++ lib.optional (!(builtins.elem rd.clientGroup (groups api)))
                "the api unit, where the bot ends a workspace, is not in ${rd.clientGroup}"
              ++ lib.optional (builtins.elem rd.clientGroup (groups worker))
                "the worker unit is in ${rd.clientGroup} — the api unit's alone"
              ++ lib.optional ((ctr.config.users.groups.${rd.clientGroup}.gid or null) != rd.clientGid
                               || (host.users.groups.${rd.clientGroup}.gid or null) != rd.clientGid)
                "${rd.clientGroup} is not ${toString rd.clientGid} on msa2 and in the container alike"
              ++ lib.optional (!(builtins.elem "matrix-room-delete.socket" ctrUnit.wants
                                 && builtins.elem "matrix-room-delete.socket" ctrUnit.after))
                "obsidianai's container does not pull the socket into its own start (Wants= and After=): a switch starts it in a transaction of its own, and nspawn refuses a bind whose source is missing — 1a73c905 rolled back so on 2026-12-02"
              ++ lib.optional (!(lib.any (r: lib.hasPrefix "d ${rd.socketDir} " r) host.systemd.tmpfiles.rules))
                "${rd.socketDir} is not made at sysinit (tmpfiles), so obsidianai's container would wait on the socket unit to start at all"
              ++ lib.optional (!(builtins.elem "timers.target" wipeTimer.wantedBy) || (wipeTimer.timerConfig.OnCalendar or null) == null)
                "matrix-room-wipe.timer is not wanted by timers.target on a calendar — a closed room would stay on Synapse for good"
              ++ lib.optional (!(lib.hasSuffix "--config ${rd.handlerConfig} wipe" wipe.serviceConfig.ExecStart))
                "matrix-room-wipe.service does not run the handler's wipe on the handler's own configuration"
              ++ lib.optional (!(builtins.elem "manamesh-pod-matrix.service" wipe.after))
                "matrix-room-wipe.service is not ordered after Synapse's pod"
              ++ lib.optional ((wipe.serviceConfig.Type or "") != "oneshot" || !(wipe.serviceConfig ? TimeoutStartSec))
                "matrix-room-wipe.service is no oneshot with a TimeoutStartSec — a stuck wipe would hold its lock unbounded"
              ++ lib.optional (rd.wipeAfter != 86400)
                "a closed room is wiped after ${toString rd.wipeAfter} s, not the day Daniel set (2026-12-04)";
          in
          pkgs.runCommand "matrix-room-delete-tests"
            {
              nativeBuildInputs = [ pkgs.coreutils ];
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.PROBLEMS = lib.concatStringsSep "\n  - " problems;
            } ''
            if [ -n "$PROBLEMS" ]; then
              echo "the room-delete socket's path is not what msa2 declares:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            cd ${./hosts/msa2/matrix-room-delete}
            ${pkgs.python3}/bin/python3 -W error::ResourceWarning -m unittest -v test_room_delete
            # the configuration msa2 renders holds every key the handler reads, and the driver it names
            ${pkgs.python3}/bin/python3 - ${rd.handlerConfig} <<'EOF'
            import json, os, sys
            with open(sys.argv[1]) as fh:
                c = json.load(fh)
            keys = {"docker", "container", "driver", "password_file", "token_file", "lock_file", "docker_config",
                    "server", "creator", "max_rooms", "per_room_seconds", "start_seconds", "wipe_after_seconds"}
            assert set(c) == keys, sorted(set(c) ^ keys)
            assert os.path.isfile(c["driver"]) and os.access(c["docker"], os.X_OK), c
            assert c["creator"] == "@obsidianai:matrix.manamesh.org" and c["container"] == "matrix-synapse", c
            assert c["wipe_after_seconds"] == 86400, c
            EOF
            touch $out
          '';

        # The box's BPMN commands (ADR-0095 §8; app/obsidianai-box/README.md, "BPMN diagrams"): bpmn-layout
        # and bpmn-check as msa2's guest carries them, on bpmn.io's two tools at the tags the press moves —
        # every branch fired once, the layout tool's own failures through stand-ins — so a press that moves
        # either tool into drawing or linting otherwise reds its own merge request.
        obsidianai-bpmn =
          let pkgs = self.nixosConfigurations.msa2.pkgs;
              bpmn = self.nixosConfigurations.msa2.config.manamesh.obsidianaiBox.guest.toolbox.bpmn;
          in pkgs.runCommand "obsidianai-bpmn-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.BPMN_TOOLS = "${bpmn.commands}/libexec/bpmn_tools.py";
              env.BPMN_BIN = "${bpmn.commands}/bin";
            } ''
            cd ${./app/obsidianai-box/bpmn}
            ${pkgs.python3}/bin/python3 -W error::ResourceWarning -m unittest -v test_bpmn_tools
            touch $out
          '';

        # The mesh canary's probe (ADR-0072), every branch against a stub docker — above all
        # the one that was the live behaviour until 2026-10-05: a request that is answered
        # while the canary has no route of its own must not be made, let alone count.
        meshcanary-probe-tests = import ./hosts/msa2/meshcanary-probe-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # Every sidecar stops when docker asks, also while `netbird up` waits on NetBird
        # ([[sidecar-stop-in-netbird-outage]]): NetBird's entrypoint from the pinned image, under
        # the docker-init msa2's docker runs, stopped with TINI_KILL_PROCESS_GROUP, without it and
        # on an ordinary day (ci/sidecar-stop.nix). modules/service-pod.nix refuses a sidecar seat
        # that does not declare it.
        sidecar-stop = import ./ci/sidecar-stop.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
          sidecarImage = import ./modules/netbird-sidecar-image.nix { pkgs = imagePkgs; };
          dockerInit = "${self.nixosConfigurations.msa2.config.virtualisation.docker.package.moby}/libexec/docker/docker-init";
        };

        # manamesh-stop-pods (session 2 of [[estate-safe-shutdown]]): the unit that
        # switches every service off, for the press, the estate's shutdown and a hand shutdown. Its
        # failure modes are all silent and all land while the estate is going down — a
        # keep-up unit swept into the stop list, an absent unit taking the whole
        # one-transaction stop with it, a unit that never stopped reported as stopped. The
        # suite also refuses a spelled service-unit name in the source, which is the
        # literal that cost two press runs with the estate stopped.
        stop-pods-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "stop-pods-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./modules/stop-pods}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # manamesh-safe-stop's body (session 3 of [[estate-safe-shutdown]]): the four
        # steps a box takes before its verb. Every pinned behaviour is a way this could be
        # silently wrong while the box is going down and nobody will read anything after
        # it — a stop nobody could READ reported as CLEAN, a receipt from an EARLIER run
        # read as this one's verdict, `unread` folded into `survivors`, or the flush
        # skipped because something above it raised.
        safe-stop-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "safe-stop-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./modules/safe-stop}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The DECLARATION half of manamesh-safe-stop — tests/safe-stop.nix proves the
        # behaviour on a VM the gate cannot run (no KVM, 3 GiB cap; tests/README.md), and
        # this pins the shape on all three real hosts by pure evaluation.
        #
        # The LAST lines are the estate's shutdown onto these hosts (modules/estate-off.nix,
        # ADR-0026): the user takes exactly the runner's key from the order, through the one
        # forced command; `off` is the prepared poweroff, started without waiting, and the one
        # command sudo allows; and the reaper's user is gone. estate-lib's own test holds the
        # user's two words; these hold what this repo hands it. If the sudo rule and what
        # `off` runs ever drift, sudo refuses and a box that was sent its shutdown stays up —
        # forgebee's check asks every box `ready` for the same reason, on the live estate.
        #
        # And the press's lane onto a host that takes it (estate-lib's reboot-lane.nix: nas and
        # kopia; msa2 imports it for its status script alone): its `reboot` starts the prepared
        # reboot without waiting, and sudo allows the lane's user exactly its status read and that
        # start — no plain `systemctl reboot`, which skips the stop and the flush
        # ([[reboot-trigger-safe-stop]], [[pi-consolidation]] #55).
        safe-stop-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            hosts = {
              inherit (self.nixosConfigurations) msa2 nas kopia;
            };
            shutdownOrder = builtins.fromJSON (builtins.readFile ./control/estate-off/order.json);
            forcedCommand = key:
              let m = builtins.match ''restrict,command="([^"]*)".*'' key;
              in if m == null then null else builtins.head m;
            check = name: sys:
              let
                cfg = sys.config;
                stopSvc = cfg.systemd.services.manamesh-stop-pods;
                pair = lib.concatStringsSep " " cfg.manamesh.stopPods.keepUpUnits;
                off = cfg.manamesh.estateOff;
                keys = cfg.users.users.estate-off.openssh.authorizedKeys.keys;
                forced = lib.filter (x: x != null) (map forcedCommand keys);
                sudoCmds = lib.concatMap (r: map (c: c.command) r.commands)
                  (lib.filter (r: (r.users or [ ]) == [ "estate-off" ])
                    cfg.security.sudo.extraRules);
                lane = cfg.manamesh.rebootTrigger;
                laneSudo = lib.concatMap (r: map (c: c.command) r.commands)
                  (lib.filter (r: (r.users or [ ]) == [ "reboottrigger" ])
                    cfg.security.sudo.extraRules);
                laneReboot = "/run/current-system/sw/bin/systemctl start --no-block manamesh-safe-reboot.service";
                perVerb = verb:
                  let
                    svc = cfg.systemd.services."manamesh-safe-${verb}";
                    post = toString (svc.serviceConfig.ExecStopPost or "");
                    bound = svc.serviceConfig.TimeoutStartSec or null;
                  in
                  lib.optional (svc.wantedBy != [ ])
                    "${name}: manamesh-safe-${verb} is wantedBy ${toString svc.wantedBy} — a stop of every service pulled into a target is an ordering cycle, and systemd breaks those by DELETING a job"
                  ++ lib.optional (!(lib.hasInfix "systemctl --no-block ${verb}" post))
                    "${name}: manamesh-safe-${verb}'s ExecStopPost does not carry `systemctl --no-block ${verb}` — the verb would then depend on the body surviving, which is exactly what may not be assumed"
                  ++ lib.optional (bound == null)
                    "${name}: manamesh-safe-${verb} rides systemd's 90 s default start timeout, against a stop that can legitimately run far past it"
                  ++ lib.optional (bound != null
                    && lib.toInt bound <= lib.toInt stopSvc.serviceConfig.TimeoutStartSec)
                    "${name}: manamesh-safe-${verb}'s bound (${toString bound}s) does not exceed the stop unit it waits on (${toString stopSvc.serviceConfig.TimeoutStartSec}s) — it would be SIGKILLed before the stop it is waiting for could finish"
                  ++ lib.optional (svc.environment.KEEP_UP_UNITS or null != pair)
                    "${name}: manamesh-safe-${verb}'s KEEP_UP_UNITS is not the eval-resolved pair (${pair}) — a spelled literal is the bug that cost two press runs with the estate stopped"
                  ++ lib.optional (svc.environment.STOP_UNIT or "" == "")
                    "${name}: manamesh-safe-${verb} names no stop unit, so its body would refuse and nothing would be stopped";
              in
              lib.concatMap perVerb [ "reboot" "poweroff" ]
              ++ lib.optional (cfg.users.users ? reaper)
                "${name}: the reaper's user is still declared — the reaper is retired, and no box is to take its key (ADR-0026)"
              ++ lib.optional (keys != [ ''restrict,command="/run/current-system/sw/bin/estate-off-dispatch" ${shutdownOrder.runner.key}'' ])
                "${name}: the shutdown's user does not take exactly the runner's key from control/estate-off/order.json, through the one forced command: ${toString keys}"
              ++ lib.optional (forced != [ "/run/current-system/sw/bin/estate-off-dispatch" ])
                "${name}: the shutdown's key does not carry exactly one forced command, the dispatch: ${toString forced}"
              ++ lib.optional (!(lib.elem off.scripts.dispatch cfg.environment.systemPackages))
                "${name}: the dispatch the shutdown's key names is not in the system's profile, so its login would run nothing"
              ++ lib.optional (off.offUnit != "manamesh-safe-poweroff.service")
                "${name}: `off` is not the prepared poweroff (manamesh-safe-poweroff.service) but ${toString off.offUnit} — a bare poweroff hits the shutdown's 30 s sync timeout on a host that runs services"
              ++ lib.optional (!(lib.hasInfix "start --no-block manamesh-safe-poweroff.service" off.offCommand))
                "${name}: `off` does not start the prepared poweroff without waiting — a dropped ssh session would kill the stop mid-way: ${off.offCommand}"
              ++ lib.optional (sudoCmds != [ off.offCommand ])
                "${name}: sudo allows the shutdown's user ${toString sudoCmds}, and `off` runs ${off.offCommand} — they must be the same one command, or sudo refuses and the box stays up while the run counts its shutdown as sent"
              ++ lib.optionals lane.enable (
                lib.optional (lane.rebootUnit != "manamesh-safe-reboot.service")
                  "${name}: the press's lane reboots this host ${if lane.rebootUnit == null then "with a plain systemctl reboot" else "through ${lane.rebootUnit}"}, not through the prepared reboot (manamesh-safe-reboot.service) — the estate's one way to take a flake host down, which stops its services and flushes before the verb"
                ++ lib.optional (laneSudo != [ "${lane.scripts.status}" laneReboot ])
                  "${name}: sudo allows the press's lane user ${toString laneSudo}, not exactly its status read and the prepared reboot's start (${laneReboot}) — any other reboot it may run skips the safe stop"
              )
              # The box the press runs on is rebooted by part 3 itself, not through the lane
              # (hosts/msa2/press.nix, `ownRebootUnit`; [[press-carries-on-after-msa2]]).
              ++ lib.optional ((cfg.manamesh.press.enable or false)
                && cfg.manamesh.press.ownRebootUnit != "manamesh-safe-reboot.service")
                "${name}: the press's part 3 reboots this host, the one it runs on, through ${cfg.manamesh.press.ownRebootUnit}, not through the prepared reboot (manamesh-safe-reboot.service) — the estate's one way to take a flake host down";
            problems = lib.concatLists (lib.mapAttrsToList check hosts);
          in
          pkgs.runCommand "safe-stop-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "safe-stop invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: both verbs carry their own ExecStopPost, bounds derive past the stop unit, the keep-up pair comes from eval, and on all three hosts the shutdown's user takes the runner's key from the order, off is the prepared poweroff and the one command sudo allows it, the reaper's user is gone, and every host the press's lane reaches is rebooted through its prepared reboot and nothing else, as is the host the press itself runs on"
            touch $out
          '';

        # games-control unit tests (ADR-0045): the runtime tier's privileged daemon is
        # stdlib-only python — its unittest suite (RCON wire format, player parsing, the
        # verb router / allowlist / auth) runs in the same gate, so a broken control
        # surface can never fast-forward to `deploy`.
        games-control-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "games-control-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/games-control}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # agenda-stats unit tests (the hub's agenda page): the collector decides what
        # reaches a wall panel, and every pinned behaviour here is a way it could lie —
        # an all-day event drawn as a block would show a fully-booked day that is empty,
        # a closed task surviving the filter would show work that is done, and a token
        # leaking into a `degraded` string would publish it to every acc_hub viewer.
        agenda-stats-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "agenda-stats-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/agenda-stats}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # gpu-hold-check unit tests (the `hosts_msa2-gpu` alarm's verdict, ADR-0083 §5): the
        # one branch that needs memory — "awake with nobody holding it for five minutes" is
        # measured from the last holder leaving, never from the wake — and every collector
        # failure, fired against fixtures because there is no safe way to manufacture a
        # failed wake or a stuck hold on the card ([[gpu-hold-alarm-release-red]]).
        gpu-hold-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "gpu-hold-check-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/gpu-hold-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # ytqueue-automove (ADR-0042, amended 2026-11-25) is a root job over the media tree, so every
        # exit it names is fired against a tree and a YTPTube history of its own, above all the two
        # it must never lose: it moves nothing YTPTube did not write to the root, and it overwrites
        # nothing. The three paths its unit sets are held against what they mirror: compose's
        # download folder and its bind, and the folder ytqueue-prune empties. A rename on one side
        # reds here, not as videos moved where nothing looks, or where nothing ever expires them.
        ytqueue-automove-tests =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            inherit (nixpkgs) lib;
            services = self.nixosConfigurations.msa2.config.systemd.services;
            env = services.ytqueue-automove.environment;
            compose = lib.splitString "\n" (builtins.readFile ./app/ytqueue/compose.yaml);
            hasLine = re: lib.any (l: builtins.match re l != null) compose;
          in
          assert lib.assertMsg (hasLine " *YTP_DOWNLOAD_PATH: ${env.YTQ_CONTAINER_ROOT}( .*)?")
            "checks.ytqueue-automove-tests: app/ytqueue/compose.yaml's YTP_DOWNLOAD_PATH is not ${env.YTQ_CONTAINER_ROOT}, the root hosts/msa2/ytqueue-automove.nix reads YTPTube's history for";
          assert lib.assertMsg (hasLine " *- ${env.YTQ_HOST_ROOT}:${env.YTQ_CONTAINER_ROOT}( .*)?")
            "checks.ytqueue-automove-tests: app/ytqueue/compose.yaml binds no ${env.YTQ_HOST_ROOT} at ${env.YTQ_CONTAINER_ROOT}, the folder hosts/msa2/ytqueue-automove.nix moves out of";
          assert lib.assertMsg (lib.hasInfix "target=\"${env.YTQ_HOST_ROOT}/${env.YTQ_DEST}\"" services.ytqueue-prune.script)
            "checks.ytqueue-automove-tests: ytqueue-prune (hosts/msa2/services.nix) does not empty ${env.YTQ_HOST_ROOT}/${env.YTQ_DEST}, the folder hosts/msa2/ytqueue-automove.nix moves into";
          pkgs.runCommand "ytqueue-automove-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/ytqueue-automove}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The nextcloud reconcilers' shared readiness gate (hosts/msa2/nextcloud-ready.nix), every
        # branch against a stub occ — above all the version-move window, where the OLD install
        # reads ready while the image copies its code in: it must DEFER, never proceed
        # ([[nextcloud-ready-version-window]], the 2026-09-23 34 → 35 boot).
        nextcloud-ready-tests = import ./hosts/msa2/nextcloud-ready-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # The Nextcloud rings (ADR-0094): every branch of a storage's walk and its ExecStopPost
        # record against a stub docker — a scan Nextcloud refuses with exit 0, the pod down, a
        # Nextcloud not ready, the tank away, a folder the walk cannot read, a ring mid-walk, a
        # killed walk — and each record read back by the nextcloud-ring check that judges it.
        nextcloud-ring-tests = import ./hosts/msa2/nextcloud-ring-tests.nix {
          pkgs = nixpkgs.legacyPackages.x86_64-linux;
        };

        # nextcloud-ring-check unit tests (the `services_nextcloud-ring` verdict, ADR-0094): every
        # verdict and bound against a fixture, every storage's in one line, and an argument it does
        # not understand refused.
        nextcloud-ring-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "nextcloud-ring-check-tests" { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/nextcloud-ring-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # tts-lane-check unit tests (the `services_tts-lane` verdict — ADR-0043's wedged-lane
        # compensator, re-keyed by ADR-0085 §7). Nothing here can be manufactured on the
        # estate: a wedged render, a card that never comes back, an hours-long queue wait.
        # The old inline version had ONE branch and no suite, and could push green while
        # crashed.
        #
        # ⚠ TWO CONTRACTS WITH app/tts/ ARE ENFORCED HERE, both by handing the producer in and
        # failing rather than skipping without it (the omada-stats/hoststats rule):
        #   * the SCHEMA — the fixture DB applies the portal's own migrations in name order,
        #     exactly as db.py does, because this checker names six columns of a table that
        #     tree owns. A rename there reds in the gate instead of at 05:00 on msa2.
        #   * the FAULT CLASSES — the suite scans handler.py for its `FAULT_* = "…"` literals
        #     and demands they match the checker's tuple, because the alarm reds on `engine`
        #     and stays quiet about `caller`. A fourth class added over there would otherwise
        #     fall outside the rule in silence.
        tts-lane-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "tts-lane-check-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.TTS_MIGRATIONS_DIR = "${./app/tts/app/migrations}";
              env.TTS_HANDLER_PY = "${./app/tts/app/handler.py}";
              env.TTS_ENGINE_SUPERVISOR_PY = "${./app/tts/engine/supervisor.py}";
              env.TTS_ENGINE_MAIN_PY = "${./app/tts/engine/main.py}";
            } ''
            cd ${./hosts/msa2/tts-lane-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # recording-lane-check unit tests (the `services_recording-lane` verdict — ADR-0027's
        # 2026-10-07 amendment, the tts-lane-check mold). What the row says cannot be staged
        # cheaply on the estate — a transcription failing after its retries, a landing that
        # loses a race, a GitLab answering 502 for one request of ten — so every verdict is
        # fired against a stand-in GitLab, and above all the third answer: a read that failed
        # is UNREAD, never "nothing stuck".
        #
        # ⚠ THE PRODUCERS ARE HANDED IN, and the suite fails rather than skips without them
        # (the tts-lane-check rule): the pipeline's job names are read out of the two CI
        # templates, the queue's directories and job-file suffixes out of obsidianai's scanner
        # and recording handler, and the pipeline states that are still walking out of the
        # wall's collector. A rename in any of them reds here instead of turning the row green
        # for ever. Craig's exporter and the runbook too: the list the exporter writes must be
        # the shape the checker reads, and every word in it must be named in the runbook's table.
        recording-lane-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "recording-lane-check-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.CI_MEETINGS_YML = "${./ci/recording-meetings.yml}";
              env.CI_TRANSCRIBE_YML = "${./ci/recording-transcribe.yml}";
              env.RECORDING_SCAN_PY = "${./app/obsidianai/src/worker/recording_scan.py}";
              env.RECORDING_HANDLER_PY = "${./app/obsidianai/src/worker/handlers/recording.py}";
              env.RECORDING_STATS_PY = "${./hosts/msa2/recording-stats/recording_stats.py}";
              env.CRAIG_EXPORTER_SH = "${./app/craig/exporter/export-recordings.sh}";
              env.DND_PIPELINE_README = "${./docs/dnd-pipeline/README.md}";
            } ''
            cd ${./hosts/msa2/recording-lane-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # board-stats unit tests (the hub's board page). Its agreement with the real tool
        # is the check below; these pin the shapes docs/tasks/ does not currently hold —
        # an unreadable checkout, a walk that is not a prefix, a malformed session
        # heading, a goal with no sessions — because a branch that has never executed is
        # unshipped code.
        # ⚠ `git` is in nativeBuildInputs because the DetachedCheckout tests build a real
        # repository and detach it — the only honest way to ask "what does the collector
        # report about the tree deploy-pull actually leaves behind?". Their first run in
        # this sandbox died `FileNotFoundError: 'git'`, which is the gate doing its job:
        # the tests passed on a workstation where git is simply always there. A
        # dependency a test only reaches on one path is invisible until that path runs.
        # HOME and the identity are set for the same reason — `git commit` refuses
        # without them, and the sandbox has neither.
        board-stats-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "board-stats-tests"
            { nativeBuildInputs = [ pkgs.git ];
              env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            export HOME=$TMPDIR
            git config --global user.email "gate@manamesh.invalid"
            git config --global user.name "gate"
            git config --global init.defaultBranch main
            cd ${./hosts/msa2/board-stats}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # Every hub page's rail is byte-identical, and every destination it names
        # exists. `check.py --static` is the browser-free half of the render suite, so
        # it can run HERE — whether the chromium half joins it stays
        # [[hub-render-gate]]'s call, because that one costs nixci's serial slots.
        #
        # ⭐ THE COUNT WAS THE BUG, twice. The rail is duplicated verbatim into every
        # page (ADR-0058: no build step, and a static rail still draws if the JS dies),
        # and how many copies existed lived in PROSE — index.html's comment and
        # app/hub/README.md both said "three" for weeks after agenda shipped, and
        # "four" until the board page landed. A count kept by hand drifts every time it
        # can. So nothing counts any more: whatever pages exist in site/, their rails
        # are COMPARED, modulo the one thing that legitimately differs (which page
        # marks itself current). Both branches were forced red once before this
        # shipped — a one-character label change, and a deleted destination.
        # The same static pass holds the wall's part of every page since 2026-11-13: each
        # page loads site/wall.js before its own script, and every reload list names it —
        # home alone asking the wall's box had paged Daniel whenever the wall showed another
        # page ([[wall-page-silent-off-home]]); each of its branches was forced red once too.
        hub-rail-in-step =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "hub-rail-in-step"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cp -r ${./app/hub} hub
            chmod -R u+w hub
            ${pkgs.python3}/bin/python3 hub/tools/check.py --static
            touch $out
          '';

        # The wall's five Plex subsets == what app/hub/tools/glyphs.py declares,
        # intersected with what the IBM Plex source faces actually draw.
        #
        # ⭐ The bug this replaces was a PASTED LIST. app/hub/README.md carried the
        # pyftsubset command, and it named U+25CF (●), U+25B8 (▸) and U+25C2 (◂) — none
        # of which was in any shipped file and none of which COULD be, because IBM Plex
        # draws none of the three in any face. So the documentation was authoritative,
        # unrunnable and wrong at once, and the page silently fell back for characters
        # somebody believed were covered. A list nothing checks is a list that drifts;
        # the declaration is now code, and this compares it to the bytes.
        #
        # ⚠ The intersection is the point: pyftsubset drops what the source lacks, so
        # "the file equals the declaration" is never true and would be the wrong
        # assertion. glyphs.py reports the un-drawable ones as notes and fails only on a
        # real disagreement.
        hub-font-subsets =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            py = pkgs.python3.withPackages (ps: [ ps.fonttools ps.brotli ]);
          in pkgs.runCommand "hub-font-subsets"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            ${py}/bin/python3 ${./app/hub/tools/glyphs.py} \
              --verify ${pkgs.ibm-plex}/share/fonts \
              --fonts ${./app/hub/site/fonts}
            touch $out
          '';

        # ⭐ THE AGREEMENT: the board page's collector and `tools/tasks.sh` must render
        # the SAME BOARD, byte for byte, from this tree.
        #
        # The ladder said reuse the tool (rung 2) and the tool could not be reused: the
        # page ships every task file's BODY — 398 KB of arbitrary markdown, measured
        # 2026-09-06 — and JSON-escaping that in POSIX awk is a trap, not reuse, inside
        # 789 lines of bash+awk that `tasks-lint` gates `advance-deploy` on. So there are
        # two parsers of one grammar, and this is the machine that keeps them in step:
        # fix the class, not the instance. What it catches is the whole failure mode of a
        # second implementation — an ordering rule that drifts, a `later` default that
        # stops matching, an epic that stops nesting under its arc, a session status the
        # wall reads differently from the tool. A drift reds HERE, rather than as a wall
        # quietly disagreeing with `tasks.sh list` about what work exists.
        #
        # ⚠ Both halves read THIS checkout, so a difference is always code and never two
        # different trees. The tool is the copy flake.lock pins, run directly: a build has no
        # nix for tools/tasks.sh to call, and the tool finds the repo from where it is run. A
        # change to what the board draws lands in estate-lib first and reds this at the next
        # pin move: the pin and the copy below move in one merge request (app/hub/README.md).
        board-stats-agreement =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "board-stats-agreement"
            { nativeBuildInputs = [ pkgs.bash pkgs.gawk pkgs.coreutils pkgs.findutils
                                    pkgs.diffutils pkgs.python3 ];
              env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            (cd ${./.} && LC_ALL=C bash ${estate-lib}/tasks/tasks.sh list) > from-tool.txt
            python3 ${./.}/hosts/msa2/board-stats/board_stats.py --repo ${./.} --board > from-collector.txt
            if ! diff -u from-tool.txt from-collector.txt > board.diff; then
              echo "the board page's collector DISAGREES with tools/tasks.sh:" >&2
              cat board.diff >&2
              echo "" >&2
              echo "hosts/msa2/board-stats/board_stats.py renders a COPY of board_text()." >&2
              echo "Whichever half is right, both must say it: fix the copy, or, if the board's" >&2
              echo "grammar itself moved in estate-lib, move the pin and the copy in one MR." >&2
              exit 1
            fi
            echo "ok: $(wc -l < from-tool.txt) board lines identical from both parsers"
            touch $out
          '';

        # The landing watcher's own gate ([[merge-watch]]): tools/merge-watch.sh is the
        # code every landing is now watched by, and its sad paths cannot be fired on the
        # live estate — a red main gate pauses deploys, a quarantine rolls a box back. So
        # every ending is fired HERE, against a stand-in forge and hub
        # (ci/merge-watch-fixture/), and the estate-sync hint it leans on before each merge
        # is read on doctored feeds in the same run. shellcheck rides along: nothing else
        # runs it over tools/*.sh.
        #
        # The tool starts no nix — an evaluation freezes an admin station
        # ([[merge-watch-no-eval]]) — so the one thing it still needs evaluated is evaluated
        # HERE: the boxes' quiet hours. It reads the two defaults off
        # modules/deploy-poke.nix as text; `quietHours` is what msa2, nas and kopia
        # evaluate them to, and the self-test is red unless the two agree — on one window
        # for all three, so a box that overrides its hours is red as well.
        #
        # The board is the second thing held here. The tool draws the task board into what it
        # pushes ([[merge-watch-owns-board]]), with the tasks tool the pushed commit pins — which
        # it fetches from estate-lib with git, because tools/tasks.sh finds it with nix. So the
        # self-test is handed that tool (MW_TASKS_TOOL, the estate-lib this flake pins) and one
        # of its worlds pins it: the tool has to run on the copy merge-watch makes for it, draw
        # inside the block merge-watch takes for the board, and what is pushed has to be what the
        # same tool draws in a plain checkout. A pin that moves the tool's markers is red here.
        #
        # ⚠ The inputs are the four paths below, those hours and that one file, and nothing
        # else, on purpose: the check is rebuilt only when the tool, the hint, the fixture, the
        # module or the pinned tasks tool changes, so a prose-only landing does not pay its
        # minutes (board-stats-agreement above copies the whole tree, and reruns on every commit).
        # The sandbox has no network, which is the second half of the proof: nothing in
        # the self-test can be reading the estate.
        merge-watch-selftest =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            quietHours = pkgs.lib.unique (map
              (h:
                let poke = self.nixosConfigurations.${h}.config.manamesh.deployPoke;
                in "${toString poke.quietFromHourUtc} ${toString poke.quietUntilHourUtc}")
              [ "msa2" "nas" "kopia" ]);
          in pkgs.runCommand "merge-watch-selftest"
            { # util-linux: the turn's lock is flock's, and two runs at once are killed by process group (setsid)
              nativeBuildInputs = [ pkgs.bash pkgs.git pkgs.jq pkgs.coreutils pkgs.gnused
                                    pkgs.gnugrep pkgs.gawk pkgs.findutils pkgs.util-linux
                                    pkgs.shellcheck ];
              # read by ci/merge-watch-fixture/run.sh: "3 6", or "3 6;4 7" when boxes differ
              MW_QUIET_EVALUATED = pkgs.lib.concatStringsSep ";" quietHours;
              # read by ci/merge-watch-fixture/run.sh: the tasks tool the estate pins
              MW_TASKS_TOOL = "${estate-lib}/tasks/tasks.sh"; } ''
            mkdir -p tree/tools tree/ci tree/modules
            cp ${./tools/merge-watch.sh} tree/tools/merge-watch.sh
            cp ${./tools/estate-sync.sh} tree/tools/estate-sync.sh
            cp ${./modules/deploy-poke.nix} tree/modules/deploy-poke.nix
            cp -r ${./ci/merge-watch-fixture} tree/ci/merge-watch-fixture
            chmod -R u+w tree
            shellcheck tree/tools/merge-watch.sh tree/tools/estate-sync.sh \
              tree/ci/merge-watch-fixture/run.sh tree/ci/merge-watch-fixture/glab \
              tree/ci/merge-watch-fixture/curl tree/ci/merge-watch-fixture/nix \
              tree/ci/merge-watch-fixture/tasks
            # without the evaluated hours the self-test passes and says "not compared": here
            # that is a comparison that could not look, so it is refused before it runs
            test -n "$MW_QUIET_EVALUATED" \
              || { echo "merge-watch-selftest: the boxes' evaluated quiet hours did not reach this build"; exit 1; }
            # the same for the board: without the pinned tasks tool the self-test draws with
            # its stand-in and says so, which here would be an agreement nobody checked
            test -r "$MW_TASKS_TOOL" \
              || { echo "merge-watch-selftest: the pinned tasks tool did not reach this build ($MW_TASKS_TOOL)"; exit 1; }
            HOME=$TMPDIR bash tree/tools/merge-watch.sh --self-test
            touch $out
          '';

        # The hub's read collectors. Each one decides what a wall panel says about the
        # estate, and every pinned behaviour is a way it could lie quietly: a dead
        # collector leaving ghost jobs pulsing, a re-run-green workflow still showing
        # red, a truncated sha, a token reaching the JSON every acc_hub browser reads.
        # (hoststats and kestra-stats predate this gate and were never in it — the
        # 2026-08-02 delivery-card work added to both, so they join here. omada-stats
        # predated it too and joined when its OC200 diet landed. hub-demand decides
        # whether any of them run at all, so it belongs here more than most: its ways
        # of being wrong are all silent, from "collect forever" to "never again".)
        hub-collector-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "hub-collector-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1";
              # hoststats reads the card queue's tickets, which the consumers' gpuqueue.py
              # writes — the producer-in-the-sandbox rule: its suite takes a real ticket
              # with the real module and FAILS without it ([[gpu-work-on-the-wall]]).
              env.GPUQUEUE_PY = "${./app/whisper/app/gpuqueue.py}";
              # ...and it reads the speech portal's queue DB, so the tts lanes are tested
              # against the portal's own migrations, the tts-lane-check rule.
              env.TTS_MIGRATIONS_DIR = "${./app/tts/app/migrations}";
              # ...and obsidianai's, on the same terms: its strips are built against the
              # assistant's own migrations, and the two things hoststats copies from that tree
              # — the worker's lanes and the name a spoken answer's render goes by at the
              # portal ([[hub-oai-speak-stage]]) — are read from the files that define them.
              env.OBSIDIANAI_MIGRATIONS_DIR = "${./app/obsidianai/src/db/migrations}";
              env.OBSIDIANAI_LANES_PY = "${./app/obsidianai/src/worker/lanes.py}";
              env.OBSIDIANAI_SPEAK_REPLY_PY = "${./app/obsidianai/src/worker/handlers/speak_reply.py}";
              env.OBSIDIANAI_BRIEFING_PY = "${./app/obsidianai/src/worker/handlers/briefing.py}";
              # ...and the speech lane's record of each rewrite for listening, which the `rewrite`
              # station is read from: the suite writes records through the worker's own module
              # and reads them back ([[hub-oai-listening-stage]]).
              env.OBSIDIANAI_REWRITE_RECORD_PY = "${./app/obsidianai/src/worker/rewrite_record.py}";
              # ...and the page's own lap length. A producer keeps finished work on the wire
              # at least the wall's DONE_LAP_S plus a tick (ADR-0081's amendment); hoststats,
              # statuspage-stats and bambu-stats each hold their window against the constant in
              # the file that owns it, and FAIL without it ([[hoststats-finished-work]]).
              env.HUB_APP_JS = "${./app/hub/site/app.js}";
              # bambu-stats pins probepi's mesh address beside hoststats' own pin, and the suite
              # holds the two equal ([[probepi-wall]]).
              env.HOSTSTATS_PY = "${./hosts/msa2/hoststats/hoststats.py}";
              env.BAMBU_STATS_NIX = "${./hosts/msa2/bambu-stats.nix}";
              # ...and a camera still's name, which the hub's route takes too
              # ([[printer-camera-on-wall]]).
              env.HUB_CONTAINER_NIX = "${./app/hub/container.nix}";
              # ...and forgebee's door, which hoststats reads the forge's backup through: the address
              # msa2 pins for the box and the port its policy opens ([[kopia-backup-progress]]).
              env.MSA2_BACKUPS_NIX = "${./hosts/msa2/backups.nix}";
              env.NETBIRD_POLICIES_TF = "${./netbird/policies.tf}";
            } ''
            for suite in ${./hosts/msa2/hoststats} ${./hosts/msa2/kestra-stats} \
                         ${./hosts/msa2/ci-stats} ${./hosts/msa2/hub-demand} \
                         ${./hosts/msa2/netlat} ${./hosts/msa2/recording-stats} \
                         ${./hosts/msa2/statuspage-stats} ${./hosts/msa2/bambu-stats}; do
              ( cd "$suite" && ${pkgs.python3}/bin/python3 -m unittest discover -v . )
            done

            # omada-stats joins with its MODULE copied in beside it: one of its tests
            # asserts a fact about the UNIT rather than the code — that the cached
            # controller token lands on tmpfs and never in /var/lib/omada-stats, which
            # the hub pod bind-mounts. That file is not part of the suite directory,
            # and the test fails loudly rather than skipping if it is not there.
            omada="$TMPDIR/omada-stats"
            install -d "$omada"
            install -m444 ${./hosts/msa2/omada-stats}/*.py "$omada/"
            install -m444 ${./hosts/msa2/omada-stats.nix} "$omada/omada-stats.nix"
            ( cd "$omada" && ${pkgs.python3}/bin/python3 -m unittest discover -v . )
            touch $out
          '';

        # whisper unit tests (ADR-0075): the suite that gated the retired whisper:build
        # CI job, now run against the SAME nixpkgs python env the store-built image
        # ships — the old pip-versioned gate tested versions the image didn't run.
        # Byte-compatibility oracle for the two workers' API contract + the Phase-7
        # queue semantics. Model never loads (faked); httpx is the test-only dep.
        whisper-tests =
          let pkgs = imagePkgs;
          in pkgs.runCommand "whisper-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [ ps.fastapi ps.python-multipart ps.httpx ]))
              ];
            } ''
            cd ${./app/whisper}
            python3 -m unittest discover -v .
            touch $out
          '';

        # Craig's exporter (app/craig/exporter/check.nix): every way a recording can go, one sweep
        # at a time on the image's own tools, against a stand-in for kitchen's job API — the
        # archive read back the way the pipeline reads it. On the images' package set, the image's.
        craig-exporter = import ./app/craig/exporter/check.nix {
          pkgs = imagePkgs;
        };

        # Craig's bot health check (app/craig/bot-health-check.nix): every verdict of
        # config/bot-health.cjs against a stand-in for the bot's control API ([[craig-bot-row]]).
        craig-bot-health = import ./app/craig/bot-health-check.nix {
          pkgs = imagePkgs;
        };

        # dnd-worker unit tests ([[ci-tool-images-nix]], ADR-0075): the suite that gated
        # the retired dnd-worker:test CI job — which ran on python:3.11-slim while the
        # image shipped 3.14 — now against the SAME nixpkgs env app/dnd-worker/image.nix
        # ships. Hermetic with real git (local bare origins); whisper and GitLab mocked.
        dnd-worker-tests =
          let
            pkgs = imagePkgs;
            image = import ./app/dnd-worker/image.nix { inherit pkgs; };
          in pkgs.runCommand "dnd-worker-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              # the player roster the notes take in: every username on it must read back from
              # a track name of both Craigs (test_transcribe.py, [[craig-v3-hop]])
              env.DND_ROSTERS = "${./app/obsidianai/src/worker/claude/prompts/_rosters.md}";
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [ ps.requests ps.pytest ]))
                pkgs.git
                pkgs.git-lfs
              ];
            } ''
            cd ${./app/dnd-worker}
            python3 -m pytest app/ -q -p no:cacheprovider

            # The track-name parser's teeth, the same idiom: v2's rule — drop whatever follows the
            # last `_` — put back on purpose must fail the roster test, which v3's names
            # (4-player6.flac) would have read as `senor` ([[craig-v3-hop]]).
            mut=$TMPDIR/dnd-worker-mutant
            cp -r ${./app/dnd-worker} "$mut" && chmod -R u+w "$mut"
            sed -i 's/return username\[:-2\] if username.endswith("_0") and len(username) > 2 else username/return username.rsplit("_", 1)[0]/' \
              "$mut/app/transcribe.py"
            if cmp -s ${./app/dnd-worker}/app/transcribe.py "$mut/app/transcribe.py"; then
              echo "ERROR: the parser's mutant changed nothing — its sed no longer matches transcribe.py" >&2
              exit 1
            fi
            # pytest's own codes: 1 = tests ran and failed, 5 = nothing collected (a renamed test)
            rc=0
            (cd "$mut" && python3 -m pytest app/test_transcribe.py -q -p no:cacheprovider \
                -k test_every_roster_name_reads_back_from_both_craigs) >/dev/null 2>&1 || rc=$?
            if [ "$rc" != 1 ]; then
              echo "ERROR: the roster test on v2's track-name rule exited $rc, not 1 (failed) — it guards nothing" >&2
              exit 1
            fi
            echo "teeth: the roster test caught v2's track-name rule"

            # The image's /etc/gitconfig carries the `[filter "lfs"]` block, asserted against
            # git-lfs itself ([[dnd-worker-lfs-filter]]): without it `git lfs pull` fetches
            # nothing and exits 0 — four days of empty transcripts, 2026-09-03 → 09-06. Two
            # runs, the needs-lint idiom: the image's config must pass and an empty one must
            # fail, so the teeth are proven on every run.
            export HOME=$TMPDIR
            want='git config filter.lfs.process = "git-lfs filter-process"'
            if ! GIT_CONFIG_SYSTEM=${image.etc}/etc/gitconfig GIT_CONFIG_GLOBAL=/dev/null git lfs env | grep -xF -- "$want" >/dev/null; then
              echo "ERROR: the image's /etc/gitconfig does not configure the LFS filter — git lfs pull would no-op with exit 0" >&2
              GIT_CONFIG_SYSTEM=${image.etc}/etc/gitconfig GIT_CONFIG_GLOBAL=/dev/null git lfs env >&2
              exit 1
            fi
            if GIT_CONFIG_SYSTEM=/dev/null GIT_CONFIG_GLOBAL=/dev/null git lfs env | grep -xF -- "$want" >/dev/null; then
              echo "ERROR: an empty git config PASSED the LFS filter assertion — the check lost its teeth" >&2
              exit 1
            fi
            touch $out
          '';

        # quartz fixture — Quartz v5's publish image (app/quartz, [[quartz-v5-pilot]]): the image's own
        # `quartz-publish`, the script every v5 publish job runs, on fixture repos in the sandbox (no
        # network), then the site it wrote opened in headless Chromium. It asserts what the jobs rely
        # on and fires every refusal once, so a Quartz move that changes what the publish rests on —
        # a plugin's CDN address, the marks Quartz reports a fault with, the address shape, the shape
        # of the settings — fails HERE, at the gate of the change that moves it, and never at a publish
        # (Quartz moves by hand since 2026-11-21: app/quartz/README.md, "Versions"). A refusal is held
        # to the words of the step that refused and to the thing its case planted, never to Quartz's
        # sentence about it: upstream rewords those, and a rewording that still refuses is no fault
        # ([[quartz-fixture-upstream-wording]]). A miss is named and counted and the run goes on, to
        # fail at its end — on 2026-11-08 the first miss, a reworded sentence, hid a second fault:
        #   1. a repo with no settings (the meetings site) publishes under its sub-path: lowercase
        #      addresses, a redirect page at each old one, the sub-path in every absolute address and
        #      never upstream's own, the site's own fonts and libraries;
        #   2. the browser: every page asks the site and nobody else, and the math, the diagram, the
        #      graph, the search and the explorer are there — and a stock build is refused by the same
        #      run, naming the CDN, so the probe's teeth are proven every time it is built; a Chromium
        #      with no font of its own (the sandbox gives it DejaVu) is not read;
        #   3. analytics: the stock defaults refused by name, one site per provider of the tree's own
        #      list refused, a provider on its own host published clean through the settings step;
        #   4. the publish refuses, leaving nothing served: v4 settings, a shallow checkout where the
        #      settings date pages by git (a whole clone gives each page its own note's last commit),
        #      a plugin that is not installed, a plugin that throws, two pages on one address, a font
        #      the site cannot serve — in the theme or in Quartz's built-in fonts — settings that still
        #      name a plugin Quartz has taken into its core;
        #   5. the tools' own refusals: no settings file, a CDN host planted in a page, a library
        #      address the image does not carry, a directory with nothing to read; and each form the
        #      settings can give Quartz's built-in fonts, read back as the settings step left it; the
        #      two guards the publish runs before its rsync, every answer of each; and the image's git
        #      config, which the job's LFS pull needs;
        #   6. the vault sites' look (app/quartz/quartz.config.vault.yaml, [[quartz-v5-vault-sites]]):
        #      a site published with that file, and each difference it makes read back from the
        #      pages against the same vault on upstream's defaults — a BPMN diagram drawn and a folder
        #      link read as its note's name among them; a note marked a draft stays off it;
        #   7. obsidianai's links (app/obsidianai/src/note_links.py): the address it computes for a
        #      note, against the pages Quartz made of a vault of awkward names, and the note it finds
        #      for a [[wikilink]] — Obsidian's rule — against Quartz's own link, each by the relation
        #      it is declared to have (app/quartz/links-check.py);
        #   8. the BPMN plugin (app/quartz/plugins/bpmn, [[bpmn-on-the-sites]]): every key of the
        #      block read back from the page, each fault in a block shown on the page while the site
        #      publishes, a file the viewer cannot draw and a viewer the site does not serve shown in
        #      the browser, and a plugin without its viewer refused;
        #   9. the campaign wikis (app/quartz/quartz.config.campaign.yaml, [[quartz-v5-campaign-sites]]):
        #      a site published with that file and each of its differences read back; the map plugin
        #      (app/quartz/plugins/leaflet) — its keys and markers read back, each fault shown on the
        #      page while the site publishes, the map drawn in the browser with its icons' font, a
        #      failing image, a missing Leaflet and missing icons each caught, a plugin without its
        #      Leaflet refused; a folder link read as its note's name by Quartz itself, under upstream's
        #      defaults and the campaign settings alike (jackyzha0/quartz#2643); and every old folder
        #      address given a redirect page to its folder's page.
        quartz-fixture =
          let
            pkgs = imagePkgs;
            image = import ./app/quartz/image.nix { inherit pkgs; };
            p = image.passthru;
          in assert nixpkgs.lib.assertMsg p.caDeclared
            "app/quartz: the image must ship cacert and declare SSL_CERT_FILE — git-lfs and the OG-image font fetch use it";
          pkgs.runCommand "quartz-fixture"
            { nativeBuildInputs = [ p.nodejs p.publish p.quartzSettings p.noAnalytics p.folderRedirects p.outsideGuard p.analyticsGuard p.lfsPointerGuard pkgs.python3 pkgs.gitMinimal ]; } ''
            export HOME=$TMPDIR
            # Chromium's one font of its own. The build sandbox has none, and Blink, laying out a page while one of its
            # web fonts loads, stands a font of its own in for it — with none at all it drops the web font's sources
            # and fails it (Chromium 157: RemoteFontFaceSource::CreateLoadingFallbackFontData, CSSFontFace::GetFontData):
            # the map's icons missed their font so in a quarter of the gate's runs ([[quartz-map-icons-gate-miss]]).
            # site-probe.mjs will not read where Chromium says it has no font; step 2 proves that.
            export FONTCONFIG_FILE=${pkgs.makeFontsConf { fontDirectories = [ pkgs.dejavu_fonts ]; }}
            misses=0
            fail() { echo "quartz-fixture: $*" >&2; misses=$((misses + 1)); }   # counted; the run fails at its end
            passed() { local m=$1; shift; if [ "$misses" = "$m" ]; then echo "$*"; fi; }   # a step's line, only when it missed nothing
            tree=${p.tree}/opt/quartz
            chromium=${pkgs.chromium}/bin/chromium
            mkdir -p repos sites

            # The fixture vault: a link to a note whose name has a capital and a space, math, a
            # diagram, a note in a folder with a capital, a file, and a BPMN diagram shown with the
            # Obsidian plugin's block, its file in a folder.
            mkdir -p repos/site/vault/Folder repos/site/vault/Maps repos/site/vault/Diagrams
            printf -- '# Process\n\n```bpmn\nurl: [[Order Flow.bpmn]]\n```\n' > repos/site/vault/Process.md
            cp --no-preserve=mode ${./app/quartz/plugins/bpmn/fixture/flow.bpmn} "repos/site/vault/Diagrams/Order Flow.bpmn"
            printf -- '---\ntitle: Fixture\ntags: [Alpha]\n---\n\nLinks: [[Second Note]], [[Diagram]], [[Folder/Deep Note]].\n\n![[Maps/Map One.png]]\n' > repos/site/vault/index.md
            printf -- '# Second Note\n\nBack to [[index]]. Math: $a^2+b^2=c^2$ and\n\n$$\n\\int_0^1 x^2\\,dx = \\tfrac{1}{3}\n$$\n' > "repos/site/vault/Second Note.md"
            printf -- '# Diagram\n\n```mermaid\ngraph TD\n  A[Start] --> B{Choice}\n  B -->|yes| C[Done]\n```\n\nSee [[Second Note]].\n' > repos/site/vault/Diagram.md
            printf -- '# Deep Note\n\nIn a folder. [[index]]\n' > "repos/site/vault/Folder/Deep Note.md"
            printf -- '# Inline\n\nAn inline #inlinetag in a sentence, and **bold that ends in #7**\n\nA quote as typed: it\047s fine.\n' > repos/site/vault/Inline.md
            printf '\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82' > "repos/site/vault/Maps/Map One.png"

            # 1. The meetings site's case: no settings in the repo.
            (cd repos/site && SITE=vault SLUG=fixture CAMPAIGN=fixture quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") \
              || fail "the publish of a repo with no settings failed"
            s=$TMPDIR/sites/vault/fixture
            for f in index.html second-note.html diagram.html folder/deep-note.html maps/map-one.png static/contentIndex.json \
                     "static/lib/npm/katex@0.16.11/dist/katex.min.css" "static/lib/npm/d3@7/dist/d3.min.js" \
                     "static/lib/npm/pixi.js@8/dist/pixi.js" "static/lib/cdnjs/mermaid/11.4.0/mermaid.esm.min.mjs"; do
              test -s "$s/$f" || fail "the published site has no $f"
            done
            ls "$s"/static/fonts/*.woff2 > /dev/null || fail "the published site carries no fonts"
            grep -q 'url=./second-note' "$s/Second-Note.html" || fail "the old address Second-Note has no redirect page to ./second-note"
            grep -q 'href="./second-note"' "$s/index.html" || fail "index.html does not link ./second-note"
            grep -q '<loc>https://vault.manamesh.org/fixture/second-note' "$s/sitemap.xml" || fail "the sitemap's addresses lack the sub-path"
            grep -q '<link>https://vault.manamesh.org/fixture</link>' "$s/index.xml" || fail "the feed's address lacks the sub-path"
            if grep -q 'quartz\.jzhao\.xyz' "$s/sitemap.xml"; then fail "the sitemap names upstream's address — the build used upstream's settings"; fi
            if find "$s" -path "$s/static/lib" -prune -o -type f \( -name '*.html' -o -name '*.js' -o -name '*.css' \) -print0 | xargs -0 grep -l '"/static/'; then
              fail "a root-absolute /static/ reference — it 404s under the sub-path (the July 2026 v5 cut)"
            fi

            # 2. The browser, on the site the publish wrote.
            node ${p.probe} --chromium "$chromium" --serve "$s" --prefix /fixture \
              --page "" --page second-note --page diagram --page folder/deep-note --page Second-Note \
              --expect "":graph --expect "":search --expect "":explorer --expect second-note:katex --expect diagram:mermaid \
              || fail "site-probe refused the published site (above)"
            # ... and on a stock build of the same vault — upstream's defaults at our address, no publish
            # step: refused, naming the CDN. The same site is step 3's stock case.
            m=$misses
            cp -aL "$tree" stocktree && chmod -R u+w stocktree
            (cd stocktree \
              && node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.setIn(["configuration","baseUrl"],"vault.manamesh.org/fixture");fs.writeFileSync("quartz.config.yaml",d.toString())' \
              && node quartz/bootstrap-cli.mjs build -d ../repos/site/vault -o ../stock > ../stock-build.log 2>&1) || { cat stock-build.log; fail "the stock build failed"; }
            rc=0; node ${p.probe} --chromium "$chromium" --serve stock --prefix /fixture --page "" > probe-stock.log 2>&1 || rc=$?
            [ "$rc" = 1 ] || { cat probe-stock.log; fail "site-probe answered $rc on a stock build, want 1"; }
            grep -q 'cdn\.jsdelivr\.net' probe-stock.log || { cat probe-stock.log; fail "site-probe's refusal of a stock build does not name cdn.jsdelivr.net"; }
            passed "$m" "site-probe refused the stock build: $(grep -c '^   http' probe-stock.log) outside request(s)"
            # ... and where Chromium has no font of its own, as the sandbox gives it none: not read, saying why — a
            # reading there would miss a web font the site serves, at random.
            m=$misses
            rc=0; env -u FONTCONFIG_FILE node ${p.probe} --chromium "$chromium" --serve "$s" --prefix /fixture --page "" > probe-nofont.log 2>&1 || rc=$?
            [ "$rc" = 2 ] || { cat probe-nofont.log; fail "site-probe answered $rc where Chromium has no font of its own, want 2"; }
            grep -q 'no font of its own' probe-nofont.log || { cat probe-nofont.log; fail "site-probe's refusal where Chromium has no font does not say so"; }
            passed "$m" "site-probe would not read where Chromium has no font: $(grep -m1 'no font of its own' probe-nofont.log)"

            # 3. Analytics. The stock defaults (Plausible) with no settings step: refused by name.
            m=$misses
            rc=0; analytics-guard stock 2> guard-stock.log || rc=$?
            [ "$rc" = 1 ] || fail "analytics-guard answered $rc on a stock-defaults site, want 1"
            grep -q 'plausible\.io' guard-stock.log || fail "the refusal of a stock-defaults site does not name plausible.io: $(cat guard-stock.log)"
            # Every provider the tree's settings admit, each on a host of its own, is refused — read
            # from the tree, so a provider upstream adds fails here until the markers know it.
            providers=$(sed -n 's/^ *provider: "\([a-z0-9-]*\)".*/\1/p' "$tree/quartz/cfg.ts" | sort -u)
            [ -n "$providers" ] || fail "no analytics provider read from quartz/cfg.ts — the provider walk has nothing to walk"
            for pr in $providers; do
              (cd stocktree && P="$pr" node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.setIn(["configuration","baseUrl"],"vault.manamesh.org/fixture");d.setIn(["configuration","analytics"],d.createNode({provider:process.env.P,host:"https://analytics-fixture.invalid",scriptSrc:"https://analytics-fixture.invalid/count.js",websiteId:"fixture",siteId:"1",tagId:"G-FIXTURE",apiKey:"fixture",projectId:"fixture"}));fs.writeFileSync("quartz.config.yaml",d.toString())' \
                && node quartz/bootstrap-cli.mjs build -d ../repos/site/vault -o "../site-$pr" > "../build-$pr.log" 2>&1) || { cat "build-$pr.log"; fail "the build with provider $pr failed"; }
              rc=0; analytics-guard "site-$pr" 2> "guard-$pr.log" || rc=$?
              [ "$rc" = 1 ] || fail "analytics-guard answered $rc on a site built with provider $pr, want 1 — the markers have no line that sees it"
            done
            passed "$m" "analytics-guard refused all $(echo "$providers" | wc -w) providers: $(echo $providers)"
            # The same provider on its own host, through the publish: published clean of that host.
            grep -rq 'analytics-fixture\.invalid' site-matomo || fail "the matomo site does not carry its host — the control cannot see"
            mkdir -p repos/own && cp -r repos/site/vault repos/own/
            (cd stocktree && node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.setIn(["configuration","analytics"],d.createNode({provider:"matomo",host:"https://analytics-fixture.invalid",siteId:"1"}));fs.writeFileSync("../repos/own/quartz.config.yaml",d.toString())')
            (cd repos/own && SITE=vault SLUG=own quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") || fail "the publish of a repo whose settings switch matomo on failed"
            if grep -rl 'analytics-fixture\.invalid' "$TMPDIR/sites/vault/own"; then fail "the settings step ran and the site still carries the provider's host"; fi

            # 4. The publish's refusals: each exits as named, says why in the words of the step that
            # refused, names what its case planted, and serves nothing. Both are read from the refusal
            # itself — its first REFUSED or "cannot serve" line on — and never from Quartz's log above
            # it, which names the planted plugin whether the publish refuses or not.
            refused() {  # refused <repo> <want exit> <why> <what> [extra quartz-publish args]
              local name=$1 want=$2 why=$3 what=$4 m=$misses; shift 4
              local rc=0
              (cd "repos/$name" && SITE=vault SLUG="case-$name" CAMPAIGN="$name" quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites" "$@") > "$name.log" 2>&1 || rc=$?
              [ "$rc" = "$want" ] || fail "the publish answered $rc on $name, want $want"
              sed -n -E '/REFUSED|cannot serve/,$p' "$name.log" > "$name.refusal"
              grep -qF -- "$why" "$name.refusal" || fail "the publish's refusal of $name does not say '$why'"
              grep -qF -- "$what" "$name.refusal" || fail "the publish's refusal of $name does not name '$what'"
              [ ! -e "$TMPDIR/sites/vault/case-$name" ] || fail "the publish refused $name and served it anyway"
              if [ "$misses" = "$m" ]; then
                echo "refused as designed: $name ($rc) — $(head -n1 "$name.refusal" | cut -c1-160)"
              else
                cat "$name.log"
              fi
            }
            plain() { mkdir -p "repos/$1/vault"; printf '# Home\n\nA note.\n' > "repos/$1/vault/index.md"; }
            withplugin() {  # withplugin <case> <source>
              plain "$1"
              (cd stocktree && S="$2" O="../repos/$1/quartz.config.yaml" node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.get("plugins").add(d.createNode({source:process.env.S,enabled:true}));fs.writeFileSync(process.env.O,d.toString())')
            }
            fault='Quartz reported a fault and exited 0'   # the publish's words for a fault read from Quartz's log
            plain v4; printf 'export default {}\n' > repos/v4/quartz.config.ts
            refused v4 2 "is Quartz v4's settings" quartz.config.ts
            # Dates by git ([[campaign-page-dates]]): a repo whose Old.md last changed in its first commit and
            # New.md in its third. Cloned whole, each page shows its own note's last commit, not the newest;
            # cloned one commit deep, the publish refuses — Old's page would show the third commit's date.
            mkdir -p datesrc/vault && (cd datesrc && git init -q -b main &&
              c() { GIT_AUTHOR_DATE=$1 GIT_COMMITTER_DATE=$1 git -c user.name=fixture -c user.email=fixture@invalid commit -q -m "$1"; } &&
              printf '# Home\n\n[[Old]] and [[New]].\n' > vault/index.md && printf '# Old\n' > vault/Old.md && git add -A && c 2026-01-02T03:04:05Z &&
              printf '# New\n' > vault/New.md && git add -A && c 2026-02-03T04:05:06Z &&
              printf '# New\n\nChanged.\n' > vault/New.md && git add -A && c 2026-03-04T05:06:07Z) \
              || fail "the dated fixture repo could not be made"
            git clone -q "file://$PWD/datesrc" repos/datesfull
            (cd repos/datesfull && SITE=vault SLUG=dates CAMPAIGN=dates quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") > datesfull.log 2>&1 \
              || { cat datesfull.log; fail "the publish of a whole clone failed"; }
            for want in old.html:2026-01-02T03:04:05 new.html:2026-03-04T05:06:07; do
              grep -q "datetime=\"''${want#*:}" "$TMPDIR/sites/vault/dates/''${want%%:*}" \
                || fail "''${want%%:*} of a whole clone does not show its note's last commit, ''${want#*:}Z: $(grep -o 'datetime="[^"]*"' "$TMPDIR/sites/vault/dates/''${want%%:*}" | head -1)"
            done
            git clone -q --depth 1 "file://$PWD/datesrc" repos/shallow
            refused shallow 2 "is a shallow checkout" GIT_DEPTH
            withplugin missing @quartz-community/no-such-plugin
            refused missing 1 "$fault" no-such-plugin
            # A plugin that throws while loading, installed the way an npm plugin is (a scoped name, its
            # package.json exported, its category declared) in a copy of the tree.
            cp -aL "$tree" throwtree && chmod -R u+w throwtree
            mkdir -p throwtree/node_modules/@fixture/thrower
            printf '{"name":"@fixture/thrower","version":"1.0.0","type":"module","main":"index.js","exports":{".":"./index.js","./package.json":"./package.json"},"quartz":{"name":"thrower","category":"transformer","version":"1.0.0"}}\n' > throwtree/node_modules/@fixture/thrower/package.json
            printf 'export default function FixtureThrower() { throw new Error("fixture: this plugin throws while loading") }\n' > throwtree/node_modules/@fixture/thrower/index.js
            withplugin thrower @fixture/thrower
            refused thrower 1 "$fault" 'fixture: this plugin throws while loading' --tree "$TMPDIR/throwtree"
            rm -rf throwtree
            # Two pages on one address: the one fault Quartz prints without a mark, so its words are
            # what the publish matches — and what the refusal names.
            plain collision; printf '# One\n' > repos/collision/vault/Foo.md; printf '# Two\n' > repos/collision/vault/foo.md
            refused collision 1 "$fault" 'slug collision'
            plain font
            (cd stocktree && node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.setIn(["configuration","theme","typography","header"],"Comic Sans MS");fs.writeFileSync("../repos/font/quartz.config.yaml",d.toString())')
            refused font 2 'cannot serve' 'Comic Sans MS'
            # ... and one named only in Quartz's built-in fonts (configuration.fonts, Quartz's own since its
            # head of 2026-11-21), where the old fonts plugin's options now go.
            plain fontcfg
            (cd stocktree && node -e 'const Y=require("yaml"),fs=require("fs"),d=Y.parseDocument(fs.readFileSync("quartz.config.default.yaml","utf8"));d.setIn(["configuration","fonts"],d.createNode({h1:"Papyrus"}));fs.writeFileSync("../repos/fontcfg/quartz.config.yaml",d.toString())')
            refused fontcfg 2 'cannot serve' Papyrus
            # Settings that still name a plugin Quartz has taken into its core: the site builds, and
            # Quartz says so with a ⚠, which refuses as a ✗ does. Since a plugin that is not installed
            # went from ⚠ to ✗ (2026-11-08), this is the case that holds the publish to Quartz's warnings.
            withplugin legacy @quartz-community/crawl-links
            refused legacy 1 "$fault" crawl-links

            # 5. The tools' own refusals.
            mkdir no-settings
            rc=0; quartz-no-analytics no-settings || rc=$?
            [ "$rc" = 2 ] || fail "quartz-no-analytics answered $rc on a tree with no settings file, want 2"
            mkdir bad-settings && printf 'configuration: [unclosed\n' > bad-settings/quartz.config.yaml && cp bad-settings/quartz.config.yaml bad.before
            ln -s "$tree/package.json" bad-settings/package.json && ln -s "$tree/node_modules" bad-settings/node_modules
            rc=0; quartz-no-analytics bad-settings || rc=$?
            [ "$rc" = 2 ] || fail "quartz-no-analytics answered $rc on settings that do not parse, want 2"
            cmp -s bad.before bad-settings/quartz.config.yaml || fail "quartz-no-analytics refused a settings file and changed it anyway"
            # Quartz's built-in fonts (configuration.fonts, since its head of 2026-11-21) default to Google
            # Fonts. Each form a repo can write there, through the settings step and read back as the step
            # left it: on or empty becomes a map that says local, and so does a map whatever it said — none
            # at all is step 1's publish, end to end; off is left; anything else is refused with nothing
            # written, because Quartz reads it as its defaults.
            siteFonts=${pkgs.lib.escapeShellArg (builtins.concatStringsSep "," p.siteLibs.families)}
            fontsform() {  # fontsform <case> <YAML of configuration.fonts> <want exit> [<want, as JSON, of what the step left>]
              local d="fonts-$1" rc=0 got
              mkdir "$d" && ln -s "$tree/package.json" "$d/package.json" && ln -s "$tree/node_modules" "$d/node_modules"
              printf 'configuration:\n  pageTitle: Fonts\n  fonts: %s\n' "$2" > "$d/quartz.config.yaml" && cp "$d/quartz.config.yaml" "$d.before"
              QUARTZ_SITE_FONTS=$siteFonts quartz-settings "$d" --base-url vault.manamesh.org/fonts > "$d.log" 2>&1 || rc=$?
              if [ "$rc" != "$3" ]; then fail "the settings step answered $rc on configuration.fonts '$2', want $3: $(cat "$d.log")"; return; fi
              if [ "$3" != 0 ]; then
                cmp -s "$d.before" "$d/quartz.config.yaml" || fail "the settings step refused configuration.fonts '$2' and changed the file anyway"
                grep -qF 'configuration.fonts' "$d.log" || fail "the settings step's refusal of configuration.fonts '$2' does not name configuration.fonts: $(cat "$d.log")"
                return
              fi
              got=$(cd "$d" && node -e 'const Y=require("yaml"),fs=require("fs");process.stdout.write(JSON.stringify(Y.parse(fs.readFileSync("quartz.config.yaml","utf8")).configuration.fonts))')
              [ "$got" = "$4" ] || fail "the settings step left configuration.fonts '$2' as $got, want $4"
            }
            fontsform on true 0 '{"fontOrigin":"local"}'
            fontsform empty "" 0 '{"fontOrigin":"local"}'
            fontsform map '{ fontOrigin: googleFonts, h1: Schibsted Grotesk }' 0 '{"fontOrigin":"local","h1":"Schibsted Grotesk"}'
            fontsform off false 0 'false'
            fontsform word local 2
            cp -r "$s" planted && printf '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/x@1/x.css">\n' >> planted/index.html
            rc=0; outside-guard planted /fixture 2> planted.log || rc=$?
            [ "$rc" = 1 ] && grep -q 'cdn\.jsdelivr\.net' planted.log || fail "outside-guard answered $rc on a page naming a CDN host, want 1 naming it: $(cat planted.log)"
            cp -r "$s" unknown && printf '<script src="/fixture/static/lib/npm/nope@1/nope.js"></script>\n' >> unknown/index.html
            rc=0; outside-guard unknown /fixture 2> unknown.log || rc=$?
            [ "$rc" = 1 ] && grep -q 'nope@1' unknown.log || fail "outside-guard answered $rc on a library address the site does not carry, want 1 naming it: $(cat unknown.log)"
            mkdir empty
            rc=0; outside-guard empty /fixture || rc=$?
            [ "$rc" = 2 ] || fail "outside-guard answered $rc on a directory with nothing to read, want 2"
            rc=0; outside-guard not-there /fixture || rc=$?
            [ "$rc" = 2 ] || fail "outside-guard answered $rc on a missing directory, want 2"
            # The two guards the publish runs before every rsync, every answer: lfs-pointer-guard reads the
            # published site clean (0), refuses it with a pointer planted (1, naming the file) and calls an empty
            # directory unread (2); analytics-guard calls a directory with no script file, and a missing one,
            # unread (2) — its refusals are step 3's.
            rc=0; lfs-pointer-guard "$s" > lfs-clean.log 2>&1 || rc=$?
            [ "$rc" = 0 ] || fail "lfs-pointer-guard answered $rc on the published site, want 0: $(cat lfs-clean.log)"
            cp -r "$s" lfsplanted && printf 'version https://git-lfs.github.com/spec/v1\noid sha256:%064d\nsize 123\n' 0 > lfsplanted/maps/map-one.png
            rc=0; lfs-pointer-guard lfsplanted 2> lfs-planted.log || rc=$?
            [ "$rc" = 1 ] && grep -q 'maps/map-one\.png' lfs-planted.log || fail "lfs-pointer-guard answered $rc on a site with a pointer planted, want 1 naming it: $(cat lfs-planted.log)"
            rc=0; lfs-pointer-guard empty || rc=$?
            [ "$rc" = 2 ] || fail "lfs-pointer-guard answered $rc on an empty directory, want 2"
            rc=0; analytics-guard empty || rc=$?
            [ "$rc" = 2 ] || fail "analytics-guard answered $rc on a directory with no script file, want 2"
            rc=0; analytics-guard not-there || rc=$?
            [ "$rc" = 2 ] || fail "analytics-guard answered $rc on a missing directory, want 2"
            # The image's /etc/gitconfig configures the LFS filter — without it the job's `git lfs pull` fetches
            # nothing and exits 0 ([[dnd-worker-lfs-filter]]) — and an empty config fails the same read.
            lfsenv() { PATH=${pkgs.gitMinimal}/bin:${pkgs.git-lfs}/bin:$PATH GIT_CONFIG_SYSTEM=$1 GIT_CONFIG_GLOBAL=/dev/null git lfs env; }
            want='git config filter.lfs.process = "git-lfs filter-process"'
            lfsenv ${p.etc}/etc/gitconfig | grep -xF -- "$want" >/dev/null \
              || fail "the image's /etc/gitconfig does not configure the LFS filter — the job's git lfs pull would fetch nothing and exit 0"
            if lfsenv /dev/null | grep -xF -- "$want" >/dev/null; then fail "an empty git config passed the LFS filter read — the check has lost its teeth"; fi

            # 6. The vault sites' look. Every vault repo carries a copy of quartz.config.vault.yaml as
            # its quartz.config.yaml; the fixture vault is published with THAT file, and each of its
            # `# vault:` differences is read back from the pages — against step 1's site, the same
            # vault on upstream's defaults, so a mark upstream renames fails on the control and a
            # check never passes for want of looking.
            m=$misses
            mkdir -p repos/vaultlook && cp -r repos/site/vault repos/vaultlook/
            printf -- '---\ndraft: true\n---\n\n# A draft\n\nNot for the site yet.\n' > repos/vaultlook/vault/Draft.md
            printf -- '---\ndraft: false\n---\n\n# Not a draft\n\nFor the site.\n' > "repos/vaultlook/vault/Not Draft.md"
            cp --no-preserve=mode ${./app/quartz/quartz.config.vault.yaml} repos/vaultlook/quartz.config.yaml   # the store's copy is read-only; a checkout's is not
            (cd repos/vaultlook && SITE=vault SLUG=vaultlook quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") \
              || fail "the publish with the vault settings failed"
            v=$TMPDIR/sites/vault/vaultlook
            # A note marked a draft stays off the site, its text included: a plugin the settings named
            # did that until 2026-11-08, Quartz itself since. The note beside it, marked draft: false,
            # is what proves the read can see.
            test -s "$v/not-draft.html" || fail "the vault settings' site has no not-draft.html — the draft check cannot see"
            if test -e "$v/draft.html"; then fail "the vault settings' site publishes a note marked draft: true"; fi
            if grep -rqF 'Not for the site yet' "$v"; then fail "a draft's text is on the vault settings' site"; fi
            differs() {  # differs <page> <mark> <upstream's defaults write it: yes|no> <what the settings do>
              # the site read is $look, named $lookname — the vault settings' here, the campaign settings' in step 9
              local page=$1 mark=$2 control=$3 what=$4 site=''${look:-$v} name=''${lookname:-the vault settings}
              # a page that is not there has no mark either: unread, never clean
              test -s "$s/$page" || fail "the control has no $page to read ($what)"
              test -s "$site/$page" || fail "$name' site has no $page to read ($what)"
              if [ "$control" = yes ]; then
                grep -q -- "$mark" "$s/$page" || fail "the control lost its mark: upstream's defaults no longer write $mark into $page ($what)"
                if grep -q -- "$mark" "$site/$page"; then fail "$name — $what — and $page still carries $mark"; fi
              else
                if grep -q -- "$mark" "$s/$page"; then fail "the control lost its mark: upstream's defaults now write $mark into $page ($what)"; fi
                grep -q -- "$mark" "$site/$page" || fail "$name — $what — and $page does not carry $mark"
              fi
            }
            differs second-note.html readermode yes "no reader-mode button"
            differs index.html note-properties yes "no properties panel"
            differs index.html flex-component yes "the search and the dark-mode button each on a line of its own"
            differs folder/index.html 'class="explorer' yes "no explorer on a folder page"
            differs tags/alpha.html 'class="explorer' yes "no explorer on a tag page"
            differs index.html breadcrumb-container no "breadcrumbs on the index page too"
            differs index.html 'class="tags' no "a note's tags under its title"
            differs second-note.html desktop-only no "the explorer and the table of contents on a desktop only"
            # BPMN diagrams draw (the estate's plugin): the block becomes a diagram's container, which
            # upstream's defaults leave a code block; the file link under it opens the served file.
            differs process.html 'class="bpmn-diagram"' no "BPMN diagrams draw"
            differs process.html 'data-language="bpmn"' yes "the bpmn block is a diagram, not code"
            grep -q 'href="./diagrams/order-flow.bpmn"' "$v/process.html" || fail "the diagram's file link on the vault settings' site is not ./diagrams/order-flow.bpmn"
            test -s "$v/diagrams/order-flow.bpmn" || fail "the vault settings' site does not serve the diagram's file at diagrams/order-flow.bpmn"
            grep -q 'class="explorer' "$v/second-note.html" || fail "the vault settings lost the explorer on a note's page"
            grep -q 'href="https://vault.manamesh.org/"' "$v/index.html" || fail "the vault settings' footer link is not on the page"
            for f in CNAME favicon.ico; do
              test -e "$s/$f" || fail "the control lost its mark: upstream's defaults no longer write $f"
              if test -e "$v/$f"; then fail "the vault settings switch $f off, and the site carries one"; fi
            done
            # No `#word` in a note's text is a tag (parseTags: false) — and that keeps bold text that ends
            # in a #number bold, which is why it is set. A tag from a note's frontmatter stays a tag:
            # tags/alpha.html was read above.
            test -e "$s/tags/inlinetag.html" || fail "the control lost its mark: upstream's defaults no longer make a tag page of an inline #tag"
            if test -e "$v/tags/inlinetag.html"; then fail "the vault settings switch inline tags off, and the site has a tag page for one"; fi
            grep -q '#inlinetag' "$v/inline.html" || fail "the vault settings' site does not show the inline #tag as the text it is"
            grep -q '<strong>bold that ends in #7</strong>' "$v/inline.html" || fail "the vault settings' site lost the bold of text that ends in a #number"
            # Quotes as typed, as Obsidian shows them (enableSmartyPants: false): upstream's defaults
            # curl them, and on 2026-11-08's Quartz curled 76 of them the wrong way on 40 vault pages.
            differs inline.html 'it’s fine' yes "quotes as typed"
            grep -qF "it's fine" "$v/inline.html" || fail "the vault settings' site does not show the quote as typed"
            # A folder link reads as its note's name: [[Folder/Deep Note]] on the index page reads "Deep Note" —
            # Quartz's own since jackyzha0/quartz#2643's fix (5b863b07), which step 9 holds upstream's defaults to.
            # Read from the note's own text, the article: the backlinks beside it list "Deep Note" by its title
            # whatever the links say.
            articlelinks() { tr '\n' ' ' < "$1" | grep -o '<article[^>]*>.*</article>' | grep -o '<a [^>]*>[^<]*</a>'; }
            articlelinks "$v/index.html" > vaultlook.links || fail "the vault settings' index.html has no links in its article to read"
            grep -qF '>Deep Note</a>' vaultlook.links || fail "the vault settings' index.html does not read [[Folder/Deep Note]] as Deep Note: $(tr '\n' ' ' < vaultlook.links)"
            if grep -qF '>Folder/Deep Note</a>' vaultlook.links; then fail "a folder link on the vault settings' index.html still shows its folder"; fi
            # Every link a full page load: the single-page router is the one script that listens for the
            # browser's back button.
            routers() {
              local n=0 f
              while IFS= read -r -d "" f; do
                if grep -q popstate "$f"; then n=$((n + 1)); fi
              done < <(find "$1" -path "$1/static/lib" -prune -o -name '*.js' -print0)
              echo "$n"
            }
            [ "$(routers "$s")" -ge 1 ] || fail "the control lost its mark: no script of a default site listens for popstate"
            [ "$(routers "$v")" = 0 ] || fail "the vault settings switch the single-page router off, and a script still listens for popstate"
            node ${p.probe} --chromium "$chromium" --serve "$v" --prefix /vaultlook \
              --page "" --page second-note --page diagram --page folder/ --page process \
              --expect "":graph --expect "":search --expect "":explorer --expect second-note:katex --expect diagram:mermaid \
              --expect process:bpmn \
              || fail "site-probe refused the site published with the vault settings (above)"
            passed "$m" "the vault settings: every marked difference read back from the site, and the draft left off it"

            # 7. obsidianai's links. It computes a note's address in Python — Quartz's own rule,
            # written a second time — and finds the note a [[wikilink]] names by Obsidian's rule,
            # with Quartz's reading where Obsidian finds nothing. A vault of awkward names is
            # published with the vault settings, and links-check compares what that file answers
            # with the pages Quartz made, and each link with Quartz's own by the relation declared
            # for it below: a page only Obsidian's rule finds (a name two notes share), one only
            # Quartz links (two candidates of one length, which Obsidian settles by the order they
            # appeared in), another page than Quartz's. So a Quartz that starts or stops resolving
            # one of them reds here, in either direction — Quartz 5.1 started to find a nested note
            # named like its folder, and those two lines lost their declaration
            # ([[quartz-51-nested-links]]). Two rules of 5.1's are held by lines only the site's
            # reading answers: a note named like its folder, one folder down, linked with a dash
            # typed for its space, which Obsidian does not open; and a note whose name is written
            # with a combining accent, whose address is the name's in NFC — its bytes are spelled
            # out below, so no editor can quietly compose them.
            # Then every refusal once: a copy of the file that does not lowercase, a copy whose
            # lookup is the site's alone, no relation declared, a declared link the vault lacks,
            # and a vault with nothing in it, which it must call unread.
            l=repos/links/vault
            mkdir -p $l/Folder $l/Topic $l/A $l/B $l/Maps $l/Briefing $l/Cases/One \
              $l/Sub/Nested $l/journal $l/Twin $l/Else $l/Pick $l/Elsewhere "$l/Deep/Folder Note"
            printf -- '---\ntitle: Links\n---\n\n- [[Second Note]]\n- [[second note]]\n- [[Deep Note]]\n- [[Folder/Deep Note]]\n- [[Deep Note|the deep one]]\n- [[Second Note#A Heading]]\n- [[Topic]]\n- [[Topic/Topic]]\n- [[R&D 100%%]]\n- [[Über Uns]]\n- [[One/Case One]]\n- [[A/Same]]\n- [[Same]]\n- [[Nope]]\n- [[Map One.png]]\n- [[2026-07-05]]\n- [[Nested]]\n- [[Nested/Nested]]\n- [[Sub/Nested]]\n- [[Twin]]\n- [[Pick]]\n- [[second-note]]\n- [[Folder-Note]]\n- [[Folder-Note/Folder-Note]]\n- [[Caf\xc3\xa9]]\n- [[Cafe\xcc\x81]]\n' > $l/index.md
            printf '# Second Note\n\n## A Heading\n\nText.\n' > "$l/Second Note.md"
            printf '# Deep Note\n' > "$l/Folder/Deep Note.md"
            printf '# A note named like its folder\n' > $l/Topic/Topic.md
            printf '# An ampersand and a percent sign\n' > "$l/R&D 100%.md"
            printf '# An umlaut\n' > "$l/Über Uns.md"
            printf '# A question mark and a hash\n' > "$l/Was? Wie #1.md"
            printf '# One of two\n' > $l/A/Same.md
            printf '# The other\n' > $l/B/Same.md
            printf '# Found by the end of its path\n' > "$l/Cases/One/Case One.md"
            printf '# The morning briefing has this shape\n' > $l/Briefing/2026-07-05.md
            printf '# The journal has a note of the same name, on a shorter path\n' > $l/journal/2026-07-05.md
            printf '# Named like its folder, one folder down\n' > $l/Sub/Nested/Nested.md
            printf '# Named like its folder\n' > $l/Twin/Twin.md
            printf '# The same name on a path of the same length\n' > $l/Else/Twin.md
            printf '# Named like its folder, on the shorter path\n' > $l/Pick/Pick.md
            printf '# The same name on a longer path\n' > $l/Elsewhere/Pick.md
            printf '# Named like its folder, one folder down, with a space in its name\n' > "$l/Deep/Folder Note/Folder Note.md"
            printf '# Written with a combining accent: e, then U+0301\n' > "$l/$(printf 'Cafe\xcc\x81').md"
            printf '%s\n' 'obsidian-only [[2026-07-05]]' 'site-only [[Twin]]' 'other-page [[Pick]]' > repos/links/relations
            cp "repos/site/vault/Maps/Map One.png" "$l/Maps/Map One.png"
            cp --no-preserve=mode ${./app/quartz/quartz.config.vault.yaml} repos/links/quartz.config.yaml
            (cd repos/links && SITE=vault SLUG=links quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") \
              || fail "the publish of the links vault failed"
            linkscheck() { python3 ${./app/quartz/links-check.py} "$@"; }
            linkscheck ${./app/obsidianai/src/note_links.py} $l "$TMPDIR/sites/vault/links" repos/links/relations \
              || fail "obsidianai's note_links.py and Quartz stand otherwise to each other than declared, on an address or a link (above)"
            m=$misses
            mkdir wrong-rule && sed 's/\.lower()//' ${./app/obsidianai/src/note_links.py} > wrong-rule/note_links.py
            if cmp -s wrong-rule/note_links.py ${./app/obsidianai/src/note_links.py}; then fail "the wrong copy of note_links.py is the right one — nothing was taken out of it"; fi
            rc=0; linkscheck wrong-rule/note_links.py $l "$TMPDIR/sites/vault/links" repos/links/relations 2> links-wrong.log || rc=$?
            [ "$rc" = 1 ] || { cat links-wrong.log; fail "links-check answered $rc on a rule that does not lowercase, want 1"; }
            grep -q '^links-check: Second Note.md: .*redirect page' links-wrong.log || { cat links-wrong.log; fail "links-check's refusal does not name Second Note.md as landing on a redirect page"; }
            grep -q '^links-check: \[\[second note\]\]: note_links links nothing, Quartz links second-note.html' links-wrong.log || { cat links-wrong.log; fail "links-check's refusal does not name the link Quartz resolves and the wrong rule does not"; }
            passed "$m" "links-check refused the rule that does not lowercase: $(grep -c '^links-check: ' links-wrong.log) line(s)"
            # the lookup as it was until 2026-10-09 — the site's reading alone — against the same declarations
            m=$misses
            mkdir site-alone && sed 's/ranked = self\.candidates(target, source)/ranked = []/' ${./app/obsidianai/src/note_links.py} > site-alone/note_links.py
            if cmp -s site-alone/note_links.py ${./app/obsidianai/src/note_links.py}; then fail "the site-alone copy of note_links.py is the right one — nothing was taken out of it"; fi
            rc=0; linkscheck site-alone/note_links.py $l "$TMPDIR/sites/vault/links" repos/links/relations 2> links-site-alone.log || rc=$?
            [ "$rc" = 1 ] || { cat links-site-alone.log; fail "links-check answered $rc on a lookup that is the site's alone, want 1"; }
            for want in '[[2026-07-05]]: neither links a page — declared obsidian-only' \
                        '[[Twin]]: both link else/twin.html — declared site-only' \
                        '[[Pick]]: both link elsewhere/pick.html — declared other-page'; do
              grep -qF "links-check: $want" links-site-alone.log || { cat links-site-alone.log; fail "links-check's refusal of the site-alone lookup does not say: $want"; }
            done
            passed "$m" "links-check refused the lookup that is the site's alone: $(grep -c '^links-check: ' links-site-alone.log) line(s)"
            # no relation declared: each of the three kinds is named as it is observed
            m=$misses
            rc=0; linkscheck ${./app/obsidianai/src/note_links.py} $l "$TMPDIR/sites/vault/links" 2> links-undeclared.log || rc=$?
            [ "$rc" = 1 ] || { cat links-undeclared.log; fail "links-check answered $rc with no relation declared, want 1"; }
            for want in "[[2026-07-05]]: note_links links journal/2026-07-05.html, Quartz's own link opens nothing" \
                        '[[Twin]]: note_links links nothing, Quartz links else/twin.html' \
                        '[[Pick]]: note_links links pick/index.html, Quartz elsewhere/pick.html'; do
              grep -qF "links-check: $want" links-undeclared.log || { cat links-undeclared.log; fail "links-check, with no relation declared, does not say: $want"; }
            done
            passed "$m" "links-check refused the undeclared relations: $(grep -c '^links-check: ' links-undeclared.log) line(s)"
            printf '%s\n' 'obsidian-only [[Not In The Index]]' > relations-stray
            rc=0; linkscheck ${./app/obsidianai/src/note_links.py} $l "$TMPDIR/sites/vault/links" relations-stray 2> /dev/null || rc=$?
            [ "$rc" = 2 ] || fail "links-check answered $rc on a declared link the vault's index does not have, want 2"
            mkdir no-notes
            rc=0; linkscheck ${./app/obsidianai/src/note_links.py} no-notes "$TMPDIR/sites/vault/links" 2> /dev/null || rc=$?
            [ "$rc" = 2 ] || fail "links-check answered $rc on a vault with nothing in it, want 2"

            # 8. The BPMN plugin. A vault published with the vault settings, whose notes show diagrams
            # with every key of the Obsidian plugin's block and with every fault a block can carry: the
            # keys are read back from the pages, each fault is shown on its page in the plugin's words
            # while the site still publishes (Daniel, 2026-11-14: "3. a"), and the publish's log names
            # each on a "bpmn:" line. Then the browser: diagrams drawn, and a file the viewer cannot
            # read and a viewer the site does not serve each shown where the diagram would be. Last, a
            # plugin without its viewer, refused.
            m=$misses
            b=repos/bpmn/vault
            mkdir -p $b/Diagrams $b/A $b/B
            cp --no-preserve=mode ${./app/quartz/plugins/bpmn/fixture/flow.bpmn} "$b/Diagrams/Order Flow.bpmn"
            cp --no-preserve=mode ${./app/quartz/plugins/bpmn/fixture/swimlanes.bpmn} $b/Diagrams/Swimlanes.bpmn
            cp --no-preserve=mode ${./app/quartz/plugins/bpmn/fixture/flow.bpmn} $b/A/Twin.bpmn
            cp --no-preserve=mode ${./app/quartz/plugins/bpmn/fixture/flow.bpmn} $b/B/Twin.bpmn
            printf 'this is not BPMN\n' > $b/Broken.bpmn
            printf -- '# Diagrams\n\n[[Fixed]], [[Problems]], [[Unreadable]]\n' > $b/index.md
            printf -- '# Fixed\n\n```bpmn\nurl: ./Order Flow.bpmn\nenablepanzoom: false\nopendiagram: false\nheight: 250\n```\n\n```bpmn\nurl: Diagrams/Swimlanes.bpmn\nzoom: 1.5\nx: 10\ny: 5\nshowzoom: false\nforcewhitebackground: false\n```\n' > $b/Diagrams/Fixed.md
            printf -- '# Problems\n\n```bpmn\nurl: [[No Such.bpmn]]\n```\n\n```bpmn\nurl: [[Order Flow.bpmn]]\ncolour: red\n```\n\n```bpmn\nurl: [[Order Flow.bpmn]]\nheight: tall\n```\n\n```bpmn\nurl: [[Twin.bpmn]]\n```\n\n```bpmn\nurl: [[index]]\n```\n\n```bpmn\nheight: 300\n```\n' > $b/Problems.md
            printf -- '# Unreadable\n\n```bpmn\nurl: [[Broken.bpmn]]\n```\n' > $b/Unreadable.md
            cp --no-preserve=mode ${./app/quartz/quartz.config.vault.yaml} repos/bpmn/quartz.config.yaml
            (cd repos/bpmn && SITE=vault SLUG=bpmn quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") > bpmn.log 2>&1 \
              || { cat bpmn.log; fail "the publish of a vault whose blocks carry faults failed — a fault in a block is shown, never refused"; }
            d=$TMPDIR/sites/vault/bpmn
            for f in bpmn-viewer.js bpmn-js.css diagram-js.css LICENSE; do
              test -s "$d/static/plugins/bpmn/$f" || fail "the site does not serve the viewer's $f at static/plugins/bpmn/"
            done
            # Every key, read back: ./ from the note's folder, a path from the root, the canvas's height,
            # fixed instead of panning, no file link, a fixed zoom with x and y times 10 (the Obsidian
            # plugin's own reading), no zoom buttons.
            fixed=$d/diagrams/fixed.html
            grep -q 'data-bpmn-name="Order Flow.bpmn"' "$fixed" || fail "./Order Flow.bpmn from Diagrams/Fixed.md did not find the file beside it"
            grep -q 'data-bpmn-panzoom="false"' "$fixed" || fail "enablepanzoom: false is not on the page"
            grep -q 'height:250px' "$fixed" || fail "height: 250 is not the canvas's height"
            grep -q 'data-bpmn-name="Swimlanes.bpmn"' "$fixed" || fail "Diagrams/Swimlanes.bpmn, a path from the root, did not find its file"
            grep -q 'data-bpmn-zoom="1.5" data-bpmn-x="100" data-bpmn-y="50" data-bpmn-showzoom="false"' "$fixed" || fail "zoom 1.5 with x 10 and y 5, and showzoom: false, are not on the page as the plugin reads them"
            [ "$(grep -o 'class="bpmn-open' "$fixed" | wc -l)" = 1 ] || fail "opendiagram: false left a file link, or the other diagram lost its own"
            # Every fault a block can carry, on the page in the plugin's words and on a line of the log.
            for want in 'no file in the vault is called No Such.bpmn' 'a setting the site does not know: colour' \
                        'height is a number, not' 'Twin.bpmn fits more than one file (A/Twin.bpmn, B/Twin.bpmn)' \
                        '[[index]] names index.md, which is not a .bpmn file' 'it names no file (url:)'; do
              grep -qF -- "BPMN diagram: $want" "$d/problems.html" || fail "the page does not show the fault: $want"
              grep -qF -- "bpmn: Problems.md: $want" bpmn.log || fail "the publish's log does not name the fault: $want"
            done
            if grep -q 'data-language="bpmn"' "$d/problems.html"; then fail "a block with a fault was left as code — it is shown in the diagram's place"; fi
            # The browser: the diagrams drawn, and a file the viewer cannot read shown in the diagram's place.
            node ${p.probe} --chromium "$chromium" --serve "$d" --prefix /bpmn \
              --page diagrams/fixed --page unreadable --expect diagrams/fixed:bpmn --expect unreadable:bpmn-failed \
              || fail "site-probe refused the BPMN site (above)"
            # ... and a site that does not serve the viewer: the page says so where the diagram would be.
            cp -r "$d" noviewer && rm noviewer/static/plugins/bpmn/bpmn-viewer.js
            node ${p.probe} --chromium "$chromium" --serve noviewer --prefix /bpmn --page diagrams/fixed --expect diagrams/fixed:bpmn-failed \
              > probe-noviewer.log 2>&1 || { cat probe-noviewer.log; fail "a page whose viewer is not served does not say so in the diagram's place"; }
            passed "$m" "the BPMN plugin: every key read back, $(grep -c '^bpmn: ' bpmn.log) faults shown on the page with the site published, diagrams drawn and failing in the browser"
            # A plugin without its viewer cannot draw: it fails to load, which Quartz reports with its ✗,
            # and the publish refuses — naming the file that is missing.
            cp -aL "$tree" noviewertree && chmod -R u+w noviewertree && rm noviewertree/plugins/bpmn/viewer/bpmn-viewer.js
            plain bpmnviewer
            cp --no-preserve=mode ${./app/quartz/quartz.config.vault.yaml} repos/bpmnviewer/quartz.config.yaml
            refused bpmnviewer 1 "$fault" 'bpmn-viewer.js' --tree "$TMPDIR/noviewertree"
            rm -rf noviewertree

            # 9. The campaign wikis (app/quartz/quartz.config.campaign.yaml, [[quartz-v5-campaign-sites]]). The
            # fixture vault grows into one shaped like theirs — entities in folders, linked [[Folder/Name]], and a
            # map whose markers and lines sit in the Obsidian Leaflet plugin's data.json — and is published with
            # THAT file: each `# campaign:` difference read back against step 1's site, upstream's defaults on the
            # same vault. Then the map plugin (app/quartz/plugins/leaflet): the block's keys read back, each fault
            # shown on its page and named in the log while the site publishes (Daniel, 2026-11-14, for BPMN:
            # "3. a"), the map drawn in the browser with its marker's icon font, and an image the browser cannot
            # load, a site that does not serve Leaflet and one that does not serve the icons each caught; a plugin
            # without its Leaflet refused. Then the link text: a folder link read as its note's name by Quartz
            # itself, on upstream's defaults and with the campaign settings. Last, folder-redirects: every old
            # folder address of the site has a redirect page to its folder's page, the umlaut lowercased as Quartz
            # lowercases it.
            m=$misses
            c=repos/campaign/vault
            mkdir -p repos/campaign && cp -r repos/site/vault repos/campaign/
            mkdir -p $c/NPC $c/Location $c/Ordner "$c/$(printf '\xc3\x84rger')" $c/A $c/B $c/.obsidian/plugins/obsidian-leaflet-plugin
            printf -- '# Entities\n\n- [[NPC/Mad Maggie]]\n- [[NPC/Bob]]\n- [[Ordner/\xc3\x9cbersicht]]\n- [[NPC/Mad Maggie|the captain]]\n- [[NPC/Mad Maggie#Past]]\n- [[Maps/World]]\n' > $c/Entities.md
            printf -- '# Mad Maggie\n\n## Past\n\nA pirate.\n\n## Now\n\nStill a pirate. See [[Location/Candlekeep]].\n' > "$c/NPC/Mad Maggie.md"
            printf -- '# Bob\n\nA sailor.\n' > $c/NPC/Bob.md
            printf -- '# \xc3\x9cbersicht\n\nAn overview.\n' > "$c/Ordner/$(printf '\xc3\x9cbersicht').md"
            printf -- '# Trouble\n\nA folder with an umlaut.\n' > "$c/$(printf '\xc3\x84rger')/Trouble.md"
            printf -- '# Candlekeep\n\n## History\n\nA library.\n' > $c/Location/Candlekeep.md
            cp "repos/site/vault/Maps/Map One.png" "$c/Maps/World Map.png"
            cp "repos/site/vault/Maps/Map One.png" $c/A/Twin.png
            cp "repos/site/vault/Maps/Map One.png" $c/B/Twin.png
            printf 'this is not an image\n' > $c/Maps/Broken.png
            printf -- '# World\n\n```leaflet\nid: world-map\nimage: [[World Map.png]]\nheight: 300px\nwidth: 90%%\nminZoom: -2\nmaxZoom: 4\ndefaultZoom: -1\nzoomDelta: 0.25\ndarkMode: false\nunit: miles\n```\n' > $c/Maps/World.md
            printf -- '# Unloadable\n\n```leaflet\nid: broken-map\nimage: [[Broken.png]]\n```\n' > $c/Maps/Unloadable.md
            printf -- '# Problems\n\n```leaflet\nimage: [[World Map.png]]\n```\n\n```leaflet\nid: noimage\n```\n\n```leaflet\nid: missing\nimage: [[No Such.png]]\n```\n\n```leaflet\nid: web\nimage: https://example.invalid/map.png\n```\n\n```leaflet\nid: zoom\nimage: [[World Map.png]]\nminZoom: deep\n```\n\n```leaflet\nid: tall\nimage: [[World Map.png]]\nheight: tall\n```\n\n```leaflet\nid: note\nimage: [[Candlekeep]]\n```\n\n```leaflet\nid: twin\nimage: [[Twin.png]]\n```\n' > $c/Maps/Problems.md
            printf '%s\n' '{"mapMarkers":[{"id":"world-map","markers":[' \
              '{"type":"library","loc":[-10,10],"link":"Candlekeep","description":"Candlekeep"},' \
              '{"type":"nosuch","loc":[-20,20],"link":"Nowhere","description":"Nowhere"},' \
              '{"type":"default","loc":[-5,5],"link":"Location/Candlekeep#History","description":"the library history"}],' \
              '"shapes":[{"type":"polyline","color":"#3388FF","vertices":[{"lat":-1,"lng":1},{"lat":-2,"lng":2}]},' \
              '{"type":"polygon","color":"#ff0000","vertices":[{"lat":-3,"lng":3},{"lat":-4,"lng":3},{"lat":-4,"lng":4}]}],"overlays":[]}],' \
              '"defaultMarker":{"type":"default","iconName":"map-marker","color":"#dddddd"},' \
              '"markerIcons":[{"type":"library","iconName":"book","color":"#8B4513"}]}' > $c/.obsidian/plugins/obsidian-leaflet-plugin/data.json
            cp --no-preserve=mode ${./app/quartz/quartz.config.campaign.yaml} repos/campaign/quartz.config.yaml
            (cd repos/campaign && SITE=dndlog SLUG=campaign quartz-publish --work "$TMPDIR/work" --root "$TMPDIR/sites") > campaign.log 2>&1 \
              || { cat campaign.log; fail "the publish with the campaign settings failed — a fault in a map block is shown, never refused"; }
            k=$TMPDIR/sites/dndlog/campaign
            # Each `# campaign:` difference, against the same vault on upstream's defaults.
            look=$k lookname="the campaign settings"
            differs index.html note-properties yes "no properties panel"
            differs index.html 'class="tags' no "a note's tags under its title"
            differs inline.html 'it’s fine' yes "quotes as typed"
            differs second-note.html desktop-only no "the table of contents on a desktop only"
            look="" lookname=""
            grep -qF "it's fine" "$k/inline.html" || fail "the campaign settings' site does not show the quote as typed"
            grep -qF '<title>Second Note | D&amp;D Notes</title>' "$k/second-note.html" || fail "the campaign settings' title suffix ' | D&D Notes' is not on second-note.html"
            if grep -qF 'D&amp;D Notes' "$s/second-note.html"; then fail "the control lost its mark: upstream's defaults now write the campaign's title suffix"; fi
            test -e "$s/CNAME" || fail "the control lost its mark: upstream's defaults no longer write a CNAME file"
            if test -e "$k/CNAME"; then fail "the campaign settings switch the CNAME file off, and the site carries one"; fi
            test -e "$k/favicon.ico" || fail "the campaign sites carried a favicon under v4, and the campaign settings' site has none"
            [ "$(routers "$k")" = 0 ] || fail "the campaign settings switch the single-page router off, and a script still listens for popstate"
            if test -e "$k/tags/inlinetag.html"; then fail "the campaign settings switch inline tags off, and the site has a tag page for one"; fi
            grep -q '<strong>bold that ends in #7</strong>' "$k/inline.html" || fail "the campaign settings' site lost the bold of text that ends in a #number"
            passed "$m" "the campaign settings: every marked difference read back from the site"

            # The map: the block's keys as the plugin wrote them, its image and its markers' notes given their
            # addresses by Quartz's own link pass, Leaflet and Font Awesome served by the site.
            m=$misses
            mapconfig() {  # mapconfig <page>: each map's settings on the page, decoded, one JSON line per map
              node -e 'const h=require("fs").readFileSync(process.argv[1],"utf8");for(const x of h.matchAll(/data-leaflet-config="([^"]*)"/g))console.log(x[1].replace(/&#x([0-9a-f]+);/gi,(_,n)=>String.fromCodePoint(parseInt(n,16))).replace(/&#(\d+);/g,(_,n)=>String.fromCodePoint(Number(n))).replace(/&quot;/g,"\"").replace(/&lt;/g,"<").replace(/&gt;/g,">").replace(/&amp;/g,"&"))' "$1"
            }
            w=$k/maps/world.html
            mapconfig "$w" > world.json
            [ "$(wc -l < world.json)" = 1 ] || fail "maps/world.html carries $(wc -l < world.json) map(s), want 1"
            for want in '"id":"world-map"' '"height":"300px"' '"width":"90%"' '"minZoom":-2' '"maxZoom":4' '"defaultZoom":-1' '"zoomDelta":0.25' '"darkMode":false' \
                        '"library":{"icon":"book","color":"#8B4513"}' '"default":{"icon":"map-marker","color":"#dddddd"}' \
                        '"lat":-10,"lng":10,"type":"library","label":"Candlekeep","link":0' '"type":"default","label":"Nowhere","link":-1' \
                        '"kind":"polyline","color":"#3388FF"' '"kind":"polygon","color":"#ff0000"'; do
              grep -qF -- "$want" world.json || fail "the map on maps/world.html does not carry $want: $(cat world.json)"
            done
            grep -q '<img class="leaflet-map-image" src="../maps/world-map.png"' "$w" || fail "the map's image on maps/world.html is not given its address ../maps/world-map.png: $(grep -o '<img class="leaflet-map-image"[^>]*>' "$w")"
            test -s "$k/maps/world-map.png" || fail "the site does not serve the map's image at maps/world-map.png"
            grep -q 'href="../location/candlekeep"' "$w" || fail "the marker Candlekeep's note is not given its address ../location/candlekeep"
            grep -q 'href="../location/candlekeep#history"' "$w" || fail "the marker with a heading is not given ../location/candlekeep#history: $(grep -o 'leaflet-map-links.*' "$w" | cut -c1-400)"
            if grep -q 'data-language="leaflet"' "$w"; then fail "the leaflet block on maps/world.html was left as code"; fi
            for f in leaflet/leaflet.js leaflet/leaflet.css leaflet/LICENSE leaflet/images/layers.png fontawesome/css/all.min.css fontawesome/webfonts/fa-solid-900.woff2 fontawesome/LICENSE.txt; do
              test -s "$k/static/plugins/leaflet/$f" || fail "the site does not serve $f at static/plugins/leaflet/"
            done
            # What it does not draw is named in the log, and the map is drawn without it.
            for want in 'world-map: the site does not draw unit' \
                        'world-map: the marker Nowhere links Nowhere, which the vault does not have — it shows its text' \
                        'world-map: the marker type nosuch is not in .obsidian/plugins/obsidian-leaflet-plugin/data.json — drawn as the default'; do
              grep -qF -- "leaflet: Maps/World.md: $want" campaign.log || fail "the publish's log does not say: leaflet: Maps/World.md: $want"
            done
            # Every fault a block can carry, on the page in the plugin's words and on a line of the log.
            for want in 'it has no id — the Obsidian plugin draws no map without one' 'noimage names no image (image:)' \
                        'no file in the vault is called No Such.png' \
                        "web's image is a web address (https://example.invalid/map.png) — the site draws an image from the vault" \
                        'minZoom is a number, not "deep"' 'height is a length like 500px or 100%, not "tall"' \
                        'Candlekeep names Location/Candlekeep.md, which is a note, not an image' \
                        'Twin.png fits more than one file (A/Twin.png, B/Twin.png) — write its path'; do
              html=$(printf '%s' "Map: $want" | sed 's/&/\&amp;/g; s/"/\&quot;/g; s/</\&lt;/g')   # as Quartz writes a text's quotes
              grep -qF -- "Map: $want" "$k/maps/problems.html" || grep -qF -- "$html" "$k/maps/problems.html" || fail "maps/problems.html does not show the fault: $want"
              grep -qF -- "leaflet: Maps/Problems.md: $want" campaign.log || fail "the publish's log does not name the fault: $want"
            done
            if grep -q 'data-language="leaflet"' "$k/maps/problems.html"; then fail "a map block with a fault was left as code — it is shown in the map's place"; fi
            # The browser: the map drawn with its marker's icon font, an image it cannot load said in its place.
            node ${p.probe} --chromium "$chromium" --serve "$k" --prefix /campaign \
              --page maps/world --page maps/unloadable --page "" --page npc/ \
              --expect maps/world:leaflet --expect maps/unloadable:leaflet-failed --expect "":graph --expect "":search --expect "":explorer \
              || fail "site-probe refused the campaign site (above)"
            # ... a site that does not serve Leaflet: the page says so where the map would be.
            cp -r "$k" noleaflet && rm noleaflet/static/plugins/leaflet/leaflet/leaflet.js
            node ${p.probe} --chromium "$chromium" --serve noleaflet --prefix /campaign --page maps/world --expect maps/world:leaflet-failed \
              > probe-noleaflet.log 2>&1 || { cat probe-noleaflet.log; fail "a page whose Leaflet is not served does not say so in the map's place"; }
            # ... and one that does not serve the icons' font: the markers would be empty boxes, and the probe refuses.
            cp -r "$k" noicons && rm noicons/static/plugins/leaflet/fontawesome/webfonts/fa-solid-900.*
            rc=0; node ${p.probe} --chromium "$chromium" --serve noicons --prefix /campaign --page maps/world --expect maps/world:leaflet > probe-noicons.log 2>&1 || rc=$?
            [ "$rc" = 1 ] && grep -q 'MISSING: leaflet' probe-noicons.log || { cat probe-noicons.log; fail "site-probe answered $rc on markers whose icon font is not served, want 1 naming leaflet"; }
            # ... saying how far the map got, which is what a gate log has to go on when a map is missed for real
            grep -q 'leaflet-icons=missing: ' probe-noicons.log || { cat probe-noicons.log; fail "site-probe's refusal of markers whose icon font is not served does not say why (leaflet-icons=missing: …)"; }
            echo "refused as designed: markers whose icon font is not served — $(grep -o 'leaflet-icons=missing: [^;]*' probe-noicons.log | sed -n 1p)"
            passed "$m" "the map plugin: its keys and markers read back, $(grep -c '^leaflet: ' campaign.log) line(s) in the log, the map drawn with its icons and failing in the browser"
            # A plugin without its Leaflet cannot draw: it fails to load, and the publish refuses, naming the file.
            cp -aL "$tree" noleaflettree && chmod -R u+w noleaflettree && rm noleaflettree/plugins/leaflet/assets/leaflet/leaflet.js
            plain leafletless
            cp --no-preserve=mode ${./app/quartz/quartz.config.campaign.yaml} repos/leafletless/quartz.config.yaml
            refused leafletless 1 "$fault" 'leaflet.js' --tree "$TMPDIR/noleaflettree"
            rm -rf noleaflettree

            # The link text: a folder link with no text of its own reads as its note's name, one with its own text
            # keeps it, a name with a space or an umlaut as well as one without — Quartz's own since
            # jackyzha0/quartz#2643's fix (5b863b07, 2026-11-21), which took the estate's link-text plugin's place.
            # Read from the note's own text, the article (articlelinks, step 6) — the backlinks beside it list
            # "Deep Note" by its title whatever the links say.
            m=$misses
            articlelinks "$k/entities.html" > entities.links || fail "the campaign settings' entities.html has no links in its article to read"
            for want in '>Mad Maggie</a>' '>Bob</a>' '>Übersicht</a>' '>the captain</a>'; do
              grep -qF -- "$want" entities.links || fail "the campaign settings' entities.html does not read $want: $(cat entities.links)"
            done
            if grep -qF '>NPC/Mad Maggie</a>' entities.links; then fail "a folder link on the campaign settings' entities.html still shows its folder"; fi
            articlelinks "$k/index.html" | grep -F '>Deep Note</a>' >/dev/null || fail "the campaign settings' index.html does not read [[Folder/Deep Note]] as Deep Note"
            # Upstream's defaults on the same vault: the fix is Quartz's, so a Quartz that loses it shows the folder on
            # every site again — the sites' settings name nothing that would put it back.
            articlelinks "$s/index.html" > control.links || fail "the control's index.html has no links in its article to read"
            grep -qF '>Deep Note</a>' control.links || fail "upstream's defaults read [[Folder/Deep Note]] as $(grep -oF -e '>Folder/Deep Note</a>' control.links || echo 'something else'): this Quartz lost jackyzha0/quartz#2643's fix, and every site's folder links show their folders again"
            passed "$m" "the link text: a folder link reads as its note's name — Quartz's own, on upstream's defaults and with the campaign settings"

            # folder-redirects: every old folder of the campaign site opens its folder's page — the umlaut's folder
            # lowercased as Quartz lowercases it, which a shell's own lowercasing does not do outside a UTF-8 locale
            # — and the meetings case of step 1 has its one; then its own refusals.
            m=$misses
            for f in NPC:npc Location:location Maps:maps Ordner:ordner Folder:folder "$(printf '\xc3\x84rger'):$(printf '\xc3\xa4rger')"; do
              old=''${f%%:*} new=''${f#*:}
              test -s "$k/$new/index.html" || fail "the campaign site has no folder page $new/"
              url="/campaign/$(node -e 'console.log(encodeURIComponent(process.argv[1]))' "$new")/"
              grep -qF "url=$url" "$k/$old/index.html" 2>/dev/null || fail "the old folder address $old/ has no redirect page to $url"
            done
            grep -q 'folder-redirects: [1-9][0-9]* old folder address' campaign.log || fail "the publish's log does not say how many old folders it gave a redirect page"
            grep -qF 'url=/fixture/folder/' "$s/Folder/index.html" || fail "step 1's site has no redirect page at its old folder address Folder/"
            if test -e "$k/npc/index.html" && grep -q 'http-equiv="refresh"' "$k/npc/index.html"; then fail "folder-redirects overwrote the folder page npc/index.html with a redirect"; fi
            rc=0; folder-redirects 2> /dev/null || rc=$?
            [ "$rc" = 2 ] || fail "folder-redirects answered $rc with no arguments, want 2"
            rc=0; folder-redirects not-there /campaign 2> /dev/null || rc=$?
            [ "$rc" = 2 ] || fail "folder-redirects answered $rc on a missing directory, want 2"
            passed "$m" "folder-redirects: every old folder of the campaign site opens its folder's page"
            if [ "$misses" != 0 ]; then echo "quartz-fixture: $misses check(s) missed — each is named above" >&2; exit 1; fi
            touch $out
          '';

        # Kestra task image ([[kestra-task-images-loaded]], ADR-0075): the image every
        # script task in app/kestra-flows/ runs. Its effect is unobservable here — it
        # executes in a rootless podman inside a container on msa2 — so this asserts the
        # things the flows DEPEND ON and nothing would red until a tick failed: the CA
        # store and fakeNss DECLARATIONS at eval (app/quartz/image.nix's `caDeclared` idiom — a store image
        # ships neither for free; three flows do public HTTPS from inside the sandbox, and
        # the image file records what each of the two actually buys, measured on the real
        # sandbox rather than assumed), then, in the sandbox, that its own contents really
        # provide the three binaries Kestra and the probes name — `/bin/sh` (the runner
        # invokes `/bin/sh -c`, measured 2026-09-04), a bare `python` (its script line is
        # `"python" "<file>.py"`) and `wget` (exec-isolation-probe's only tool) — that the
        # declared SSL_CERT_FILE path names a file cacert actually carries at that path,
        # and that it parses as a real trust store. A nixpkgs rename on any of those is a
        # green pipeline and a dead morning briefing otherwise.
        kestra-task-image =
          let
            pkgs = imagePkgs;
            image = import ./app/kestra/task-images.nix { inherit pkgs; };
          in
          assert nixpkgs.lib.assertMsg image.passthru.caDeclared
            "kestra task image: it must ship cacert AND declare SSL_CERT_FILE at the bundle — python's ssl reads OpenSSL's store, and gmail-sort/calendar-agenda/taskmesh reach public HTTPS from the sandbox";
          assert nixpkgs.lib.assertMsg image.passthru.nssDeclared
            "kestra task image: it must ship dockerTools.fakeNss — /etc/passwd and /etc/group are parity with the alpine image it replaced, and without them getpwuid(0) raises for every caller (measured 2026-09-04); it also makes the NSS order declared rather than left to glibc's fallback";
          pkgs.runCommand "kestra-task-image" { } ''
            # The image's /bin is the merge of its contents' bin dirs: each name Kestra or a
            # probe types must come from one of them, not from this build's stdenv.
            for want in sh python wget; do
              found=""
              for p in ${toString image.passthru.contents}; do
                if [ -x "$p/bin/$want" ]; then found="$p"; break; fi
              done
              if [ -z "$found" ]; then
                echo "kestra-task-image: nothing in contents provides /bin/$want" >&2
                exit 1
              fi
              echo "/bin/$want <- $found"
            done

            # SSL_CERT_FILE names an absolute path INSIDE the image; it lands there from
            # cacert's own tree, so the declared path must exist in that package.
            bundle=${image.passthru.cacert}${image.passthru.caBundle}
            test -s "$bundle" || { echo "kestra-task-image: no CA bundle at the declared $bundle" >&2; exit 1; }

            ${image.passthru.python}/bin/python - "$bundle" <<'EOF'
            import ssl, sys
            # the stdlib the eight flows import — a python without ssl/urllib is not this image
            import json, os, re, time, pathlib, urllib.request, datetime  # noqa: F401
            ctx = ssl.create_default_context(cafile=sys.argv[1])
            n = ctx.cert_store_stats()["x509_ca"]
            assert n > 100, f"CA bundle parsed as only {n} authorities"
            print("python", sys.version.split()[0], "· CA authorities", n)
            EOF

            touch $out
          '';

        # tts portal unit tests (ADR-0075/0080): the suite that gated the retired
        # tts-app:test CI job, now run against the SAME nixpkgs env the store-built
        # image ships. This check is the POINT of the version trade, not a formality —
        # nixpkgs sits a little behind the requirements.txt it replaced (app/tts/image.nix
        # header carries the measured deltas), and the old pip-versioned gate tested
        # versions the image never ran. Queue semantics, the guarded claim, reap/retry,
        # the filename rule and the four endpoints, all engine-free: the handler's engine
        # call is an httpx.MockTransport, so nothing here reaches for Kokoro.
        tts-tests =
          let
            pkgs = imagePkgs;
            # Each target's folder, on the box that holds it, with the age of every tmpfiles rule
            # that box declares on it (app/tts/app/test_retention.py holds them to the registry,
            # ADR-0043 as amended 2026-11-15). The host paths are the pod's binds in compose.yaml,
            # and the test checks that too. A new target needs its line here, or the suite reds.
            fieldsOf = rule: builtins.filter (f: builtins.isString f && f != "") (builtins.split "[[:space:]]+" rule);
            folder = host: path: {
              inherit host path;
              ages = builtins.filter (age: age != "-")
                (map (fs: if builtins.length fs > 5 then builtins.elemAt fs 5 else "-")
                  (builtins.filter (fs: builtins.length fs > 1 && builtins.elemAt fs 1 == path)
                    (map fieldsOf self.nixosConfigurations.${host}.config.systemd.tmpfiles.rules)));
            };
          in pkgs.runCommand "tts-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.TTS_RETENTION_RULES = builtins.toJSON {
                ephemeral = folder "msa2" "/var/lib/tts/audio";
                briefing = folder "nas" "/tank/media/briefings";
                audiobook = folder "nas" "/tank/media/audiobooks";
              };
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [
                  ps.fastapi ps.aiosqlite ps.httpx ps.pydantic-settings
                ]))
                # THE SAME ffmpeg THE IMAGE SHIPS ([[tts-card-lane]], ADR-0085 §5). The card
                # engine answers WAV only and the portal transcodes, so this suite converts a
                # real WAV and asks ffprobe what came out: a nixpkgs pin that ever loses
                # libopus reds HERE rather than at 07:00 on a briefing. Not a test-only dep —
                # it is the production encoder, exercised in the env that ships it, and the
                # suite FAILS rather than skips if it is missing.
                pkgs.ffmpeg-headless
              ];
            } ''
            # the retention test skips without the hosts' rules; here it must run
            test -n "$TTS_RETENTION_RULES" || { echo "no TTS_RETENTION_RULES: the retention test would skip" >&2; exit 1; }
            cd ${./app/tts}
            python3 -m unittest discover -v -s app -t .
            touch $out
          '';

        # The Higgs engine's own suite (ADR-0085, [[tts-card-lane]]). It runs under nixpkgs'
        # python while the engine ships on the vendor image's 3.14 — deliberately: what is
        # tested here is the pure logic, which is the part a wrong answer hides in. The
        # splitter's German-date rule (narrower than the bench's, and the English regression
        # it fixes), the WAV path the image's missing soundfile made ours, and the guard's
        # verdict — round 1's "5 seconds of speech then silence to the token cap", which
        # reads as a fluent render and loses the text. Nothing here imports torch or
        # transformers: child.py loads them inside the child, after the spawn.
        # `-s engine -t .` on both this and tts-tests above is load-bearing — a bare
        # `discover .` from app/tts finds BOTH suites and runs each in the wrong env.
        # fastapi + httpx joined for test_main.py ([[tts-card-lane]]): the DOOR's refusal
        # branches are HTTP statuses, and two of them have already reached the portal as a
        # bare 500 (a latin-1 header, an unwrapped take()) — so they are fired through the
        # real ASGI app rather than reasoned about. Nothing here imports torch either way.
        tts-engine-tests =
          let pkgs = imagePkgs;
          in pkgs.runCommand "tts-engine-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [ ps.numpy ps.fastapi ps.httpx ]))
              ];
            } ''
            cd ${./app/tts}
            python3 -m unittest discover -v -s engine -t .
            touch $out
          '';

        # imagegen supervisor unit tests ([[imagegen-pod]], ADR-0088): the session's clocks fired
        # one by one (session.py is pure), and the door, the card turn and the child fired through
        # the REAL aiohttp app against a real child process (supervisor/fakecomfy.py, a stand-in
        # that answers the routes the supervisor uses the way ComfyUI v0.36.0 does) and a real card
        # queue in a temp directory — spawn, reap, a crash, a refusal, the wait behind another
        # holder, the drain past the backstop, the self-test's three verdicts, and the reader that
        # reads a prompt's model files beside it (ADR-0098) — a mode-000 weight among them, which is
        # why this build must not run as root. aiohttp, pillow and pyyaml come from nixpkgs here and
        # from the image or the wheel tree in the pod: same API, and nothing in the suite imports
        # torch or needs a card. Loopback only — the sandbox has it.
        imagegen-supervisor-tests =
          let pkgs = imagePkgs;
          in pkgs.runCommand "imagegen-supervisor-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [ ps.aiohttp ps.pillow ps.pyyaml ]))
              ];
            } ''
            cd ${./app/imagegen}
            python3 -W error::DeprecationWarning -m unittest discover -v -s supervisor -t .
            touch $out
          '';

        # imagegen's downloader ([[imagegen-model-bakeoff]]): the one door a weight reaches msa2 through
        # (app/imagegen/tools/rig/bench/fetch.py) carries Daniel's Civitai key, and python's urllib hands
        # an Authorization header on to whatever host a redirect names — Civitai answers every download
        # with a redirect to a signed CDN URL. So the real CLI is fired against a stand-in Civitai and a
        # stand-in CDN on loopback: the key reaches the first and never the second; a version sold for
        # Buzz and a login wall without a key are refused by name without stopping the queue; a .part
        # resumes through a fresh redirect; --max-rate paces. Stdlib only.
        imagegen-fetch-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "imagegen-fetch-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
            } ''
            cd ${./app/imagegen/tools/rig/bench}
            ${pkgs.python3}/bin/python3 -W error::DeprecationWarning -m unittest -v test_fetch
            touch $out
          '';

        # imagegen-lane-check unit tests (the `services_imagegen-lane` verdict, ADR-0088 §5 — the
        # tts-lane-check mold): every verdict fired against a fixture, and the names the checker
        # keys on — the engine-fault ends, the holding states, the schema — read out of the
        # supervisor's OWN code (SUPERVISOR_DIR), so a rename over there fails here instead of
        # turning the row green for ever.
        imagegen-lane-check-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "imagegen-lane-check-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.SUPERVISOR_DIR = "${./app/imagegen/supervisor}";
            } ''
            cd ${./hosts/msa2/imagegen-lane-check}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # THE CARD QUEUE'S COPIES ARE ONE FILE ([[imagegen-pod]]). gpuqueue.py and card.py are
        # copied between the card's consumers on purpose — no two of them share an image, so a
        # shared module would need a build mechanism the estate does not have — and each copy says
        # "a fix to one is knowingly applied to the other". With a third consumer that sentence
        # became four files nothing compared: a fix applied to three of them is a consumer taking
        # turns by different rules, found on the card. So the copies are compared here, byte for
        # byte, and a drifted one reds the gate with its name.
        gpu-queue-copies-identical =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "gpu-queue-copies-identical" { } ''
            # Arguments are `repo-path=store-path` pairs: a store path says nothing to the person
            # reading the red, the repo path says which copy to open.
            same() {
              first=$1; shift
              for f in "$@"; do
                if ! ${pkgs.diffutils}/bin/cmp -s "''${first#*=}" "''${f#*=}"; then
                  echo "DRIFTED: ''${f%%=*} differs from ''${first%%=*} — the card's consumers copy this file byte for byte" >&2
                  exit 1
                fi
              done
            }
            same app/whisper/app/gpuqueue.py=${./app/whisper/app/gpuqueue.py} \
                 app/tts/engine/gpuqueue.py=${./app/tts/engine/gpuqueue.py} \
                 app/imagegen/supervisor/gpuqueue.py=${./app/imagegen/supervisor/gpuqueue.py} \
                 app/imagegen/tools/rig/bench/gpuqueue.py=${./app/imagegen/tools/rig/bench/gpuqueue.py}
            same app/tts/engine/card.py=${./app/tts/engine/card.py} \
                 app/imagegen/supervisor/card.py=${./app/imagegen/supervisor/card.py} \
                 app/imagegen/tools/rig/bench/card.py=${./app/imagegen/tools/rig/bench/card.py}
            touch $out
          '';

        # claude-usage meter unit tests (ADR-0080, lane 1): the suite that gated the
        # retired claude-usage:test CI job, run against the SAME nixpkgs env the container's
        # unit runs (app/claude-usage/app.nix — one definition, two consumers) plus the
        # test-only deps. Hermetic: NO network, NO CLI, NO real credentials — fetch_raw,
        # cli_refresh and the credential read are monkeypatched; what it pins is the
        # usage-shape normalisation (the Fable scoped-weekly lift, ADR-0050), the
        # cache/health state machine, the 401 refresh-retry and the three handlers.
        # pytest, not unittest: the suite is pytest-style classes without TestCase.
        claude-usage-tests =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            app = import ./app/claude-usage/app.nix { inherit pkgs; };
          in pkgs.runCommand "claude-usage-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [ app.testEnv ];
            } ''
            cd ${./app/claude-usage}
            python3 -m pytest -q -p no:cacheprovider app/
            touch $out
          '';

        # claude-api unit tests (ADR-0080, lane 1 — [[service-shape-migrate-claude]]): the
        # suite that gated the retired claude:test CI job, run against the SAME nixpkgs env the
        # container's unit runs (app/claude/app.nix — one definition, two consumers) plus
        # pytest. Hermetic: the CLI subprocess and the usage endpoint are faked — no network,
        # no token, no model. What it pins: the floor policy, the CLI invocation shape (prompt
        # on stdin), result parsing, the FIFO queue, the usage gate's hold/fail-open.
        claude-tests =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            app = import ./app/claude/app.nix { inherit pkgs; };
          in pkgs.runCommand "claude-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [ app.testEnv ];
            } ''
            cd ${./app/claude}
            python3 -m pytest -q -p no:cacheprovider app/
            touch $out
          '';

        # claude's lane-1 invariants, by pure evaluation (the vaultwarden-invariants shape —
        # the cheap half of what a VM test would prove; tests/README.md says why VM tests are
        # not gates). Each line is a way the migration could silently regress:
        #   * the pod declared again would mean two things own one peer identity;
        #   * the token read from anywhere but the container's own sops store would mean the
        #     plaintext exists on msa2, or a bind of /run/secrets pinning a generation forever;
        #   * :8200 on the all-interfaces list would reopen the cable door the host rule
        #     closed (ADR-0068 #2) — wt0 only, belt and braces;
        #   * the CLI from anywhere but the overlay's package would be a typed pin again;
        #   * a second worker would break the FIFO queue that IS the usage gate;
        #   * a missing NAT member is a container with no way to the control plane.
        claude-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            host = self.nixosConfigurations.msa2.config;
            ctr = host.containers.claude.config;
            unit = ctr.systemd.services.claude-api;
            envFile = toString unit.serviceConfig.EnvironmentFile;
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            # The CLI the CONTAINER carries (host pkgs + the ADR-0019 overlay, under the host's
            # unfree predicate) — never stable nixpkgs' own claude-code, which is overlay-less,
            # unfree-refused at eval, and a different version.
            claudePkg = nixpkgs.lib.findFirst (q: nixpkgs.lib.getName q == "claude-code") null
              ctr.environment.systemPackages;
            problems =
              nixpkgs.lib.optional (host.manamesh.pods ? claude)
                "the claude POD is still declared — pod and container would share one peer"
              ++ nixpkgs.lib.optional (!(nixpkgs.lib.hasPrefix "/run/secrets/" envFile))
                "claude-api reads its token from outside the container's own sops store"
              ++ nixpkgs.lib.optional (!(builtins.elem 8200 (ctr.networking.firewall.interfaces.wt0.allowedTCPPorts or [ ])))
                ":8200 is not open on wt0 — Gatus and the runner's forwarder would be refused"
              ++ nixpkgs.lib.optional (builtins.elem 8200 ctr.networking.firewall.allowedTCPPorts)
                ":8200 is open on EVERY interface — the cable door ADR-0068 #2 closed, reopened from inside"
              ++ nixpkgs.lib.optional (claudePkg == null)
                "claude-code is not on the container's systemPackages — the CLI is not nixpkgs'"
              ++ nixpkgs.lib.optional (claudePkg != null
                   && (unit.environment.CLAUDE_CLI or "") != "${claudePkg}/bin/claude")
                "CLAUDE_CLI does not point at the container's own claude-code — a typed pin is back"
              ++ nixpkgs.lib.optional (!(nixpkgs.lib.hasInfix "--workers 1" unit.serviceConfig.ExecStart))
                "claude-api is not a single worker — the FIFO queue (the usage gate) would race"
              ++ nixpkgs.lib.optional (!(builtins.elem "claude" natNames))
                "claude is not a manamesh.containerNat member — no egress to the control plane";
          in
          pkgs.runCommand "claude-invariants"
            { env.PROBLEMS = nixpkgs.lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "claude lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: pod retired, token from in-container sops, :8200 on wt0 only, CLI from nixpkgs, one worker, NAT member"
            touch $out
          '';

        # Every Claude Code CLI on msa2 runs with no nonessential traffic — no telemetry or error reports to Datadog
        # ([[claude-code-telemetry]], ADR-0030's amendment of 2026-12-04; modules/claude-code-settings.nix), by both
        # layers Daniel took on 2026-12-04, so either alone holds: each system on msa2 that carries the CLI — on its
        # packages or on a unit's path; the host and every container — holds the managed-settings file with the switch
        # in its `env` block, and each unit there with the CLI on its path carries the switch in its own environment.
        # By evaluation of msa2's own configuration, so a fourth container that brings the CLI is judged as it lands.
        # The three that carry it today must be found, or the scan itself is blind. The agent box, a system of its own,
        # is held by its self-test, which reads the CLI's init event every hour (app/obsidianai-box/job/box_job.py).
        claude-code-settings =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            switch = "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC";
            isCli = p: lib.getName p == "claude-code";
            systems = { msa2 = host; } // lib.mapAttrs (_: c: c.config) host.containers;
            runners = sys: lib.filterAttrs (_: u: lib.any isCli (u.path or [ ])) sys.systemd.services;
            carries = sys: lib.any isCli sys.environment.systemPackages || runners sys != { };
            carriers = lib.attrNames (lib.filterAttrs (_: carries) systems);
            managed = sys:
              let etc = sys.environment.etc."claude-code/managed-settings.json" or null;
              in if etc == null || etc.text == null then null else builtins.fromJSON etc.text;
            judge = name: sys:
              lib.optional (((managed sys).env.${switch} or null) != "1")
                "${name} carries the CLI without /etc/claude-code/managed-settings.json setting ${switch}=1 in its env block (import modules/claude-code-settings.nix)"
              ++ lib.mapAttrsToList (u: _: "${name}'s ${u} has the CLI on its path without ${switch}=1 in its environment")
                   (lib.filterAttrs (_: u: (u.environment.${switch} or null) != "1") (runners sys));
            missing = lib.subtractLists carriers [ "claude" "claudeusage" "obsidianai" ];
            problems =
              lib.optional (missing != [ ])
                "the scan found no CLI in ${lib.concatStringsSep ", " missing}, which carry it — the scan is blind, or the CLI moved"
              ++ lib.concatMap (n: judge n systems.${n}) carriers;
          in
          pkgs.runCommand "claude-code-settings"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "a Claude Code CLI on msa2 may report to Datadog:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: ${lib.concatStringsSep ", " carriers} carry the CLI, each with the managed settings' ${switch} and every unit that runs it with its own"
            touch $out
          '';

        # obsidianai unit tests (ADR-0080, lane 1 — [[service-shape-migrate-obsidianai]]): the
        # suite that gated the retired obsidianai:test CI job, run against the SAME env the
        # container's two units run (app/obsidianai/app.nix — one definition, two consumers, from
        # the images' package set since [[obsidianai-app-images-pin]]) plus pytest; git and
        # git-lfs stay the hosts', as on the worker's PATH. The CI lane ran it on python:3.11 while the image ran 3.14; this runs it
        # on the interpreter the box runs. Hermetic: NO network, NO model — the whisper
        # anti-hallucination filter, the box's hand-back rules (what a run's copy may bring back
        # into the clone), vault-profile validation, prompt assembly, the usage-gate verdicts, the
        # lanes, the recording queue — and each lane's tool offer, read from the CLI the worker
        # runs: logged out, it prints its init event (the offered tools) before it refuses, so a
        # press that moves claude-code to a version where --tools means something else reds here
        # ([[obsidianai-lane-tools]]). Invocation as the retired lane's, but for a short --basetemp:
        # the gate builds outside a sandbox, under /nix/var/nix/builds/nix-<pid>-<n>, where pytest's
        # own pytest-of-<user>/pytest-<n> and a test's name left the stand-in launchers' sockets 2-3
        # bytes inside the 108 a unix socket's path may have ([[obsidianai-test-socket-margin]]).
        obsidianai-tests =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            app = import ./app/obsidianai/app.nix { pkgs = imagePkgs; };
            worker = self.nixosConfigurations.msa2.config.containers.obsidianai.config.systemd.services.obsidianai-worker;
          in pkgs.runCommand "obsidianai-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              # The CLI exactly as the worker unit names it (obsidianai-invariants pins that to
              # the container's own claude-code).
              env.OBSIDIANAI_CLAUDE_CLI = worker.environment.CLAUDE_CODE_PATH;
              # The worker unit's telemetry switch, as msa2 evaluates it: the real CLI's runs are handed it as the
              # runner hands the unit's on, and each init event must say the CLI's telemetry is off
              # (tests/test_runner_tools.py, [[claude-code-telemetry]]).
              env.OBSIDIANAI_WORKER_TELEMETRY_SWITCH = worker.environment.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC or "";
              # The spaces the worker unit is handed, as it is handed them: the suite holds each to
              # a vault the assistant has (tests/test_vault_profiles.py).
              env.OBSIDIANAI_SILVERBULLET_SPACES = worker.environment.SILVERBULLET_SPACES;
              # The box's socket's ceiling, as msa2 declares it: the worker's boxed loops and the
              # self-test's box fit under it exactly (tests/test_rooms_in_parallel.py, ADR-0095 §7).
              env.OBSIDIANAI_BOX_SOCKET_MAX =
                toString self.nixosConfigurations.msa2.config.systemd.sockets.obsidianai-box.socketConfig.MaxConnections;
              # The profile list the box's launcher reads: each chat room's read-only mounts where the
              # worker cuts them are where the launcher mounts them (tests/test_room_in_box.py, ADR-0095 §2).
              env.OBSIDIANAI_BOX_PROFILES = "${self.nixosConfigurations.msa2.config.manamesh.obsidianaiBox.profiles}";
              # The environment the box's job hands every CLI it starts, as msa2's guest evaluates it: the
              # agents' test runs the CLI in it against a stand-in API (tests/test_box_agents.py,
              # [[obsidianai-box-agents]]) — every agent on opus at max effort, read from what it asks for.
              env.OBSIDIANAI_BOX_JOB_ENV =
                builtins.toJSON self.nixosConfigurations.msa2.config.manamesh.obsidianaiBox.guest.jobEnv;
              # The container's own tmpfiles rules, as msa2 evaluates them: every folder the code
              # drops audio into is aged out by one of them (tests/test_audio_ages_out.py,
              # [[audio-ages-out]]).
              env.OBSIDIANAI_TMPFILES_RULES =
                builtins.toJSON self.nixosConfigurations.msa2.config.containers.obsidianai.config.systemd.tmpfiles.rules;
              # git: the git_ops suite drives real local repos (push classification,
              # the stranded-commit paths, sparse mirrors); without the binary those
              # tests skipif-away and the gate proves nothing about them (2026-09-04).
              # git-lfs, on the same terms: the tests of a PDF someone else pushed — the
              # pull that takes it, the rebase with PDFs on both sides — need the real
              # filter, and the worker's own PATH carries it (container.nix).
              nativeBuildInputs = [ app.testEnv pkgs.git pkgs.git-lfs ];
            } ''
            export HOME=$TMPDIR
            # the tool-offer test skips without the CLI; here it must run
            test -x "$OBSIDIANAI_CLAUDE_CLI" || { echo "no CLI at '$OBSIDIANAI_CLAUDE_CLI'" >&2; exit 1; }
            # and the LFS tests skip without git-lfs; here they must run
            git lfs version > /dev/null || { echo "no git-lfs on PATH: the LFS tests would skip" >&2; exit 1; }
            # and the spaces' test skips without the unit's own setting; here it must run
            test -n "$OBSIDIANAI_SILVERBULLET_SPACES" || { echo "the worker unit names no SILVERBULLET_SPACES" >&2; exit 1; }
            # and the box loops' test skips without the socket's ceiling; here it must run
            test -n "$OBSIDIANAI_BOX_SOCKET_MAX" || { echo "msa2 declares no ceiling on the box's socket" >&2; exit 1; }
            # and the mounts' test skips without the launcher's profile list; here it must run
            test -s "$OBSIDIANAI_BOX_PROFILES" || { echo "msa2 renders no profile list for the box" >&2; exit 1; }
            # and the agents' test skips without the box job's environment; here it must run
            test -n "$OBSIDIANAI_BOX_JOB_ENV" || { echo "msa2's guest names no environment for its job" >&2; exit 1; }
            # and the audio folders' test skips without the container's tmpfiles rules; here it must run
            test -n "$OBSIDIANAI_TMPFILES_RULES" || { echo "no OBSIDIANAI_TMPFILES_RULES: the audio test would skip" >&2; exit 1; }
            # the shipped profiles file, so the schema gate reads what the box mounts
            export OBSIDIANAI_PROFILES_YAML=${./app/obsidianai/config/vault-profiles.yaml}
            cd ${./app/obsidianai/src}
            PYTHONPATH=.:worker python3 -m pytest -q -p no:cacheprovider --basetemp="$TMPDIR/t" tests/
            touch $out
          '';

        # obsidianai's lane-1 invariants, by pure evaluation (the vaultwarden/claude shape — the
        # cheap half; tests/obsidianai-unit-tie.nix proves the tie's BEHAVIOUR and cannot run in
        # the gate). Each line is a way the migration could silently regress:
        #   * the pod declared again would mean two things own one peer and one state tree;
        #   * a secret read from anywhere but the container's own sops store would mean the
        #     plaintext exists on msa2, or a bind of /run/secrets pinning a generation forever;
        #   * :8100 on the all-interfaces list would reopen the cable door ADR-0068 #2 closed;
        #     :8100 NOT on wt0 would refuse Gatus — the row reds and the migration looks broken;
        #   * the mesh reaches the api's probe alone, /api/health ([[obsidianai-api-door-closed]]):
        #     the probe declared off :8100, the backend (every route) bound anywhere but loopback,
        #     the worker asking it anywhere else, or the backend's port on a firewall list, and the
        #     door the policy opens would lead somewhere else — main.py refuses a backend host off
        #     loopback at start, and its tests hold the routes;
        #   * the CLI from anywhere but the overlay's package would be a typed pin again;
        #   * the /data bind moving off /var/lib/obsidianai, or the tmpfiles owner disagreeing
        #     with the container's uid, is the bind-mount-is-a-number trap;
        #   * the tie's edges missing on the real units means a half can come back alone —
        #     exactly what the VM test proved the tie prevents;
        #   * an ExecStartPre on the worker is a JOB in the inner boot transaction; a job that
        #     waits for the network holds READY, and the host configures the veth only after
        #     READY — measured 2026-08-30 as a 90 s deadlock, then a quarantine. Waits live
        #     inside ExecStart, where a Type=simple job ends at fork;
        #   * a missing NAT member is a container with no way to the control plane;
        #   * the memory sweep gone means a CLI that stopped honouring the runner's auto-memory
        #     switch would keep what it wrote ([[obsidianai-auto-memory-off]]);
        #   * no agent runs in this container since the cutover (ADR-0095, 2026-10-25): a tool on
        #     the worker's PATH beyond what the worker runs itself is the old way coming back (the
        #     agent's tools are its box's — app/obsidianai-box/toolbox.nix, held by its self-test);
        #     a Todoist token in the env file is a copy the gateway's no longer is the only one of;
        #     and the transcript sweep gone would leave an agent's run here unremoved.
        obsidianai-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            host = self.nixosConfigurations.msa2.config;
            ctr = host.containers.obsidianai.config;
            api = ctr.systemd.services.obsidianai-api;
            worker = ctr.systemd.services.obsidianai-worker;
            backendPort = api.environment.API_PORT or "";
            firewallTcp = ctr.networking.firewall.allowedTCPPorts
              ++ nixpkgs.lib.concatMap (i: i.allowedTCPPorts or [ ])
                   (builtins.attrValues ctr.networking.firewall.interfaces);
            tie = import ./app/obsidianai/units-tie.nix;
            envFileOf = u: toString u.serviceConfig.EnvironmentFile;
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            dataBind = host.containers.obsidianai.bindMounts."/data".hostPath or "";
            claudePkg = nixpkgs.lib.findFirst (q: nixpkgs.lib.getName q == "claude-code") null
              ctr.environment.systemPackages;
            hasAll = xs: ys: nixpkgs.lib.all (y: builtins.elem y xs) ys;
            problems =
              nixpkgs.lib.optional (host.manamesh.pods ? obsidianai)
                "the obsidianai POD is still declared — pod and container would share one peer and one state tree"
              ++ nixpkgs.lib.optional (!(nixpkgs.lib.hasPrefix "/run/secrets/" (envFileOf api)))
                "obsidianai-api reads its secrets from outside the container's own sops store"
              ++ nixpkgs.lib.optional (!(nixpkgs.lib.hasPrefix "/run/secrets/" (envFileOf worker)))
                "obsidianai-worker reads its secrets from outside the container's own sops store"
              ++ nixpkgs.lib.optional (!(builtins.elem 8100 (ctr.networking.firewall.interfaces.wt0.allowedTCPPorts or [ ])))
                ":8100 is not open on wt0 — Gatus's probe would be refused"
              ++ nixpkgs.lib.optional (builtins.elem 8100 ctr.networking.firewall.allowedTCPPorts)
                ":8100 is open on EVERY interface — the cable door ADR-0068 #2 closed, reopened from inside"
              ++ nixpkgs.lib.optional ((api.environment.PROBE_PORT or "") != "8100")
                "the api's probe is not declared on :8100 — the port Gatus probes and the wt0 rule opens"
              ++ nixpkgs.lib.optional ((api.environment.API_HOST or "") != "127.0.0.1" || backendPort == "")
                "the api unit does not bind its backend (every route) to 127.0.0.1 — the mesh would reach more than /api/health"
              ++ nixpkgs.lib.optional ((worker.environment.BEE1_API_URL or "") != "http://127.0.0.1:${backendPort}/api")
                "the worker does not ask the backend on its loopback socket (BEE1_API_URL)"
              ++ nixpkgs.lib.optional (backendPort != "" && builtins.elem (nixpkgs.lib.toInt backendPort) firewallTcp)
                "the backend's port is on a firewall list — its socket answers the container's loopback alone"
              ++ nixpkgs.lib.optional (claudePkg == null)
                "claude-code is not on the container's systemPackages — the CLI is not nixpkgs'"
              ++ nixpkgs.lib.optional (claudePkg != null
                   && (worker.environment.CLAUDE_CODE_PATH or "") != "${claudePkg}/bin/claude")
                "CLAUDE_CODE_PATH does not point at the container's own claude-code — a typed pin is back"
              ++ nixpkgs.lib.optional (dataBind != "/var/lib/obsidianai")
                "the /data bind is not the host's /var/lib/obsidianai — the pod-era state would be orphaned"
              ++ nixpkgs.lib.optional (ctr.users.users.claude.uid or null != 1000)
                "the container's claude uid is not 1000 — the bind carries the NUMBER"
              ++ nixpkgs.lib.optional
                (!(builtins.elem "d /var/lib/obsidianai 0700 1000 1000 -" host.systemd.tmpfiles.rules))
                "hosts/msa2/services.nix does not pre-own /var/lib/obsidianai to 1000:1000"
              ++ nixpkgs.lib.optional (!(hasAll worker.requires tie.worker.requires
                   && hasAll worker.after tie.worker.after
                   && hasAll worker.bindsTo tie.worker.bindsTo
                   && hasAll worker.partOf tie.worker.partOf))
                "the worker does not carry the tie units-tie.nix declares (Requires/After/BindsTo/PartOf the api)"
              ++ nixpkgs.lib.optional (!(hasAll api.wants tie.api.wants && hasAll api.partOf tie.api.partOf))
                "the api does not carry the tie units-tie.nix declares (Wants/PartOf the worker)"
              ++ nixpkgs.lib.optional (worker.serviceConfig ? ExecStartPre)
                "the worker has an ExecStartPre — a start-pre that waits for the network deadlocks the container's boot (READY waits for an empty job queue; the veth comes after READY)"
              ++ nixpkgs.lib.optional (!(builtins.elem "obsidianai" natNames))
                "obsidianai is not a manamesh.containerNat member — no egress to the control plane"
              ++ nixpkgs.lib.optional
                (!(builtins.elem "R /home/claude/.claude/projects/*/memory" ctr.systemd.tmpfiles.rules))
                "the container no longer sweeps the CLI's memory directories at start — auto-memory could keep what it wrote"
              ++ nixpkgs.lib.optional (!(builtins.elem "netbird-obsidianai.service" api.after))
                "the api no longer orders after netbird — a stop would take the mesh down first and the api's shutdown could wait on Matrix sends past nspawn's timeout"
              ++ nixpkgs.lib.optional
                # what the worker runs itself, and the five NixOS puts on every service's path
                (nixpkgs.lib.subtractLists [ "claude-code" "git" "git-lfs" "ffmpeg"
                                             "coreutils" "findutils" "gnugrep" "gnused" "systemd" ]
                   (map nixpkgs.lib.getName worker.path) != [ ])
                "the worker's PATH carries more than the one-turn calls' CLI, git, git-lfs, ffmpeg and NixOS's own five — no agent runs in the container since the cutover, and its tools are its box's"
              ++ nixpkgs.lib.optional
                (nixpkgs.lib.hasInfix "TODOIST" ctr.sops.templates."obsidianai-app.env".content
                   || ctr.sops.secrets ? obsidianai_todoist_token)
                "the container renders a Todoist token again — the gateway's copy is the only one since the cutover"
              ++ nixpkgs.lib.optional
                (!(builtins.elem "R /home/claude/.claude/projects/-data-vaults-*" ctr.systemd.tmpfiles.rules))
                "the container no longer sweeps the agent's transcripts from its runs here — no agent runs here, and anything that looks like one goes";
          in
          pkgs.runCommand "obsidianai-invariants"
            { env.PROBLEMS = nixpkgs.lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "obsidianai lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: pod retired, secrets from in-container sops, :8100 on wt0 only and the probe's, the backend on loopback alone, CLI from nixpkgs, /data bind + uid 1000 lockstep, the tie on both units, the api after netbird, NAT member, memory swept, no agent's tool or Todoist token in the container, its transcripts swept"
            touch $out
          '';

        # exit lane-1 invariants (ADR-0080/0037 — [[service-shape-migrate-exit]]): the pure-eval
        # half of tests/exit-egress.nix, read back off the REAL container. The VM test proves the
        # egress BEHAVES; this pins that the container DECLARES it — the routing peer's
        # forwarding and loose rpfilter, the tunnel's routes confined to table 100, both halves
        # of `table inet exit` (SNAT + the kill switch), the watchdog's 180 s, the key from the
        # container's own sops store, no start-pre in the boot job queue, the NAT member, and the
        # HOST's wireguard module (a guest cannot modprobe).
        exit-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            ctr = host.containers.exit.config;
            ex = ctr.manamesh.exit;
            tun = ctr.networking.wireguard.interfaces.mlv0;
            tbl = ctr.networking.nftables.tables.exit.content or "";
            units = ctr.systemd.services;
            # The four egress units only: nixpkgs' netbird client unit carries a preStart of its
            # own (the config.json merge) that waits for nothing — six containers boot through
            # it; the check first flagged it (2026-08-30) and the list was narrowed, not the rule.
            withPre = lib.filter (n: (units.${n}.serviceConfig or { }) ? ExecStartPre)
              (lib.filter (n: units ? ${n})
                [ "exit-steer" "exit-tunnel-watch" "wireguard-mlv0" "wireguard-mlv0-peer-egress" ]);
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            problems =
              lib.optional (host.manamesh.pods ? exit)
                "the exit POD is still declared — pod and container would share one peer"
              ++ lib.optional (!(lib.hasPrefix "/run/secrets/" ex.privateKeyFile))
                "the Mullvad key is read from outside the container's own sops store"
              ++ lib.optional (tun.table != "100" || !(builtins.elem "0.0.0.0/0" (lib.head tun.peers).allowedIPs))
                "mlv0's default routes are not confined to table 100 — the main table would learn the tunnel and the underlay would ride it"
              ++ lib.optional (!(ctr.boot.kernel.sysctl."net.ipv4.conf.all.forwarding" or false))
                "IPv4 forwarding is off — the routing peer cannot forward"
              ++ lib.optional (ctr.networking.firewall.checkReversePath != "loose")
                "reverse-path filtering is not loose — strict drops the mesh's traffic into the tunnel and Mullvad's return"
              ++ lib.optional (!(lib.hasInfix "iifname \"wt0\" oifname != \"mlv0\" counter drop" tbl))
                "the kill switch is missing from table inet exit"
              ++ lib.optional (!(lib.hasInfix "oifname \"mlv0\" masquerade" tbl))
                "SNAT onto mlv0 is missing from table inet exit"
              ++ lib.optional ctr.networking.firewall.filterForward
                "filterForward is on — the NixOS firewall would police FORWARD on top of the kill switch"
              ++ lib.optional (ex.handshakeMaxAge != 180)
                "the watchdog's limit is not the retired healthcheck's 180 s"
              ++ lib.optional (ex.meshInterface != "wt0" || ctr.services.netbird.clients.exit.interface != "wt0")
                "the steering interface and the netbird client's interface differ — forwarded traffic would miss the tunnel"
              ++ lib.optional (withPre != [ ])
                "ExecStartPre on ${lib.concatStringsSep ", " withPre} — a start-pre in the boot job queue holds the container's READY"
              ++ lib.optional (!(builtins.elem "exit" natNames))
                "exit is not a manamesh.containerNat member — no egress to the control plane or to Mullvad"
              ++ lib.optional (!(builtins.elem "wireguard" host.boot.kernelModules))
                "msa2 does not declare the wireguard kernel module — the guest cannot modprobe it for mlv0";
          in
          pkgs.runCommand "exit-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "exit lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: pod retired, key from in-container sops, routes in table 100, forwarding + loose rpfilter, SNAT + kill switch declared, watchdog at 180 s, no start-pre, NAT member, wireguard on the host"
            touch $out
          '';

        # status's lane-1 invariants, by pure evaluation (the vaultwarden/claude/obsidianai/exit
        # shape — [[service-shape-migrate-status]]). No VM test for this one: the doorman has no
        # behaviour the live cutover does not prove better, so the gate pins what must be
        # DECLARED — the three things the migration had to carry verbatim (the frame-ancestors
        # CSP the wall's frame depends on, the websocket upgrade Gatus's page rides, the Pi
        # upstream by IP), the door on wt0 only, the pod retired with its setup key, the NAT
        # member, and the cert reload reaching the container. No ExecStartPre clause: this
        # container authors no unit of its own (nginx's own pre-start is a config check that
        # waits for nothing — the unit exit's check had to exclude, for the same reason).
        status-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            ctr = host.containers.status.config;
            vhost = ctr.services.nginx.virtualHosts."status.manamesh.org";
            wt0Ports = ctr.networking.firewall.interfaces.wt0.allowedTCPPorts or [ ];
            tls = host.containers.status.bindMounts."/etc/tls" or { };
            upstream = ctr.services.nginx.upstreams.gatus_pi.servers or { };
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            problems =
              lib.optional (host.manamesh.pods ? status)
                "the status POD is still declared — pod and container would share one peer"
              ++ lib.optional (host.sops.secrets ? status_nb_setup_key)
                "the pod's setup key is still declared on the host — the identity is seeded and the key is spent"
              ++ lib.optional (ctr.networking.hostName != "status" || ctr.services.netbird.clients.status.interface != "wt0")
                "the peer name or the mesh interface moved — srv_acc_gatus_tcp, the A-record and the hub's frame key on the old ones"
              ++ lib.optional (!(upstream ? "100.94.182.150:8080"))
                "the upstream is not the Pi's Gatus at 100.94.182.150:8080 — the page would show something else, or nothing"
              ++ lib.optional (!(lib.hasInfix "frame-ancestors 'self' https://hub.manamesh.org" vhost.extraConfig))
                "the frame-ancestors CSP is missing — the wall's status tile becomes a one-way door again"
              ++ lib.optional (!(vhost.locations."/".proxyWebsockets or false))
                "the websocket upgrade is off — Gatus's auto-refreshing page would stall"
              ++ lib.optional (vhost.sslCertificate != "/etc/tls/fullchain.pem"
                  || (tls.hostPath or "") != "/var/lib/acme/manamesh.org" || !(tls.isReadOnly or false))
                "the wildcard is not the host's ACME store, bind-mounted read-only"
              ++ lib.optional (!(builtins.elem 443 wt0Ports && builtins.elem 80 wt0Ports))
                "the door is not open on wt0 — nothing on the mesh could reach the page"
              ++ lib.optional (ctr.networking.firewall.allowedTCPPorts != [ ])
                "ports are open on EVERY interface — the cable would answer too (ADR-0080's cable rule)"
              ++ lib.optional (!(builtins.elem "status" natNames))
                "status is not a manamesh.containerNat member — no egress to the control plane"
              ++ lib.optional (!(lib.hasInfix "-M status reload nginx" (host.systemd.services.status-cert-reload.script or "")))
                "the wildcard renewal reload does not reach the container's nginx";
          in
          pkgs.runCommand "status-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "status lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: pod and setup key retired, same peer on wt0, Pi upstream, frame-ancestors + websockets declared, wildcard RO, door on wt0 only, NAT member, cert reload reaches the container"
            touch $out
          '';

        # games lane-1 invariants ([[service-shape-migrate-games]], ADR-0080). What the migration
        # had to carry VERBATIM and what its one new mechanism rests on, pinned by pure eval (the
        # "assert the configuration exists" rule): the bearer reaches nginx as an `include` of an
        # IN-CONTAINER sops template owned by nginx's user, and never as a string in the vhost —
        # so the token is in no store path; the two /api routes aim at the daemon by IP with their
        # named captures intact (nginx's own variables are never substituted by anything — the
        # exit item of session 9, asked deterministically); the strict CSP with frame-ancestors
        # and font-src; the map's #446 rules (gzip_static, no try_files, the empty-204 tiles);
        # the site and the pack served from the store with no bind; the map and the wildcard as
        # read-only binds; the door on wt0 only; the NAT member; the cert reload reaching the
        # container; the pod and its setup key retired while the daemon's host-side token STAYS
        # (games-control.nix reads it). Everything sits under `manamesh.games.enable`: with the
        # switch off, the check asserts the off-mode shape instead — nothing games-shaped declared.
        games-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            on = host.manamesh.games.enable;
            ctr = host.containers.games.config;
            vh = ctr.services.nginx.virtualHosts;
            games = vh."games.manamesh.org";
            mapVh = vh."map.manamesh.org";
            redirect = vh."http-redirect";
            apiList = games.locations."= /api/servers";
            apiVerbName = "~ ^/api/servers/(?<gc_name>[a-z0-9-]+)/(?<gc_verb>start|stop)$";
            apiVerb = games.locations.${apiVerbName};
            # Every POST-only location is a write route, and every write route takes only the page's own
            # origin, as the hub's do ([[hub-write-origin-guard]]; here since 2026-11-30, found in
            # [[nginx-path-rules-estate]]'s read) — found by what it IS, so a route added later cannot skip
            # the guard by not being named here.
            originGuard = "if ($http_origin != \"https://games.manamesh.org\") { return 403; }";
            writeLocs = lib.filterAttrs (_: l: lib.hasInfix "if ($request_method != POST)" (l.extraConfig or "")) games.locations;
            unguarded = builtins.attrNames (lib.filterAttrs (_: l: !(lib.hasInfix originGuard (l.extraConfig or ""))) writeLocs);
            tpl = ctr.sops.templates."games-token.part";
            wt0Ports = ctr.networking.firewall.interfaces.wt0.allowedTCPPorts or [ ];
            binds = host.containers.games.bindMounts;
            bindOk = path: src: (binds.${path}.hostPath or "") == src && (binds.${path}.isReadOnly or false);
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            inStore = p: lib.hasPrefix builtins.storeDir p;
            problems =
              if !on then
                lib.optional (host.containers ? games || host.manamesh.pods ? games || host.systemd.services ? games-age-seed)
                  "manamesh.games.enable is false but something games-shaped is still declared — the reclaim flip must remove the dashboard with the game pods"
              else
                lib.optional (host.manamesh.pods ? games)
                  "the games POD is still declared — pod and container would share one peer"
                ++ lib.optional (host.sops.secrets ? games_nb_setup_key)
                  "the pod's setup key is still declared on the host — the identity is seeded and the key is spent"
                ++ lib.optional (!(host.sops.secrets ? games_control_token))
                  "the daemon's host-side token is gone — games-control.nix reads games_control_token as its token_file; the container's copy is a SECOND encryption, not a move"
                ++ lib.optional (ctr.networking.hostName != "games" || ctr.services.netbird.clients.games.interface != "wt0")
                  "the peer name or the mesh interface moved — srv_acc_gamesctl and the games./map. A-records key on the old ones"
                ++ lib.optional (apiList.proxyPass != "http://100.94.12.253:8720/v1/servers")
                  "the status-list route no longer aims at games-control on msa2's wt0 :8720"
                ++ lib.optional (writeLocs == { })
                  "no POST-only location was found — the start/stop route changed shape, and the origin rule below would read nothing"
                ++ lib.optional (unguarded != [ ])
                  "a write route takes any origin (${lib.concatStringsSep ", " unguarded}) — nginx adds the bearer, so a page on another site could start or stop a server through it"
                ++ lib.optional (apiVerb.proxyPass != "http://100.94.12.253:8720/v1/servers/$gc_name/$gc_verb")
                  "the start/stop route lost its named captures or its upstream — nginx's own variables must reach the daemon unsubstituted"
                ++ lib.optional (!(lib.hasInfix "$request_method" apiVerb.extraConfig && lib.hasInfix "$uri" games.locations."/".extraConfig && lib.hasInfix "$host$request_uri" redirect.locations."/".extraConfig))
                  "an nginx runtime variable ($request_method / $uri / $host$request_uri) vanished from the rendered config"
                ++ lib.optional (!(lib.hasInfix "include ${tpl.path};" apiList.extraConfig && lib.hasInfix "include ${tpl.path};" apiVerb.extraConfig))
                  "an /api route does not include the rendered games-token.part — that request would reach the daemon without the bearer (403)"
                ++ lib.optional (!(lib.hasPrefix "/run/secrets/" tpl.path) || inStore tpl.path)
                  "the token include is not an in-container sops path — the bearer would sit in the store or on the host"
                ++ lib.optional (lib.hasInfix "Bearer" (apiList.extraConfig + apiVerb.extraConfig + games.extraConfig))
                  "a bearer string is written into the vhost config itself — it would land in the nix store"
                ++ lib.optional (tpl.owner != "nginx" || tpl.mode != "0400" || !(builtins.elem "nginx.service" tpl.reloadUnits))
                  "games-token.part is not nginx-owned 0400 with an nginx reload — its `-t` pre-start runs as nginx and a rotation must reload"
                ++ lib.optional (ctr.sops.age.keyFile != "/var/lib/sops-age/keys.txt" || !(bindOk "/var/lib/sops-age" "/var/lib/games-age"))
                  "the container's age identity is not the read-only bind of /var/lib/games-age that games-age-seed stages"
                ++ lib.optional (!(host.sops.secrets ? games_ctr_age_key) || !(builtins.elem "container@games.service" (host.systemd.services.games-age-seed.before or [ ])))
                  "games-age-seed is missing or not ordered before the container — the key would not be staged before sops-nix runs inside"
                ++ lib.optional (!(lib.hasInfix "frame-ancestors 'self' https://hub.manamesh.org" games.extraConfig))
                  "the frame-ancestors CSP is missing — the wall's games tile becomes a one-way door"
                ++ lib.optional (!(lib.hasInfix "font-src 'self'" games.extraConfig))
                  "font-src 'self' is missing — the five Plex subsets are blocked silently and the page falls back to DejaVu (#745)"
                ++ lib.optional (!(inStore games.root) || !(inStore (games.locations."/pack/".alias or "")))
                  "the dashboard or the pack is not served from the store — a bind or an env-file hop crept back in"
                ++ lib.optional (mapVh.root != "/srv/mc-map" || !(bindOk "/srv/mc-map" "/var/lib/games/minecraft-map"))
                  "the map is not the read-only bind of /var/lib/games/minecraft-map at /srv/mc-map"
                ++ lib.optional (!(lib.hasInfix "gzip_static always" mapVh.extraConfig) || lib.hasInfix "try_files" (mapVh.locations."/".extraConfig or "") || !(lib.hasInfix "return 204" (mapVh.locations."@empty".extraConfig or "")))
                  "the map's #446 rules drifted — gzip_static always, NO try_files on the map host, and the empty-204 tiles location are load-bearing"
                ++ lib.optional (games.sslCertificate != "/etc/tls/fullchain.pem" || !(bindOk "/etc/tls" "/var/lib/acme/manamesh.org"))
                  "the wildcard is not the host's ACME store, bind-mounted read-only"
                ++ lib.optional (!(builtins.elem 443 wt0Ports && builtins.elem 80 wt0Ports))
                  "the door is not open on wt0 — nothing on the mesh could reach the page"
                ++ lib.optional (ctr.networking.firewall.allowedTCPPorts != [ ])
                  "ports are open on EVERY interface — the cable would answer too (ADR-0080's cable rule)"
                ++ lib.optional (!(builtins.elem "games" natNames))
                  "games is not a manamesh.containerNat member — no egress to the control plane"
                ++ lib.optional (!(lib.hasInfix "-M games reload nginx" (host.systemd.services.games-cert-reload.script or "")))
                  "the wildcard renewal reload does not reach the container's nginx";
          in
          pkgs.runCommand "games-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "games lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: ${if on then "pod and setup key retired, the daemon's token kept host-side, same peer on wt0, both /api routes with their captures aimed at the daemon and including the in-container nginx-owned token line (none of it in the store), CSP + font-src, site and pack from the store, map and wildcard RO with the #446 rules, door on wt0 only, NAT member, cert reload reaches the container" else "games switched off and nothing games-shaped declared"}"
            touch $out
          '';

        # hub's lane-1 invariants ([[service-shape-migrate-hub]], ADR-0080). What the migration
        # had to carry VERBATIM and what its two mechanisms rest on, pinned by pure eval (the
        # "assert the configuration exists" rule): both bearers reach nginx as `include`s of
        # in-container sops templates owned by nginx's user — never as strings in the vhost —
        # so no token is in any store path; the eight-route allowlist survives with its named
        # capture, POST-only guards and literal daemon/Pi IPs (nginx's own variables are never
        # substituted by anything, asked deterministically); the demand mechanism has BOTH
        # halves — the per-location access_log in the demand format inside, and the
        # uid-60-owned dir + pre-created logs on the host (hub-demand.nix), because the pod's
        # root-master assumption died with the pod; the three feeds and the wildcard are
        # read-only binds and demand is the ONE writable one; the site is served from the
        # store; the CSP keeps its frame-src pair and admits no framer but itself; the door is
        # wt0-only; the pod, its setup key and both env templates are retired while the
        # daemons' host-side tokens STAY (agenda-control.nix / update-control.nix read them).
        hub-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            ctr = host.containers.hub.config;
            vh = ctr.services.nginx.virtualHosts;
            hub = vh."hub.manamesh.org";
            redirect = vh."http-redirect";
            closeName = "~ \"^/api/tasks/(?<ac_task>[A-Za-z0-9_-]{4,48})/close$\"";
            closeLoc = hub.locations.${closeName};
            # The wall's start of a part of the press (ADR-0102): one digit of three, named,
            # and after it an update's run — part 2 is started on the update its row showed
            # (ADR-0102's amendment of 2026-11-21); the daemon takes a run after part 2 alone.
            pressName = "~ \"^/api/press/(?<press_part>[1-3])/start(?<press_update>/[0-9]{8}T[0-9]{6}Z)?$\"";
            pressLoc = hub.locations.${pressName} or { };
            releaseLoc = hub.locations."= /api/imagegen/release";
            # The printers' stills ([[printer-camera-on-wall]]): one picture route, its name the shape
            # bambu-stats writes (its suite holds bambu-stats, this regex and app.js equal).
            stillName = "~ \"^/api/still/(?<still>[a-z0-9]{1,16}-[0-9]{9,11}\\.jpg)$\"";
            stillLoc = hub.locations.${stillName}.extraConfig or "";
            stillsDir = host.manamesh.bambuStats.stillsDir;
            relDir = host.manamesh.imagegenControl.socketDir;
            relSock = host.systemd.sockets.imagegen-control.socketConfig or { };
            relSvc = host.systemd.services.imagegen-control.serviceConfig or { };
            # The printers' cameras live ([[printer-camera-hub-stream]]): two reads on bambu-cams' socket.
            camsDir = host.manamesh.bambuCams.socketDir;
            camsList = hub.locations."= /api/cams" or { };
            camsName = "~ \"^/api/cams/(?<cam>[a-z0-9]{1,16})$\"";
            camsLoc = hub.locations.${camsName} or { };
            camsSock = host.systemd.sockets.bambu-cams.socketConfig or { };
            camsUnit = host.systemd.services.bambu-cams or { };
            camsSvc = camsUnit.serviceConfig or { };
            camsAllow = lib.toList (camsSvc.IPAddressAllow or [ ]);
            # A unit's start limit, or null: the options have no default, and reading one that was never
            # set THROWS — which `or` does not catch — so a removed limit would red as an evaluation
            # error instead of in this check's own words.
            limitOf = unit: opt: let v = builtins.tryEval (unit.${opt} or null); in if v.success then v.value else null;
            restartsBounded = unit: svc:
              let burst = limitOf unit "startLimitBurst"; interval = limitOf unit "startLimitIntervalSec";
              in burst != null && interval != null
                 && interval > burst * lib.toInt (lib.removeSuffix "s" (svc.RestartSec or "0s"));
            # Every POST-only location is a write route, and every write route takes only the hub's
            # own origin ([[hub-write-origin-guard]]) — found by what it IS, so a route added later
            # cannot skip the guard by not being named here.
            originGuard = "if ($http_origin != \"https://hub.manamesh.org\") { return 403; }";
            writeLocs = lib.filterAttrs (_: l: lib.hasInfix "if ($request_method != POST)" (l.extraConfig or "")) hub.locations;
            unguarded = builtins.attrNames (lib.filterAttrs (_: l: !(lib.hasInfix originGuard (l.extraConfig or ""))) writeLocs);
            estateLoc = hub.locations."= /api/estate";
            tplA = ctr.sops.templates."agenda-token.part";
            tplU = ctr.sops.templates."update-token.part";
            wt0Ports = ctr.networking.firewall.interfaces.wt0.allowedTCPPorts or [ ];
            binds = host.containers.hub.bindMounts;
            bindOk = path: src: (binds.${path}.hostPath or "") == src && (binds.${path}.isReadOnly or false);
            natNames = map (m: m.name) host.manamesh.containerNat.members;
            inStore = p: lib.hasPrefix builtins.storeDir p;
            demandDir = host.manamesh.hubDemand.directory;
            nginxUid = toString host.ids.uids.nginx;
            feeds = [ "host" "omada" "agenda" "board" ];
            feedLoc = f: hub.locations."= /api/${f}".extraConfig or "";
            boardClosed = hub.locations."= /api/board/closed".extraConfig or "";
            tokenTplOk = tpl: tpl.owner == "nginx" && tpl.mode == "0400"
              && builtins.elem "nginx.service" tpl.reloadUnits
              && lib.hasPrefix "/run/secrets/" tpl.path && !(inStore tpl.path);
            problems =
              lib.optional (host.manamesh.pods ? hub)
                "the hub POD is still declared — pod and container would share one peer"
              ++ lib.optional (host.sops.secrets ? hub_nb_setup_key
                  || host.sops.templates ? "hub-nb.env" || host.sops.templates ? "hub-app.env")
                "a pod-era secret or env template is still declared on the host — the identity is seeded and the bearers render inside"
              ++ lib.optional (!(host.sops.secrets ? agenda_control_token && host.sops.secrets ? update_control_token))
                "a daemon's host-side token is gone — agenda-control.nix and update-control.nix read them as token_file; the container's copies are SECOND encryptions, not moves"
              ++ lib.optional (ctr.networking.hostName != "hub" || ctr.services.netbird.clients.hub.interface != "wt0")
                "the peer name or the mesh interface moved — the A-record, the Gatus row and the -ctl group seats key on the old ones"
              ++ lib.optional (closeLoc.proxyPass or "" != "http://100.94.12.253:8721/v1/tasks/$ac_task/close")
                "the task-close route lost its named capture or its upstream — the id must reach agenda-control on msa2's wt0 :8721 unsubstituted"
              ++ lib.optional (pressLoc.proxyPass or "" != "http://100.94.12.253:8722/v1/parts/$press_part/start$press_update")
                "the press route lost its named part, its update or its upstream — the part, and part 2's update, must reach update-control on msa2's wt0 :8722 unsubstituted"
              ++ lib.optional (hub.locations ? "= /api/update/press")
                "the old press's button route is back — /api/update/press started manamesh-update, which the wall no longer starts"
              ++ lib.optional (estateLoc.proxyPass or "" != "http://100.94.182.150:8080/api/v1/endpoints/statuses$is_args$args")
                "the estate rollup no longer proxies the Pi's Gatus statuses with the query passed through"
              ++ lib.optional (!(lib.hasInfix "$request_method" (closeLoc.extraConfig or "")
                  && lib.hasInfix "$request_method" (pressLoc.extraConfig or "")))
                "a write route lost its POST-only guard — GET would reach the daemon"
              ++ lib.optional (!(lib.hasInfix "$uri" (hub.locations."/".extraConfig or "")
                  && lib.hasInfix "$host$request_uri" (redirect.locations."/".extraConfig or "")))
                "an nginx runtime variable ($uri / $host$request_uri) vanished from the rendered config"
              ++ lib.optional (!(lib.hasInfix "include ${tplA.path};" (closeLoc.extraConfig or "")
                  && lib.hasInfix "include ${tplU.path};" (pressLoc.extraConfig or "")))
                "a write route does not include its rendered token line — that request would reach the daemon without the bearer (401)"
              ++ lib.optional (!(tokenTplOk tplA && tokenTplOk tplU))
                "a token template is not an nginx-owned 0400 in-container sops path with an nginx reload — its `-t` pre-start runs as nginx, a rotation must reload, and the bearer must sit in no store path"
              ++ lib.optional (lib.hasInfix "Bearer" ((closeLoc.extraConfig or "") + (pressLoc.extraConfig or "") + hub.extraConfig))
                "a bearer string is written into the vhost config itself — it would land in the nix store"
              ++ lib.optional (ctr.sops.age.keyFile != "/var/lib/sops-age/keys.txt" || !(bindOk "/var/lib/sops-age" "/var/lib/hub-age"))
                "the container's age identity is not the read-only bind of /var/lib/hub-age that hub-age-seed stages"
              ++ lib.optional (!(host.sops.secrets ? hub_ctr_age_key) || !(builtins.elem "container@hub.service" (host.systemd.services.hub-age-seed.before or [ ])))
                "hub-age-seed is missing or not ordered before the container — the key would not be staged before sops-nix runs inside"
              ++ lib.optional (!(lib.hasInfix "log_format demand" ctr.services.nginx.commonHttpConfig))
                "the empty demand log_format is gone — every access_log line below would fail nginx's config parse"
              ++ lib.optional (!(lib.all (f: lib.hasInfix "access_log /srv/demand/${f}.log demand;" (feedLoc f)) feeds))
                "a read feed lost its demand access_log — its collector would idle forever while the page polls (the silent half of hub-demand)"
              ++ lib.optional (!(lib.all (f: lib.hasInfix "alias /srv/data/${f}/latest.json;" (feedLoc f)) feeds))
                "a read feed no longer serves its bind-mounted latest.json"
              ++ lib.optional (!(lib.all (f: builtins.hasAttr f host.manamesh.hubDemand.ttl) feeds))
                "a feed nginx logs demand for is not declared in hubDemand.ttl — its log is not pre-created and its collector has no gate"
              ++ lib.optional (!(builtins.elem "d ${demandDir} 0755 ${nginxUid} ${nginxUid} -" host.systemd.tmpfiles.rules))
                "the demand dir is not owned by the container's nginx uid on the host — the uid-60 master cannot open its logs and the container reds at start (hub-demand.nix)"
              ++ lib.optional (!(lib.all (f: builtins.elem "f ${demandDir}/${f}.log 0644 ${nginxUid} ${nginxUid} -" host.systemd.tmpfiles.rules) feeds))
                "a demand log is not pre-created nginx-owned — a root-side poke could hand nginx a file it cannot open"
              ++ lib.optional ((binds."/srv/demand".hostPath or "") != demandDir || (binds."/srv/demand".isReadOnly or true))
                "the demand dir is not the container's ONE writable bind of ${demandDir}"
              ++ lib.optional (!(builtins.elem "/srv/demand" (lib.toList (ctr.systemd.services.nginx.serviceConfig.ReadWritePaths or [ ]))))
                "/srv/demand is not in the nginx unit's ReadWritePaths — ProtectSystem=strict presents it read-only to exactly the service the bind exists for (the 2026-08-30 cutover failure)"
              ++ lib.optional (!(bindOk "/srv/data/host" "/var/lib/hoststats"
                  && bindOk "/srv/data/omada" "/var/lib/omada-stats"
                  && bindOk "/srv/data/agenda" "/var/lib/agenda-stats"
                  && bindOk "/srv/data/board" "/var/lib/board-stats"))
                "a file-contract feed is not the read-only bind the pod carried"
              ++ lib.optional (!(lib.hasInfix "alias /srv/data/stills/$still;" stillLoc
                  && lib.hasInfix "default_type image/jpeg;" stillLoc))
                "the stills route is gone, moved off its name's shape, or no longer serves a JPEG from the stills bind — a print's still would draw as a broken picture"
              ++ lib.optional (lib.hasInfix "access_log" stillLoc)
                "the stills route logs demand — no collector is gated on it, and a log nobody reads is a byte per picture"
              ++ lib.optional (!(bindOk "/srv/data/stills" stillsDir))
                "the stills are not the read-only bind of bambu-stats' directory (${stillsDir}) — the container could write the pictures, or read none"
              ++ lib.optional (!(builtins.elem "d ${stillsDir} 2775 root bambu-stills -" host.systemd.tmpfiles.rules))
                "the stills directory is not tmpfiles' — nspawn refuses to start on a bind whose source does not exist, and only tmpfiles runs before the container at boot and before a switch restarts it"
              ++ lib.optional (!(lib.hasInfix "alias /srv/data/board/closed.json;" boardClosed
                  && lib.hasInfix "access_log /srv/demand/board.log demand;" boardClosed))
                "the chronicle route is gone or logs demand to its own feed — a [[wiki-link]] into a closed task must poke the SAME log the board polls, or the collector can be gated off exactly when the reader follows one"
              ++ lib.optional (!(lib.hasInfix "frame-src https://games.manamesh.org https://status.manamesh.org" hub.extraConfig))
                "the frame-src pair is missing — the wall's games/status tiles go blank silently"
              ++ lib.optional (!(lib.hasInfix "frame-ancestors 'self'\"" hub.extraConfig))
                "frame-ancestors is not exactly 'self' — the home screen frames others, nothing frames it"
              ++ lib.optional (!(lib.hasInfix "font-src 'self'" hub.extraConfig))
                "font-src 'self' is missing — the Plex subsets are blocked silently and the wall falls back to DejaVu"
              ++ lib.optional (!(inStore hub.root))
                "the home screen is not served from the store — a bind crept back in"
              ++ lib.optional (hub.sslCertificate != "/etc/tls/fullchain.pem" || !(bindOk "/etc/tls" "/var/lib/acme/manamesh.org"))
                "the wildcard is not the host's ACME store, bind-mounted read-only"
              ++ lib.optional (!(builtins.elem 443 wt0Ports && builtins.elem 80 wt0Ports))
                "the door is not open on wt0 — nothing on the mesh could reach the page"
              ++ lib.optional (ctr.networking.firewall.allowedTCPPorts != [ ])
                "ports are open on EVERY interface — the cable would answer too (ADR-0080's cable rule)"
              ++ lib.optional (!(builtins.elem "hub" natNames))
                "hub is not a manamesh.containerNat member — no egress to the control plane"
              ++ lib.optional (!(lib.hasInfix "-M hub reload nginx" (host.systemd.services.hub-cert-reload.script or "")))
                "the wildcard renewal reload does not reach the container's nginx"
              # The wall's end-imagegen button ([[imagegen-wall-release]]): one verb on a socket only
              # this container sees — its route and guards, the read-only bind, systemd's socket, and
              # the one group the daemon borrows to reach imagegen's supervisor.
              ++ lib.optional (releaseLoc.proxyPass or "" != "http://unix:${relDir}/release.sock:/v1/release")
                "the imagegen release route no longer aims at imagegen-control's socket in ${relDir}"
              ++ lib.optional (!(lib.hasInfix "$request_method" (releaseLoc.extraConfig or "")))
                "the imagegen release route lost its POST-only guard — GET would reach the daemon"
              ++ lib.optional (builtins.length (builtins.attrNames writeLocs) < 3)
                "fewer than three POST-only locations found (${toString (builtins.length (builtins.attrNames writeLocs))}) — the origin-guard check below would pass by finding nothing"
              ++ lib.optional (unguarded != [ ])
                "a write route takes a POST from any origin: ${lib.concatStringsSep ", " unguarded} — a page on any site, open in a seat's browser, could fire it"
              ++ lib.optional (!(bindOk relDir relDir))
                "the release socket's directory is not a read-only bind at its own path — connecting writes nothing, so the mount must not allow it"
              ++ lib.optional ((relSock.ListenStream or "") != "${relDir}/release.sock"
                  || (relSock.SocketGroup or "") != "nginx" || (relSock.SocketMode or "") != "0660")
                "the release socket is not root:nginx 0660 at ${relDir}/release.sock — the hub's nginx (gid 60) must be its only way in"
              ++ lib.optional (!(builtins.elem "container@hub.service" (host.systemd.sockets.imagegen-control.before or [ ])))
                "the release socket is not ordered before the hub container — nspawn refuses to start on a bind whose source does not exist"
              ++ lib.optional (!(relSvc.DynamicUser or false) || !(builtins.elem "imagegen-nginx" (lib.toList (relSvc.SupplementaryGroups or [ ])))
                  || (host.users.groups.imagegen-nginx.gid or null) != 101)
                "imagegen-control is not a DynamicUser holding the NAMED group imagegen-nginx = gid 101 — systemd resolves SupplementaryGroups= through the group database, so a bare number fails at step GROUP (the first landing's crash loop)"
              # The printers' cameras live ([[printer-camera-hub-stream]]): two reads on a socket only this
              # container sees — the routes, GET alone and the stream unbuffered; the read-only bind and
              # the directory made before the container; systemd's socket; and the daemon's one way out.
              ++ lib.optional ((camsList.proxyPass or "") != "http://unix:${camsDir}/cams.sock:/cams"
                  || (camsLoc.proxyPass or "") != "http://unix:${camsDir}/cams.sock:/cams/$cam")
                "a camera route no longer aims at bambu-cams' socket in ${camsDir} — the list or the stream reaches nothing, or the name reaches the daemon unsubstituted"
              ++ lib.optional (!(lib.all (l: lib.hasInfix "limit_except GET { deny all; }" (l.extraConfig or "")) [ camsList camsLoc ]))
                "a camera route takes more than GET — both are reads"
              ++ lib.optional (!(lib.hasInfix "proxy_buffering off;" (camsLoc.extraConfig or "")))
                "the camera stream is buffered by nginx — a page would get its pictures in lumps, late"
              ++ lib.optional (lib.hasInfix "access_log" ((camsList.extraConfig or "") + (camsLoc.extraConfig or "")))
                "a camera route logs demand — no collector is gated on it, and every request would be a byte nobody reads"
              ++ lib.optional (!(bindOk camsDir camsDir))
                "the cameras' socket directory is not a read-only bind at its own path"
              ++ lib.optional (!(builtins.elem "container@hub.service" (host.systemd.sockets.bambu-cams.before or [ ]))
                  || !(builtins.elem "d ${camsDir} 0755 root root -" host.systemd.tmpfiles.rules))
                "the cameras' socket directory is not made before the hub container — nspawn refuses to start on a bind whose source does not exist, and tmpfiles makes it before a switch restarts units, whenever the new socket unit starts"
              ++ lib.optional ((camsSock.ListenStream or "") != "${camsDir}/cams.sock"
                  || (camsSock.SocketGroup or "") != "nginx" || (camsSock.SocketMode or "") != "0660")
                "the cameras' socket is not root:nginx 0660 at ${camsDir}/cams.sock — the hub's nginx (gid 60) must be its only way in"
              ++ lib.optional (!(camsSvc.DynamicUser or false) || (camsSvc.IPAddressDeny or "") != "any"
                  || builtins.length camsAllow != 1
                  || !(lib.hasInfix "--source ${lib.removeSuffix "/32" (builtins.head (camsAllow ++ [ "" ]))}:8734" (camsSvc.ExecStart or "")))
                "bambu-cams is not a DynamicUser whose one address is the probepi it asks — it could reach more of the mesh than the cameras it relays"
              ++ lib.optional (!(restartsBounded camsUnit camsSvc))
                "bambu-cams' restarts are not bounded inside their own spacing — a daemon that cannot start would loop in auto-restart, which no failed-unit sweep sees"
              ++ lib.optional (!(restartsBounded host.systemd.services.imagegen-control relSvc))
                "imagegen-control's restarts are not bounded inside their own spacing — a daemon that cannot start would loop in auto-restart, which no failed-unit sweep sees"
              ++ lib.optional (!(builtins.elem "d /var/lib/imagegen/run 0750 33 101 -" host.systemd.tmpfiles.rules))
                "the supervisor's socket directory is no longer 0750 33:101 — the release daemon's one extra group would stop reaching it, or reach something else";
          in
          pkgs.runCommand "hub-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "hub lane-1 invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: pod, setup key and env templates retired, daemons' tokens kept host-side, same peer on wt0, twelve routes with captures/POST guards/literal IPs, the stills route a read-only JPEG alias into its tmpfiles-made RAM bind, the two camera reads GET-only and unbuffered on bambu-cams' read-only socket bind (root:nginx 0660, its directory made before the container, a DynamicUser reaching probepi alone, restarts bounded), every write route taking only the hub's own origin, the imagegen release on its read-only socket bind (root:nginx 0660, ordered before the container, a DynamicUser borrowing the named gid 101, restarts bounded), both bearers as in-container nginx-owned includes (none in the store), demand logged per feed inside and uid-60-owned + pre-created on the host, feeds and wildcard RO with demand the one RW bind, site from the store, CSP frame pair + 'self'-only ancestors, door on wt0 only, NAT member, cert reload reaches the container"
            touch $out
          '';

        # jellyfin's pod invariants, by pure evaluation and the pod's own text (ADR-0080's "assert
        # the configuration exists" rule; [[jellyfin-docker]]). What the move must not lose is pinned
        # where it is DECLARED: the one peer (no container beside the pod, no key, the placeholder,
        # the carry ordered first), the tree at its own paths, uid 1200 with the render group, the
        # iGPU by PCI address — under its by-path name and under its kernel name resolved at each
        # start, which libdrm needs (measured 2026-11-22) — the declared transcode config and its
        # install, the tank tie, the recipe held inside 12 (since [[jellyfin-12]]; inside 10.11 until
        # then), the proxy contract and the cert reload. Sad paths forced once before landing: the
        # app's uid changed, and at 12's move the recipe as the shape `12.*` and with its version
        # read from the tag — each redded the check.
        jellyfin-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            pod = host.manamesh.pods.jellyfin or { enable = false; };
            unit = host.systemd.services.manamesh-pod-jellyfin or { };
            carry = host.systemd.services.jellyfin-identity-carry or { };
            # The pod's own files, read as text the way gpu-device-by-path reads compose:
            # path concatenation, never interpolation.
            compose = builtins.readFile ./app/jellyfin/compose.yaml;
            nginx = builtins.readFile ./app/jellyfin/config/nginx.conf;
            encoding = builtins.readFile ./app/jellyfin/config/encoding.xml;
            network = builtins.readFile ./app/jellyfin/config/network.xml;
            recipe = builtins.readFile ./app/jellyfin/image.nix;
            inCompose = s: lib.hasInfix s compose;
            inEncoding = s: lib.hasInfix s encoding;
            inNetwork = s: lib.hasInfix s network;
            inNginx = s: lib.hasInfix s nginx;
            # The transcoder, chosen: msa2's iGPU by PCI address ([[jellyfin-gpu-device-pin]],
            # ADR-0039 + ADR-0082). The generic "never a renderD<n> as a source" rule is
            # gpu-device-by-path below; this pins WHICH GPU, the decision it cannot see.
            gpuNode = "/dev/dri/by-path/pci-0000:01:00.0-render";
            mounts = lib.toList (unit.unitConfig.RequiresMountsFor or [ ]);
            startPre = toString (lib.toList (unit.serviceConfig.ExecStartPre or [ ]));
            problems =
              lib.optional (host.containers ? jellyfin)
                "the lane-1 container is still declared — container and pod would run one peer twice"
              ++ lib.optional (!(pod.enable or false))
                "the jellyfin pod is not enabled"
              ++ lib.optional ((pod.netbird.keyFile or null) != null || host.sops.secrets ? jellyfin_nb_setup_key)
                "a setup key is declared — the identity is carried, and a key could enrol a second peer"
              ++ lib.optional ((unit.environment.NB_SETUP_KEY or "") != "none-the-identity-is-carried")
                "the placeholder setup key is gone — a sidecar on an empty volume could enrol a peer"
              ++ lib.optional (!(builtins.elem "manamesh-pod-jellyfin.service" (carry.requiredBy or [ ]))
                  || !(builtins.elem "manamesh-pod-jellyfin.service" (carry.before or [ ])))
                "the identity carry is not required before the pod — its sidecar could start on an empty volume"
              ++ lib.optional (!(lib.hasInfix "manamesh-jellyfin_nb-state manamesh-jellyfin nb-state" (carry.serviceConfig.ExecStart or "")))
                "the carry does not fill the volume compose names (project manamesh-jellyfin, key nb-state)"
              ++ lib.optional (!(inCompose "hostname: jellyfin") || !(inCompose "NB_HOSTNAME: jellyfin")
                  || !(inCompose "- nb-state:/var/lib/netbird"))
                "the peer name or its state moved — the A-record, the Gatus row and all three grants key on `jellyfin`"
              ++ lib.optional (!(lib.hasInfix ''trackedTag = "12";'' recipe)
                  || !(lib.hasInfix ''versionFrom = "label:org.opencontainers.image.version";'' recipe))
                "the recipe may move past 12, or is read by a shape — a major changes the database for good and moves by hand, behind a backup (update-guide.md's hand-moved list; [[jellyfin-12]]), and a shape with fixed numbers is labelled by its last one ([[press-shape-literal-runs]])"
              ++ lib.optional (!(inCompose ''user: "1200:1200"''))
                "the app does not run as uid 1200 — the tree is 1200's, and the image's default is root"
              ++ lib.optional (!(builtins.elem "d /var/lib/jellyfin 0700 1200 1200 -" host.systemd.tmpfiles.rules))
                "the tree's tmpfiles owner is not 1200 — the uid lockstep with compose is broken"
              ++ lib.optional (!(inCompose ''- "303"''))
                "the render group is not added — the device grant is the group, not the node's 0666"
              ++ lib.optional (!(inCompose "source: ${gpuNode}") || !(inCompose "target: ${gpuNode}"))
                "the device is not the iGPU by PCI address — the transcoder chosen on 2026-09-05 (ADR-0039)"
              # Resolved by the pod module's start step since 2026-11-28 ([[gpu-pods-kernel-name]]): the
              # declaration, and the step on the rendered unit, so a module that dropped it reds here too.
              ++ lib.optional (!(inCompose "target: \${JELLYFIN_RENDER_NODE:?")
                  || (pod.renderNodes.JELLYFIN_RENDER_NODE or null) != gpuNode
                  || !(lib.hasInfix "JELLYFIN_RENDER_NODE" startPre) || !(lib.hasInfix gpuNode startPre)
                  || !(builtins.elem "-/run/manamesh-render-nodes/jellyfin.env" (lib.toList (unit.serviceConfig.EnvironmentFile or [ ]))))
                "the iGPU is not also inside under its kernel name, resolved at each start — libdrm takes it for no render node, and VAAPI opens nothing (measured 2026-11-22)"
              ++ lib.optional (!(inCompose "- /var/lib/jellyfin:/var/lib/jellyfin"))
                "the tree is not at its own path — jellyfin.db's absolute paths would point nowhere"
              ++ lib.optional (!(inCompose "- /tank/media:/media:ro"))
                "the library is not the tank's media dataset read-only"
              ++ lib.optional (!(inCompose "JELLYFIN_DATA_DIR: /var/lib/jellyfin/config")
                  || !(inCompose "JELLYFIN_CONFIG_DIR: /var/lib/jellyfin/config/config")
                  || !(inCompose "JELLYFIN_LOG_DIR: /var/lib/jellyfin/config/log")
                  || !(inCompose "JELLYFIN_CACHE_DIR: /var/lib/jellyfin/cache")
                  || !(inCompose "XDG_CACHE_HOME: /var/lib/jellyfin/cache"))
                "the paths left the container's layout — at the image's /config and /cache the database's paths point nowhere"
              ++ lib.optional (!(lib.hasInfix "/var/lib/jellyfin/config/config/encoding.xml" (unit.preStart or "")))
                "the declared encoding.xml is not installed before each start — the dashboard's encoding settings would rule again"
              ++ lib.optional (!(inEncoding "<HardwareAccelerationType>vaapi</HardwareAccelerationType>")
                  || !(inEncoding "<VaapiDevice>${gpuNode}</VaapiDevice>"))
                "the transcode config is not VAAPI on the iGPU's by-path name — the same string as compose's source and target"
              ++ lib.optional (!(inEncoding "<EnableHardwareEncoding>true</EnableHardwareEncoding>")
                  || !(inEncoding "<AllowHevcEncoding>true</AllowHevcEncoding>"))
                "hardware encoding (H.264 + HEVC) is off — the capability ADR-0039 bought"
              ++ lib.optional (!(inEncoding "<AllowAv1Encoding>false</AllowAv1Encoding>"))
                "AV1 encode is not off — VCN 3.1.2 has none; jellyfin would hand ffmpeg an impossible job"
              ++ lib.optional (!(inEncoding "<EnableTonemapping>false</EnableTonemapping>"))
                "tone-mapping is not off — that needs the unproven OpenCL stack proven first (its own task, never a rider)"
              # The viewer's address ([[jellyfin-known-proxies]]): Jellyfin takes X-Forwarded-For, -Proto
              # and -Host from its known proxies alone, so the list is the pod's nginx and nothing else, and
              # nginx sets all three itself. An empty list records every viewer as 127.0.0.1; a wider one,
              # or a header passed through from a client, lets a viewer name its own address or host.
              ++ lib.optional (!(lib.hasInfix "/var/lib/jellyfin/config/config/network.xml" (unit.preStart or "")))
                "the declared network.xml is not installed before each start — the dashboard's network settings would rule again"
              ++ lib.optional (!(inNetwork "<KnownProxies>\n    <string>127.0.0.1</string>\n  </KnownProxies>"))
                "Jellyfin's known proxies are not exactly the pod's nginx, 127.0.0.1 — empty, it records every viewer as 127.0.0.1; wider, a peer could forge its address"
              ++ lib.optional (!(inNginx "upstream jellyfin_app { server 127.0.0.1:8096; }"))
                "nginx does not reach Jellyfin from 127.0.0.1, the one proxy Jellyfin trusts"
              ++ lib.optional (!(inNginx "proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;"))
                "nginx does not append the viewer's address to X-Forwarded-For — Jellyfin would read a client's own value"
              ++ lib.optional (!(inNginx "proxy_set_header X-Forwarded-Proto https;")
                  || !(inNginx "proxy_set_header X-Forwarded-Host  $host;"))
                "nginx does not set X-Forwarded-Proto and X-Forwarded-Host itself — Jellyfin trusts both from it, so neither may come through from a client"
              ++ lib.optional (!(inNetwork "<LocalNetworkSubnets />") || !(inNetwork "<EnableRemoteAccess>true</EnableRemoteAccess>"))
                "the viewers are no longer all remote with remote access on — every viewer remote is Daniel's call (2026-11-30), and with remote access off Jellyfin refuses them all"
              ++ lib.optional (!(inCompose "JELLYFIN_PublishedServerUrl: https://jellyfin.manamesh.org"))
                "Jellyfin does not advertise https://jellyfin.manamesh.org — it would name one of its interfaces at :8096, which the mesh opens to no one"
              ++ lib.optional (!(builtins.elem "/tank/media" mounts))
                "the pod is not tied to the tank's mount — a NAS stop would leave it serving a dead mount"
              ++ lib.optional (!(inNginx "proxy_set_header Upgrade") || !(inNginx "proxy_read_timeout      3600s")
                  || !(inNginx "client_max_body_size 100M"))
                "the proxy contract thinned — websocket upgrade, hour-long streams and dashboard uploads are declared verbatim or not at all"
              ++ lib.optional (!(inNginx ''X-Manamesh-Pod                     "jellyfin"''))
                "the estate headers thinned — X-Manamesh-Pod names the terminator"
              ++ lib.optional (!(lib.hasInfix "docker exec jellyfin-nginx nginx -s reload" (host.systemd.services.jellyfin-cert-reload.script or "")))
                "the wildcard renewal reload does not reach the pod's nginx";
          in
          pkgs.runCommand "jellyfin-invariants"
            {
              env.PROBLEMS = lib.concatStringsSep "\n  - " problems;
              nativeBuildInputs = [ pkgs.libxml2 ];
            } ''
            fail=0
            if [ -n "$PROBLEMS" ]; then
              echo "jellyfin pod invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              fail=1
            fi
            # A settings file Jellyfin cannot parse it runs without, on its defaults, with one line in its
            # own log (BaseConfigurationManager.LoadConfiguration, 12.4), which nothing on the estate reads:
            # a declared file that is not well-formed would ship as no setting at all.
            if ! xmllint --noout ${pkgs.writeText "encoding.xml" encoding} ${pkgs.writeText "network.xml" network}; then
              echo "jellyfin pod invariants VIOLATED: a declared settings file is not well-formed XML — Jellyfin would run on its defaults instead, its only sign a line in its own log" >&2
              fail=1
            fi
            [ "$fail" = 0 ] || exit 1
            echo "ok: no container beside the pod, no key, the placeholder set and the carry first; same peer and state volume; recipe held inside 12, its version from the label; uid 1200 in lockstep with tmpfiles, render group, the iGPU by PCI address under its by-path name and its kernel name resolved at each start; the tree at its own paths, the library read-only; encoding.xml declared (VAAPI on the by-path name, H.264 + HEVC encode, no AV1 encode, tone-mapping off) and installed before each start; network.xml declared (the pod's nginx its one known proxy, every viewer remote, remote access on) and installed before each start, nginx setting the three forwarded headers itself, the published URL advertised, both files well-formed; tied to the tank; proxy contract verbatim; the cert reload reaches the pod's nginx"
            touch $out
          '';

        # The identity carry, every way out fired once ([[jellyfin-docker]], shared since
        # [[ntfy-docker]]): the script `<pod>-identity-carry` runs before every start of a pod in
        # manamesh.identityCarry (modules/identity-carry/identity-carry.sh), against a stand-in docker
        # and systemctl. Carried and read back, with compose's two labels; an empty file in an existing
        # volume carried over; an identity already there left alone, whatever the source says; and
        # refused — leaving no volume behind — while the container runs, when its state cannot be read,
        # when there is nothing to carry, when docker cannot answer, and when the arguments are not five.
        identity-carry =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in
          pkgs.runCommand "identity-carry"
            { nativeBuildInputs = [ pkgs.bash pkgs.coreutils pkgs.diffutils pkgs.gnugrep ]; }
            ''
              set -euo pipefail
              script=${./modules/identity-carry/identity-carry.sh}
              mkdir bin
              cat > bin/docker <<'EOF'
              #!${pkgs.bash}/bin/bash
              set -eu
              if [ -n "''${DOCKER_DEAD:-}" ]; then echo "Cannot connect to the Docker daemon" >&2; exit 1; fi
              case "$1 $2" in
                "volume ls") ls "$VOLS" ;;
                "volume inspect")
                  v=''${*: -1}
                  if [ ! -d "$VOLS/$v" ]; then echo "Error: No such volume: $v" >&2; exit 1; fi
                  echo "$VOLS/$v/_data" ;;
                "volume create")
                  shift 2; labels=""
                  while [ "$1" = --label ]; do labels="$labels$2"$'\n'; shift 2; done
                  mkdir -p "$VOLS/$1/_data"; printf '%s' "$labels" > "$VOLS/$1/labels"; echo "$1" ;;
                *) echo "stand-in docker: unexpected $*" >&2; exit 9 ;;
              esac
              EOF
              cat > bin/systemctl <<'EOF'
              #!${pkgs.bash}/bin/bash
              if [ "$1" != is-active ]; then echo "stand-in systemctl: unexpected $*" >&2; exit 9; fi
              case "$UNIT_STATE" in
                active) echo active; exit 0 ;;
                silent) exit 1 ;;
                *) echo "$UNIT_STATE"; exit 3 ;;
              esac
              EOF
              chmod +x bin/docker bin/systemctl
              export PATH="$PWD/bin:$PATH"
              mkdir src; echo '{"PrivateKey":"the-carried-one"}' > src/config.json
              src=$PWD/src/config.json

              # carry ARGS... — run the script, keep its output and its exit code
              carry() { rc=0; bash "$script" "$@" > out 2>&1 || rc=$?; }
              fail() { cat out >&2; echo "identity-carry: $1" >&2; exit 1; }
              novol() { if [ -e "$VOLS/vol" ]; then fail "$1 — and left a volume behind"; fi; }

              echo "1. carried, with compose's labels, mode 0600, read back"
              export VOLS=$PWD/v1 UNIT_STATE=inactive; mkdir "$VOLS"
              carry "$src" vol proj nb-state ctr.service
              [ "$rc" = 0 ] || fail "a stopped container's identity was not carried (rc $rc)"
              cmp -s "$src" "$VOLS/vol/_data/default.json" || fail "the carried file differs"
              [ "$(stat -c %a "$VOLS/vol/_data/default.json")" = 600 ] || fail "the carried file is not 0600"
              grep -qx com.docker.compose.project=proj "$VOLS/vol/labels" || fail "no project label"
              grep -qx com.docker.compose.volume=nb-state "$VOLS/vol/labels" || fail "no volume label"
              grep -q "read back equal" out || fail "the carry did not say so"

              echo "2. an identity already there is left alone, whatever the source says"
              echo '{"PrivateKey":"another"}' > src/other.json
              carry "$PWD/src/other.json" vol proj nb-state ctr.service
              [ "$rc" = 0 ] || fail "an identity already in place was refused (rc $rc)"
              cmp -s "$src" "$VOLS/vol/_data/default.json" || fail "an identity already in place was overwritten"
              grep -q "already holds an identity" out || fail "it did not say the identity was there"

              echo "3. an empty file in an existing volume is carried over"
              : > "$VOLS/vol/_data/default.json"
              carry "$src" vol proj nb-state ctr.service
              [ "$rc" = 0 ] && cmp -s "$src" "$VOLS/vol/_data/default.json" || fail "an empty identity was not replaced"

              echo "4. a failed container counts as stopped"
              export VOLS=$PWD/v4 UNIT_STATE=failed; mkdir "$VOLS"
              carry "$src" vol proj nb-state ctr.service
              [ "$rc" = 0 ] || fail "a failed container's identity was not carried (rc $rc)"

              for case in "5 active running" "6 silent unread" "7 activating starting" "8 deactivating stopping"; do
                set -- $case
                echo "$1. refused while the container is $3"
                export VOLS=$PWD/v$1 UNIT_STATE=$2; mkdir "$VOLS"
                carry "$src" vol proj nb-state ctr.service
                [ "$rc" = 1 ] || fail "carried (or crashed, rc $rc) while the container is $3"
                novol "refused while $3"
              done

              echo "9. refused when there is nothing to carry"
              export VOLS=$PWD/v9 UNIT_STATE=inactive; mkdir "$VOLS"
              carry "$PWD/src/absent.json" vol proj nb-state ctr.service
              [ "$rc" = 1 ] || fail "no source, yet not refused (rc $rc)"
              grep -q "nothing to carry" out || fail "it did not say there was nothing to carry"
              novol "no source"

              echo "10. refused when docker cannot answer"
              export VOLS=$PWD/v10 DOCKER_DEAD=1; mkdir "$VOLS"
              carry "$src" vol proj nb-state ctr.service
              [ "$rc" != 0 ] || fail "a docker that cannot answer read as no volume"
              novol "docker dead"
              unset DOCKER_DEAD

              echo "11. refused without exactly five arguments"
              carry "$src" vol proj nb-state
              [ "$rc" = 2 ] || fail "four arguments were taken (rc $rc)"

              echo "ok: carried with compose's labels and read back; an empty one replaced; one in place left alone; refused while the container runs, starts or stops, when its state is unread, with nothing to carry, with docker silent, and with the wrong arguments — no volume left behind"
              touch $out
            '';

        # ADR-0082 decision 4 — "consumers bind a GPU by its by-path name, never by
        # renderD<n>" — as machinery instead of prose. The R9700's arrival on 2026-09-05
        # showed why, in the worst way the rule has: the card took `renderD128` from the
        # iGPU, and jellyfin's grant — which spelled that number — silently moved a media
        # server onto a 300 W compute card nobody had chosen ([[jellyfin-gpu-device-pin]]).
        # NOTHING reds when that happens. Both are valid nodes, both transcode, the unit
        # stays green, and the only tell is a fan.
        #
        # This sweeps every host and every container, not jellyfin alone, because the two
        # consumers still ahead — nextcloud's preview ffmpeg and the R9700's first compute
        # workload ([[msa2-gpu]] session 4) — each write a grant of their own, and the
        # number is the obvious thing to type: it is what `ls /dev/dri` prints and what
        # every guide on the internet says. WHICH GPU a consumer picks is its own decision
        # (jellyfin-invariants pins jellyfin's); this check refuses only a name that cannot
        # survive the next reboot — msa2's card<n> numbering already swapped between two
        # boots of the same day.
        #
        # It reads the RENDERED DeviceAllow of every unit rather than one declaration site,
        # because a container's grant has more than one author: `allowedDevices` writes the
        # outer container@ unit, and a service module can write a second DeviceAllow onto
        # its own unit INSIDE from an option of its own (services.jellyfin's
        # hardwareAcceleration.device did exactly that while Jellyfin was lane 1). A check reading only
        # `allowedDevices` would pass a config whose inner half still names a number.
        #
        # ⚠ And because "found nothing" is the failure mode a moved attribute path would
        # produce, the check REFUSES an empty inventory: the estate is known to hold at
        # least one /dev/dri grant, so zero means this stopped looking, not that the estate
        # got clean. Its receipt prints what it scanned.
        gpu-device-by-path =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            # A DeviceAllow value is "<path-or-pattern> <perms>"; the node is the first word.
            nodeOf =
              e:
              let
                m = builtins.match "([^ ]+).*" e;
              in
              if m == null then e else builtins.head m;
            driGrants =
              label: services:
              lib.concatLists (
                lib.mapAttrsToList (
                  unit: s:
                  map (e: {
                    where = "${label} ${unit}";
                    node = nodeOf e;
                  }) (lib.filter (e: lib.hasPrefix "/dev/dri/" (nodeOf e)) (lib.toList (s.serviceConfig.DeviceAllow or [ ])))
                ) services
              );
            hostGrants =
              hostName: sys:
              driGrants hostName sys.config.systemd.services
              ++ lib.concatLists (
                lib.mapAttrsToList (
                  ctrName: c: driGrants "${hostName}/${ctrName} (inside)" c.config.systemd.services
                ) sys.config.containers
              );
            # ── the LANE-2 dialect, which no rendered DeviceAllow can show (ADR-0083 §1) ──
            #
            # A pod passes its compose file verbatim, so its GPU grant is a `devices:` entry
            # and this check used to be blind to it — the estate's only GPU-naming rule would
            # have missed the estate's FIRST GPU pod. It reads the compose TEXT, the way
            # modules/service-pod.nix reads it for stop_grace_period: path concatenation, never
            # interpolation (which would copy the whole pod folder into the store and fail pure
            # eval).
            #
            # TWO dialects in that file, because docker forced them apart — measured on msa2
            # 2026-09-06 against the iGPU's node:
            #   * SHORT (`- /dev/kfd`, `- /dev/a:/dev/b`) splits on ":", so a by-path source is
            #     unusable: `docker run --device <by-path>` answers "bad mode specified:
            #     00.0-render" (it reads the BDF's own colons as the mapping's fields) and
            #     compose answers "confusing device mapping, please use long syntax".
            #   * LONG (`- source: … / target: … / permissions: …`) carries the colons intact.
            #     Proven: a container given `source: /dev/dri/by-path/pci-0000:01:00.0-render`
            #     with `target: /dev/dri/renderD129` saw exactly 226,129 inside.
            # So a /dev/dri grant that is NOT long syntax cannot be naming its GPU by address,
            # whatever it says — that is the second offender class below, and it is a measured
            # impossibility rather than a house preference.
            composeDeviceLines =
              hostName: sys:
              lib.concatLists (
                lib.mapAttrsToList (
                  podName: pod:
                  if !pod.enable then
                    [ ]
                  else
                    let
                      # `pod.dir + "/compose.yaml"` — concatenation, NEVER interpolation.
                      lines = lib.splitString "\n" (builtins.readFile (pod.dir + "/compose.yaml"));
                      # long syntax: the whole token, colons and all.
                      longOf =
                        l:
                        let
                          m = builtins.match "[[:space:]]*-?[[:space:]]*source:[[:space:]]+(/dev/[^[:space:]#]+).*" l;
                        in
                        if m == null then null else { node = builtins.head m; long = true; };
                      # short syntax: the source is everything before the FIRST colon, because
                      # that is exactly how docker reads it.
                      shortOf =
                        l:
                        let
                          m = builtins.match "[[:space:]]*-[[:space:]]+(/dev/[^:[:space:]#]+).*" l;
                        in
                        if m == null then null else { node = builtins.head m; long = false; };
                      hit = l: if longOf l != null then longOf l else shortOf l;
                    in
                    map (h: {
                      where = "${hostName}/${podName} (compose)";
                      inherit (h) node long;
                    }) (lib.filter (h: h != null && lib.hasPrefix "/dev/dri/" h.node) (map hit lines))
                ) sys.config.manamesh.pods
              );
            composeGrants = lib.concatLists (
              lib.mapAttrsToList composeDeviceLines self.nixosConfigurations
            );
            # ── the long form's other half: the name the node gets INSIDE ([[gpu-pods-kernel-name]]) ──
            #
            # libdrm takes a node for a render node only under the name sysfs gives it (measured on
            # Jellyfin's iGPU 2026-11-22), and ROCm opens renderD<the minor KFD reports> — and that
            # name is probe order: the R9700 has been renderD128 on every boot only because it is
            # found before the iGPU. A TARGET that names a number is therefore the same bet as a
            # source that does, one boot order away from leaving its consumer without the GPU. The
            # pod module resolves the name before each start (`renderNodes`, and GPU_RENDER_NODE for
            # every gpu pod) and the target interpolates it. A device target is one under /dev/, or
            # one interpolating a variable the pod's unit resolves; a volume's long-syntax `target:`
            # is neither and is not read. The value is read up to its first space: a variable's name
            # is all that is needed of an interpolation, and a path has no space.
            composeTargets =
              hostName: sys:
              lib.concatLists (
                lib.mapAttrsToList (
                  podName: pod:
                  if !pod.enable then
                    [ ]
                  else
                    let
                      # `pod.dir + "/compose.yaml"` — concatenation, NEVER interpolation.
                      lines = lib.splitString "\n" (builtins.readFile (pod.dir + "/compose.yaml"));
                      resolved = lib.attrNames pod.renderNodes ++ lib.optional pod.gpu "GPU_RENDER_NODE";
                      targetOf =
                        l:
                        let
                          m = builtins.match "[[:space:]]*-?[[:space:]]*target:[[:space:]]+([^[:space:]#]+).*" l;
                        in
                        if m == null then null else builtins.head m;
                      varOf =
                        t:
                        let
                          m = builtins.match "\\$\\{([A-Za-z_][A-Za-z0-9_]*).*" t;
                        in
                        if m == null then null else builtins.head m;
                      shown = t: if varOf t == null then t else "\${${varOf t}}, resolved at each start";
                    in
                    map (t: {
                      where = "${hostName}/${podName} (compose)";
                      target = t;
                      shown = shown t;
                    }) (lib.filter (t: t != null && (lib.hasPrefix "/dev/" t || builtins.elem (varOf t) resolved)) (map targetOf lines))
                ) sys.config.manamesh.pods
              );
            targets = lib.concatLists (lib.mapAttrsToList composeTargets self.nixosConfigurations);
            numberedTargets = map (g: "${g.where} maps a GPU in as ${g.target}")
              (lib.filter (g: builtins.match "/dev/dri/(card|renderD)[0-9]+" g.target != null) targets);
            targetInventory = map (g: "${g.where} target ${g.shown}") targets;
            unitGrants = lib.concatLists (lib.mapAttrsToList hostGrants self.nixosConfigurations);
            grants = map (g: g // { long = true; }) unitGrants ++ composeGrants;
            byNumber = g: builtins.match "/dev/dri/(card|renderD)[0-9]+" g.node != null;
            offenders = map (g: "${g.where} grants ${g.node}") (lib.filter byNumber grants);
            # The node printed here is what DOCKER would read as the source — truncated at
            # the first colon — which is the whole reason the form is broken.
            shortDri = map (g: "${g.where}: docker would read the source as ${g.node}")
              (lib.filter (g: !g.long && !(byNumber g)) grants);
            inventory = map (g: "${g.where} -> ${g.node}") grants;
          in
          pkgs.runCommand "gpu-device-by-path"
            {
              env.OFFENDERS = lib.concatStringsSep "\n  - " offenders;
              env.SHORTDRI = lib.concatStringsSep "\n  - " shortDri;
              env.INVENTORY = lib.concatStringsSep "\n  " inventory;
              env.SCANNED = toString (builtins.length grants);
              env.NUMBERED_TARGETS = lib.concatStringsSep "\n  - " numberedTargets;
              env.TARGET_INVENTORY = lib.concatStringsSep "\n  " targetInventory;
              env.SCANNED_TARGETS = toString (builtins.length targets);
            }
            ''
              if [ "$SCANNED" -eq 0 ]; then
                echo "gpu-device-by-path scanned ZERO /dev/dri grants — it looked at nothing." >&2
                echo "jellyfin's pod holds one by construction, so this is a broken check, not a clean" >&2
                echo "estate: the DeviceAllow attribute path moved under it. Fix the check." >&2
                exit 1
              fi
              if [ -n "$OFFENDERS" ]; then
                echo "a unit binds a GPU by ENUMERATION NUMBER (ADR-0082 decision 4):" >&2
                echo "  - $OFFENDERS" >&2
                echo >&2
                echo "renderD<n> and card<n> are handed out in probe order: they move when a GPU is" >&2
                echo "added or removed, and msa2's card<n> numbering swapped between two boots of" >&2
                echo "2026-09-05 on its own. Name the device by PCI address instead —" >&2
                echo "  /dev/dri/by-path/pci-<BDF>-render   (iGPU 0000:01:00.0, R9700 0000:06:00.0)" >&2
                echo "systemd stat()s a DeviceAllow path, so it follows that symlink; measured, with" >&2
                echo "its negative control, on 2026-09-05 (ADR-0039's amendment of that day). Rules and the" >&2
                echo "per-boot lookup: hosts/msa2/dgpu.md." >&2
                exit 1
              fi
              if [ -n "$SHORTDRI" ]; then
                echo "a pod grants a GPU in compose SHORT syntax (ADR-0083 decision 1):" >&2
                echo "  - $SHORTDRI" >&2
                echo >&2
                echo "Short syntax splits the entry on ':', and a by-path source is FULL of colons" >&2
                echo "(pci-0000:06:00.0-render) — so docker reads the BDF's own colons as the" >&2
                echo "mapping's fields. Measured on msa2 2026-09-06: \`docker run --device <by-path>\`" >&2
                echo "answers 'bad mode specified: 00.0-render', and compose answers 'confusing" >&2
                echo "device mapping, please use long syntax'. A /dev/dri grant here therefore" >&2
                echo "cannot be naming its GPU by address. Use the long form:" >&2
                echo "  devices:" >&2
                echo "    - source: /dev/dri/by-path/pci-0000:06:00.0-render" >&2
                echo '      target: ''${GPU_RENDER_NODE:?…}' >&2
                echo "      permissions: rwm" >&2
                echo "(/dev/kfd needs no mapping and stays short.) ADR-0083, hosts/msa2/dgpu.md." >&2
                exit 1
              fi
              if [ "$SCANNED_TARGETS" -eq 0 ]; then
                echo "gpu-device-by-path scanned ZERO device targets — it looked at nothing." >&2
                echo "jellyfin's pod and the three card pods each map a GPU in under a target, so this is" >&2
                echo "a broken read, not a clean estate: the target syntax or the option it reads moved" >&2
                echo "under it. Fix the check." >&2
                exit 1
              fi
              if [ -n "$NUMBERED_TARGETS" ]; then
                echo "a pod maps a GPU in under an ENUMERATION NUMBER (ADR-0083 §1 as amended 2026-11-28):" >&2
                echo "  - $NUMBERED_TARGETS" >&2
                echo >&2
                echo "libdrm takes a node for a render node only under the name sysfs gives it, and ROCm" >&2
                echo "opens renderD<the minor KFD reports> — and that name is probe order: the R9700 is" >&2
                echo "renderD128 only because the boot finds it before the iGPU. Map the node in under the" >&2
                echo "name the pod's unit resolves before each start instead:" >&2
                echo '      target: ''${GPU_RENDER_NODE:?…}     (a gpu pod; any other pod: renderNodes.<VAR>)' >&2
                echo "modules/service-pod.nix \`renderNodes\`, [[gpu-pods-kernel-name]]." >&2
                exit 1
              fi
              echo "ok: all $SCANNED /dev/dri grant(s) name their GPU by PCI address, not by enumeration number"
              echo "  $INVENTORY"
              echo "ok: all $SCANNED_TARGETS device target(s) name the node by its resolved kernel name or a path, never a number"
              echo "  $TARGET_INVENTORY"
              touch $out
            '';

        # ntfy's pod invariants, by pure evaluation and the pod's own text (ADR-0080's "assert the
        # configuration exists" rule; [[ntfy-docker]]). What the move must not lose is pinned where it
        # is DECLARED: the one peer (no container beside the pod, no key, the carry wired for this pod —
        # modules/identity-carry.nix, whose assertions refuse a key and a container at eval), the tree at
        # its own path under uid 1400 in lockstep with tmpfiles, the container's settings carried whole
        # (server.yml's lines, as ntfy reads them: the measured 128K, attachments off, read-write default
        # access, behind-proxy, the loopback port nginx upstreams), the recipe on its tracked shape, the
        # proxy contract, the health check that took over from the container's inner-unit sweep, and the
        # cert reload. The door rule itself is checks.ntfy-door's, run. Sad paths forced once before
        # landing: the app's uid changed, the placeholder dropped, the health check removed — each redded
        # this check.
        ntfy-invariants =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            lib = nixpkgs.lib;
            host = self.nixosConfigurations.msa2.config;
            pod = host.manamesh.pods.ntfy or { enable = false; };
            unit = host.systemd.services.manamesh-pod-ntfy or { };
            carry = host.systemd.services.ntfy-identity-carry or { };
            # The pod's own files, read as text the way jellyfin-invariants reads its own: path
            # concatenation, never interpolation.
            compose = builtins.readFile ./app/ntfy/compose.yaml;
            nginx = builtins.readFile ./app/ntfy/config/nginx.conf;
            recipe = builtins.readFile ./app/ntfy/image.nix;
            # server.yml's settings as lines, its comments and blank lines left out: a setting is held
            # exactly as ntfy will read it, and a comment that quotes one cannot stand in for it.
            settings = lib.filter (l: l != "" && !(lib.hasPrefix "#" l))
              (lib.splitString "\n" (builtins.readFile ./app/ntfy/config/server.yml));
            set = l: builtins.elem l settings;
            inCompose = s: lib.hasInfix s compose;
            inNginx = s: lib.hasInfix s nginx;
            problems =
              lib.optional (host.containers ? ntfy)
                "the lane-1 container is still declared — container and pod would run one peer twice"
              ++ lib.optional (!(pod.enable or false))
                "the ntfy pod is not enabled"
              ++ lib.optional ((pod.netbird.keyFile or null) != null || host.sops.secrets ? ntfy_nb_setup_key)
                "a setup key is declared — the identity is carried, and a key could enrol a second peer"
              ++ lib.optional (!(host.manamesh.identityCarry ? ntfy)
                  || (unit.environment.NB_SETUP_KEY or "") != "none-the-identity-is-carried")
                "the identity carry is not declared for this pod — its sidecar could start on an empty volume with nothing to stop it enrolling (modules/identity-carry.nix)"
              ++ lib.optional (!(builtins.elem "manamesh-pod-ntfy.service" (carry.requiredBy or [ ]))
                  || !(lib.hasInfix "/var/lib/nixos-containers/ntfy/var/lib/netbird-ntfy/config.json manamesh-ntfy_nb-state manamesh-ntfy nb-state container@ntfy.service" (carry.serviceConfig.ExecStart or "")))
                "the carry does not take the container's identity into the volume compose names (project manamesh-ntfy, key nb-state) before the pod"
              ++ lib.optional (!(inCompose "hostname: ntfy") || !(inCompose "NB_HOSTNAME: ntfy")
                  || !(inCompose "- nb-state:/var/lib/netbird"))
                "the peer name or its state moved — 100.94.40.26 is pinned by address in several files (README.md), and every DNS-name consumer, the Gatus row and all three grants key on `ntfy`"
              ++ lib.optional (!(lib.hasInfix ''trackedTag = "v*.*.*";'' recipe)
                  || !(lib.hasInfix ''versionFrom = "tag";'' recipe))
                "the recipe left its tracked shape — the press would no longer move the pager (update-guide.md §Vendor recipes, the version-tag class)"
              ++ lib.optional (!(inCompose ''user: "1400:1400"''))
                "the app does not run as uid 1400 — the tree is 1400's, and the image's default is root"
              ++ lib.optional (!(builtins.elem "d /var/lib/ntfy 0700 1400 1400 -" host.systemd.tmpfiles.rules))
                "the tree's tmpfiles owner is not 1400 — the uid lockstep with compose is broken"
              ++ lib.optional (!(inCompose "- /var/lib/ntfy:/var/lib/ntfy"))
                "the tree is not at its own path — the cache and the auth db would be left behind"
              ++ lib.optional (!(inCompose "- ./config/server.yml:/etc/ntfy/server.yml:ro") || !(inCompose ''command: ["serve"]''))
                "ntfy does not serve the pod's config/server.yml — it would start on its defaults"
              ++ lib.optional (!(set ''cache-file: "/var/lib/ntfy/cache.db"'') || !(set ''auth-file: "/var/lib/ntfy/user.db"''))
                "the db paths moved off the tree's file names — the cutover would start empty"
              ++ lib.optional (!(set ''base-url: "https://ntfy.manamesh.org"''))
                "base-url is not the front door — download links and the web app would point elsewhere"
              ++ lib.optional (!(set ''listen-http: "127.0.0.1:2586"'') || !(inNginx "upstream ntfy_app { server 127.0.0.1:2586; }"))
                "ntfy's bind and nginx's upstream disagree — the proxy would answer 502 with every container up"
              ++ lib.optional (!(set "behind-proxy: true"))
                "behind-proxy is off — every client would rate-limit as nginx's loopback address"
              ++ lib.optional (!(set ''auth-default-access: "read-write"''))
                "auth-default-access moved off read-write — the mesh is the SOLE gate by design (ADR-0004/0013), and every tokenless publisher and subscriber would 403"
              ++ lib.optional (!(set ''message-size-limit: "128K"''))
                "message-size-limit is not the measured 128K — it was sized so that no webhook's whole event got a 400, and stays as the page doors' limit: the door rule, not this number, keeps a whole event off a poke topic (config/nginx.conf; checks.ntfy-door)"
              ++ lib.optional (!(set ''attachment-cache-dir: ""''))
                "attachments are not declared off — the pod never had them, and the container said so in this same line"
              ++ lib.optional (!(inCompose "wget -qO- http://127.0.0.1:2586/v1/health"))
                "the app's health check is gone — its unhealthy mark is what reds hosts_msa2 when ntfy hangs (hosts/msa2/container-health-check.nix), the container's inner-unit sweep's successor"
              ++ lib.optional (!(inNginx "proxy_set_header Upgrade") || !(inNginx "proxy_read_timeout      3600s")
                  || !(inNginx "proxy_buffering         off"))
                "the proxy contract thinned — a subscription is a LONG-LIVED stream: websocket upgrade, hour-long timeouts and buffering off are declared verbatim or not at all"
              ++ lib.optional (!(inNginx ''X-Manamesh-Pod                    "ntfy"''))
                "the estate headers thinned — X-Manamesh-Pod names the terminator"
              ++ lib.optional (!(inNginx "ssl_certificate     /etc/tls/fullchain.pem;")
                  || !(inCompose "- /var/lib/acme/manamesh.org:/etc/tls:ro"))
                "the wildcard is not the host's ACME store, mounted read-only"
              ++ lib.optional (!(lib.hasInfix "docker exec ntfy-nginx nginx -s reload" (host.systemd.services.ntfy-cert-reload.script or "")))
                "the wildcard renewal reload does not reach the pod's nginx";
          in
          pkgs.runCommand "ntfy-invariants"
            { env.PROBLEMS = lib.concatStringsSep "\n  - " problems; } ''
            if [ -n "$PROBLEMS" ]; then
              echo "ntfy pod invariants VIOLATED:" >&2
              echo "  - $PROBLEMS" >&2
              exit 1
            fi
            echo "ok: no container beside the pod, no key, the carry and its placeholder declared; same peer and state volume; recipe on v*.*.*; uid 1400 in lockstep with tmpfiles, the tree at its own path; server.yml carried whole (db paths, base-url, 2586 agreeing with nginx's upstream, behind-proxy, read-write access, 128K, attachments off); the health check in place; proxy contract verbatim; wildcard RO; the cert reload reaches the pod's nginx"
            touch $out
          '';

        # ntfy's front door, run ([[poke-topics-fixed-body-row]]; ADR-0008 and ADR-0033 amended
        # 2026-10-12): a topic that only carries pokes takes at most a poke, so a GitLab webhook made
        # by hand cannot put a whole event on one. The nginx and the ntfy are the pod's own since
        # [[ntfy-docker]] — the two images it loads, read from its image list here, with the files
        # compose mounts — and the six publishers of pages are held to an address that takes a page.
        # What it holds is in its file's header and in app/ntfy/tools/door-test.sh.
        ntfy-door =
          let
            lib = nixpkgs.lib;
            msa2 = self.nixosConfigurations.msa2.config;
            pod = msa2.manamesh.pods.ntfy
              or (throw "checks.ntfy-door: msa2 declares no ntfy pod (hosts/msa2/services.nix)");
            image = name: lib.findFirst (i: (i.imageName or "") == name)
              (throw "checks.ntfy-door: the ntfy pod loads no `${name}` image (hosts/msa2/services.nix, its images)")
              pod.images;
          in
          import ./app/ntfy/door-check.nix {
            pkgs = imagePkgs;
            nginxImage = image "nginx";
            ntfyImage = image "ntfy";
            podNginx = pod.dir + "/config/nginx.conf";
            podServer = pod.dir + "/config/server.yml";
            pageRule = msa2.manamesh.nginxPageRevalidatePods; # the copy the pod's seat mounts
            # The press's pages: the address its roster declares, where the reporter pages a
            # hold (hosts/msa2/press/report.py, A HOLD'S PAGE). The old press's unit carried it
            # until 2026-11-15, and the door was held open for the parts that would page.
            pressTopic =
              msa2.manamesh.press.pagesTopic
                or (throw "checks.ntfy-door: msa2's press names no address for its pages (hosts/msa2/press/roster.nix, `pages`)");
            piWatchScript =
              self.nixosConfigurations.nas.config.systemd.services.manamesh-pi-watch.script
                or (throw "checks.ntfy-door: nas declares no manamesh-pi-watch unit, whose pages go to ntfy (hosts/nas/pi-watchdog.nix)");
            gatusConfig = ./control/watchpi/gatus/config.yaml;
            reaperFlow = ./app/kestra-flows/games-reaper.yaml;
            strangerStart =
              msa2.systemd.services.lan-stranger.serviceConfig.ExecStart
                or (throw "checks.ntfy-door: msa2 declares no lan-stranger unit, whose pages go to ntfy (hosts/msa2/omada-stats.nix)");
            doorsStart =
              msa2.systemd.services.lan-gear-doors.serviceConfig.ExecStart
                or (throw "checks.ntfy-door: msa2 declares no lan-gear-doors unit, whose pages go to ntfy (hosts/msa2/lan-gear-doors.nix)");
            test = ./app/ntfy/tools/door-test.sh;
          };

        # update-control's suite (ADR-0102): the wall's start of a part of the press, on a real
        # loopback socket, with the check it asks being the press's OWN feed.py on a state folder
        # of the suite's — a lock held is a 409 in the press's words, a lock free a start — and
        # `systemctl` a stand-in. Every way the verb could start something it should not, or hide
        # that it failed, is fired once: a part that would not start, a check that failed, hung
        # or said something else, no bearer, the retired /v1/press, a start systemd turned down.
        update-control-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "update-control-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.PRESS_FEED_PY = "${./hosts/msa2/press/feed.py}";
            } ''
            cd ${./hosts/msa2/update-control}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # The rows the press's refusal on a red estate stands on ([[press-refuses-on-red]],
        # pi-consolidation #62, D3): part 3 waits on every Gatus row before it stops anything, and a
        # NetBird outage or a full disk on msa2 is a red row there and nothing else — so Gatus's
        # config must declare each row hosts/msa2/press/estate.py names in STANDS_ON, read by
        # Gatus's own key rule, and a copy with one taken out is seen to fail. It is a check of the
        # flake and not of msa2's build, so that a change to Gatus's config builds no new msa2.
        press-estate-rows =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
              python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
          in pkgs.runCommand "press-estate-rows"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            mkdir check
            cp ${./hosts/msa2/press/estate.py} check/estate.py
            cp ${./hosts/msa2/press/estate_rows.py} check/estate_rows.py
            ${python}/bin/python3 check/estate_rows.py ${./control/watchpi/gatus/config.yaml} > said.txt
            cat said.txt
            mv said.txt $out
          '';

        # agenda-control unit tests (ADR-0067): the hub's first WRITE path. The verb
        # allowlist, the bearer check, task-id rejection (a crafted id would otherwise
        # aim the POST at a different Todoist endpoint), ring coalescing, and the rule
        # that a FAILED close never rings — all pinned here, because this is the shape
        # the future reaper/reboot controls are expected to inherit.
        agenda-control-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "agenda-control-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/agenda-control}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # imagegen-control unit tests ([[imagegen-wall-release]]): the wall's fourth verb, with no
        # bearer — its socket is the capability. Fired against a stand-in supervisor on a real unix
        # socket: the stop is forced and carries no Origin, the supervisor's two answers pass through
        # and anything else is a 502 that names it, every refusal (method, path, query, body,
        # chunked body) reaches NOTHING, and a start without systemd's socket is refused by name.
        imagegen-control-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "imagegen-control-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./hosts/msa2/imagegen-control}
            ${pkgs.python3}/bin/python3 -W error::DeprecationWarning imagegen_control.py --self-test
            ${pkgs.python3}/bin/python3 -W error::DeprecationWarning -m unittest discover -v .
            touch $out
          '';

        # bambu-cams unit tests ([[printer-camera-hub-stream]]): one connection to each printer's camera
        # for every viewer of the hub's page, fired against a stand-in probepi on a real socket — the
        # list and every refusal, a viewer starting on a key frame, two viewers on one connection, the
        # camera let go after its last viewer and kept for one that comes back, a stalled viewer slowing
        # nobody, every way a session ends said on the page and asked again — and the pins it shares
        # with its module, bambu-stats, the hub's route and the player.
        bambu-cams-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "bambu-cams-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.BAMBU_CAMS_NIX = "${./hosts/msa2/bambu-cams.nix}";
              env.BAMBU_STATS_NIX = "${./hosts/msa2/bambu-stats.nix}";
              env.HUB_CONTAINER_NIX = "${./app/hub/container.nix}";
              env.HUB_CAMS_JS = "${./app/hub/site/cams.js}";
            } ''
            cd ${./hosts/msa2/bambu-cams}
            ${pkgs.python3}/bin/python3 -W error::DeprecationWarning -m unittest discover -v .
            touch $out
          '';
      };

      # Standalone disko layouts for the data mirrors (ADR-0014). Scoped to ONLY the
      # tank disks (sda/sdb) so the one-time create on a LIVE host never touches the
      # boot NVMe: `nix run github:nix-community/disko -- --mode … --flake .#tank-<h>`.
      # The same files are imported by hosts/<h>/configuration.nix for mounting.
      diskoConfigurations = {
        tank-nas   = import ./hosts/nas/tank.nix;
        tank-kopia = import ./hosts/kopia/tank.nix;
      };

      # `nix develop` — project tooling for the secrets workflow (declarative +
      # reproducible vs ad-hoc `nix shell`). REQUIRED for sops: a bare `sops` OUTSIDE
      # this shell FAILS ("age-plugin-yubikey: executable file not found") — the plugin
      # is only on PATH here and the YubiKeys are the recipients (README §Secrets).
      # YubiKey decrypt also needs pcscd at the system level (the scdaemon/CCID gotcha).
      devShells.x86_64-linux.default =
        let pkgs = nixpkgs.legacyPackages.x86_64-linux;
        in pkgs.mkShell {
          packages = with pkgs; [ sops age ssh-to-age age-plugin-yubikey jq ];
          shellHook = ''
            # ADR-0009's pre-commit guard is INERT until this line runs, so a FRESH CLONE
            # carries no local guard until someone enters this shell — and `--no-verify`
            # skips it even when they have. What does not depend on a local step is the
            # gate: `sops-guard` (ciphertext at sops-managed paths) and `private-key-guard`
            # (raw key material anywhere) in ci/forge-gate.yml.
            git config --local core.hooksPath .githooks 2>/dev/null || true
            # The estate runs TWO GitLabs — the forge, forge.manamesh.org (this repo's origin,
            # ADR-0070), and msa2's gitlab.manamesh.org (which hosts the box repos). This
            # shell exported GITLAB_HOST=forge.manamesh.org from 2026-08-10 to 2026-08-31,
            # when glab ignored the git remote. It no longer does — glab 1.99 resolves the
            # host from the CURRENT REPO's remote — and the export OVERRODE that resolution:
            # inside this shell, a bare `glab api projects/1` run from the forgepi clone
            # answered from the FORGE (measured 2026-08-31; ADR-0070's amendment carries all
            # three cases). Exporting nothing is what lets each clone reach its own instance;
            # pass GITLAB_HOST inline for a one-off call against the other one.
          '';
        };
    };
}
