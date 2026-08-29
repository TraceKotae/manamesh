{
  description = "manamesh — NetBird meshnet of self-hosted services on NixOS (GitOps)";
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    # Independent (no `follows`) — pulls `netbird` from unstable to keep it current:
    # any frozen release lags fast-moving netbird within weeks (26.05 ships 0.71.4 but
    # then freezes it). The permanent pattern behind ADR-0019. See netbirdFromUnstable.
    #
    # ⚠ THIS INPUT IS WHY A LOCKFILE BUMP CAN BE A MESH BUMP ([[nixpkgs-lane]], 2026-08-16).
    # Its consumer is fromUnstable below, so moving it moves the netbird HOST AGENT on
    # every host — and the fleet's canary-ahead precondition cannot see that, because it
    # reads `app/*/compose.yaml` image lines and a lockfile has none. Since 2026-08-26 it
    # also moves `claude-code` (msa2's claude-usage container — ADR-0019 amended); that
    # second consumer changes nothing about the mesh coupling below, it only means "this
    # input moved" no longer implies "only netbird moved".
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
    disko = { url = "github:nix-community/disko"; inputs.nixpkgs.follows = "nixpkgs"; };
    sops-nix = { url = "github:Mic92/sops-nix"; inputs.nixpkgs.follows = "nixpkgs"; };
  };
  outputs = { self, nixpkgs, nixpkgs-unstable, disko, sops-nix, ... }:
    let
      # Overlay from unstable, by NAME and nothing else (ADR-0019): `netbird` (not
      # netbird-ui — the stable module is kept; netbird-host.nix sets ui.enable = false so
      # the GUI wrapper, which breaks against unstable netbird-ui, is never built) and,
      # since 2026-08-26, `claude-code` (ADR-0019 amendment, [[service-shape-migrate-
      # claude-usage]]): a frozen release lags fast-moving tools within weeks — at the same
      # lockfile 26.05 shipped 2.1.223 against unstable's 2.1.238 — and the three
      # Claude-CLI services (claude-usage now; claude, obsidianai next) need the current
      # CLI, so they take unstable's cadence on every press rather than a typed npm pin.
      # `config` is inherited from the host's nixpkgs.config, so msa2's allowUnfreePredicate
      # (claude-code is unfree) applies to this import too.
      fromUnstable = _final: prev: {
        inherit (import nixpkgs-unstable { inherit (prev) system config; }) netbird claude-code;
      };
      mkHost = name: nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [
          { nixpkgs.overlays = [ fromUnstable ]; }
          disko.nixosModules.disko
          sops-nix.nixosModules.sops
          ./modules/base.nix
          ./modules/disko.nix
          ./modules/service-pod.nix
          ./modules/netbird-host.nix
          ./modules/deploy-pull.nix
          ./modules/deploy-poke.nix
          ./modules/reaper-target.nix
          ./modules/kopia-client.nix
          ./modules/backup-jobs.nix
          ./modules/estate-gc.nix
          ./hosts/${name}/configuration.nix
        ];
      };
    in {
      nixosConfigurations = {
        msa2  = mkHost "msa2";
        nas   = mkHost "nas";
        kopia = mkHost "kopia";
      };

      # CI build gate (ADR-0018): `nix flake check` BUILDS each host's toplevel, not
      # just evaluates it — so a commit that evaluates but fails to build (e.g. a sops
      # manifest referencing a missing key) never fast-forwards `deploy`. Plain flake
      # check only eval-checks nixosConfigurations, which is not enough.
      checks.x86_64-linux = {
        msa2  = self.nixosConfigurations.msa2.config.system.build.toplevel;
        nas   = self.nixosConfigurations.nas.config.system.build.toplevel;
        kopia = self.nixosConfigurations.kopia.config.system.build.toplevel;

        # The Kopia wrapper's SERVICE-DIALECT resolution (hosts/msa2/backups.nix,
        # ADR-0080 rule 4 + ADR-0011). The wrapper tolerates a missing unit and calls it a
        # "cold snapshot" — correct for an off-mode game pod, and a LIE for a lane-1
        # service whose container is running while its pod unit no longer exists: it would
        # snapshot a live SQLite mid-write, exit 0 and keep backups_nightly green.
        #
        # Both branches are proven here against the REAL module rather than a copy of its
        # logic, using extendModules to ask the same host the same question in three
        # shapes — because the container branch has no live caller yet (vaultwarden is
        # still a pod), and a branch that has never executed is unshipped code. The third
        # shape forces the GUARD's sad path, which is the half that actually prevents the
        # next migration from reintroducing this.
        backups-service-dialect-test =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            base = self.nixosConfigurations.msa2;

            # msa2 with vaultwarden declared lane 1 — the exact shape MR 2 lands.
            asContainer = base.extendModules {
              modules = [{
                containers.vaultwarden = {
                  autoStart = true;
                  config = { ... }: { system.stateVersion = "25.11"; };
                };
              }];
            };

            # msa2 with a job naming a service this host does not run in EITHER dialect.
            stranded = base.extendModules {
              modules = [{
                manamesh.backups.jobs.nosuchservice = {
                  msa2Paths = [ "/var/lib/nosuchservice" ];
                  at = "03:59";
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
              env.AS_POD = scriptOf base "vaultwarden";
              env.AS_CONTAINER = scriptOf asContainer "vaultwarden";
              env.GUARD_FIRES = if guardFires then "yes" else "no";
            } ''
            fail() { echo "FAIL: $*" >&2; exit 1; }

            # 1. lane 2 (today): the pod dialect, unchanged.
            grep -q 'units="manamesh-pod-vaultwarden\.service"' "$AS_POD" \
              || fail "a pod service did not resolve to manamesh-pod-<svc>: $(grep -o 'units="[^"]*"' "$AS_POD")"

            # 2. lane 1: the container dialect, and NOT a stale pod unit alongside it.
            grep -q 'units="container@vaultwarden\.service"' "$AS_CONTAINER" \
              || fail "a container service did not resolve to container@<svc>: $(grep -o 'units="[^"]*"' "$AS_CONTAINER")"
            grep -q 'manamesh-pod-vaultwarden\.service' "$AS_CONTAINER" \
              && fail "a container service still names its retired pod unit — the stop would no-op and the snapshot would run LIVE"

            # 3. the guard's sad path: a stranded job must FAIL the build, not snapshot live.
            [ "$GUARD_FIRES" = yes ] \
              || fail "a job naming no declared pod or container did not trip the assertion"

            echo "ok: pod -> manamesh-pod-<svc>, container -> container@<svc>, stranded job -> build failure"
            touch $out
          '';

        # The container->LAN policy (hosts/msa2/container-egress.nix, ADR-0068). Asserted
        # against the RENDERED unit script rather than the .nix source, and by WALKING
        # the rules for a table of destinations rather than checking that any particular
        # rule exists — because the failure this gate exists for was invisible to both
        # weaker forms. The file enumerated the gear from the controller's inventory,
        # implemented that list faithfully, and still left the switch's second management
        # leg reachable from every pod. What is pinned is the verdict for an address
        # nobody wrote down.
        container-egress-policy-test =
          let
            pkgs = nixpkgs.legacyPackages.x86_64-linux;
            rendered = pkgs.writeText "manamesh-container-egress-rules"
              self.nixosConfigurations.msa2.config.systemd.services.manamesh-container-egress.script;
          in pkgs.runCommand "container-egress-policy-test"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              env.EGRESS_RULES = rendered;
            } ''
            cd ${./hosts/msa2/container-egress}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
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
              # hoststats' Pi-round table must cover every stage the PRESS can emit,
              # and the guard scans the producer rather than a hand-kept list — so it
              # needs the producer in the sandbox, the same way omada-stats gets its
              # module below. Absent, the guard FAILS rather than skipping: a check
              # that cannot look has not passed.
              env.UPDATE_PRESS_SRC = "${./hosts/msa2/update-press/update-press.py}";
            } ''
            for suite in ${./hosts/msa2/hoststats} ${./hosts/msa2/kestra-stats} \
                         ${./hosts/msa2/ci-stats} ${./hosts/msa2/hub-demand} \
                         ${./hosts/msa2/netlat} ${./hosts/msa2/recording-stats}; do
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

        # estate-gc (ADR-0079): the collector that DELETES things. Every pinned
        # behaviour is a way it could eat a rollback artifact (the keep-2 floor,
        # the digest-pin spelling) or hold silently (empty keep-set, docker
        # absent) — the sad paths are forced here because on the estate they
        # only fire mid-recovery.
        estate-gc-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "estate-gc-tests"
            { env.PYTHONDONTWRITEBYTECODE = "1"; } ''
            cd ${./modules/estate-gc}
            ${pkgs.python3}/bin/python3 -m unittest discover -v .
            touch $out
          '';

        # whisper unit tests (ADR-0075): the suite that gated the retired whisper:build
        # CI job, now run against the SAME nixpkgs python env the store-built image
        # ships — the old pip-versioned gate tested versions the image didn't run.
        # Byte-compatibility oracle for the two workers' API contract + the Phase-7
        # queue semantics. Model never loads (faked); httpx is the test-only dep.
        whisper-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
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

        # tts portal unit tests (ADR-0075/0080): the suite that gated the retired
        # tts-app:test CI job, now run against the SAME nixpkgs env the store-built
        # image ships. This check is the POINT of the version trade, not a formality —
        # nixpkgs sits a little behind the requirements.txt it replaced (app/tts/image.nix
        # header carries the measured deltas), and the old pip-versioned gate tested
        # versions the image never ran. Queue semantics, the guarded claim, reap/retry,
        # the filename rule and the four endpoints, all engine-free: the handler's engine
        # call is an httpx.MockTransport, so nothing here reaches for Kokoro.
        tts-tests =
          let pkgs = nixpkgs.legacyPackages.x86_64-linux;
          in pkgs.runCommand "tts-tests"
            {
              env.PYTHONDONTWRITEBYTECODE = "1";
              nativeBuildInputs = [
                (pkgs.python3.withPackages (ps: [
                  ps.fastapi ps.aiosqlite ps.httpx ps.pydantic-settings
                ]))
              ];
            } ''
            cd ${./app/tts}
            python3 -m unittest discover -v .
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
            git config --local core.hooksPath .githooks 2>/dev/null || true
            # The estate runs TWO GitLabs — forgepi's forge.manamesh.org (this repo's origin,
            # ADR-0070) and msa2's gitlab.manamesh.org (which hosts manamesh/forgepi). glab
            # does NOT infer the host from the git remote; it uses its configured default, so
            # a bare `glab api projects/1/...` here answered from msa2 (2026-08-10). It failed
            # loudly only because project 1 does not exist there — a matching id would have
            # answered from the wrong instance, and `glab mr merge` would have merged on it.
            export GITLAB_HOST=forge.manamesh.org
          '';
        };
    };
}
