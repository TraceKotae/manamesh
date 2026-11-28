{ config, lib, pkgs, imagePkgs, estate-lib, ... }:
# Service pods that run on msa2 — one `enable` line per service (ADR-0016).
# The pod pattern is proven by app/hello; real services land here from Phase 5.2 on.
# To add one, follow new-service-onboarding.md:
#   manamesh.pods.<svc> = {
#     enable = true;
#     dir = ../../app/<svc>;
#     netbird.keyFile = config.sops.templates."<svc>-nb.env".path;
#   };
{
  # hello — the canonical MINIMAL pod reference (sidecar + a *separate* nginx terminating
  # the wildcard) AND a live mesh/TLS canary. GitLab (Phase 5.2) is the monolith EXCEPTION
  # (bundled nginx), so hello stays the worked example of the standard H2S pattern that
  # Nextcloud (Phase 6) and friends copy. As a canary it serves a trivial 200 over the mesh,
  # isolating "mesh + split-DNS + wildcard-TLS + pod layer healthy" from any heavy app's
  # health — and is a stable Phase-9 synthetic-probe target that never churns on deploys.
  # Kept ON deliberately; reachable by admin via admin_hello_tcp (netbird/policies.tf).
  #
  # ⭐ DECIDED 2026-08-29 (Daniel, [[hello-shape-decision]]): **hello stays a pod, permanently**
  # — it is the canary for the shape that cannot go nix-native. What settled it was the count:
  # with every remaining service's lane designated, [[estate-nix-native]] ends at 13 lane-1
  # containers and **14 pods**, so the pod mold is half the estate, not a shrinking residue,
  # and something has to keep proving it healthy. Every other pod would also red on a
  # pod-layer breakage — with its own application's health mixed in. hello is the CLEAN red:
  # a trivial 200 with no app to blame, on a probe that never churns on deploys.
  # ⚠ A second thing rides its Gatus row: msa2's ONLY *.manamesh.org expiry condition
  # (control/watchpi/gatus/config.yaml:85-91 — the file's other CERTIFICATE_EXPIRATION at :162
  # is forgepi's own issuer). Anything that ever moves hello re-homes that check in the same MR.
  # Staying a pod is not the same as being FINISHED: a complete lane-2 resident's images are
  # store artifacts (ADR-0075), and hello still carries one hand-typed nginx:alpine digest.
  # Its body closes with the shared nginx recipe — [[nginx-alpine-drv]].
  sops.secrets."hello_setup_key".sopsFile = ../../secrets/hello.yaml;
  sops.templates."hello-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."hello_setup_key"}";

  manamesh.pods.hello = {
    enable = true; # ON — intentional mesh/TLS canary + the standard-pattern reference
    dir = ../../app/hello;
    netbird.keyFile = config.sops.templates."hello-nb.env".path;
    images = [ (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; }) ];
  };

  # meshcanary — the mesh BROKERING canary (ADR-0072): a scratch sidecar-only pod whose one
  # job is to be restarted by meshcanary-reporter.nix every ~5 min and prove a FRESH handshake
  # still brokers (established-tunnels-green was blind to the 2026-08-11/12 signal outage —
  # hello above proves the mesh SERVES; this proves it still CONNECTS). Nothing depends on it,
  # nothing reaches it inbound; its entire mesh reach is Gatus /health on the Pi.
  #
  # ⭐ DECIDED 2026-08-29 (Daniel, [[meshcanary-shape-exemption]]): **lane 2 and COMPLETE — not
  # an exemption.** Its one member reads the shared sidecar recipe, so it carries no
  # hand-typed pin at all (no sha256 in its compose; absent from ci/declared-pins-waiver.txt,
  # both verified 2026-08-29) — lane 2 IS store-built images under the pod mold, and this pod
  # is already exactly that. Recording a debt it does not have would have been the error.
  # Lane 1 was never the question: there is no application here, and meshcanary-reporter.nix
  # drives the pod by `docker restart` + `docker exec` — a port rewrites the brokering canary
  # (ADR-0072), it does not migrate a service. Like hello above, it is a canary OF the pod
  # layer's own runtime: hello proves the mesh SERVES, this proves it still CONNECTS.
  sops.secrets."meshcanary_nb_setup_key".sopsFile = ../../app/meshcanary/secrets.yaml;
  sops.templates."meshcanary-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."meshcanary_nb_setup_key"}";

  manamesh.pods.meshcanary = {
    enable = true; # ON — deliberately bounced by its reporter; a stopped canary is a red tile, not drift
    dir = ../../app/meshcanary;
    netbird.keyFile = config.sops.templates."meshcanary-nb.env".path;
  };

  # gitlab — Phase 5.2 image-build + registry engine (ADR-0017/0020). Omnibus monolith
  # (bundled nginx terminates the wildcard; no separate nginx/db container). DB + git repos
  # on NVMe; registry/artifacts/LFS on tank/gitlab NFS; tuned for ~8 users (app/gitlab/).
  #
  # ONE combined env file carries the sidecar's NB_SETUP_KEY *and* the omnibus
  # GITLAB_ROOT_PASSWORD; docker-compose expands ${VAR} per container. This slightly
  # overloads netbird.keyFile (documented as the pod's EnvironmentFile) — a general
  # pods.<svc>.environmentFiles option is the clean refactor once Nextcloud needs it (Phase 6).
  sops.secrets."gitlab_nb_setup_key".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.secrets."gitlab_root_password".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.secrets."gitlab_smtp_password".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.templates."gitlab-pod.env".content = ''
    NB_SETUP_KEY=${config.sops.placeholder."gitlab_nb_setup_key"}
    GITLAB_ROOT_PASSWORD=${config.sops.placeholder."gitlab_root_password"}
    GITLAB_SMTP_PASSWORD=${config.sops.placeholder."gitlab_smtp_password"}
  '';

  manamesh.pods.gitlab = {
    enable = true;
    dir = ../../app/gitlab;
    netbird.keyFile = config.sops.templates."gitlab-pod.env".path;
    # Store-loaded omnibus image (ADR-0075, [[gitlab-update-path]] MR 2b): the recipe is
    # the pin; a version move through it is gated by the ticket and doored by the
    # preflight, exactly as the compose pin was.
    images = [ (import ../../app/gitlab/image.nix { pkgs = imagePkgs; }) ];
  };

  # The manamesh-ci docker network — HOST-owned (Phase 8 item 2 / P0.2). The gitlab pod's
  # compose created it until now; that breaks the moment OTHER pods join permanently
  # (the whisper sidecar carries a CI-facing alias so sidecar-less jobs can reach it; the
  # gitlab-runner sidecar carries `claude` for its own forwarder — [[ci-reach-via-runner]]):
  # docker refuses to remove a network with active endpoints, so gitlab's own `compose down`
  # would fail on every restart — and a joining pod started before gitlab would find no
  # network. This oneshot creates it idempotently; every compose file references it
  # `external: true`; nothing ever removes it (an idle bridge is free). Every pod that JOINS
  # the network must order after/want this unit (gitlab below; whisper and gitlab-runner
  # follow — claude left the street 2026-08-30, [[ci-reach-via-runner]]).
  systemd.services.docker-network-manamesh-ci = {
    description = "Ensure the manamesh-ci docker network exists (CI jobs <-> pod sidecars)";
    after = [ "docker.service" ];
    requires = [ "docker.service" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
    script = ''
      ${pkgs.docker}/bin/docker network inspect manamesh-ci >/dev/null 2>&1 \
        || ${pkgs.docker}/bin/docker network create manamesh-ci
    '';
  };
  systemd.services.manamesh-pod-gitlab = {
    after = [ "docker-network-manamesh-ci.service" ];
    wants = [ "docker-network-manamesh-ci.service" ];
  };

  # manamesh-gate — the network of the runner's `nixci-gate` lane and of nothing else (ADR-0102
  # decision 2 and its amendment of 2026-11-14; app/gitlab-runner/README.md, «nixci-gate»): that
  # lane's job containers and the runner pod's sidecar, which answers there for the estate's cache
  # and for GitLab. Host-owned like the CI street above, for the same reason — a pod joins it, so
  # compose must never own it. Its subnet is PINNED, inside docker's pool (ADR-0063) and beside the
  # two obsidianai doors' (172.30.0.0/24, 172.30.1.0/24): the forwarder admits the cache's port by
  # this subnet and by nothing else (app/gitlab-runner/config/ci-forward.conf — change both
  # together). A network of this name with another subnet is refused by name, never adopted: the
  # forwarder's fence would then admit the wrong addresses, or none.
  systemd.services.docker-network-manamesh-gate = {
    description = "Ensure the manamesh-gate docker network exists (the nixci-gate lane's jobs <-> the runner's forwarder)";
    after = [ "docker.service" ];
    requires = [ "docker.service" ];
    wantedBy = [ "multi-user.target" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
    path = [ pkgs.docker ];
    script = ''
      want=172.30.2.0/24
      if have=$(docker network inspect manamesh-gate --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}' 2>/dev/null); then
        if [ "$have" != "$want" ]; then
          echo "manamesh-gate exists on '$have', not $want — remove it by hand (docker network rm manamesh-gate, the runner pod stopped) and start this unit again" >&2
          exit 1
        fi
      else
        docker network create --subnet "$want" manamesh-gate
      fi
    '';
  };

  # NVMe homes for the omnibus config/data/logs bind-mounts (Postgres + Gitaly live here), plus the
  # gitlab-runner's writable config dir (persists .runner_system_id across restarts — no UI churn).
  #
  # The three omnibus dir modes MUST match what the image's reconfigure enforces at container start
  # (cookbook gitlab/recipes/default.rb: /etc/gitlab 0775, /var/opt/gitlab 0755, /var/log/gitlab
  # 0755): tmpfiles re-asserts `d` modes on EVERY switch, so a stricter mode here chmods a RUNNING
  # gitlab on any pod-untouched deploy — nginx (gitlab-www) and puma/sidekiq (git) lose traversal to
  # the workhorse/redis sockets under /var/opt/gitlab and every request 502s ("Waiting for GitLab to
  # boot") until the next pod restart heals it. Exactly that took GitLab down ~24h, 2026-06-09/10.
  systemd.tmpfiles.rules = [
    "d /var/lib/gitlab 0750 root root -" # host-side parent only — never mounted into the container
    "d /var/lib/gitlab/config 0775 root root -" # -> /etc/gitlab
    "d /var/lib/gitlab/data 0755 root root -" # -> /var/opt/gitlab (runtime sockets live below it)
    "d /var/lib/gitlab/logs 0755 root root -" # -> /var/log/gitlab (rails logs written as `git`)
    "d /var/lib/gitlab-runner 0750 root root -"
    "d /var/lib/gitlab-runner/config 0750 root root -"
    # Nextcloud (Phase 6): parent 0751 so BOTH uid 33 (www-data) and uid 70 (postgres) can traverse
    # to their own subdirs; html 0755 owned by www-data — the SEPARATE nginx container serves static
    # assets as its worker uid 101 ("other"), so it needs traverse+read on the webroot (config.php
    # stays 0640 / uid 33, so nginx still can't read it); PGDATA strict 0700 / uid 70.
    "d /var/lib/nextcloud 0751 root root -"
    "d /var/lib/nextcloud/html 0755 33 33 -"
    "d /var/lib/nextcloud/db 0700 70 70 -"
    # whisper (Phase 7): HF model cache on the NVMe hot tier; container runs as root and
    # writes the cache itself, so root 0755 agrees with what the entrypoint produces.
    "d /var/lib/whisper 0755 root root -"
    # uid/gid 1500 = the whisper container's pinned user since 2026-09-09 (it runs non-root,
    # locked down — [[whisper-card-lane]]); `Z` hands it the files the root-run era wrote.
    "d /var/lib/whisper/model-cache 0755 1500 1500 -"
    "Z /var/lib/whisper/model-cache - 1500 1500 -"
    # whisper's running-job progress file, read host-side by recording-stats
    # ([[whisper-progress-marker]]; the obsidianai-db direct-read mold).
    "d /var/lib/whisper/state 0755 1500 1500 -"
    "Z /var/lib/whisper/state - 1500 1500 -"
    # craig: parent 0751 so postgres (70, the alpine image's uid) and the exporter (33)
    # traverse to their own subdirs; PGDATA strict 0700/70; exporter state 0750/33.
    # Parent-only beyond that — containers own their interiors (the GitLab 0750-EACCES
    # lesson). v2's database, /var/lib/craig/postgres (999), is left as it was until
    # [[craig-rec-dataset-retire]] removes it; a tmpfiles line never deletes.
    "d /var/lib/craig 0751 root root -"
    "d /var/lib/craig/db 0700 70 70 -"
    "d /var/lib/craig/exporter 0750 33 33 -"
    # craig-rec: v3's /data — rec/ (the bot's raw files), downloads/ and output/ (the cooks)
    # — OUTSIDE /var/lib/craig, the Kopia source, so raw recordings are never backed up.
    # The apps run as root; 0751 + rec/ and output/ 0755 let the exporter (33) read the raw
    # files' .ogg.info and kitchen's cooked zips by name (both bound read-only).
    "d /var/lib/craig-rec 0751 root root -"
    "d /var/lib/craig-rec/rec 0755 root root -"
    "d /var/lib/craig-rec/output 0755 root root -"
    # sites (Phase 8 item 2 / P1): built Quartz sites + landing pages, WRITTEN by
    # pipeline-lane CI jobs (run as root in their containers — the runner mounts this
    # rw), SERVED read-only by the dndlog/vault containers' nginx as "other". 0755 root is
    # therefore LOAD-BEARING both ways — never tighten it (the GitLab 0750-EACCES
    # lesson; tmpfiles re-asserts on every switch). Derived artifacts: backup-exempt.
    "d /var/lib/sites 0755 root root -"
    # Per-site webroots (Phase 8 item 2, P4): written by root-running pipeline-lane
    # jobs (landing:render, publish), served RO by the dndlog/vault containers. 0755 root
    # like the parent — NEVER tighten (the GitLab 0750-EACCES lesson).
    "d /var/lib/sites/dndlog 0755 root root -"
    "d /var/lib/sites/vault 0755 root root -"
    # foundryvtt (Phase 8, ADR-0028): felddy v13+ runs NON-ROOT as 1000:1000 and never
    # chowns /data — these rules ARE the ownership contract (re-asserted every switch;
    # the restore pre-chowned the trees to match — the GitLab 0750-EACCES lesson, applied
    # in advance). Parent 0751 root; per-instance /data roots owned by the container uid.
    # BOTH dirs exist regardless of which instance is enabled (world state survives
    # flips). NOTE: uid 1000 on msa2 was the `reaper` login's until that user left on
    # 2026-11-14 (ADR-0026), and is no login's since: it stays recorded in
    # /var/lib/nixos/uid-map, so NixOS never hands it to a new user (app/foundryvtt/).
    "d /var/lib/foundry 0751 root root -"
    "d /var/lib/foundry/avernus 0750 1000 1000 -"
    "d /var/lib/foundry/pirates 0750 1000 1000 -"
    # matrix (Phase 8, ADR-0029): parent 0751 so postgres (70) and synapse (991)
    # traverse to their own subdirs; interiors strict + container-owned (the GitLab
    # 0750-EACCES lesson). The media store lives on /tank/matrix (nas-side perms,
    # uid 991 — set at the one-time zfs create, hosts/nas/tank.nix).
    "d /var/lib/matrix 0751 root root -"
    "d /var/lib/matrix/db 0700 70 70 -"
    "d /var/lib/matrix/synapse 0700 991 991 -"
    # obsidianai: the agent's state — SQLite job queue + FTS5 index + audio /
    # attachments + the vault clones (under /data/vaults — config/vault-profiles.yaml).
    # uid 1000 = the container's `claude` user (app/obsidianai/container.nix, bind-mounted
    # rw as /data — a bind carries the NUMBER, keep the two in lockstep); interiors
    # container-owned (the GitLab 0750-EACCES lesson). Backup-exempt (vaults live in git —
    # the whisper/claude precedent). NVMe (ADR-0014).
    "d /var/lib/obsidianai 0700 1000 1000 -"
    # claude-usage (the usage meter): the user:profile OAuth login lives here
    # (CLAUDE_CONFIG_DIR=/data/usage-claude), seeded once + rotated in place by the CLI. uid 1000 =
    # the container's `claude` user, bind-mounted rw as /data — app/claude-usage/container.nix
    # (the number the retired reaper login had on msa2 — no login's since 2026-11-14).
    # 0700 (an OAuth credential, like obsidianai). Backup-exempt (re-seedable via `claude auth
    # login`). NVMe (ADR-0014).
    "d /var/lib/claude-usage 0700 1000 1000 -"
    # ntfy (Phase 9, ADR-0033): the pager's SQLite cache + auth db, bound into the pod's app at the
    # SAME path (app/ntfy/compose.yaml), as it was into the lane-1 container from 2026-08-31 to
    # 2026-11-23. Kopia-jobbed since 2026-08-18 (modules/backup-jobs.nix, 03:24 — the press's stop ->
    # backup -> start-first window). NVMe (ADR-0014).
    #
    # ⭐ uid 1400 is PINNED, and these two lines are half of that pin — keep them in lockstep with
    # compose's `user: "1400:1400"` (the jellyfin/kestra rule; 1400 continues 1000 (the retired reaper
    # login's), kestra-exec 1100, jellyfin 1200, vaultwarden 1300 — verified free on msa2 2026-08-31).
    # The first pod ran ntfy as ROOT; the Z line re-owned that live tree at the 2026-08-31 switch, and it
    # STAYS: it self-heals a restore of a pod-era (root-owned) snapshot, mode `-` so it re-owns without
    # rewriting file modes. checks.ntfy-invariants holds the pair to compose.
    "d /var/lib/ntfy 0700 1400 1400 -"
    "Z /var/lib/ntfy - 1400 1400 -"
    # vaultwarden (the password manager): SQLite db + attachments + the JWT rsa_key, bound into the
    # pod's app at the image's own /data (app/vaultwarden/compose.yaml) — the pod era's mount — as it
    # was into the lane-1 container at the same path from 2026-08-29 to 2026-11-25. Backed up nightly
    # (modules/backup-jobs.nix). NVMe (ADR-0014).
    #
    # ⭐ uid 1300 is PINNED, and these two lines are half of that pin — keep them in lockstep with
    # compose's `user: "1300:1300"` (the jellyfin/kestra rule; checks.vaultwarden-invariants holds
    # the pair). It pre-dates this pod: the first pod ran vaultwarden as ROOT, and the lane-1
    # container pinned 1300 because the nixpkgs module's user had NO uid — a DYNAMIC allocation,
    # which a bind mount carries across as a raw NUMBER (measured 2026-08-29: 997/995, on msa2
    # **sshd** and systemd-coredump). 1300 continues the estate's 100-step convention (1000,
    # kestra-exec 1100, jellyfin 1200) and was verified free here.
    #
    # The Z line was the one-time root -> 1300 re-own of the LIVE tree at the 2026-08-29 switch (d
    # only fixes the top dir) — the kestra/jellyfin precedent, mode `-` so it re-owns without
    # rewriting file modes. It stays: it self-heals a restore of a pod-era (root-owned) snapshot.
    "d /var/lib/vaultwarden 0700 1300 1300 -"
    "Z /var/lib/vaultwarden - 1300 1300 -"
    # jellyfin (the media server): SQLite library DB + metadata + cache, bound into the pod's app
    # at the SAME path (app/jellyfin/compose.yaml), as it was into the lane-1 container from
    # 2026-08-31 to 2026-11-22, so this tree is both the host's and the app's. uid 1200 is PINNED
    # and pre-dates both moves — the pod ran as estate-assigned 1200 (ADR-0040 amended 2026-07-23)
    # and so did the container, so neither move changed an owner; keep these lines in lockstep with
    # the app's `user: "1200:1200"` in compose (the kestra rule above). The Z line was the one-time
    # root->1200 migration of the live tree and STAYS (the kestra precedent): it self-heals a
    # restore of a pre-hardening (root-owned) snapshot, mode `-` so it re-owns without rewriting
    # modes. Config is backed up nightly (modules/backup-jobs.nix — backups.nix stops and starts the
    # pod); cache is exempt. The media library is the NAS tank/media (READ-ONLY mount, world-read
    # bits), never here. NVMe (ADR-0014).
    "d /var/lib/jellyfin 0700 1200 1200 -"
    "d /var/lib/jellyfin/config 0700 1200 1200 -"
    "d /var/lib/jellyfin/cache 0700 1200 1200 -"
    "Z /var/lib/jellyfin - 1200 1200 -"
    # kestra (workflow orchestration, ADR-0041): parent 0751 so postgres (70), kestra (1000) and the
    # exec sandbox (1100) traverse to their own subdirs; PGDATA strict 0700/70; Kestra internal storage
    # 0700/1000 — the uid the kestra image runs as (non-root). Interiors container-owned (the GitLab
    # 0750-EACCES lesson). NVMe (ADR-0014). Backup-EXEMPT: state is disposable — flows live in git,
    # secrets in sops (ADR-0041).
    #
    # ⭐ 1001 -> 1000 (2026-07-20): upstream SILENTLY changed the image's default uid between kestra
    # v1.3.25 and v1.3.28 — /etc/passwd in v1.3.28 has only `kestra:x:1000:1000`, and /app is owned by
    # 1000. It is in NO release note. Because storage is 0700, the new uid could not even traverse its
    # own data and EVERY flow that writes an output died with "…-manifest.json (Permission denied)" —
    # while the pod stayed "healthy" and Gatus stayed green, since the health probe only hits :8081.
    # compose now pins `user: "1000:1000"` explicitly so this coupling is declared rather than
    # inherited; keep the two in lockstep. The Z line below is the one-time migration of the existing
    # tree (d only fixes the top dir); mode `-` so it re-owns without rewriting file modes.
    "d /var/lib/kestra 0751 root root -"
    "d /var/lib/kestra/db 0700 70 70 -"
    "d /var/lib/kestra/storage 0700 1000 1000 -"
    "Z /var/lib/kestra/storage - 1000 1000 -"
    # cycle 2b — the rootless-podman exec sandbox (kestra-exec, uid/gid 1100; users.users below). exec =
    # podman graphroot (images/layers). run = the Docker-compat API socket dir, 0750 so kestra-app (a
    # member of the kestra-exec GROUP via compose group_add) can traverse it to the group-rw socket.
    "d /var/lib/kestra/exec 0700 1100 1100 -"
    "d /var/lib/kestra/run 0750 1100 1100 -"
    # edgewalk CI artifact archive (ADR-0047): the Kestra edgewalk-artifacts flow writes each GitLab
    # pipeline's builds here (worker JVM = uid 1000, joined to gid 33 via compose group_add); Nextcloud
    # surfaces it READ-ONLY as external storage (uid 33). Owner/group 33 + setgid 2775 so Kestra-written
    # files inherit gid 33 and www-data can read them. NVMe; a daily host timer prunes >180d
    # (edgewalk-ci-retention below). Backup-EXEMPT: GitLab-regenerable build outputs.
    "d /var/lib/edgewalk-ci 2775 33 33 -"
    # ⭐ setgid above guarantees gid 33 on every child, but NOT group WRITE — and that gap broke the
    # archive on 2026-07-20. Kestra's worker runs umask 0022, so each per-pipeline folder it creates
    # lands 2755 (group r-x). Access therefore silently degrades from "any member of gid 33" to
    # "whoever happens to own it", and the archive dies the moment Kestra's uid moves. It moved: the
    # v1.3.28 bump (#517/#519) took the image from uid 1001 to 1000, and every upload into a folder
    # the old uid had created started throwing java.nio.file.AccessDeniedException — 103 executions
    # over ~5h, and SILENTLY, because the up_* tasks are allowFailure:true so the flow ends WARNING
    # while the errors:->matrix-notify handler only fires on FAILED.
    # Fix the ACCESS MODEL, not the ownership: gid 33 is the contract (Kestra writes via group_add,
    # www-data reads), and the writer's uid is deliberately nobody's business. Chowning to 1000 would
    # only re-break at the next upstream uid flip.
    # Default ACL => folders created here inherit group write whatever the writer's umask is.
    # ⚠️ This CURES new folders but cannot REPAIR the ones the old uid created, and tmpfiles is
    # structurally unable to: a glob line over the children dies with "Detected unsafe path
    # transition /var/lib/edgewalk-ci (owned by 33) -> …/Pipeline N … (owned by 1001) during
    # canonicalization" — systemd refuses to descend where ownership changes mid-walk, which is a
    # deliberate ownership-confusion guard, not a syntax problem. Verified on the host. The legacy
    # repair therefore lives in edgewalk-ci-retention below, which already walks this tree AS ROOT.
    "a+ /var/lib/edgewalk-ci - - - - d:group::rwx"
    # The archive's Nextcloud ring (ADR-0094, hosts/msa2/nextcloud-ring.nix): once every binary of a
    # pipeline has landed, edgewalk-archive-one writes `archived` here through its /ring mount, and
    # nextcloud-ring-edgewalk-ci's path unit watches the file. Kestra REPLACES it (delete, then create),
    # so group write on this folder is all it needs — and tmpfiles makes the folder, never Kestra.
    "d /var/lib/edgewalk-ci-ring 2775 33 33 -"
    # ytqueue (the YouTube download portal, ADR-0042): YTPTube runs as 33:33 (the tank/media NFS gid contract),
    # so /config must be 33-owned — else docker creates the bind-mount source as root:root and the app can't
    # write. Holds SQLite history + presets + the auto-updated yt-dlp. The download tree is the NAS tank/media
    # (nas-side perms), never here. Backup-EXEMPT: history transient, presets re-creatable (app/ytqueue/README.md).
    "d /var/lib/ytqueue 0750 33 33 -"
    "d /var/lib/ytqueue/config 0750 33 33 -"
    # (ADR-0064: /var/lib/ytqueue-rescan is GONE with the find -newer poll it held the watermark for.
    # No tmpfiles line resurrects it; the leftover dir on msa2 is inert and can be removed by hand.)
    # manyfold (the 3D-model library, ADR-0086): /config holds the SQLite database + plugins. The image's
    # entrypoint starts as root and drops to PUID/PGID 33, and SQLite writes its journal beside the database,
    # so /config itself must already be 33-owned. Backed up nightly with its two NAS datasets as one pair.
    "d /var/lib/manyfold 0750 33 33 -"
    "d /var/lib/manyfold/config 0750 33 33 -"
    # authentik (the sign-in service, ADR-0090): PostgreSQL's cluster (uid 70, strict — pg18 lands it in the
    # 18/docker subdir) and Authentik's /data (uploaded icons and files). Parent 0751 so each owner reaches
    # its own subdir (the matrix pattern). ⭐ uid 1600 is PINNED — the server and worker run as 1600:1600
    # (app/authentik/compose.yaml), NOT the image's 1000, the number that owns other services' 0700
    # credentials on msa2 (the `reaper` login's until 2026-11-14); 1600 continues the 100-step convention (1000,
    # kestra-exec 1100, jellyfin 1200, vaultwarden 1300, ntfy 1400, whisper 1500) and appears nowhere else.
    "d /var/lib/authentik 0751 root root -"
    "d /var/lib/authentik/db 0700 70 70 -"
    "d /var/lib/authentik/data 0700 1600 1600 -"
    # silverbullet (pages written together, ADR-0091): the data folder — users, sessions, the space and its
    # git history. ⭐ uid 1700 is PINNED — the setup and server seats run as 1700:1700
    # (app/silverbullet/compose.yaml), continuing the 100-step convention (authentik 1600); it appears
    # nowhere else. 0700: the folder holds password hashes and session keys.
    "d /var/lib/silverbullet 0700 1700 1700 -"
    # silverbullet-sync (ADR-0092): the worker's bare repositories — fetched copies of each vault repo
    # and its twin — its status file and its records of every pass. uid 1800 is PINNED: the worker
    # seat runs as 1800:1800 (app/silverbullet-sync/compose.yaml, the next 100-step). NVMe, and no
    # Kopia source: all of it can be made again from the two repositories (the service's README).
    "d /var/lib/silverbullet-sync 0700 1800 1800 -"
    # games platform (ADR-0045): factorio saves/mods/config-state. The app container runs as the
    # image's `factorio` user (845:845 — the ADR-0045 non-root hardening profile), so the tree is
    # pre-owned for it (the entrypoint's chown-as-root path is never taken). Saves are DB-class
    # churn -> NVMe (ADR-0014, the Foundry-worlds precedent). Backed up nightly at 03:12
    # (modules/backup-jobs.nix; the restore-prior-state wrapper never resurrects a reaped server).
    "d /var/lib/games 0755 root root -"
    "d /var/lib/games/factorio 0755 845 845 -"
    # minecraft (ADR-0045 cycle 2): world + pack-installed mods + itzg state (= the pod's /data).
    # The app container runs as 846:846 (games-minecraft) via compose `user:`, which makes itzg
    # SKIP its root-side chown/setup entirely — so the tree MUST be pre-owned (the factorio-845
    # pattern; docker would root-create it otherwise, the cycle-1 crash-loop lesson). Backed up
    # nightly at 03:16 (modules/backup-jobs.nix).
    "d /var/lib/games/minecraft 0755 846 846 -"
    # BlueMap (ADR-0045 cycle 2): the config-override mount parents must be pre-owned (docker
    # root-creates missing bind-mount parents INSIDE 846's config tree otherwise — the factorio
    # config/ lesson), and the shared tile/webapp dir (MC pod writes as 846; the games
    # container's nginx reads it RO as uid 60 — world-readable, measured 2026-08-30) sits
    # DELIBERATELY outside the backed-up minecraft tree: regenerable cache, open-ended
    # growth with exploration/pregen.
    "d /var/lib/games/minecraft/config 0755 846 846 -"
    "d /var/lib/games/minecraft/config/bluemap 0755 846 846 -"
    "d /var/lib/games/minecraft/config/bluemap/storages 0755 846 846 -"
    "d /var/lib/games/minecraft-map 0755 846 846 -"
    # config/ pre-owned too: docker ROOT-creates missing parent dirs when it materializes the
    # file bind-mounts inside (server-settings/adminlist/rconpw), which left config/ root-owned
    # and the 845 entrypoint unable to write map-gen-settings.json there (first-start finding).
    "d /var/lib/games/factorio/config 0755 845 845 -"
    # tts (the TTS job portal, ADR-0043): the SQLite queue + ephemeral audio (tts-app) on the NVMe
    # hot tier (ADR-0014). tts-app runs as root, so root 0755 agrees with what it writes; the
    # permanent audiobooks live on the NAS tank/media subtree (nas-side perms, gid 33), never here.
    # The Kokoro engine bundles its model in the image, so IT needs no model cache. What is backed
    # up is the voice registry on the tank (ADR-0085 §2), never this tree: the queue is
    # re-submittable and the audio re-synthesisable (app/tts/README.md).
    # The ephemeral target's audio ages out here, by modification time, after the retention the
    # portal's registry declares for it (app/tts/app/targets.py; ADR-0043 as amended 2026-11-15):
    # tts-tests refuses this age when it disagrees with the registry.
    "d /var/lib/tts 0755 root root -"
    "d /var/lib/tts/db 0755 root root -"
    "d /var/lib/tts/audio 0755 root root m:30d"
    # The higgs engine's two dirs. ROOT-owned, and that is a measured requirement rather than a
    # default: the container runs as uid 0 (its vendor image's interpreter lives under /root — the
    # exception ADR-0085 §3 records) with cap_drop ALL, and without CAP_DAC_OVERRIDE that root
    # obeys file modes like any user — pointed at a 1501-owned dir it could not write its progress
    # file at all (2026-09-12, read from the engine's own warning).
    # The HF cache holds the 9.4 GB of weights, SEEDED once from a local copy and mounted
    # read-only at runtime (ADR-0083 §6: weights live on the NVMe hot tier, never on the tank, and
    # are reconstructible — backup-exempt).
    "d /var/lib/tts/model-cache 0755 root root -"
    "Z /var/lib/tts/model-cache - root root -"
    # The engine's running-render progress file (tts-engine/v1), read host-side by the lane
    # reporter over the bind — whisper's job-file mold, and ADR-0085 §7's evidence.
    "d /var/lib/tts/state 0755 root root -"
    "Z /var/lib/tts/state - root root -"
    # imagegen (ComfyUI on the card, ADR-0088). The engine container runs as 33:33, non-root — its
    # image's interpreter is a world-readable venv, unlike the speech engine's — and 33 because its
    # pictures land on tank/imagegen where Nextcloud (33) will show the kept ones.
    # models/: the NVMe folder ComfyUI searches BEFORE the weights' home on the NAS (tank/models/imagegen,
    # ADR-0083 §6 as amended 2026-10-13), mounted READ-ONLY. Empty since that day, when 561 GiB of
    # weights left this disk for the tank: it holds a COPY of a weight only when Daniel asks for one
    # to load fast again, never the only copy — so it is backup-exempt and may be emptied at any time.
    # Declared here AND mounted by the compose, so both sides can see it (the lesson of the Chatterbox
    # cache that sat undeclared until it was deleted by hand, app/tts/README.md).
    "d /var/lib/imagegen 0755 root root -"
    "d /var/lib/imagegen/models 0755 root root -"
    # base/: ComfyUI's own writable world — user/ (Daniel's saved workflows, settings and ComfyUI's
    # SQLite file: a database never goes on NFS, ADR-0014; backed up, modules/backup-jobs.nix),
    # custom_nodes/ (empty, must exist), temp/, home/ (triton's and MIOpen's kernel caches).
    "d /var/lib/imagegen/base 0750 33 33 -"
    "d /var/lib/imagegen/base/user 0750 33 33 -"
    # state/: the session's state file, receipts and ComfyUI's logs — read host-side by the lane
    # reporter (hosts/msa2/imagegen-lane-reporter.nix), hence 0755.
    "d /var/lib/imagegen/state 0755 33 33 -"
    # run/: the unix socket nginx reaches the supervisor through (the engine container has no
    # network). The socket has no login and no TLS — the mesh policy guards the door in FRONT of
    # nginx — so who can reach this directory is who can skip that door (ADR-0068: measure a new
    # interface from the other side). Owner 33 (the supervisor makes the socket), group 101 (the
    # nginx image's worker — it only traverses; the socket itself is 0666), nobody else. msa2 has
    # no gid 101 and no uid 33 of its own [measured 2026-09-17], so on the host that leaves root.
    "d /var/lib/imagegen/run 0750 33 101 -"
    # fetch/: the hand-run downloader's home (app/imagegen/README.md, "Getting a model onto the box") —
    # bench/ is rsynced from the repo before each run, logs/ and inventory.tsv are what the runs wrote.
    # Root's alone, mounted into no pod: the fetch container binds it for the length of one run.
    "d /var/lib/imagegen/fetch 0755 root root -"
  ];

  # Reload the pod's bundled nginx when the wildcard renews in place (~day 60) or when the
  # 26.05 minica placeholder is replaced by the real lego cert. A systemd.path watcher fires
  # as ROOT — the acme renew service runs as the unprivileged `acme` user (no docker-socket
  # access) and reloadServices/postRun can't reach into a container. Omnibus runs ONE nginx
  # (verified: `gitlab-ctl status` lists a single `nginx`) serving BOTH the gitlab and registry
  # server blocks, so one `gitlab-ctl hup nginx` reloads the cert for both names. The `registry`
  # runit service is the Go blob server on plaintext 127.0.0.1:5000 — it terminates no TLS and
  # needs no reload.
  systemd.paths.gitlab-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.gitlab-cert-reload = {
    description = "Reload GitLab's bundled nginx (gitlab + registry vhosts) on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec gitlab gitlab-ctl hup nginx || true
    '';
  };

  # The ADR-0025 deploy-time registry pull path — a project deploy token rendered as a docker
  # config DIR (`docker-registry-config.json` → /run/secrets/rendered/docker), opted into per
  # pod unit via Environment=DOCKER_CONFIG — RETIRED 2026-09-04 ([[registry-machinery-retire]]).
  # Every pod image is store-built and docker-loaded at pod start (ADR-0075), no unit sets
  # DOCKER_CONFIG, and the proof came before the declaration left: the token was revoked on
  # the mirror (2026-09-03 22:28Z), then a converge and the 2026-09-04 press ran green without
  # it. The two dead keys leave app/gitlab/secrets.yaml at the task's close (a YubiKey edit).
  # The registry vhost stays live, unused (Daniel, 2026-09-01); root's ~/.docker was never touched.

  # gitlab-runner — Phase 5.2b CI runner (ADR-0017/0020, the build role retired 2026-09-03 —
  # [[registry-machinery-retire]]): runs the mirror's CI jobs and nothing else — a pure GitOps
  # consumer, never in the deploy path; no image is built or pushed here any more (the two
  # in-house tool images are nix builds, ./ci-images.nix). Pod = gitlab-runner agent + sidecar
  # (peer `gitlab-runner`) + the forwarder. The agent reaches gitlab.manamesh.org over the mesh
  # (scar_gitlab_runner -> scar_gitlab:443) and uses the docker executor: it mounts the host
  # docker socket to spawn job containers (CONTROL PLANE only — jobs never get the socket). See
  # app/gitlab-runner/ + ADR-0017 (amended: no socket *in jobs*; runner control-plane socket accepted).
  # THREE lanes ride this pod since 2026-07-15 (untagged / pipeline / edgewalk) — the README is the lane map.
  sops.secrets."gitlab_runner_nb_setup_key".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_pipeline_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_edgewalk_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_nixci_gate_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;

  # Sidecar NB_SETUP_KEY (the pod's EnvironmentFile via netbird.keyFile).
  sops.templates."gitlab-runner-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."gitlab_runner_nb_setup_key"}";

  # The runner config.toml with all FOUR lanes' glrt- auth tokens injected (replacing
  # the placeholders in the git-tracked app/gitlab-runner/config.toml — build lane +
  # pipeline lane since Phase 8 item 2 / P1 + the edgewalk lane since 2026-07-15 + the
  # nixci-gate lane since 2026-11-14).
  # Rendered to a FIXED path that the pod bind-mounts READ-ONLY over
  # /etc/gitlab-runner/config.toml — the tokens never touch git or the Nix store.
  sops.templates."gitlab-runner-config.toml" = {
    path = "/run/secrets/rendered/gitlab-runner-config.toml";
    content = builtins.replaceStrings
      [ "__RUNNER_TOKEN__" "__PIPELINE_RUNNER_TOKEN__" "__EDGEWALK_RUNNER_TOKEN__" "__NIXCI_GATE_RUNNER_TOKEN__" ]
      [
        config.sops.placeholder."gitlab_runner_token"
        config.sops.placeholder."gitlab_pipeline_runner_token"
        config.sops.placeholder."gitlab_edgewalk_runner_token"
        config.sops.placeholder."gitlab_nixci_gate_runner_token"
      ]
      (builtins.readFile ../../app/gitlab-runner/config.toml);
  };

  manamesh.pods.gitlab-runner = {
    enable = true;
    dir = ../../app/gitlab-runner;
    netbird.keyFile = config.sops.templates."gitlab-runner-nb.env".path;
    images = [
      # Store-loaded, paired with the gitlab pod's image (same major, ≤2 minors behind —
      # ci/gitlab-upgrade-ticket.sh enforces the pair on every MR).
      (import ../../app/gitlab-runner/image.nix { pkgs = imagePkgs; })
      # ci-forward: the CI jobs' door to claude, carried over the mesh under the runner's own
      # identity — the estate's nginx recipe, stream module ([[ci-reach-via-runner]]).
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };
  # Join-ordering on the host-owned CI street (P0.2: every joiner orders after the oneshot) —
  # the sidecar carries the `claude` alias there since 2026-08-30 — and on the nixci-gate lane's
  # own network, where it carries the cache's and GitLab's since 2026-11-14. `wants` for both: a
  # network on the wrong subnet fails its unit by name, which reds this host's row, and the pod
  # still starts — the forwarder then admits nobody to the lane's two doors, so that lane's jobs
  # fail at their clone and the other three lanes keep running.
  systemd.services.manamesh-pod-gitlab-runner = {
    after = [ "docker-network-manamesh-ci.service" "docker-network-manamesh-gate.service" ];
    wants = [ "docker-network-manamesh-ci.service" "docker-network-manamesh-gate.service" ];
  };

  # nextcloud — Phase 6: the FIRST service deployed entirely through the loop, and the first
  # multi-container shared-netns pod (sidecar + postgres + redis + nextcloud-fpm + nginx + cron;
  # app/nextcloud/). DB + code/config/apps on NVMe (/var/lib/nextcloud, tmpfiles above); bulk user
  # data on tank/nextcloud NFS. Mesh identity and app secrets are SEPARATED via the new
  # service-pod.nix `environmentFiles` option (the clean refactor the gitlab note earmarked for
  # Phase 6): netbird.keyFile carries NB_SETUP_KEY; environmentFiles carries the app passwords.
  sops.secrets."nextcloud_nb_setup_key".sopsFile = ../../app/nextcloud/secrets.yaml;
  sops.secrets."nextcloud_postgres_password".sopsFile = ../../app/nextcloud/secrets.yaml;
  sops.secrets."nextcloud_admin_password".sopsFile = ../../app/nextcloud/secrets.yaml;
  sops.secrets."nextcloud_redis_password".sopsFile = ../../app/nextcloud/secrets.yaml;
  # Mailgun SMTP login for nextcloud@mg.manamesh.org — a DEDICATED credential (revocable
  # without touching gitlab's); the gitlab smtp shape, see app/nextcloud/README.md (Mail).
  sops.secrets."nextcloud_smtp_password".sopsFile = ../../app/nextcloud/secrets.yaml;

  sops.templates."nextcloud-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."nextcloud_nb_setup_key"}";
  sops.templates."nextcloud-app.env".content = ''
    POSTGRES_PASSWORD=${config.sops.placeholder."nextcloud_postgres_password"}
    NEXTCLOUD_ADMIN_PASSWORD=${config.sops.placeholder."nextcloud_admin_password"}
    REDIS_PASSWORD=${config.sops.placeholder."nextcloud_redis_password"}
    NEXTCLOUD_SMTP_PASSWORD=${config.sops.placeholder."nextcloud_smtp_password"}
  '';

  manamesh.pods.nextcloud = {
    enable = true;
    dir = ../../app/nextcloud;
    netbird.keyFile = config.sops.templates."nextcloud-nb.env".path;
    environmentFiles = [ config.sops.templates."nextcloud-app.env".path ];
    images = [
      (import ../../app/nextcloud/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/postgres-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/redis-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };
  # No DOCKER_CONFIG: since 2026-09-01 every image this pod runs is store-fed (the app/cron
  # image became app/nextcloud/image.nix — ADR-0075), so the pod pulls nothing from any
  # registry and the deploy-token opt-in left with the registry reference (ADR-0036 addendum).

  # Reload the pod's nginx when the wildcard renews in place (~day 60) or when the 26.05 minica
  # placeholder is replaced by the real lego cert. A root systemd.path watcher fires the reload —
  # the acme renew service runs as the unprivileged `acme` user (no docker-socket access) and
  # reloadServices/postRun can't reach into a container. H2S variant of gitlab-cert-reload: a
  # standalone nginx, so a plain `nginx -s reload` in the pod (vs gitlab's `gitlab-ctl hup nginx`).
  systemd.paths.nextcloud-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.nextcloud-cert-reload = {
    description = "Reload Nextcloud's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec nextcloud-nginx nginx -s reload || true
    '';
  };

  # whisper — Phase 7: the first S2S pod (sidecar + app, NO nginx/DNS/TLS —
  # srv_acc_whisper -> scar_whisper:8000 is the access boundary, WireGuard the
  # encryption). large-v3 fp16 on the R9700 since 2026-09-09, float32 on 8 pinned physical
  # cores as the loud fallback, one job at a time, FIFO queue. Since 2026-08-18 the FIRST STORE-BUILT image
  # (ADR-0075): app/whisper/image.nix is the derivation, `images` below loads it — no
  # registry, no digest pin, no DOCKER_CONFIG.
  sops.secrets."whisper_nb_setup_key".sopsFile = ../../app/whisper/secrets.yaml;
  sops.templates."whisper-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."whisper_nb_setup_key"}";

  manamesh.pods.whisper = {
    enable = true;
    dir = ../../app/whisper;
    netbird.keyFile = config.sops.templates."whisper-nb.env".path;
    images = [ (import ../../app/whisper/image.nix { pkgs = imagePkgs; }) ];
    # The R9700, since 2026-09-09 ([[whisper-card-lane]], ADR-0084): the estate's first GPU
    # consumer, in ADR-0083's lane-2 dialect — the compose names the by-path node + /dev/kfd,
    # this renders the grant's facts (dgpu.nix) into the unit's environment.
    gpu = true;
  };

  # Since P1 the sidecar also joins the host-owned CI network (alias `whisper` for
  # pipeline jobs) — order after the oneshot.
  systemd.services.manamesh-pod-whisper = {
    after = [ "docker-network-manamesh-ci.service" ];
    wants = [ "docker-network-manamesh-ci.service" ];
  };

  # tts — the text-to-speech job portal (ADR-0043): an S2S pod like whisper (sidecar + tts-app +
  # kokoro engine sharing one netns, NO nginx/DNS/TLS — srv_acc_tts -> scar_tts:8000 is the access
  # boundary). BOTH images are store-built as of 2026-08-23 (ADR-0075, lane 2 per ADR-0080 —
  # [[service-shape-migrate-tts]]): the portal is a streamLayeredImage of estate code, the engine a
  # pullImage of remsky's vendor server (which ships only as an image — that is what sets the pod's
  # lane, since one netns cannot hold two runtimes). No registry, no CI lane, no DOCKER_CONFIG.
  # Queue SQLite + ephemeral audio on NVMe (/var/lib/tts, tmpfiles above); permanent audiobooks on the
  # NAS tank/media subtree, bind-mounted rw in compose. Only secret = the NB setup key. Since
  # 2026-09-12 the pod also runs the `higgs` engine on the card and reads the voice registry from
  # /tank/tts/voices (ADR-0085) — that registry IS backed up (job `tts`), this host tree is not.
  sops.secrets."tts_nb_setup_key".sopsFile = ../../app/tts/secrets.yaml;
  sops.templates."tts-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."tts_nb_setup_key"}";

  manamesh.pods.tts = {
    enable = true;
    dir = ../../app/tts;
    netbird.keyFile = config.sops.templates."tts-nb.env".path;
    # Store-loaded, both of them: TTS_APP_IMAGE + KOKORO_IMAGE for compose to interpolate.
    images = [
      (import ../../app/tts/image.nix { pkgs = imagePkgs; })
      (import ../../app/tts/kokoro-image.nix { pkgs = imagePkgs; })
      (import ../../app/tts/engine-image.nix { pkgs = imagePkgs; })
    ];
    # The R9700, since 2026-09-12 ([[tts-card-lane]], ADR-0085): the estate's SECOND GPU consumer,
    # in ADR-0083's lane-2 dialect — the compose's `higgs` service names the by-path node +
    # /dev/kfd, this renders the grant's facts (dgpu.nix) into the unit's environment. Two
    # consumers on one card is measured, not assumed: 9.3 GiB beside whisper's 4.8 on a 31.9 GiB
    # card, 0.893x against 0.884x with the card to itself (ADR-0085's Measurements).
    gpu = true;
  };

  # dnd-worker — Phase 7's drop-folder watcher pod, retired at Phase 8 P3.4 and fully
  # tidied at P5 (ADR-0027): the recording pipeline supersedes it. THE POD IS GONE; the
  # IMAGE is very much alive as the pipeline's tool — since 2026-09-03 a nix build
  # (app/dnd-worker/image.nix, [[ci-tool-images-nix]]) that ./ci-images.nix docker-loads
  # onto this daemon as `dnd-worker:ci` at every converge, consumed by
  # ci/recording-{pipeline,transcribe,meetings}.yml with `pull_policy: never`. Do not read
  # "retired" as "unused" — app/dnd-worker is load-bearing, it just runs in CI, not here.
  #
  # ⚠ CORRECTED 2026-08-29: this block used to say the mesh identity was "deliberate
  # future netbird surgery". That surgery ALREADY HAPPENED — the setup key and the peer
  # were retired together on 2026-06-12 (netbird/setup-keys.tf, ADR-0027), and
  # srv_acc_whisper was re-taken by obsidianai on 2026-06-13 (netbird/groups.tf). Verified
  # against the live mesh: no peer, no DNS. The comment had been describing done work as
  # pending for two and a half months.
  #
  # The pod's last artifact, app/dnd-worker/compose.yaml, was deleted 2026-08-29 — it
  # described a pod with no unit, nothing read it, and it was the estate's last literal
  # netbird sidecar pin ([[netbird-sidecar-drv]]). The spent setup key still sits in
  # app/dnd-worker/secrets.yaml as history. /var/lib/dnd-worker (Phase-7 gate artifacts,
  # untouched since 2026-06-11) is unmanaged — delete by hand when sentiment runs out.
  manamesh.ciImages = [
    (import ../../app/dnd-worker/image.nix { pkgs = imagePkgs; })
    # quartz — the published sites' publish image ([[quartz-v5-pilot]], 2026-10-02): Quartz at a
    # pinned rev with its node_modules baked in, loaded as `quartz:ci` for the publish jobs of
    # ci/recording-{publish,pipeline,meetings}.yml.
    (import ../../app/quartz/image.nix { pkgs = imagePkgs; })
    # forge-gate — the gate's job image ([[edgewalk-nix-volume-seed]], 2026-10-30): estate-lib's recipe,
    # nixci's gate lanes run the same one, built here from this repo's nixpkgs and loaded as
    # `forge-gate:nix` for edgewalk's jobs. It keeps nothing under /nix, so it can move under the
    # lane's volume.
    (import "${estate-lib}/gate-image.nix" { pkgs = imagePkgs; })
    # forge-gate:nixci-gate — the same recipe for the runner's nixci-gate lane, handed the estate
    # cache's address as that lane's jobs reach it, under its own tag so that edgewalk's image above
    # keeps naming no cache (app/gitlab-runner/gate-image.nix, ADR-0102 decision 2).
    (import ../../app/gitlab-runner/gate-image.nix { pkgs = imagePkgs; inherit estate-lib; })
  ];

  # craig — Craig v3, the Discord voice recorder, on upstream's own image (one image, six
  # containers) + the universal exporter archiving every recording onto /tank/recordings
  # (Nextcloud external storage; pipelines consume the share). H2S pod: nginx
  # terminates the wildcard at craig.manamesh.org (acc_craig -> scar_craig:443 is
  # the entire mesh surface). app/craig/README.md carries the contracts. The bot's own
  # health check asks it whether every shard is connected to Discord, and a bot that is
  # not turns hosts_msa2 red as `craig-bot-unhealthy` ([[craig-bot-row]]).
  # The dropped dashboard's three keys — client_id, client_secret and jwt_secret — left
  # secrets.yaml with the switchover to v3.
  sops.secrets."craig_nb_setup_key".sopsFile = ../../app/craig/secrets.yaml;
  sops.secrets."craig_discord_bot_token".sopsFile = ../../app/craig/secrets.yaml;
  sops.secrets."craig_discord_app_id".sopsFile = ../../app/craig/secrets.yaml;
  sops.secrets."craig_postgres_password".sopsFile = ../../app/craig/secrets.yaml;
  sops.templates."craig-pod.env".content = ''
    NB_SETUP_KEY=${config.sops.placeholder."craig_nb_setup_key"}
    BOT_TOKEN=${config.sops.placeholder."craig_discord_bot_token"}
    BOT_APPLICATION_ID=${config.sops.placeholder."craig_discord_app_id"}
    POSTGRES_PASSWORD=${config.sops.placeholder."craig_postgres_password"}
  '';

  manamesh.pods.craig = {
    enable = true;
    dir = ../../app/craig;
    netbird.keyFile = config.sops.templates."craig-pod.env".path;
    images = [
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/postgres-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/redis-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../app/craig/image.nix { pkgs = imagePkgs; })
      (import ../../app/craig/exporter/image.nix { pkgs = imagePkgs; })
    ];
  };

  # claude — Phase 8 item 2: Claude-as-a-service — is a LANE-1 CONTAINER since 2026-08-30
  # (app/claude/container.nix, imported by configuration.nix): no pod, no registry pull, no
  # npm pin, no docker street. Its consumers are sidecar-less CI JOBS reaching it THROUGH
  # THEIR RUNNER's forwarder over the mesh (srv_acc_claude -> scar_claude:8200,
  # [[ci-reach-via-runner]]), and Gatus (/health.selftest). The 1-year
  # CLAUDE_CODE_OAUTH_TOKEN reaches the CONTAINER by sops-inside-the-container
  # (app/claude/secrets-container.yaml, the shape vaultwarden's container built first). The HOST-side copy of that
  # token (app/claude/secrets.yaml) retired 2026-08-30 with obsidianai's migration — nothing on
  # msa2 renders it any more ([[service-shape-migrate-claude]], [[service-shape-migrate-obsidianai]]).

  # obsidianai — the agentic Matrix->Claude-Code vault assistant (ADR-0030) — is a LANE-1
  # CONTAINER since 2026-08-30 (app/obsidianai/container.nix, imported by configuration.nix):
  # no pod, no registry pull, no npm pin. Its EIGHT secrets — its own four, the OAuth token it
  # shares with claude, and mailmesh's Google trio — decrypt INSIDE the container
  # (app/obsidianai/secrets-container.yaml); the pod-era host template, its five declarations,
  # the setup key and app/obsidianai/secrets.yaml all retired with the pod. Gatus keeps probing
  # :8100 on the same peer (srv_acc_monitor_obsidianai_tcp). The tmpfiles line above still
  # pre-owns /var/lib/obsidianai (bound as /data, uid 1000 both sides).

  # claude-usage — the Claude subscription-usage meter — is a LANE-1 CONTAINER since
  # 2026-08-26 (app/claude-usage/container.nix, imported by configuration.nix): no pod, no
  # sops secret (the one-off setup key is spent; the identity was seeded from the pod's
  # nb-state volume), no registry pull. Its host-side state is the tmpfiles line above
  # (/var/lib/claude-usage) — [[service-shape-migrate-claude-usage]].

  # exit — the Mullvad exit node (ADR-0037) — is a LANE-1 CONTAINER since 2026-08-30
  # (app/exit/container.nix, imported by configuration.nix): no pod, no registry pull, no
  # Dockerfile. The ROUTING PEER's identity was seeded from the pod's nb-state volume (the
  # default routes in netbird/routes.tf bind to it by name and never re-bound); its ONE secret,
  # the Mullvad WireGuard private key, decrypts INSIDE the container
  # (app/exit/secrets-container.yaml). The setup key, the two host-side declarations, the two
  # templates, the DOCKER_CONFIG line and app/exit/secrets.yaml retired with the pod. Gatus keeps
  # pinging the same peer (srv_acc_monitor_exit_icmp); a dead Mullvad tunnel now reds hosts_msa2
  # through the container's own watchdog — [[service-shape-migrate-exit]].

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.craig-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.craig-cert-reload = {
    description = "Reload craig's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec craig-nginx nginx -s reload || true
    '';
  };

  # dndlog + vault — Phase 8 item 2, P4: the two static sites. They serve
  # /var/lib/sites/<site> RO; the pipeline lane writes the content, so deploys here
  # are definition-only — publishing never restarts anything. Disjoint audiences by
  # design: acc_dndlog (players, as onboarded) vs acc_vault (Daniel ONLY).
  # BOTH are lane-1 services now (ADR-0080): nspawn containers, not pods —
  # app/dndlog/container.nix and app/vault/container.nix, imported from
  # configuration.nix, each with its cert-reload path-unit and its shared-NAT member.
  # Their spent one-off setup keys + sops templates died with the pods (identity
  # carried over in both cases). Nothing about either service lives in this file.

  # livekit — Phase 8 (ADR-0028): the estate A/V SFU (every Foundry world's avclient
  # module; later Element/Synapse). Signal = nginx wss :443 -> 127.0.0.1:7880; media =
  # DIRECT to the sidecar mesh IP (udp 7882 mux + tcp 7881 fallback) — the pod's
  # config-render one-shot injects the wt0 IP as rtc.node_ip at every start, no
  # STUN/TURN (mesh-only by construction). Stateless: backup-exempt by declaration
  # (app/livekit/README.md §10). Server image = store-loaded pullImage recipe
  # (app/livekit/image.nix, ADR-0075); never pipeline-built — no DOCKER_CONFIG.
  sops.secrets."livekit_nb_setup_key".sopsFile = ../../app/livekit/secrets.yaml;
  sops.secrets."livekit_api_key".sopsFile = ../../app/livekit/secrets.yaml;
  sops.secrets."livekit_api_secret".sopsFile = ../../app/livekit/secrets.yaml;
  sops.templates."livekit-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."livekit_nb_setup_key"}";
  # The SFU's key list (LIVEKIT_KEYS, NEWLINE-separated "key: secret" pairs — verified
  # against the v1.13.1 flag parser) is COMPOSED in app/livekit/compose.yaml from the
  # single-line vars below, because systemd's EnvironmentFile cannot carry a multi-line
  # value. Two consumers since ADR-0029 (the ADR-0028 reserved hook, revocable per
  # consumer): the Foundry/worlds pair (app/livekit/secrets.yaml) + the matrix pod's
  # lk-jwt pair (app/matrix/secrets.yaml — the SAME pair its lk-jwt-service signs with).
  sops.templates."livekit-app.env".content = ''
    LIVEKIT_API_KEY=${config.sops.placeholder."livekit_api_key"}
    LIVEKIT_API_SECRET=${config.sops.placeholder."livekit_api_secret"}
    MATRIX_LIVEKIT_KEY=${config.sops.placeholder."matrix_livekit_api_key"}
    MATRIX_LIVEKIT_SECRET=${config.sops.placeholder."matrix_livekit_api_secret"}
  '';

  manamesh.pods.livekit = {
    enable = true;
    dir = ../../app/livekit;
    netbird.keyFile = config.sops.templates."livekit-nb.env".path;
    environmentFiles = [ config.sops.templates."livekit-app.env".path ];
    images = [
      (import ../../app/livekit/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/busybox-image.nix { pkgs = imagePkgs; })
    ];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.livekit-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.livekit-cert-reload = {
    description = "Reload livekit's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec livekit-nginx nginx -s reload || true
    '';
  };

  # foundryvtt — Phase 8 (ADR-0028) + ON-DEMAND since ADR-0052: TWO worlds, ONE folder,
  # and since the single-vhost cutover (ADR-0052 amendment, 2026-07-23) ONE mesh identity:
  # both instance pods share the persistent peer `foundryvtt` (nb-state in one shared
  # docker volume) and one vhost foundryvtt.manamesh.org — sound precisely because
  # `exclusiveInstances` guarantees at most one world RUNNING (whichever is up owns the
  # peer; the other is a cold tree). Per instance still: own unit, compose project, NVMe
  # data dir (worlds are LevelDB — ADR-0014 beats ADR-0016's old worlds->NAS line; both
  # amended). foundry is a GAME — manual-start (autoStart=false), BOTH worlds enabled as
  # dashboard tiles, gated on `manamesh.games.enable`. ONE license enforced at RUNTIME:
  # games-control 409s a start while the sibling runs + the ExecCondition backstop.
  # THE WORLD FLIP = two clicks on games.manamesh.org — same URL either way
  # (app/foundryvtt/runbook-foundry-livekit.md; a PR disabling an instance stays the break-glass
  # path). The sops foundry.com creds are rendered into the pod env so felddy
  # AUTO-DOWNLOADS the pinned version on a bump (no manual cache seeding — ADR-0028
  # amended 2026-06-19); downloads still cache to /var/lib/foundry/<inst>/container_cache
  # so steady-state boots don't re-fetch.
  sops.secrets."foundryvtt_nb_setup_key".sopsFile = ../../app/foundryvtt/secrets.yaml;
  sops.secrets."foundryvtt_license_key".sopsFile = ../../app/foundryvtt/secrets.yaml;
  sops.secrets."foundryvtt_admin_key".sopsFile = ../../app/foundryvtt/secrets.yaml;
  # foundry.com account creds — felddy fetches the pinned distribution with these
  # (ADR-0028 amended), so no pre-seeded zip is needed. Empty ⇒ the pod refuses to
  # start (compose's `${FOUNDRY_USERNAME:?}` guard) — the fail-safe.
  sops.secrets."foundryvtt_username".sopsFile = ../../app/foundryvtt/secrets.yaml;
  sops.secrets."foundryvtt_password".sopsFile = ../../app/foundryvtt/secrets.yaml;

  # ONE identity key for BOTH instances (the shared nb-state volume holds the enrolled
  # peer; the one-off key is spent at first enrollment and inert after).
  sops.templates."foundryvtt-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."foundryvtt_nb_setup_key"}";
  # Shared across instances (pod-level environmentFiles): the ONE license + admin
  # key + the foundry.com account creds. The creds let felddy fetch the pinned
  # distribution on a version bump (ADR-0028 amended) — compose forwards them into
  # the container; downloads cache so steady-state boots don't re-fetch.
  sops.templates."foundryvtt-shared.env".content = ''
    FOUNDRY_LICENSE_KEY=${config.sops.placeholder."foundryvtt_license_key"}
    FOUNDRY_ADMIN_KEY=${config.sops.placeholder."foundryvtt_admin_key"}
    FOUNDRY_USERNAME=${config.sops.placeholder."foundryvtt_username"}
    FOUNDRY_PASSWORD=${config.sops.placeholder."foundryvtt_password"}
  '';

  manamesh.pods.foundryvtt = {
    enable = config.manamesh.games.enable; # a game (ADR-0052): off-mode reclaims it too
    autoStart = false; # the ADR-0045 runtime tier: exists, but only games-control starts it
    exclusiveInstances = true; # ONE license = at most ONE world RUNNING (ADR-0052 backstop)
    dir = ../../app/foundryvtt;
    environmentFiles = [ config.sops.templates."foundryvtt-shared.env".path ];
    instances.pirates = {
      enable = true; # a dashboard tile (ADR-0052) — enabled = offered, not running
      netbird.keyFile = config.sops.templates."foundryvtt-nb.env".path; # SHARED identity
      environment.INSTANCE = "pirates";
      # auto-launch: a start ends with the world LIVE, not at the setup screen
      # (one-time /license EULA re-accept gates a fresh-restore's first boot).
      environment.FOUNDRY_WORLD = "pirate-campaign";
    };
    instances.avernus = {
      enable = true; # the second tile — games-control + ExecCondition keep it exclusive
      netbird.keyFile = config.sops.templates."foundryvtt-nb.env".path; # SHARED identity
      environment.INSTANCE = "avernus";
      environment.FOUNDRY_WORLD = "descent-into-avernus";
    };
    images = [
      (import ../../app/foundryvtt/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # Smoke-start (ADR-0052): autoStart=false means activation never proves a changed
  # Foundry compose still starts — a broken world would surface at click time on session
  # day. This RemainAfterExit oneshot is bounced by the switch whenever a merge touches
  # app/foundryvtt (restartTriggers on the dir's store hash — the same trigger idiom as
  # the pod units), starting the DESIGNATED world so the deploy window sees it come up;
  # the reaper collects it within ~1h (setup-counts-as-idle guarantees collection even if
  # auto-launch regresses). Also fires at boot — rare (ADR-0021), equally reaper-collected.
  systemd.services.foundryvtt-smoke-start = lib.mkIf config.manamesh.games.enable {
    description = "Start the pirates world after a Foundry-touching deploy (ADR-0052)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" ];
    restartTriggers = [ "${../../app/foundryvtt}" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
      ExecStart = "${pkgs.systemd}/bin/systemctl start --no-block manamesh-pod-foundryvtt-pirates.service";
    };
  };

  # H2S cert-reload on wildcard renewal, one watcher PER INSTANCE — `|| true`
  # makes the disabled world's watcher a no-op (its container doesn't exist).
  systemd.paths.foundryvtt-avernus-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.foundryvtt-avernus-cert-reload = {
    description = "Reload foundryvtt-avernus' nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec foundryvtt-avernus-nginx nginx -s reload || true
    '';
  };
  systemd.paths.foundryvtt-pirates-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.foundryvtt-pirates-cert-reload = {
    description = "Reload foundryvtt-pirates' nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec foundryvtt-pirates-nginx nginx -s reload || true
    '';
  };

  # matrix — Phase 8 (ADR-0029): the friends-only Synapse homeserver + lk-jwt-service
  # (the MatrixRTC auth bridge) + the mautrix-whatsapp appservice (ADR-0048, a
  # local synapse API — federation stays off) behind one nginx (app/matrix/).
  # H2S: acc_matrix -> :443
  # is the ENTIRE inbound surface — federation is off inside the homeserver, not merely
  # unexposed. The pod is also a mesh CLIENT of the SFU (srv_acc_livekit -> :443,
  # lk-jwt's room-service calls); the matrix-scoped LIVEKIT_KEYS pair below is what the
  # SFU's key list gains in the wiring PR (ADR-0028's reserved hook). Secrets flow
  # sops -> EnvironmentFiles -> the pod's config-render one-shot (synapse cannot read
  # env vars); the SIGNING KEY lives in sops, so homeserver-identity DR is a secrets
  # restore, never a file rescue. Upstream images, NOT pipeline-built — no DOCKER_CONFIG;
  # LANE 2 since 2026-09-01 (ADR-0080, [[service-shape-migrate-matrix]]): all three
  # service images are store-loaded pullImage recipes (app/matrix/*-image.nix), so the
  # pins live in recipes, not here and not in compose.
  sops.secrets."matrix_nb_setup_key".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_postgres_password".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_signing_key".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_registration_shared_secret".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_macaroon_secret_key".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_form_secret".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_smtp_password".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_livekit_api_key".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_livekit_api_secret".sopsFile = ../../app/matrix/secrets.yaml;
  # ADR-0048 (WhatsApp bridge in this pod): the mautrix appservice token pair +
  # the double-puppet registration pair — all self-minted hex, consumed by the
  # config-render one-shot.
  sops.secrets."matrix_whatsapp_as_token".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_whatsapp_hs_token".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_doublepuppet_as_token".sopsFile = ../../app/matrix/secrets.yaml;
  sops.secrets."matrix_doublepuppet_hs_token".sopsFile = ../../app/matrix/secrets.yaml;

  sops.templates."matrix-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."matrix_nb_setup_key"}";
  # The signing key is one line WITH SPACES ("ed25519 a_xxxx <base64>") — quoted so
  # systemd's EnvironmentFile carries it verbatim into compose (the LIVEKIT_KEYS idiom).
  sops.templates."matrix-app.env".content = ''
    POSTGRES_PASSWORD=${config.sops.placeholder."matrix_postgres_password"}
    MATRIX_SIGNING_KEY="${config.sops.placeholder."matrix_signing_key"}"
    MATRIX_REGISTRATION_SHARED_SECRET=${config.sops.placeholder."matrix_registration_shared_secret"}
    MATRIX_MACAROON_SECRET_KEY=${config.sops.placeholder."matrix_macaroon_secret_key"}
    MATRIX_FORM_SECRET=${config.sops.placeholder."matrix_form_secret"}
    MATRIX_SMTP_PASSWORD=${config.sops.placeholder."matrix_smtp_password"}
    MATRIX_LIVEKIT_KEY=${config.sops.placeholder."matrix_livekit_api_key"}
    MATRIX_LIVEKIT_SECRET=${config.sops.placeholder."matrix_livekit_api_secret"}
    MATRIX_WHATSAPP_AS_TOKEN=${config.sops.placeholder."matrix_whatsapp_as_token"}
    MATRIX_WHATSAPP_HS_TOKEN=${config.sops.placeholder."matrix_whatsapp_hs_token"}
    MATRIX_DOUBLEPUPPET_AS_TOKEN=${config.sops.placeholder."matrix_doublepuppet_as_token"}
    MATRIX_DOUBLEPUPPET_HS_TOKEN=${config.sops.placeholder."matrix_doublepuppet_hs_token"}
  '';

  manamesh.pods.matrix = {
    enable = true;
    dir = ../../app/matrix;
    netbird.keyFile = config.sops.templates."matrix-nb.env".path;
    environmentFiles = [ config.sops.templates."matrix-app.env".path ];
    images = [
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/postgres-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/busybox-image.nix { pkgs = imagePkgs; })
      (import ../../app/matrix/synapse-image.nix { pkgs = imagePkgs; })
      (import ../../app/matrix/whatsapp-image.nix { pkgs = imagePkgs; })
      (import ../../app/matrix/lk-jwt-image.nix { pkgs = imagePkgs; })
    ];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.matrix-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.matrix-cert-reload = {
    description = "Reload matrix's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec matrix-nginx nginx -s reload || true
    '';
  };

  # ntfy — the pager (app/ntfy/, ADR-0033), mesh-only. H2S pod (sidecar + app + nginx) on the image ntfy's
  # maker publishes — lane 2 again since 2026-11-23, after a lane-1 container from 2026-08-31
  # ([[ntfy-docker]], ADR-0080's 2026-11-14 amendment): a NixOS release no longer moves it. The
  # container's peer, tree, uid, settings and front door came over unchanged (app/ntfy/compose.yaml's
  # header). SQLite, so no db container and no db secret, and no setup key either: the identity is
  # carried (below). Images store-loaded (ADR-0075): ntfy from app/ntfy/image.nix, plus the shared
  # nginx/sidecar recipes. Its tree is backed up nightly (modules/backup-jobs.nix; backups.nix stops and
  # starts this pod), and the press keeps it up through its window (`stopPods.keepUp`, configuration.nix).
  manamesh.pods.ntfy = {
    enable = true;
    dir = ../../app/ntfy;
    # No key file: the sidecar runs on the identity carried from the container, never a new enrolment.
    netbird.keyFile = null;
    images = [
      (import ../../app/ntfy/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # The container's NetBird identity into the pod's state volume, before the pod's first start — the
  # reverse of the 2026-08-31 seed: `ntfy-identity-carry`, and the placeholder setup key on the pod's unit
  # (modules/identity-carry.nix). The pod era's own volume, a June copy of the same key in an older form,
  # was deleted before the move at Daniel's go, so the carry finds none and takes the container's live one.
  # It goes, with the container's tree, in its leftovers' session ([[docker-lane-migration]] #7).
  manamesh.identityCarry.ntfy = { };

  # Reload ntfy's nginx when the wildcard renews in place — the nextcloud-cert-reload pattern.
  systemd.paths.ntfy-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.ntfy-cert-reload = {
    description = "Reload ntfy's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec ntfy-nginx nginx -s reload || true
    '';
  };

  # vaultwarden — the password vault (app/vaultwarden/, ADR-0035), mesh-only, Daniel's devices only. H2S pod
  # (sidecar + app + nginx) on the image Vaultwarden's maker publishes — lane 2 again since 2026-11-25, after a
  # lane-1 container from 2026-08-29 ([[vaultwarden-docker]], ADR-0080's 2026-11-14 amendment, ADR-0035's of
  # that date): a NixOS release no longer moves it. The container's peer, tree, uid, settings and front door
  # came over unchanged (app/vaultwarden/compose.yaml's header). SQLite, so no db container and no db secret,
  # and no setup key either: the identity is carried (below). Images store-loaded (ADR-0075): vaultwarden from
  # app/vaultwarden/image.nix, plus the shared nginx/sidecar recipes. Its tree is backed up nightly
  # (modules/backup-jobs.nix; backups.nix stops and starts this pod).
  #
  # Its one secret, the Mailgun password, comes from the pod-era app/vaultwarden/secrets.yaml, which msa2 opens
  # with its own key, as an env file compose interpolates (ADR-0080's lane-2 rule; never a bind of a path sops
  # manages). In the container it was decrypted inside by a key of the container's own and never existed on
  # msa2; the move gives that up, as every pod's secret is rendered on its host. The file's other key,
  # vaultwarden_nb_setup_key, is a one-off key used by the first pod's enrolment in June, read by nothing.
  sops.secrets."vaultwarden_smtp_password".sopsFile = ../../app/vaultwarden/secrets.yaml;
  sops.templates."vaultwarden-app.env".content =
    "SMTP_PASSWORD=${config.sops.placeholder."vaultwarden_smtp_password"}";

  manamesh.pods.vaultwarden = {
    enable = true;
    dir = ../../app/vaultwarden;
    # No key file: the sidecar runs on the identity carried from the container, never a new enrolment.
    netbird.keyFile = null;
    environmentFiles = [ config.sops.templates."vaultwarden-app.env".path ];
    images = [
      (import ../../app/vaultwarden/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # The container's NetBird identity into the pod's state volume, before the pod's first start — the reverse
  # of the 2026-08-29 seed: `vaultwarden-identity-carry`, and the placeholder setup key on the pod's unit
  # (modules/identity-carry.nix). The pod era's own volume went on 2026-08-29 (Daniel's call that day), so the
  # carry finds none and takes the container's live config.json. It goes, with the container's tree, in its
  # leftovers' session ([[docker-lane-migration]] #7).
  manamesh.identityCarry.vaultwarden = { };

  # Reload vaultwarden's nginx when the wildcard renews in place — the nextcloud-cert-reload pattern.
  systemd.paths.vaultwarden-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.vaultwarden-cert-reload = {
    description = "Reload vaultwarden's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec vaultwarden-nginx nginx -s reload || true
    '';
  };


  # jellyfin — the media server (app/jellyfin/, ADR-0040), mesh-only. H2S pod (sidecar + app + nginx) on
  # the image Jellyfin's makers publish — lane 2 again since 2026-11-22, after a lane-1 container from
  # 2026-08-31 ([[jellyfin-docker]], ADR-0080's 2026-11-14 amendment): a NixOS release no longer moves
  # it. 12 since 2026-11-22, a hand move of its recipe behind a backup ([[jellyfin-12]]); the press
  # moves it inside 12, and a major is a hand move again (app/jellyfin/README.md). The container's
  # peer, tree, paths, uid and device came over unchanged (app/jellyfin/compose.yaml's header). SQLite,
  # so no db container and no db secret, and no setup key either: the identity is carried (below).
  # Images store-loaded (ADR-0075): jellyfin from app/jellyfin/image.nix, plus the shared nginx/sidecar
  # recipes. Config backed up nightly (modules/backup-jobs.nix; backups.nix stops and starts this pod).
  manamesh.pods.jellyfin = {
    enable = true;
    dir = ../../app/jellyfin;
    # No key file: the sidecar runs on the identity carried from the container, never a new enrolment.
    netbird.keyFile = null;
    # The iGPU's kernel name for compose's second device entry, written by the unit's start step
    # below. `-`: absent until that step has run once since boot; systemd reads the file again for
    # ExecStart, after the step (measured on msa2 2026-11-22), and compose refuses to start without it.
    environmentFiles = [ "-/run/jellyfin-pod/render-node.env" ];
    images = [
      (import ../../app/jellyfin/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  systemd.services.manamesh-pod-jellyfin = {
    # The library is the tank's, so the pod is tied to the mount as the container was (its /media
    # bind generated the same edge): starting the pod mounts the tank, and a deliberate tank.mount
    # stop (nas maintenance) stops the pod with it, which nothing restarts — start it again after the
    # maintenance (`services_jellyfin` reds until then). hosts/msa2/storage.nix is tuned for this.
    unitConfig.RequiresMountsFor = "/tank/media";
    # Before every start, two things:
    #   * the iGPU's kernel name, resolved from its by-path link — probe order (renderD129 while the
    #     R9700 is up, renderD128 without it), so it is read here and never written in compose, which
    #     maps the node in under it as well as under its by-path name (compose.yaml says why). A link
    #     that resolves to nothing, or to no render node, stops the start here;
    #   * the transcode config, DECLARED (ADR-0040): installed, so a dashboard edit lasts until the
    #     next restart. Jellyfin writes the file back at start with its defaults filled in, so a copy
    #     of the file it replaces would be a new identical copy at every start; none is kept (Daniel,
    #     2026-11-22: "lets skip it"). The uid is the tree's, 1200 (tmpfiles above).
    preStart = ''
      node=$(readlink -e /dev/dri/by-path/pci-0000:01:00.0-render) \
        || { echo "jellyfin: the iGPU's by-path link (pci-0000:01:00.0) resolves to nothing" >&2; exit 1; }
      case "$node" in
        /dev/dri/renderD[0-9]*) ;;
        *) echo "jellyfin: the iGPU's by-path link resolves to $node, not a render node" >&2; exit 1 ;;
      esac
      mkdir -p /run/jellyfin-pod
      printf 'JELLYFIN_RENDER_NODE=%s\n' "$node" > /run/jellyfin-pod/render-node.env
      echo "jellyfin: the iGPU is $node"
      install -o 1200 -g 1200 -m 0600 ${../../app/jellyfin/config/encoding.xml} \
        /var/lib/jellyfin/config/config/encoding.xml
    '';
  };

  # The container's NetBird identity into the pod's state volume, before the pod's first start — the
  # reverse of the 2026-08-31 seed: `jellyfin-identity-carry`, and the placeholder setup key on the pod's
  # unit (modules/identity-carry.nix). The carry runs before every start of the pod and does nothing once
  # the volume holds an identity, as it has since 2026-11-22. It goes, with the container's tree, in
  # [[jellyfin-container-retire]].
  manamesh.identityCarry.jellyfin = { };

  # Reload jellyfin's nginx when the wildcard renews in place — the nextcloud-cert-reload pattern.
  systemd.paths.jellyfin-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.jellyfin-cert-reload = {
    description = "Reload jellyfin's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec jellyfin-nginx nginx -s reload || true
    '';
  };

  # ytqueue — the YouTube download-job portal (app/ytqueue/, ADR-0042), mesh-only. H2S pod (the jellyfin/
  # ntfy shape: sidecar + app + nginx) PLUS a 4th internal container, the bgutil POT provider. SQLite
  # backend, so NO db container + NO db secret — the ONLY secret is the NB setup key. Config on msa2 NVMe at
  # /var/lib/ytqueue/config (tmpfiles above, 33:33 — the app runs as 33:33); the download tree is the NAS
  # tank/media subtree, bind-mounted rw (app/ytqueue/compose.yaml), gid-33 group-uniform with the rest of the
  # library. Inbound from Daniel's and Robin's devices (acc_ytqueue -> :443). yt-dlp refreshes itself at runtime (YTP_YTDLP_AUTO_UPDATE,
  # kept by decision at the lane-2 migration); the images are pinned. Backup-EXEMPT
  # (tank/media mirror-protected, /config re-creatable — app/ytqueue/README.md). Images store-loaded (ADR-0075,
  # lane 2 per ADR-0080): ytptube + bgutil from app/ytqueue/image.nix — ONE file for the pair, because the
  # provider must major-match the bundled bgutil plugin — plus the shared nginx/sidecar recipes; not
  # pipeline-built, so no DOCKER_CONFIG.
  sops.secrets."ytqueue_nb_setup_key".sopsFile = ../../app/ytqueue/secrets.yaml;
  sops.templates."ytqueue-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."ytqueue_nb_setup_key"}";

  manamesh.pods.ytqueue = {
    enable = true;
    dir = ../../app/ytqueue;
    netbird.keyFile = config.sops.templates."ytqueue-nb.env".path;
    images =
      let ytq = import ../../app/ytqueue/image.nix { pkgs = imagePkgs; };
      in [
        # The major-match pair, one recipe file (see its header for the bump procedure).
        ytq.ytptube
        ytq.bgutil
        (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      ];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.ytqueue-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.ytqueue-cert-reload = {
    description = "Reload ytqueue's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec ytqueue-nginx nginx -s reload || true
    '';
  };

  # 🪦 ytqueue-jellyfin-rescan (the service + its 5-minute timer) was REMOVED here by ADR-0064.
  # It answered "did anything change?" by walking all of /tank/media over NFS every 5 minutes,
  # forever — 288 full tree walks a day to catch a handful of real events, and structurally blind to
  # DELETIONS (a `find -newer` only ever sees things get newer). The doorbell replaces it: Nextcloud
  # and YTPTube each ring app/kestra-flows/media-rescan-hook.yaml when they actually change the tree,
  # and a daily 07:20 Berlin backstop re-reconciles for everything that rings nothing (direct host
  # writes: tts audiobooks, hand-dropped files). Same media analogue as the edgewalk poll ADR-0047
  # killed. The Jellyfin key below STAYS: the retention prune still pokes /Library/Refresh directly.
  #
  # The Jellyfin API key for the prune's poke (a sops secret, revocable in Jellyfin's dashboard).
  # The Kestra rescan flow deliberately uses its OWN key (sops media_jellyfin_api_key), so either can
  # be revoked without breaking the other.
  sops.secrets."jellyfin_refresh_api_key".sopsFile = ../../secrets/hosts/msa2-jellyfin-refresh.yaml;

  # ytqueue retention prune (ADR-0042 follow-up): daily, defensively-scoped eviction of aged downloads from the
  # NAS media tree. `transientTargets` is the prune's SAFETY ALLOWLIST — only these named subfolders under
  # /tank/media are ever touched; Youtube is the registry's one target since the Movies row was dropped
  # (Daniel, 2026-11-25), and ytqueue-automove moves a video YTPTube wrote to the root into it
  # (hosts/msa2/ytqueue-automove.nix; checks.ytqueue-automove-tests holds the two on one folder). msa2 mounts /tank via NFS with
  # no_root_squash and this runs as root, so every path is hardcoded, -d-guarded, and never the /tank/media
  # parent (-mindepth 1). Prune is by CTIME not mtime: yt-dlp's default --mtime can backdate a single-stream
  # file's mtime to the video's UPLOAD date (the format string has non-merged fallbacks), which would evict a
  # freshly-downloaded old video immediately; ctime is always when the file landed = true "keep N days after
  # download". The download-archive (dedups re-submits) lives on /config (NVMe), OUTSIDE the target, so a prune
  # never triggers a re-download. On an eviction, poke Jellyfin directly — the prune KNOWS it deleted something,
  # so it says so immediately rather than waiting on the doorbell's daily backstop (ADR-0064) — reusing the same
  # sops key + srv_acc_jellyfin grant.
  systemd.services.ytqueue-prune =
    let
      transientTargets = [ { dir = "Youtube"; days = 60; } ];
      pruneOne = t: ''
        target="/tank/media/${t.dir}"
        if [ ! -d "$target" ]; then
          echo "ytqueue-prune: $target missing - skipping" >&2
        else
          evicted=$(find "$target" -mindepth 1 -type f -ctime +${toString t.days} -print -delete || true)
          find "$target" -mindepth 1 -type d -empty -delete || true
          if [ -n "$evicted" ]; then
            echo "ytqueue-prune: evicted from ${t.dir} (>${toString t.days}d since download):"
            echo "$evicted"
            pruned=1
          fi
        fi
      '';
    in
    {
      description = "Evict aged ytqueue downloads from /tank/media (per-target retention)";
      unitConfig.RequiresMountsFor = "/tank/media";
      serviceConfig.Type = "oneshot";
      path = [ pkgs.findutils pkgs.curl pkgs.coreutils ];
      script = ''
        pruned=
        ${builtins.concatStringsSep "\n" (map pruneOne transientTargets)}
        if [ -n "$pruned" ]; then
          key=$(cat ${config.sops.secrets."jellyfin_refresh_api_key".path})
          if curl -fsS -m 20 -X POST "https://jellyfin.manamesh.org/Library/Refresh" \
               -H "Authorization: MediaBrowser Token=$key" >/dev/null; then
            echo "ytqueue-prune: poked Jellyfin to drop evicted items"
          else
            echo "ytqueue-prune: Jellyfin poke failed - evicted items clear on the next rescan/scan" >&2
          fi
        else
          echo "ytqueue-prune: nothing aged out"
        fi
      '';
    };

  systemd.timers.ytqueue-prune = {
    description = "Daily ytqueue retention prune";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "daily";
      Persistent = true;
      RandomizedDelaySec = "15m";
    };
  };

  # manyfold — the 3D-model library for Daniel and Robin (app/manyfold/, ADR-0086), mesh-only. H2S pod
  # (sidecar + manyfold-solo + nginx). SQLite and its own Redis live inside the app container, so NO db
  # container and NO db password. /config on msa2 NVMe at /var/lib/manyfold/config (tmpfiles above, 33:33 —
  # the image drops to PUID/PGID 33); the models on the NAS tank/manyfold and tank/manyfold-fdm, one per
  # library, bind-mounted rw. Single-user: acc_manyfold (Daniel's four devices + Robin's three) -> :443 is
  # the whole gate. Two secrets, split the nextcloud way: the mesh key on netbird.keyFile, and
  # SECRET_KEY_BASE — which signs the session cookies and the links handed to slicers, so changing it
  # signs everyone out — on environmentFiles. Backed up with both datasets as one pair
  # (modules/backup-jobs.nix). Images store-loaded (ADR-0075; lane 2 per
  # ADR-0080): manyfold-solo from app/manyfold/image.nix, plus the shared nginx/sidecar recipes.
  sops.secrets."manyfold_nb_setup_key".sopsFile = ../../app/manyfold/secrets.yaml;
  sops.secrets."manyfold_secret_key_base".sopsFile = ../../app/manyfold/secrets.yaml;
  sops.templates."manyfold-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."manyfold_nb_setup_key"}";
  sops.templates."manyfold-app.env".content =
    "SECRET_KEY_BASE=${config.sops.placeholder."manyfold_secret_key_base"}";

  manamesh.pods.manyfold = {
    enable = true;
    dir = ../../app/manyfold;
    netbird.keyFile = config.sops.templates."manyfold-nb.env".path;
    environmentFiles = [ config.sops.templates."manyfold-app.env".path ];
    images = [
      (import ../../app/manyfold/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.manyfold-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.manyfold-cert-reload = {
    description = "Reload manyfold's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec manyfold-nginx nginx -s reload || true
    '';
  };

  # imagegen — ComfyUI on the R9700, for Daniel alone (app/imagegen/, ADR-0088), mesh-only. H2S pod
  # (sidecar + nginx + the engine container) and the estate's THIRD card consumer — the first used by
  # a person, so it holds the card for a SESSION and the two job consumers wait it out. The engine
  # image is AMD's ROCm PyTorch image verbatim, MOVED BY HAND (image.nix says why, with the rig's
  # measurement); what the estate adds rides in as read-only binds: the supervisor from the pod's
  # own folder, and two store paths rendered below — ComfyUI's source at its pinned commit and the
  # tree of 66 wheels pip's own resolver chose inside that image. The engine container has NO
  # network; nginx reaches the supervisor through a unix socket (/var/lib/imagegen/run). Weights on
  # tank/models read-only, behind an NVMe folder that is searched first and is empty (ADR-0083 §6 as
  # amended 2026-10-13); ComfyUI's writable world on NVMe, the pictures on tank/imagegen (tmpfiles
  # above, hosts/nas/tank.nix). ComfyUI has no login: acc_imagegen (Daniel's four devices) -> :443 is
  # the whole gate. One secret, the mesh key. Backed up: base/user and the tank's library/ and input/
  # (modules/backup-jobs.nix); weights, caches and work/ are exempt (app/imagegen/README.md).
  sops.secrets."imagegen_nb_setup_key".sopsFile = ../../app/imagegen/secrets.yaml;
  sops.templates."imagegen-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."imagegen_nb_setup_key"}";
  # NOT the pod's: Daniel's keys for the hand-run model downloader (app/imagegen/README.md, "Getting
  # a model onto the box") — Civitai's, and Hugging Face's for a GATED repo. No container of the pod
  # mounts either, and the engine has no network to use them on; fetch.sh reads them as root and
  # hands them to the downloader on stdin, one `<host> <key>` line each, each key to its own host.
  sops.secrets."civitai_token".sopsFile = ../../secrets/hosts/msa2-civitai.yaml;
  sops.secrets."hf_token".sopsFile = ../../secrets/hosts/msa2-hf.yaml;

  manamesh.pods.imagegen = {
    enable = true;
    dir = ../../app/imagegen;
    netbird.keyFile = config.sops.templates."imagegen-nb.env".path;
    images = [
      (import ../../app/imagegen/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
    # The R9700, since 2026-09-17 ([[imagegen-pod]], ADR-0088): ADR-0083's lane-2 dialect — the
    # compose's `engine` service names the by-path node + /dev/kfd and binds the card queue, this
    # renders the grant's facts (dgpu.nix) into the unit's environment.
    gpu = true;
  };

  # What the compose interpolates beyond the grant: the two store paths the engine binds read-only
  # — as PATHS IN THE UNIT, so a moved pin changes the unit and compose recreates the container (a
  # fixed host path would stay stale in a running one; the page rule's lesson) — and the session's
  # three numbers from dgpu.nix's one declaration. Only this unit gets them: rendering them into
  # every granted pod would restart whisper and tts for numbers they never read.
  systemd.services.manamesh-pod-imagegen.environment =
    let session = config.manamesh.gpu.dgpu.session; in {
      IMAGEGEN_COMFYUI_SRC = "${import ../../app/imagegen/comfyui.nix { pkgs = imagePkgs; }}";
      IMAGEGEN_PYDEPS = "${import ../../app/imagegen/pydeps.nix { pkgs = imagePkgs; }}";
      IMAGEGEN_IDLE_MIN = toString session.idleMinutes;
      IMAGEGEN_TAB_GRACE_S = toString session.tabGraceSeconds;
      IMAGEGEN_MAX_HOURS = toString session.maxHours;
    };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.imagegen-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.imagegen-cert-reload = {
    description = "Reload imagegen's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec imagegen-nginx nginx -s reload || true
    '';
  };

  # authentik — the estate's sign-in service (app/authentik/, ADR-0090), mesh-only. H2S pod with TWO DOORS:
  # nginx serves auth.manamesh.org on :443 for people (acc_authentik) and auth-admin.manamesh.org on :8443
  # for the administrator, from the admin stations alone (acc_authentik_admin). Sidecar + PostgreSQL + the
  # `server` and `worker` seats of ONE image + nginx; PostgreSQL and Authentik's listeners on loopback.
  # NO GITLAB SERVER EVER JOINS (Daniel, 2026-09-27; app/authentik/README.md says why, the gate enforces
  # the mesh half). State on msa2 NVMe at /var/lib/authentik (tmpfiles above), backed up nightly as one
  # source with the pod stopped (modules/backup-jobs.nix) — it holds the signing keys, so the backup is as
  # sensitive as the service. Brands, flows and users are blueprints, applied by authentik-declarations
  # (./authentik-declarations.nix), never by restarting this pod. Secrets split the nextcloud way: the
  # mesh key on netbird.keyFile; the database password, the secret key (signs every session — changing it
  # signs everyone out), the bootstrap hash and the Mailgun login on environmentFiles. The bootstrap hash is
  # of a random password nobody keeps: it only closes the setup page at the first start, and the check makes
  # akadmin's password unusable. The Mailgun login is authentik@mg.manamesh.org's own — a DEDICATED
  # credential, revocable without touching any other service's mail (the nextcloud smtp shape; it sends the
  # reset links, app/authentik/README.md). Images store-loaded (ADR-0075; lane 2 per ADR-0080).
  sops.secrets."authentik_nb_setup_key".sopsFile = ../../app/authentik/secrets.yaml;
  sops.secrets."authentik_db_password".sopsFile = ../../app/authentik/secrets.yaml;
  sops.secrets."authentik_secret_key".sopsFile = ../../app/authentik/secrets.yaml;
  sops.secrets."authentik_bootstrap_password_hash".sopsFile = ../../app/authentik/secrets.yaml;
  sops.secrets."authentik_smtp_password".sopsFile = ../../app/authentik/secrets.yaml;
  sops.templates."authentik-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."authentik_nb_setup_key"}";
  sops.templates."authentik-app.env".content = ''
    AUTHENTIK_DB_PASSWORD=${config.sops.placeholder."authentik_db_password"}
    AUTHENTIK_SECRET_KEY=${config.sops.placeholder."authentik_secret_key"}
    AUTHENTIK_BOOTSTRAP_PASSWORD_HASH=${config.sops.placeholder."authentik_bootstrap_password_hash"}
    AUTHENTIK_SMTP_PASSWORD=${config.sops.placeholder."authentik_smtp_password"}
  '';

  manamesh.pods.authentik = {
    enable = true;
    dir = ../../app/authentik;
    netbird.keyFile = config.sops.templates."authentik-nb.env".path;
    environmentFiles = [ config.sops.templates."authentik-app.env".path ];
    images = [
      (import ../../app/authentik/image.nix { pkgs = imagePkgs; })
      (import ../../modules/postgres-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern (both doors share one nginx).
  systemd.paths.authentik-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.authentik-cert-reload = {
    description = "Reload authentik's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec authentik-nginx nginx -s reload || true
    '';
  };

  # silverbullet — Markdown pages written together (app/silverbullet/, ADR-0091), mesh-only. H2S pod
  # (sidecar + setup + silverbullet + nginx); SilverBullet on loopback, nginx the one way in. Data on msa2
  # NVMe at /var/lib/silverbullet (tmpfiles above, 1700:1700), backed up nightly with the pod stopped
  # (modules/backup-jobs.nix). Its own login guards it: the local administrator `admin`, made by the pod's
  # setup seat at the first start from the password here — for recovery and scripted checks, never handed
  # out; people sign in through Authentik, their accounts declared in silverbullet-users.nix
  # ([[silverbullet-sso]]). Changing the password here changes nothing once the account exists (setup runs
  # only on an empty folder). Secrets split the nextcloud way: the mesh key on netbird.keyFile, the admin
  # password and the OIDC client secret on environmentFiles. Images store-loaded
  # (ADR-0075; lane 2 per ADR-0080).
  sops.secrets."silverbullet_nb_setup_key".sopsFile = ../../app/silverbullet/secrets.yaml;
  sops.secrets."silverbullet_admin_password".sopsFile = ../../app/silverbullet/secrets.yaml;
  # SilverBullet's OIDC client secret at Authentik ([[silverbullet-sso]]) — its own file, created without a
  # decrypt (.sops.yaml, the separate-file precedent). Two readers: authentik-declarations hands it to the
  # provider's blueprint (app/authentik/blueprints/60-silverbullet.yaml), and SilverBullet signs its token
  # requests with it (the setup seat writes it into authentication.json at every start). A rotation re-runs
  # the declarations and restarts the pod, so both ends move together.
  sops.secrets."silverbullet_oidc_client_secret" = {
    sopsFile = ../../app/silverbullet/secrets-oidc.yaml;
    restartUnits = [ "authentik-declarations.service" "manamesh-pod-silverbullet.service" ];
  };
  # SilverBullet's GitLab token ([[silverbullet-gitlab-route]], ADR-0091 decision 9) — the one credential of
  # the `silverbullet` account (hosts/msa2/gitlab-users.nix), which pushes the twins. Its own file, created
  # without a decrypt like the OIDC secret's. One reader: the pod's server seat, through the env file
  # below. The file sits in the pod's folder, so a new value restarts the pod by itself
  # (modules/service-pod.nix).
  sops.secrets."silverbullet_gitlab_token".sopsFile = ../../app/silverbullet/secrets-gitlab.yaml;
  sops.templates."silverbullet-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."silverbullet_nb_setup_key"}";
  sops.templates."silverbullet-app.env".content = ''
    SILVERBULLET_ADMIN_PASSWORD=${config.sops.placeholder."silverbullet_admin_password"}
    SILVERBULLET_OIDC_CLIENT_SECRET=${config.sops.placeholder."silverbullet_oidc_client_secret"}
    SILVERBULLET_GITLAB_TOKEN=${config.sops.placeholder."silverbullet_gitlab_token"}
  '';

  manamesh.pods.silverbullet = {
    enable = true;
    dir = ../../app/silverbullet;
    netbird.keyFile = config.sops.templates."silverbullet-nb.env".path;
    environmentFiles = [ config.sops.templates."silverbullet-app.env".path ];
    images = [
      (import ../../app/silverbullet/image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # git-lfs for the pod ([[silverbullet-git-lfs]], ADR-0091 amended 2026-10-04): one static file the
  # setup and server seats bind read-only — as a PATH IN THE UNIT, imagegen's shape above, so a moved
  # package set changes the unit and compose recreates the seats (a fixed host path would stay stale
  # in a running one). Why a file and not a layer on the vendor's image: app/silverbullet/git-lfs.nix.
  systemd.services.manamesh-pod-silverbullet.environment.SILVERBULLET_GIT_LFS =
    "${import ../../app/silverbullet/git-lfs.nix { pkgs = imagePkgs; }}/bin/git-lfs";

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.silverbullet-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.silverbullet-cert-reload = {
    description = "Reload silverbullet's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec silverbullet-nginx nginx -s reload || true
    '';
  };

  # silverbullet-sync — keeps a vault repo and its SilverBullet twin equal (app/silverbullet-sync/,
  # ADR-0092). An egress pod: the sidecar and one worker seat, nothing listening and no nginx. State
  # on msa2 NVMe at /var/lib/silverbullet-sync (tmpfiles above, 1800:1800), deliberately not backed
  # up. Two secrets, one file: the mesh setup key, and the token of the worker's GitLab account
  # (hosts/msa2/gitlab-users.nix declares the account; the token is a DB-side object, recorded in
  # app/gitlab/README.md).
  sops.secrets."silverbullet_sync_nb_setup_key".sopsFile = ../../app/silverbullet-sync/secrets.yaml;
  sops.secrets."silverbullet_sync_gitlab_token".sopsFile = ../../app/silverbullet-sync/secrets.yaml;
  sops.templates."silverbullet-sync-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."silverbullet_sync_nb_setup_key"}";
  sops.templates."silverbullet-sync-app.env".content =
    "SILVERBULLET_SYNC_GITLAB_TOKEN=${config.sops.placeholder."silverbullet_sync_gitlab_token"}";

  manamesh.pods.silverbullet-sync = {
    enable = true;
    dir = ../../app/silverbullet-sync;
    netbird.keyFile = config.sops.templates."silverbullet-sync-nb.env".path;
    environmentFiles = [ config.sops.templates."silverbullet-sync-app.env".path ];
    images = [ (import ../../app/silverbullet-sync/image.nix { pkgs = imagePkgs; }) ];
  };

  # The worker's settings ([[silverbullet-sync]]): the render of app/silverbullet-sync/config.nix, one
  # JSON file the worker seat binds read-only — as a PATH IN THE UNIT, silverbullet's git-lfs shape
  # above, so a changed list of vaults changes the unit and compose recreates the seat.
  # checks.silverbullet-sync reads THIS value back through the worker's own loader.
  systemd.services.manamesh-pod-silverbullet-sync.environment.SILVERBULLET_SYNC_CONFIG =
    "${(import ../../app/silverbullet-sync/app.nix { pkgs = imagePkgs; }).configFile}";

  # The worker's fence ([[sync-worker-seat-off-the-internet]]): the script the pod's `fence` seat
  # runs before the worker starts, rendered by app/silverbullet-sync/fence.nix with this box's
  # mesh address space (./silverbullet-sync-fence.nix) — the same shape, a path in the unit, so
  # changed rules recreate the seat. The reporter reads the same rendering back as data.
  systemd.services.manamesh-pod-silverbullet-sync.environment.SILVERBULLET_SYNC_FENCE =
    "${(import ./silverbullet-sync-fence.nix { inherit config; pkgs = imagePkgs; }).script}";

  # The obsidianai agent box's two doors (ADR-0095 §4; [[obsidianai-way-out-declared]]): squid, the
  # box's one way to the public web, and the gateway that holds the subscription token. The first
  # pods with NO sidecar (modules/service-pod.nix `sidecar = false`): no mesh identity, no published
  # port, only msa2's own host reaches them. What surrounds them on the host — their addresses, the
  # router's list squid refuses, the gateway's token copy, each run's credentials, the logs and the
  # check — is ./obsidianai-doors.nix. Stateless but for 30 days of logs: no backup.
  manamesh.pods.obsidianai-squid = {
    enable = true;
    dir = ../../app/obsidianai-squid;
    sidecar = false;
    images = [ (import ../../app/obsidianai-squid/image.nix { pkgs = imagePkgs; }) ];
  };
  manamesh.pods.obsidianai-gateway = {
    enable = true;
    dir = ../../app/obsidianai-gateway;
    sidecar = false;
    images = [ (import ../../app/obsidianai-gateway/image.nix { pkgs = imagePkgs; }) ];
  };

  # kestra — workflow orchestration (app/kestra/, ADR-0041), replacing the unused n8n. H2S pod (the
  # nextcloud/n8n shape: sidecar + postgres + app + nginx). DB + Kestra internal storage on NVMe
  # (/var/lib/kestra, tmpfiles above); nothing on the NAS. Daniel-only inbound (acc_kestra -> :443). The
  # DB password, the basicAuth password (camelCase + MANDATORY in OSS 1.x) and the encryption key are
  # interpolated into KESTRA_CONFIGURATION by docker-compose from kestra-app.env (the ${...} mechanism,
  # NOT Kestra's buggy KESTRA_SERVER_* override — app/kestra/compose.yaml). Flows live in app/kestra-flows/
  # (a SEPARATE store path) and are pushed into the running server by manamesh-kestra-flows below. Script
  # tasks run in the rootless-podman EXEC SANDBOX as the dedicated unprivileged uid 1100 (kestra-exec
  # below), NOT the worker JVM (cycle 2b, ADR-0041). State is DISPOSABLE (ADR-0041) — NO backup. Upstream
  # images (digest-pinned, manual bumps — ADR-0073), not pipeline-built, so no DOCKER_CONFIG.
  sops.secrets."kestra_nb_setup_key".sopsFile = ../../app/kestra/secrets.yaml;
  sops.secrets."kestra_postgres_password".sopsFile = ../../app/kestra/secrets.yaml;
  sops.secrets."kestra_basic_auth_password".sopsFile = ../../app/kestra/secrets.yaml;
  sops.secrets."kestra_encryption_secret_key".sopsFile = ../../app/kestra/secrets.yaml;
  # @kestra Matrix bot access token (base64), minted out-of-band via the Synapse admin API (ADR-0041 PR-B,
  # the obsidianai pattern). Surfaced to FLOWS as the Kestra secret SECRET_MATRIX_TOKEN (kestra-app.env
  # below + a compose `environment:` passthrough), NOT into KESTRA_CONFIGURATION — a flow posts to Matrix
  # with io.kestra.plugin.core.http.Request + `Authorization: Bearer {{ secret('MATRIX_TOKEN') }}`.
  sops.secrets."kestra_matrix_access_token".sopsFile = ../../app/kestra/secrets.yaml;
  # taskmesh (ADR-0044): the task-sync flow's tokens — Todoist + ClickUp (the SaaS spokes), the
  # taskmesh-bot GitLab token (write_repository on taskmesh/tasks, the hub repo), and a base64 COPY
  # of the Gatus push token (the services_taskmesh heartbeat; the raw original stays in
  # secrets/gatus-push.yaml for the host reporters). They live in their OWN sops file (created
  # encrypt-only — no YubiKey; removed wholesale on offboarding) but render into the KESTRA pod env
  # below: flows read {{ secret('TASKMESH_*') }} (the SECRET_* base64 convention, the
  # kestra_matrix_access_token pattern). The GitLab token is consumed by WORKER-side git tasks only;
  # the SaaS tokens pass into the exec-sandbox task env per-flow (ADR-0044's privilege split).
  sops.secrets."taskmesh_todoist_token".sopsFile = ../../app/taskmesh/secrets.yaml;
  sops.secrets."taskmesh_clickup_token".sopsFile = ../../app/taskmesh/secrets.yaml;
  sops.secrets."taskmesh_gitlab_token".sopsFile = ../../app/taskmesh/secrets.yaml;
  sops.secrets."taskmesh_gatus_push_token".sopsFile = ../../app/taskmesh/secrets.yaml;
  # games (ADR-0045 cycle 3): a base64 COPY of the games-control token for the reaper flow
  # ({{ secret('GAMES_CONTROL_TOKEN') }} — the SECRET_* base64 convention, the gatus-push-copy
  # precedent); the raw original in the same app/games/secrets.yaml keeps serving the daemon
  # (games-control.nix). The dashboard container decrypts ITS OWN copy inside
  # (app/games/secrets-container.yaml) — the token is encrypted twice for good; rotate both.
  sops.secrets."games_control_token_b64".sopsFile = ../../app/games/secrets.yaml;
  # mailmesh (ADR-0046): the gmail-sort flow's Google OAuth credential — client id+secret
  # and the gmail.modify refresh token (all base64; own sops file, created encrypt-only — no
  # YubiKey). Rendered into the kestra pod env below as SECRET_MAILMESH_* and read by the flow as
  # {{ secret('MAILMESH_…') }}, which passes them ONLY into the exec-sandbox task env (networkMode
  # bridge, public egress — the ADR-0044 privilege split; the worker JVM never uses them).
  # Cycle 3 wired the remaining two: the gmail.readonly DIGEST token went to obsidianai (the
  # email_digest handler refetches the briefing ids read-only — never the modify token) — since
  # 2026-08-30 it lives ONLY in obsidianai's container envelope (app/obsidianai/secrets-
  # container.yaml, decrypted inside the container), so it has no host-side declaration any
  # more; the client id+secret below are ALSO in that envelope (kestra + obsidianai, encrypted
  # twice for good). The mailmesh-bot GitLab PAT goes to kestra (the daily tier commits the
  # ids-only job file to campaigns/obsidianbuddy via the commits API).
  sops.secrets."mailmesh_google_client_id".sopsFile = ../../app/mailmesh/secrets.yaml;
  sops.secrets."mailmesh_google_client_secret".sopsFile = ../../app/mailmesh/secrets.yaml;
  sops.secrets."mailmesh_sort_refresh_token".sopsFile = ../../app/mailmesh/secrets.yaml;
  sops.secrets."mailmesh_obsidianbuddy_token".sopsFile = ../../app/mailmesh/secrets.yaml;
  # calendar.READONLY (briefing source #2, the calendar-agenda flow — same Google client).
  sops.secrets."mailmesh_calendar_refresh_token".sopsFile = ../../app/mailmesh/secrets.yaml;
  # edgewalk CI artifact archive (ADR-0047): a project-scoped read_api token on edgewalk/edgewalk
  # (base64; own sops file, created encrypt-only — no YubiKey). Rendered into the kestra pod env below
  # as SECRET_EDGEWALK_GITLAB_TOKEN and read by the edgewalk-artifacts flow's WORKER-side http tasks as
  # {{ secret('EDGEWALK_GITLAB_TOKEN') }} — never the exec sandbox (the mesh is worker-only).
  sops.secrets."edgewalk_gitlab_token".sopsFile = ../../app/edgewalk-ci/secrets.yaml;
  # edgewalk archive WEBHOOK key (ADR-0047): the shared secret in the Kestra webhook-trigger URL path
  # (base64, 32 chars; same sops file, generated encrypt-only — no YubiKey). TWO consumers, one value:
  # the kestra pod reads it as {{ secret('EDGEWALK_WEBHOOK_KEY') }} to declare the trigger, and the
  # gitlab-users reconciler builds the project hook's URL from it (gitlab-hooks.env below). It is a
  # URL-path secret, so it must never reach a flow's LOG or a git-tracked .nix file.
  sops.secrets."edgewalk_webhook_key".sopsFile = ../../app/edgewalk-ci/secrets.yaml;
  # media-rescan (ADR-0064; sops app/media-rescan/secrets.yaml, both base64, created encrypt-only —
  # no YubiKey). A DEDICATED Jellyfin API key named "media-rescan" (revocable in Jellyfin's dashboard
  # without touching the prune's separate jellyfin_refresh_api_key), plus the doorbell's webhook key.
  # The webhook key has TWO consumers and ONE value: the kestra pod declares the trigger with it, and
  # nextcloud-webhooks.nix builds the registered hook URL from it (nextcloud-hooks.env below) — so the
  # ends cannot drift. It is a URL-PATH secret: never let it reach a flow log or a git-tracked file.
  sops.secrets."media_jellyfin_api_key".sopsFile = ../../app/media-rescan/secrets.yaml;
  sops.secrets."media_webhook_key".sopsFile = ../../app/media-rescan/secrets.yaml;
  # The update train's kestra credentials (forge Reporter token, forge pipeline
  # trigger, pair-lane trigger, train-merge Maintainer PAT, doorbell key pair)
  # were unwired here 2026-08-18 when the train retired (ADR-0073,
  # docs/tasks/retire-renovate-and-train.md), the server-side tokens were
  # revoked/deleted 2026-08-22, and the last three dead sops VALUES
  # (kestra_train_forge_{token,trigger,merge}) were removed from
  # app/kestra/secrets.yaml on 2026-08-23 in the attended session that closed
  # [[update-one-press]] — that file now holds exactly the five keys this host
  # declares. Nothing here is left of the train. One measured fact worth keeping: a
  # Maintainer project token reads that project's CI/CD variables in PLAINTEXT
  # (2026-08-09) — architecture/manamesh deliberately carries only
  # IMAGE_IDENT_TOKEN (a Developer-level note-writer; ci/forge-gate.yml's header
  # weighs it). Never park a stronger credential there.
  # (The gitlab-canary pair — kestra_gitlab_canary_{trigger,read} in
  # app/kestra/secrets-canary.yaml — sat here 2026-08-13 → 2026-09-03 and left with the
  # build-and-push probe it summoned, [[registry-machinery-retire]].)

  sops.templates."kestra-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."kestra_nb_setup_key"}";
  sops.templates."kestra-app.env".content = ''
    KESTRA_DB_PASSWORD=${config.sops.placeholder."kestra_postgres_password"}
    KESTRA_BASIC_AUTH_PASSWORD=${config.sops.placeholder."kestra_basic_auth_password"}
    KESTRA_ENCRYPTION_SECRETKEY=${config.sops.placeholder."kestra_encryption_secret_key"}
    SECRET_MATRIX_TOKEN=${config.sops.placeholder."kestra_matrix_access_token"}
    SECRET_TASKMESH_TODOIST_TOKEN=${config.sops.placeholder."taskmesh_todoist_token"}
    SECRET_TASKMESH_CLICKUP_TOKEN=${config.sops.placeholder."taskmesh_clickup_token"}
    SECRET_TASKMESH_GITLAB_TOKEN=${config.sops.placeholder."taskmesh_gitlab_token"}
    SECRET_TASKMESH_GATUS_PUSH_TOKEN=${config.sops.placeholder."taskmesh_gatus_push_token"}
    SECRET_GAMES_CONTROL_TOKEN=${config.sops.placeholder."games_control_token_b64"}
    SECRET_MAILMESH_GOOGLE_CLIENT_ID=${config.sops.placeholder."mailmesh_google_client_id"}
    SECRET_MAILMESH_GOOGLE_CLIENT_SECRET=${config.sops.placeholder."mailmesh_google_client_secret"}
    SECRET_MAILMESH_SORT_REFRESH_TOKEN=${config.sops.placeholder."mailmesh_sort_refresh_token"}
    SECRET_MAILMESH_OBSIDIANBUDDY_TOKEN=${config.sops.placeholder."mailmesh_obsidianbuddy_token"}
    SECRET_MAILMESH_CALENDAR_REFRESH_TOKEN=${config.sops.placeholder."mailmesh_calendar_refresh_token"}
    SECRET_EDGEWALK_GITLAB_TOKEN=${config.sops.placeholder."edgewalk_gitlab_token"}
    SECRET_EDGEWALK_WEBHOOK_KEY=${config.sops.placeholder."edgewalk_webhook_key"}
    SECRET_MEDIA_JELLYFIN_API_KEY=${config.sops.placeholder."media_jellyfin_api_key"}
    SECRET_MEDIA_WEBHOOK_KEY=${config.sops.placeholder."media_webhook_key"}
  '';

  # The SAME webhook key, for the OTHER end: the gitlab-users reconciler (gitlab-users.nix) asserts the
  # edgewalk project hook, whose URL embeds it. Rendered base64 exactly as Kestra's SECRET_* transport
  # convention stores it — the unit base64 -d's it when composing the URL, so the two ends can never
  # drift apart (one sops value, no second copy to rotate).
  sops.templates."gitlab-hooks.env".content =
    "EDGEWALK_WEBHOOK_KEY_B64=${config.sops.placeholder."edgewalk_webhook_key"}";

  # The media-rescan doorbell's OTHER end (ADR-0064), the gitlab-hooks.env shape: nextcloud-webhooks.nix
  # asserts the webhook_listeners rows, whose uri embeds this key, and needs the NC admin password to
  # reach the OCS API. Rendered base64 exactly as Kestra's SECRET_* convention stores it — the unit
  # base64 -d's it when composing the URL, so one sops value feeds both ends with nothing to re-rotate.
  # ⭐ No restartUnits (the gitlab-hooks.env precedent): a key rotation re-renders this file but does
  # NOT re-run the reconciler, so rotation means `systemctl start nextcloud-webhooks` by hand. That is
  # written down in app/media-rescan/README.md rather than paid for on every unrelated switch.
  sops.templates."nextcloud-hooks.env".content = ''
    MEDIA_WEBHOOK_KEY_B64=${config.sops.placeholder."media_webhook_key"}
    NC_ADMIN_PASSWORD=${config.sops.placeholder."nextcloud_admin_password"}
  '';

  manamesh.pods.kestra = {
    enable = true;
    dir = ../../app/kestra;
    netbird.keyFile = config.sops.templates."kestra-nb.env".path;
    environmentFiles = [ config.sops.templates."kestra-app.env".path ];
    images = [
      (import ../../app/kestra/image.nix { pkgs = imagePkgs; })
      (import ../../app/kestra/exec-image.nix { pkgs = imagePkgs; })
      (import ../../modules/nginx-alpine-image.nix { pkgs = imagePkgs; })
      (import ../../modules/postgres-alpine-image.nix { pkgs = imagePkgs; })
    ];
  };

  # The exec sandbox's dedicated identity (cycle 2b): a system user that owns NOTHING else on msa2, so a
  # Kestra script-task container breakout maps to uid 1100 — never to root or to uid 1000, which owns
  # other services' 0700 creds (the retired `reaper` login's number). The uid/gid is PINNED (baked into the tmpfiles
  # above, app/kestra/compose.yaml `user:`, and the injected app/kestra/config/exec/{passwd,group,
  # subuid,subgid}) and RESERVED here so nothing else claims 1100. The subordinate range is where the
  # in-container rootless podman maps task uids (host 300000-365535 — own nothing; clear of the ranges
  # NixOS hands this box's normal users from 100000 up, the retired reaper's 100000-165535 first).
  # isSystemUser => no home, nologin (this identity never logs in; it only owns + runs).
  users.groups.kestra-exec.gid = 1100;
  users.users.kestra-exec = {
    isSystemUser = true;
    uid = 1100;
    group = "kestra-exec";
    description = "Kestra rootless-podman exec sandbox (ADR-0041 cycle 2b)";
    subUidRanges = [{ startUid = 300000; count = 65536; }];
    subGidRanges = [{ startGid = 300000; count = 65536; }];
  };

  # H2S cert-reload on wildcard renewal — the nextcloud-cert-reload pattern.
  systemd.paths.kestra-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.kestra-cert-reload = {
    description = "Reload kestra's nginx on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec kestra-nginx nginx -s reload || true
    '';
  };

  # Kestra GitOps flow-sync (ADR-0041): upsert app/kestra-flows/ into the `manamesh` namespace on every
  # switch, over the pod loopback, via a throwaway pinned Kestra CLI container joined to the pod netns.
  # Flows live in a SEPARATE store path (kestraFlows) so editing one re-runs ONLY this oneshot (its
  # restartTrigger) — never a pod down/up. `--delete` makes git the source of truth (the UI is
  # read-only/dev). It waits for the API to answer (the mesh-pod-startup-race lesson) and is deliberately
  # OUTSIDE the deploy health gate: it exits 0 even on failure, so a sync hiccup can never quarantine a
  # good generation.
  systemd.services.manamesh-kestra-flows =
    let
      kestraFlows = ../../app/kestra-flows;
      # The CLI ref is DERIVED from the pod's own engine recipe — the same import the pod's
      # `images` list loads — so the server↔CLI pairing cannot skew, by construction
      # ([[service-shape-migrate-kestra]], 2026-09-01; it was comment-only once and missed
      # exactly once: the v1.3.29 server bump left this CLI at v1.3.28, found 2026-08-02).
      # The ref is the LOCAL store-loaded name:tag, not a registry ref: docker cannot pull
      # it, and does not need to — this unit wants/after the pod, whose ExecStartPre loads
      # the image before anything here runs.
      kestraImageDrv = import ../../app/kestra/image.nix { pkgs = imagePkgs; };
      kestraImage = "${kestraImageDrv.imageName}:${kestraImageDrv.imageTag}";
    in
    {
      description = "Sync app/kestra-flows -> Kestra `manamesh` namespace (GitOps push)";
      after = [ "manamesh-pod-kestra.service" ];
      wants = [ "manamesh-pod-kestra.service" ];
      wantedBy = [ "multi-user.target" ];
      restartTriggers = [ kestraFlows ];
      path = [ pkgs.docker ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        # the basicAuth password (KESTRA_BASIC_AUTH_PASSWORD) — the same sops EnvironmentFile the pod uses.
        EnvironmentFile = config.sops.templates."kestra-app.env".path;
      };
      script = ''
        set -u
        # Wait until Kestra's API answers on the pod loopback (kestra-app ships curl; reuse it).
        for i in $(seq 1 40); do
          if ${pkgs.docker}/bin/docker exec kestra-app curl -fsS http://127.0.0.1:8081/health >/dev/null 2>&1; then
            break
          fi
          sleep 3
        done
        # Throwaway CLI joined to the pod netns; mounts the flows store path read-only; prunes drift.
        # ⭐ --delete is NOT optional and NOT the default: this unit ran without it from ADR-0041
        # until 2026-08-02, while the comment above claimed prune-by-default. Proof it never
        # pruned — #746 deleted app/kestra-flows/exec-smoke.yaml, the sync reported "17 flow(s)
        # successfully updated", and exec-smoke stayed live at its June revision. It was inert
        # (no triggers), so the gap cost nothing this time; a deleted SCHEDULED flow would have
        # kept firing forever with nothing in git to explain it. Deletion is scoped to flows
        # missing from /flows in THIS namespace, so a UI-authored flow is fair game by design —
        # that IS the read-only-UI contract. (The CLI warns this command is deprecated for
        # `kestractl nsfile upload`; that migration is its own change, and nsfile has its own
        # delete semantics — do not conflate the two.)
        ${pkgs.docker}/bin/docker run --rm \
          --network container:kestra-sidecar \
          -v ${kestraFlows}:/flows:ro \
          ${kestraImage} \
          flow namespace update manamesh /flows \
            --delete \
            --server http://127.0.0.1:8080 \
            --user "daniel@manamesh.org:$KESTRA_BASIC_AUTH_PASSWORD" \
          || echo "manamesh-kestra-flows: sync failed (non-fatal; see journal)"
      '';
    };

  # edgewalk-ci retention (ADR-0047): the Kestra edgewalk-artifacts flow archives each GitLab pipeline's
  # builds into /var/lib/edgewalk-ci/<Pipeline …>/ (surfaced to Nextcloud as the "Edgewalk CI" external
  # storage). GitLab keeps only each ref's LATEST + a 4-week expiry; this is the durable 180-day tail.
  # Prune whole pipeline folders older than 180 days by mtime — each folder is written once at archive
  # time and never touched again, so mtime == archive time. Runs as root; -mindepth/-maxdepth 1 + -type d
  # means only DIRECT child folders are ever removed, never the base. Each run, when it finishes, rings
  # nextcloud-ring-edgewalk-ci (hosts/msa2/nextcloud-ring.nix, ADR-0094), which tells Nextcloud about the
  # folders that went — a desktop client never lists a folder on its own to find out.
  systemd.services.edgewalk-ci-retention = {
    description = "Prune Edgewalk CI build-archive folders older than 180 days";
    serviceConfig.Type = "oneshot";
    path = [ pkgs.findutils pkgs.coreutils ];
    script = ''
      base=/var/lib/edgewalk-ci
      [ -d "$base" ] || exit 0
      # Group-write hygiene (2026-07-20). gid 33 is this tree's access contract — Kestra writes via
      # compose group_add, Nextcloud reads as uid 33 — but Kestra's umask 0022 strips g+w from every
      # folder it creates, so access silently starts depending on the OWNER instead. That broke the
      # archive when the v1.3.28 bump moved Kestra from uid 1001 to 1000 (AccessDeniedException on
      # every upload into a pre-existing folder). The tmpfiles default ACL above fixes folders created
      # from now on; it CANNOT fix the older ones, because systemd refuses to descend from a 33-owned
      # base into 1001-owned children ("unsafe path transition"). This walker already runs as root, so
      # it is the one place that can. Idempotent — a no-op once every folder carries the bit, and
      # deliberately mode-only: we never chase the container's uid.
      fixed=$(find "$base" -mindepth 1 -maxdepth 1 -type d ! -perm -g+w -print -exec chmod g+w {} + || true)
      if [ -n "$fixed" ]; then
        echo "edgewalk-ci-retention: restored group write on:"
        echo "$fixed"
      fi
      pruned=$(find "$base" -mindepth 1 -maxdepth 1 -type d -mtime +180 -print -exec rm -rf {} + || true)
      if [ -n "$pruned" ]; then
        echo "edgewalk-ci-retention: removed (>180d):"
        echo "$pruned"
      else
        echo "edgewalk-ci-retention: nothing aged out"
      fi
    '';
  };

  systemd.timers.edgewalk-ci-retention = {
    description = "Daily Edgewalk CI archive retention prune (>180d)";
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = "daily";
      Persistent = true;
      RandomizedDelaySec = "15m";
    };
  };

  # status — status.manamesh.org, the health dashboard's doorman (ADR-0033, Increment 4) — is a
  # LANE-1 CONTAINER since 2026-08-30 (app/status/container.nix, imported by configuration.nix):
  # no pod, no image, no state, no secret. nginx inside the container terminates the wildcard
  # and passes everything through to Gatus on the Pi exactly as the pod's did; the identity was
  # seeded from the pod's nb-state volume (same peer, same IP — srv_acc_gatus_tcp and the hub's
  # frame never noticed). The setup key, its template and app/status/secrets.yaml retired with
  # the pod; the cert-reload path unit moved into container.nix (`systemctl -M status reload
  # nginx` in place of `docker exec`). No Gatus row for the page, by decision — a failed inner
  # unit reds hosts_msa2 through the lane-1 sweep — [[service-shape-migrate-status]].

  # ---- games platform (ADR-0045) — factorio + minecraft + the games dashboard ----------------
  # The game pods AND the dashboard container (app/games/container.nix) hang off the
  # `manamesh.games.enable` master switch (games-control.nix): flipping it
  # false is the one-line "I need the resources" reclaim — the units leave the config, the switch
  # downs the stacks, and only the games-control daemon's /healthz stays up (zero Gatus churn).
  # DRILLED LIVE 2026-07-03 (#425): off = pods gone, daemon green + empty list, reaper no-ops,
  # backup cold-snapshots the frozen tree, zero alerts; this revert brought everything back.

  # factorio — the PoC game (app/factorio/): Space Age, vanilla, mesh-only raw UDP (acc_games ->
  # scar_factorio:34197 — NO nginx, the ADR-0045 raw-protocol pod variant). MANUAL-START
  # (autoStart=false): boot/deploy never start it; friends start it from games.manamesh.org and
  # the cycle-3 reaper stops it when empty. The RCON password mounts into the pod as the image's
  # config/rconpw (group-read gid 845 — games-control.nix) AND is read host-side by games-control
  # for player counts; RCON is in no mesh policy. The image is store-loaded from
  # app/factorio/image.nix (pullImage — ADR-0075/0080; lane 2 chosen on the merits 2026-09-02):
  # the pin, the STABLE-channel rule and the bump procedure live there. Server must equal
  # friends' auto-updating Steam clients, so a stable bump lands promptly — the press
  # re-resolves `stable` on every run ([[press-recipe-versions]], 2026-09-03).
  sops.secrets."factorio_nb_setup_key".sopsFile = ../../app/factorio/secrets.yaml;
  sops.templates."factorio-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."factorio_nb_setup_key"}";

  manamesh.pods.factorio = {
    enable = config.manamesh.games.enable;
    autoStart = false; # the ADR-0045 runtime tier: exists, but only games-control starts it
    dir = ../../app/factorio;
    netbird.keyFile = config.sops.templates."factorio-nb.env".path;
    images = [ (import ../../app/factorio/image.nix { pkgs = imagePkgs; }) ];
    environmentFiles = [
      # Not a secret — the PATH of the rcon secret, interpolated by compose into the pod's
      # /factorio/config/rconpw bind-mount (the secret itself stays in /run/secrets, 0440/845).
      "${pkgs.writeText "factorio-app.env"
        "FACTORIO_RCONPW_FILE=${config.sops.secrets."factorio_rcon_password".path}"}"
    ];
  };

  # minecraft — the modded server (app/minecraft/, ADR-0045 cycle 2): the Create Aeronautics
  # pack, mesh-only raw TCP (acc_games -> scar_minecraft:25565 — NO nginx). MANUAL-START
  # (autoStart=false) like factorio. The pack manifest (app/minecraft/pack, packwiz) is the mod
  # truth: itzg re-syncs at every start, friends' launchers pull the SAME manifest via the games
  # container's /pack/ (served from the store — still moved ONLY by a deliberate pack PR).
  # RCON password: group-read gid 846 (games-control.nix), mounted at /run/rconpw
  # (RCON_PASSWORD_FILE) AND read host-side by games-control; RCON is in no mesh policy. The
  # image is store-loaded from app/minecraft/image.nix (pullImage — ADR-0075/0080; lane 2 as
  # designated, 2026-09-02): the pin, the NO-AUTOMATED-BUMPS decision (Daniel 2026-07-05, the
  # estate's one exception — ADR-0075) and the attended bump procedure live there. The
  # MC/NeoForge/pack/image pins move by deliberate PR only — the server and every friend's
  # client must move together (ADR-0045); the press never touches this recipe.
  sops.secrets."minecraft_nb_setup_key".sopsFile = ../../app/minecraft/secrets.yaml;
  sops.templates."minecraft-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."minecraft_nb_setup_key"}";

  manamesh.pods.minecraft = {
    enable = config.manamesh.games.enable;
    autoStart = false; # the ADR-0045 runtime tier: exists, but only games-control starts it
    dir = ../../app/minecraft;
    netbird.keyFile = config.sops.templates."minecraft-nb.env".path;
    images = [ (import ../../app/minecraft/image.nix { pkgs = imagePkgs; }) ];
    environmentFiles = [
      # Not a secret — the PATH of the rcon secret, interpolated by compose into the pod's
      # /run/rconpw bind-mount (the secret itself stays in /run/secrets, 0440/846).
      "${pkgs.writeText "minecraft-app.env"
        "MINECRAFT_RCONPW_FILE=${config.sops.secrets."minecraft_rcon_password".path}"}"
    ];
  };

  # games — games.manamesh.org + map.manamesh.org, the games dashboard (ADR-0045/0058) — is a
  # LANE-1 CONTAINER since 2026-08-30 (app/games/container.nix, imported by configuration.nix,
  # under the same `manamesh.games.enable` switch as the game pods): no pod, no image, no state.
  # nginx inside terminates the wildcard, serves the dashboard and the Minecraft pack STRAIGHT
  # FROM THE STORE (the `MC_PACK_DIR` env-file hop the pod needed is gone — and the pack still
  # moves only by deliberate PR, never by the press: minecraft's exception), serves the BlueMap
  # dir over a read-only bind, and staples the games-control bearer onto the page's /api proxy
  # from a sops template rendered INSIDE the container. The identity was seeded from the pod's
  # nb-state volume (same peer, same IP — srv_acc_gamesctl and both A-records never noticed).
  # The setup key, its template and the docker-era reload unit retired with the pod; the cert
  # reload path unit moved into container.nix. ⚠ `games_control_token` stays declared on the
  # HOST — games-control.nix reads it as the daemon's token_file, and the base64 copy above
  # feeds kestra's reaper — so app/games/secrets.yaml keeps serving those two, while the
  # container decrypts its own copy: encrypted twice, for good ([[service-shape-migrate-games]]).

  # hub — the wall/desk dashboard, hub.manamesh.org (ADR-0062 context) — is the TENTH
  # lane-1 container, app/hub/container.nix (ADR-0080, [[service-shape-migrate-hub]],
  # 2026-08-30): nginx serves the home screen from the store, the three file-contract
  # feeds stay read-only binds, the demand contract (the pod's one WRITABLE mount) changed
  # hands to the inner nginx uid (hub-demand.nix owns that), and both wall bearers are sops
  # templates rendered INSIDE the container, `include`d by their routes — the games
  # mechanism, twice. The identity was seeded from the pod's nb-state volume (same peer,
  # same IP — the Gatus row, the A-record and the seats on srv_acc_agendactl /
  # srv_acc_updatectl / srv_acc_gatus_tcp never noticed). The setup key, both env
  # templates and the docker-era cert-reload unit retired with the pod; the cert reload
  # path unit moved into container.nix. ⚠ `agenda_control_token` and `update_control_token`
  # stay declared on the HOST — agenda-control.nix and update-control.nix read them as the
  # daemons' token_file — so the container's copies are SECOND encryptions, not moves:
  # a rotation edits both envelopes ([[service-shape-migrate-hub]]).
}
