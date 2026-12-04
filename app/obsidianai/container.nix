# app/obsidianai — the agentic Matrix->Claude-Code vault assistant, as the estate's SIXTH lane-1
# service and the third one running estate code (ADR-0080, [[service-shape-migrate-obsidianai]]):
# an nspawn NixOS container — no image, no sidecar container, no registry, no CI lane, and the
# LAST `@anthropic-ai/claude-code@x.y.z` npm pin in the estate gone with the Dockerfile. Inside
# ONE netns live four ordinary systemd units: obsidianai-api (the FastAPI backend + Matrix bot,
# the backend on loopback :8101, the probe on :8100), obsidianai-worker (the three serial job
# lanes that drive the official `claude` CLI from nixpkgs-unstable over the vault clones), the
# NetBird client (the SAME mesh peer `obsidianai` the pod carried — identity seeded once from the
# pod's nb-state volume, because six mesh groups hold it by NAME and Gatus holds its IP by
# VALUE), and resolved. Inbound is EXACTLY one grant: srv_acc_monitor -> scar_obsidianai:8100
# (Gatus's /api/health probe, netbird/policies.tf) — open on wt0 ONLY (ADR-0068 #2: no cable
# door), and the probe there answers /api/health alone. Everything else is the bot reaching OUT.
#
# WHAT THIS MEMBER ADDS TO THE LANE-1 MOLD (claude-usage/claude are the application mold,
# vaultwarden the secret's — all copied, not re-derived):
#   ⭐ 1. SEVEN SECRETS FROM THREE ENVELOPES, in one in-container file. The pod's host-side
#      template rendered nine values from app/obsidianai/secrets.yaml, app/claude/secrets.yaml
#      (the shared OAuth token) and app/mailmesh/secrets.yaml (the Google trio); now ONE
#      secrets-container.yaml, decrypted INSIDE by the container's own age identity
#      (obsidianai-age-seed below), rendered as one env file both units read. host_msa2 is NOT a
#      recipient. The setup key retired (identity seeded), and the host-side copies of the OAuth
#      token and the digest refresh token retired with the pod. ⚠ The Google client id+secret are
#      ALSO kestra's (hosts/msa2/services.nix, a permanent pod) — that pair is encrypted twice for
#      good, by Daniel's call 2026-08-30; a rotation edits BOTH app/mailmesh/secrets.yaml and
#      this container's file. The Todoist token left at the cutover (2026-10-25): the agent's box
#      reaches Todoist through the gateway, whose copy is the only one (app/obsidianai-gateway).
#   ⭐ 2. TWO UNITS, TIED (units-tie.nix — one definition, proven in tests/obsidianai-unit-tie.nix
#      by killing each half). The pod's entrypoint promised "if either dies, both restart, worker
#      after api"; the API's startup sweep is the only thing that requeues a job the worker died
#      inside, so that promise is load-bearing. One slice caps both at the pod's mem_limit (4 GiB —
#      the claude CLI is a node process chewing large prompts).
#   ⭐ 3. THE STATE BIND KEEPS THE POD'S INNER PATH. /var/lib/obsidianai (1.1 GB measured
#      2026-08-30: the SQLite queue + FTS5 index, audio, attachments, the vault clones) is bound
#      at /data — the path the code defaults to and the DB stores — and uid 1000 inside == uid
#      1000 outside (the
#      tmpfiles line in services.nix), so the migration is chown-free and a rollback to the pod
#      generation reads what this wrote. Host-side readers (recording-stats, hoststats) read the
#      HOST path and never notice.
#   ⭐ 4. ~/.claude IS CARRIED, not dropped. Unlike claude's (1.5 MB of leftovers), obsidianai's
#      docker volume held 27 MB of --resume sessions for the OPEN rooms; obsidianai-claude-state-
#      migrate below copies it into the container tree once (Daniel: "carry over; discard if the
#      copy misbehaves — nothing critical in it").
#   ⭐ 5. NO AGENT RUNS HERE (since the cutover, 2026-10-25, ADR-0095): every run of the agent
#      happens in the agent's box, asked for on the socket the worker unit's group may open. The
#      worker keeps the CLI for its one-turn calls, which offer no tool, and its PATH carries what
#      it runs itself — safe-curl, todoist and the agent's tools left with the old way.
#
# Lane-1 mold notes (the rules; [[nspawn-first-container]] holds the measurements):
#   * veth 172.31.250.0/24 — allocated DOWNWARD from the top of ADR-0063's 172.16/12 (dndlog
#     .255, vault .254, claudeusage .253, vaultwarden .252, claude .251); the shared NAT
#     masquerades it out the uplink for the NetBird control plane, the relays, the Anthropic API
#     (the worker's one-turn calls) and Google; the agent's web and Todoist go through its box's
#     doors (ADR-0095 §4).
#   * container name == peer name: `obsidianai` is 10 characters, so no split.
#   * an ORDINARY live-switch landing — one that would restart dhcpcd or udevd
#     stages by itself and owes the host a reboot (modules/deploy-pull.nix, its switch refusal).
#   * kernel-mode WireGuard inside the container netns: enableTun + the src_valid_mark sysctl.
#   * nixpkgs.pkgs = host pkgs — mandatory (the nested-eval RAM tax); per-container stateVersion.
#   * the app is not the container's: its python, its libraries and its code come from the images'
#     package set (`imagePkgs`, flake.nix; [[obsidianai-app-images-pin]], ADR-0080's amendment of
#     2026-11-23), so a release bump of the hosts moves this NixOS and leaves the app where it is —
#     on 26.11's parent python 3.14 and FastAPI 0.141 failed two of its door tests. A program from
#     another set inside this system, as the unstable overlay's claude-code is (ADR-0019): its own
#     interpreter and libraries, nothing loaded into a process of the container's.
#   * no mesh DNS for the public names: the three the pod pinned via extra_hosts are
#     networking.hosts here — matrix, gitlab, and ntfy (one of [[service-shape-migrate-ntfy]]'s
#     five sites; it moved here, it did not disappear). TLS still verifies the names.
#   * the other mesh peers the pod addressed by IP (whisper, claude-usage, tts) stay by IP —
#     S2S, no DNS record, stable via each target's identity; re-resolve only on a re-enrolment.
#   * hand-run commands inside: `systemd-run -M obsidianai --collect …` with ABSOLUTE paths, or the
#     failed transient unit pages hosts_msa2 ([[health-publisher-transient-units]]).
{ config, lib, pkgs, imagePkgs, sops-nix, estate-lib, ... }:
let
  app = import ./app.nix { pkgs = imagePkgs; };
  tie = import ./units-tie.nix;
  # From the unstable overlay in flake.nix (ADR-0019); a bun-compiled binary nixpkgs wraps with
  # DISABLE_AUTOUPDATER=1 and its runtime PATH — no node, no npm. Moves on every press.
  claudeCode = pkgs.claude-code;

  # The vault profiles — the single source of truth both units read; a store path, so an edit
  # is a new path and a unit restart (the pod mounted the same file read-only).
  vaultProfiles = ./config/vault-profiles.yaml;

  # Mesh addresses held by VALUE (compose.yaml carried the same, retired): S2S consumers with no
  # DNS record. Stable via each target's persisted identity — re-resolve only after that service
  # re-enrols (`getent hosts <peer>` from an admin workstation).
  whisperUrl = "http://100.94.144.18:8000";       # scar_whisper — voice transcription
  claudeUsageUrl = "http://100.94.234.125:8080";  # scar_claude_usage — the usage gate + !usage
  ttsUrl = "http://100.94.23.126:8000";           # scar_tts — the spoken morning briefing

  # The agent's box (ADR-0095 §5, hosts/msa2/obsidianai-box.nix): its socket's folder, bound below, and
  # the group that may connect to it — the worker's alone. Nothing asks for a box before session 22.
  box = config.manamesh.obsidianaiBox;
  # msa2's room-delete socket (hosts/msa2/matrix-room-delete.nix, ADR-0030 amended 2026-12-02): its folder, bound
  # below, and the group that may connect to it — the api unit's alone, where the bot ends a workspace.
  roomDelete = config.manamesh.matrixRoomDelete;

  # The api's two sockets (ADR-0030, amended 2026-10-25; src/main.py `bind_sockets`): the backend's,
  # every route, on the container's loopback alone — the worker's — and the probe's, /api/health
  # alone, on the port the mesh policy opens to Gatus (netbird/policies.tf,
  # srv_acc_monitor_obsidianai_tcp). Named once here: the api unit, the worker's URL and the wt0
  # rule read them, and obsidianai-invariants holds the three together.
  apiPort = 8101;
  probePort = 8100;

  # Environment both units share, 1:1 with the pod's compose `environment:` block.
  commonEnv = {
    HOME = "/home/claude";
    LANG = "C.UTF-8";
    LC_ALL = "C.UTF-8";
    PYTHONDONTWRITEBYTECODE = "1";
    # Python block-buffers stdout when it is a pipe — under the journal that meant log lines
    # arriving late or lost on a kill; line-by-line is what a reader of `journalctl -M` needs.
    PYTHONUNBUFFERED = "1";
    VAULT_PROFILES_PATH = "${vaultProfiles}";
    QUARTZ_BASE_URL = "https://vault.manamesh.org";
    # The SilverBullet spaces that show a vault's notes, by the vault repo's address — from the
    # spaces' own declaration (hosts/msa2/silverbullet-users.nix, through the option of
    # modules/silverbullet-vault-spaces.nix), so no file of obsidianai names a space. An answer puts
    # an `edit` link into the space behind each note it names (src/note_links.py).
    SILVERBULLET_SPACES = builtins.toJSON config.manamesh.silverbullet.vaultSpaces;
    CLAUDE_USAGE_URL = claudeUsageUrl;
  };
in
{
  imports = [ ../../modules/silverbullet-vault-spaces.nix ];

  containers.obsidianai = {
    autoStart = true;
    privateNetwork = true;
    hostAddress = "172.31.250.1";
    localAddress = "172.31.250.2";
    enableTun = true; # /dev/net/tun + CAP_NET_ADMIN for the in-container netbird client

    bindMounts = {
      # The agent's state, on msa2's NVMe hot tier — the pod's `/var/lib/obsidianai:/data` line
      # verbatim: the SQLite job queue + FTS5 index, audio/attachments, the vault clones and the
      # recording-scan state. The ONLY writable mount. uid 1000 on both sides (see the header).
      "/data" = { hostPath = "/var/lib/obsidianai"; isReadOnly = false; };
      # The container's own age identity (obsidianai-age-seed below). A long-lived KEY, not a
      # rotating secret — which is why a file bind is right here and wrong for the secrets.
      "/var/lib/sops-age" = { hostPath = "/var/lib/obsidianai-age"; isReadOnly = true; };
      # The agent box's socket — its DIRECTORY, read-only, never the socket file: systemd owns the
      # socket on msa2 and could make it again, and a bound file would keep pointing at the old one
      # (the hub's imagegen-control bind). A connection needs the box's client group, below.
      "${box.socketDir}" = { hostPath = box.socketDir; isReadOnly = true; };
      # msa2's room-delete socket — its DIRECTORY, read-only, as the box's above. A connection needs the
      # room-delete client group, below: the api unit's, where the bot deletes an ended workspace's room.
      "${roomDelete.socketDir}" = { hostPath = roomDelete.socketDir; isReadOnly = true; };
    };

    # netbird enrollment/connect happens after start (the units don't wait on it), but first boot
    # of the inner system is more than the 1-min nspawn default.
    timeoutStartSec = "3min";

    config = { config, lib, ... }: {
      imports = [
        sops-nix.nixosModules.sops "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix
        # the CLI's managed settings: no nonessential traffic, Datadog's intakes among it ([[claude-code-telemetry]])
        ../../modules/claude-code-settings.nix
      ];

      # Host pkgs, not a fresh nixpkgs eval (measured elsewhere: ~700 MB eval RAM per naive
      # container). Captured from the OUTER module scope on purpose.
      nixpkgs.pkgs = pkgs;
      # Matches the other five containers and the host (modules/base.nix): this container
      # inherits the pod's netbird identity and state, written in the 25.11 era. Never change
      # it after first boot.
      system.stateVersion = "25.11";

      # The peer name — the netbird client reports the system hostname, so the peer, its mesh
      # IP, its six group memberships and the Gatus row all keep the address they had.
      networking.hostName = "obsidianai";

      # nspawn copies the HOST's resolv.conf in — garbage inside a privateNetwork netns
      # (nixpkgs #162686). resolved inside solves that AND is what netbird's DNS integration
      # wants.
      networking.useHostResolvConf = lib.mkForce false;
      services.resolved.enable = true;
      # ...and resolved asks a resolver of the container's own, unbound on its loopback, with
      # NetBird's names alone keeping a public fallback (estate-lib's own-resolver.nix, ADR-0105):
      # the relay its client draws is drawn from the house's address.
      manamesh.ownResolver.enable = true;

      # The three public names the pod pinned via extra_hosts (no mesh DNS for them — ADR-0025):
      # matrix + gitlab (the bot's two server-side reaches, ADR-0030) and ntfy (the recording
      # scanner's poke subscription, [[recording-pipeline-pokes]]). TLS still verifies the names
      # against the *.manamesh.org wildcard. IPs stable via the targets' persisted identities.
      networking.hosts = {
        "100.94.188.76" = [ "matrix.manamesh.org" ];
        "100.94.197.53" = [ "gitlab.manamesh.org" ];
        "100.94.40.26" = [ "ntfy.manamesh.org" ];
      };

      # Kernel WG fwmark routing — netns-scoped, mirrors the sidecar's compose sysctl.
      boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1;

      # The pod's mesh identity, now a unit. State dir pinned explicitly so the seed unit on the
      # host and this module can never drift apart on the path. No setup key: the identity is
      # SEEDED from the pod's volume once (obsidianai-nb-migrate below) — which is why
      # sops.secrets."obsidianai_nb_setup_key" retired with the pod.
      services.netbird.clients.obsidianai = {
        port = 51820;
        interface = "wt0";
        dir.baseName = "netbird-obsidianai";
        logLevel = "warn"; # modules/netbird-host.nix, "The level"
      };

      # uid 1000 — the host dir's owner (hosts/msa2/services.nix tmpfiles) and the Dockerfile's
      # `adduser -D -u 1000 claude`. A bind mount carries the NUMBER, so this must never move
      # without the tmpfiles line (the vaultwarden lesson). A real home: the CLI writes
      # ~/.claude (--resume sessions) on every job; the seed below fills it from the pod's volume.
      users.groups.claude.gid = 1000;
      # The agent box's socket admits this group (hosts/msa2/obsidianai-box.nix), the worker unit's
      # alone: the api runs as the same user and never asks for a box.
      users.groups.${box.clientGroup}.gid = box.clientGid;
      # msa2's room-delete socket admits this group (hosts/msa2/matrix-room-delete.nix), the api unit's alone:
      # the bot ends workspaces, and the worker never deletes a room.
      users.groups.${roomDelete.clientGroup}.gid = roomDelete.clientGid;
      users.users.claude = {
        isNormalUser = true;
        uid = 1000;
        group = "claude";
        home = "/home/claude";
        description = "obsidianai (the api, the worker, and every claude the worker spawns)";
      };

      # No auto-memory ([[obsidianai-auto-memory-off]]): the runner turns it off for every run and
      # fails one whose init event names a memory directory; this removes any memory directory the
      # CLI keeps under ~/.claude/projects at each container start, so a CLI that stopped honouring
      # the switch could not keep what it wrote. The 13 notes the daily room had kept went this way
      # on 2026-09-16, unmigrated — Daniel: "Delete the existing memory files."
      # (obsidianai-invariants refuses this line's removal.)
      # No agent runs here since the cutover (ADR-0095): the transcripts of the agent's runs in this
      # container go at each start — what `!end` never deleted while it looked for them under the
      # clone root ([[obsidianai-end-transcript-key]]; Daniel, 2026-10-25: "D3 a) delete them"); a run's
      # transcript lives in its conversation's storage on msa2 now. The one-turn calls keep theirs,
      # under the app's own folder, to the CLI's 30-day cleanup. And what safe-curl left: the web
      # allowlist and its fetch logs.
      systemd.tmpfiles.rules = [
        "R /home/claude/.claude/projects/*/memory"
        "R /home/claude/.claude/projects/-data-vaults-*"
        "r /data/web-allowlist.txt"
        "R /data/web-fetches"
        # The audio it leaves behind goes after 30 days ([[audio-ages-out]]; Daniel, 2026-11-15:
        # "30d can be the default for gc"): a voice message the bot saved to transcribe, a briefing
        # dropped for its post (nothing deletes it after), an answer read aloud whose post never
        # came. The container's own daily cleaner applies these, by modification time alone, so no
        # ctime refresh can keep a file; tests/test_audio_ages_out.py holds them to the folders
        # the code names.
        "e /data/audio - - - m:30d"
        "e /data/speech-replies - - - m:30d"
        "e /data/briefing-audio - - - m:30d"
      ];

      # The CLI on the container's PATH as well as the units': `machinectl shell claude@obsidianai`
      # + `claude --version` is the one-line drift check.
      environment.systemPackages = [ claudeCode ];
      # git for the hand-run probes, and LFS filters system-wide: writable vaults keep LFS
      # (obsidianbuddy attachments); git_ops also runs `git lfs install --local` per clone.
      programs.git = { enable = true; lfs.enable = true; };

      # ⭐ sops INSIDE the container, with the container's own age identity. The rendered
      # template never exists on msa2. restartUnits is sops-nix's own content-change trigger, so
      # a re-minted token restarts both units with no watcher of our own. Seven keys, three
      # provenances — see the header.
      sops = {
        age.keyFile = "/var/lib/sops-age/keys.txt";
        defaultSopsFile = ./secrets-container.yaml;
        secrets = {
          obsidianai_matrix_access_token = { }; # the bot's static Matrix login (minted, never password)
          claude_code_oauth_token = { };        # the agent credential — SHARED with app/claude (its own copy)
          obsidianai_gitlab_token = { };        # vault clone/pull/push — the dedicated obsidianai-bot
          obsidianai_infra_read_token = { };    # read-only manamesh/manamesh mirror (ADR-0034)
          mailmesh_google_client_id = { };      # the Google OAuth client (ALSO kestra's — twice-encrypted)
          mailmesh_google_client_secret = { };  # ditto
          mailmesh_digest_refresh_token = { };  # gmail.readonly, the email_digest handler — obsidianai-only
        };
        templates."obsidianai-app.env" = {
          # Names and optionality as the pod's compose declared them: the Matrix token, the OAuth
          # token and the write token are required by the code (pydantic refuses to start without
          # the first); the infra/mailmesh values are OPTIONAL by contract — a missing one
          # degrades a job, never the service — which is why the count of rendered lines, not the
          # unit's start, is their proof (the task's Log).
          content = ''
            MATRIX_ACCESS_TOKEN=${config.sops.placeholder.obsidianai_matrix_access_token}
            CLAUDE_CODE_OAUTH_TOKEN=${config.sops.placeholder.claude_code_oauth_token}
            OBSIDIANAI_GITLAB_TOKEN=${config.sops.placeholder.obsidianai_gitlab_token}
            OBSIDIANAI_INFRA_GITLAB_TOKEN=${config.sops.placeholder.obsidianai_infra_read_token}
            MAILMESH_CLIENT_ID_B64=${config.sops.placeholder.mailmesh_google_client_id}
            MAILMESH_CLIENT_SECRET_B64=${config.sops.placeholder.mailmesh_google_client_secret}
            MAILMESH_DIGEST_REFRESH_TOKEN_B64=${config.sops.placeholder.mailmesh_digest_refresh_token}
          '';
          restartUnits = [ "obsidianai-api.service" "obsidianai-worker.service" ];
        };
      };

      # ⭐ One slice = the pod's `mem_limit: 4g`, over both units and every claude subprocess.
      systemd.slices.obsidianai = {
        description = "obsidianai — the api, the worker and the claude CLIs it spawns (the pod's 4 GiB)";
        sliceConfig.MemoryMax = "4G";
      };

      # The pod's backend half, 1:1 with the entrypoint's `cd /app && python main.py`: FastAPI on
      # two sockets (the backend on 127.0.0.1:8101 for the worker, the probe on :8100 for Gatus's
      # /api/health alone) + the Matrix bot, which acts for MATRIX_OWNER_ID alone + the FTS indexer
      # (which clones with git). Its startup sweep requeues stale 'processing' jobs — the reason
      # the tie below exists.
      systemd.services.obsidianai-api = tie.api // {
        description = "obsidianai-api — FastAPI backend + Matrix bot (backend :${toString apiPort} on loopback, probe :${toString probePort})";
        wantedBy = [ "multi-user.target" ];
        # After netbird too, so a stop takes the api down while the mesh still carries its last
        # Matrix sends: a mid-job stop once took netbird down first, the api's shutdown waited on
        # sends that could not leave, and nspawn's 90 s ran out — the container was killed and
        # a good landing quarantined ([[obsidianai-stop-hangs-on-matrix]]). netbird's own start
        # job ends at fork (Type=simple, a local pre-start), so this adds no network wait to the
        # boot transaction (the worker's note below).
        after = [ "network-online.target" "netbird-obsidianai.service" ];
        wants = tie.api.wants ++ [ "network-online.target" ];
        path = [ pkgs.git pkgs.git-lfs ];
        environment = commonEnv // {
          MATRIX_HOMESERVER = "https://matrix.manamesh.org";
          MATRIX_USER_ID = "@obsidianai:matrix.manamesh.org";
          # invited to the bot's rooms at PL 100, and the one account the bot takes anything from
          MATRIX_OWNER_ID = "@daniel:matrix.manamesh.org";
          API_HOST = "127.0.0.1"; # main.py refuses a host that is not a loopback address
          API_PORT = toString apiPort;
          PROBE_HOST = "0.0.0.0"; # the container's firewall opens the port on wt0 alone (below)
          PROBE_PORT = toString probePort;
          # where the bot asks msa2 to delete an ended workspace's room (src/bot/room_delete.py)
          MATRIX_ROOM_DELETE_SOCKET = roomDelete.socket;
        };
        serviceConfig = {
          User = "claude";
          Group = "claude";
          # may ask msa2 to delete a workspace's room (hosts/msa2/matrix-room-delete.nix); the worker unit is not in it
          SupplementaryGroups = [ roomDelete.clientGroup ];
          Slice = "obsidianai.slice";
          WorkingDirectory = "${app.appRoot}";
          # The seven secrets, decrypted in-container. A plain path — the whole reason the
          # systemd-credential route was rejected (EnvironmentFile cannot read one).
          EnvironmentFile = config.sops.templates."obsidianai-app.env".path;
          ExecStart = "${app.pyEnv}/bin/python ${app.appRoot}/main.py";
          Restart = "always";
          RestartSec = "5s";
        };
      };

      # The pod's worker half, 1:1 with `cd /app/worker && PYTHONPATH=/app/worker:/app python
      # main.py`: the three serial lanes (ADR-0055, ADR-0087) that run the agent in its box over
      # copies of the vault clones, commit and push, transcribe voice via whisper, and speak the
      # briefing and answers via tts. The CLI it runs here itself — named by CLAUDE_CODE_PATH
      # (worker/config.py) — is for the one-turn calls alone, which offer no tool.
      # ⚠ The worker's waits are INSIDE ExecStart, never an ExecStartPre — and the reason is the
      # lane's sharpest trap so far. container@ is Type=notify and NixOS adds the HOST side of
      # the veth (address + route) in its ExecStartPost, i.e. only after the inner systemd says
      # READY — and systemd says READY when its boot JOB QUEUE is empty, not when a target is
      # reached. So any job in the boot transaction that waits for the network (an ExecStartPre,
      # whoever wants the unit — the api's Wants pulls this one in) holds READY, which holds the
      # veth, which holds the network: a deadlock. Measured twice on 2026-08-30: 90 s of netbird
      # "dial context deadline exceeded" until the start-pre timed out (the close-out landing),
      # then a full container start timeout and a deploy-pull QUARANTINE when a longer unit
      # timeout removed that escape hatch (the first "fix"). A Type=simple job ends at fork, so
      # a wait that runs inside the main process is no job at all: the container is READY in
      # seconds, the veth appears, the mesh comes up, and the wrapper's loop then sees it.
      # checks.obsidianai-invariants refuses any ExecStartPre on this unit;
      # tests/obsidianai-unit-tie.nix T0 pins the empty job queue.
      systemd.services.obsidianai-worker = tie.worker // {
        description = "obsidianai-worker — the three serial job lanes: the agent in its box over the vaults, whisper, speech";
        # What the worker runs itself, and nothing the agent used: the agent's tools are its box's
        # (app/obsidianai-box/toolbox.nix — poppler's pdftoppm and pdftotext among them, which the
        # box's self-test holds). obsidianai-invariants holds the list.
        path = [
          claudeCode            # the one-turn calls (a room's title, search terms, the voice echo, …)
          pkgs.git pkgs.git-lfs # vault clone/pull/push, LFS for the writable vaults
          pkgs.ffmpeg           # voice messages: ogg -> wav for whisper (handlers/transcribe.py)
        ];
        environment = commonEnv // {
          PYTHONPATH = "${app.appRoot}/worker:${app.appRoot}";
          CLAUDE_CODE_PATH = "${claudeCode}/bin/claude";
          # No telemetry or error reports to Datadog, nor any other nonessential traffic, for the one-turn calls: the
          # runner hands it on in its list of variables (`_CLAUDE_ENV_PASSTHROUGH`), the container's managed settings
          # say the same, so either alone holds, and every run's init event proves it (`_check_telemetry`;
          # modules/claude-code-settings.nix, [[claude-code-telemetry]]).
          CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
          BEE1_API_URL = "http://127.0.0.1:${toString apiPort}/api"; # the backend's loopback socket; /api = the router prefix
          WHISPER_URL = whisperUrl;
          TTS_URL = ttsUrl;
          WHISPER_REQUEST_TIMEOUT = "86400"; # long sessions; the live pipeline's value
          # the agent's box (ADR-0095 §5): the socket every run of the agent is asked for on
          OBSIDIANAI_BOX_SOCKET = box.socket;
        };
        serviceConfig = {
          User = "claude";
          Group = "claude";
          # may ask msa2 for an agent box on its socket (ADR-0095 §5); the api unit is not in it
          SupplementaryGroups = [ box.clientGroup ];
          Slice = "obsidianai.slice";
          WorkingDirectory = "${app.appRoot}/worker";
          EnvironmentFile = config.sops.templates."obsidianai-app.env".path;
          # The entrypoint's "Waiting for backend health" loop, then the MESH — both INSIDE the
          # main process (see the note above the unit), each bounded by WALL CLOCK (a curl's
          # own timeout plus a sleep is not one iteration per second), and each ending in
          # "starting anyway", as the entrypoint did: /api/health answers before netbird has
          # peered, and the worker's first act is a git pull over the mesh — at the 2026-08-30
          # cutover that pull hit its 60 s timeout ("will retry on first job") because wt0 had
          # no peers yet (the pod had the same race; the api side waits for its first Matrix
          # sync). Any reply from gitlab through the hosts pin is the mesh being up.
          ExecStart = pkgs.writeShellScript "obsidianai-worker" ''
            t0=$SECONDS
            while [ $((SECONDS - t0)) -lt 30 ]; do
              ${pkgs.curl}/bin/curl -fsS -m 2 -o /dev/null http://127.0.0.1:${toString apiPort}/api/health && break
              ${pkgs.coreutils}/bin/sleep 1
            done
            t0=$SECONDS; up=
            while [ $((SECONDS - t0)) -lt 60 ]; do
              code=$(${pkgs.curl}/bin/curl -s -m 2 -o /dev/null -w '%{http_code}' https://gitlab.manamesh.org/ || true)
              if [ -n "$code" ] && [ "$code" != 000 ]; then up=1; break; fi
              ${pkgs.coreutils}/bin/sleep 1
            done
            [ -n "$up" ] || echo "mesh not up after 60 s — starting the worker anyway (its pulls retry on the first job)"
            exec ${app.pyEnv}/bin/python ${app.appRoot}/worker/main.py
          '';
          Restart = "always";
          RestartSec = "5s";
        };
      };

      # ⭐ wt0 ONLY, and the probe's port alone. The mesh ACL is the real boundary (ADR-0004/0013)
      # and MANAMESH-VETH on the host already denies the cable to container-land; this keeps the
      # container's own firewall from ever answering :8100 on eth0 even if that host rule were
      # gone. The backend's port is on no list: its socket is bound to loopback.
      networking.firewall.interfaces.wt0.allowedTCPPorts = [ probePort ];
    };
  };

  # This service's whole claim on the shared egress unit — see hosts/msa2/container-nat.nix.
  manamesh.containerNat.members = [{ name = "obsidianai"; subnet = "172.31.250.0/24"; }];

  # The container's age identity, staged from msa2's sops into the tree the container
  # bind-mounts. IDEMPOTENT and permanent rather than a one-shot shim: if this key is ever lost
  # the container cannot decrypt and the units will not start, so it self-heals on every boot
  # instead of needing a human to remember a procedure. A copy of a LONG-LIVED KEY, not of a
  # rotating secret. Home of record: secrets/hosts/msa2-obsidianai-ctr.yaml; it decrypts exactly
  # ONE file (app/obsidianai/secrets-container.yaml), so its blast radius is that file alone.
  sops.secrets."obsidianai_ctr_age_key" = {
    sopsFile = ../../secrets/hosts/msa2-obsidianai-ctr.yaml;
    key = "age_key";
    mode = "0400";
  };
  systemd.services.obsidianai-age-seed = {
    description = "Stage obsidianai's container age identity (sops -> container tree)";
    wantedBy = [ "multi-user.target" ];
    before = [ "container@obsidianai.service" ];
    serviceConfig.Type = "oneshot";
    serviceConfig.RemainAfterExit = true;
    script = ''
      set -euo pipefail
      install -d -m 0700 -o root -g root /var/lib/obsidianai-age
      install -m 0400 -o root -g root \
        ${config.sops.secrets."obsidianai_ctr_age_key".path} \
        /var/lib/obsidianai-age/keys.txt.new
      mv -f /var/lib/obsidianai-age/keys.txt.new /var/lib/obsidianai-age/keys.txt
    '';
  };

  # The two one-time migration shims (the dndlog/vault/claude-usage/vaultwarden/claude procedure)
  # did their job at the cutover on 2026-08-30 10:01:27 UTC and were removed in the task's
  # close-out MR — journal: "seeded netbird identity from manamesh-obsidianai_nb-state" (the
  # volume's default.json and the container's config.json compared byte-identical, 2002 B; the
  # peer came up at the SAME 100.94.253.88) and "seeded ~/.claude (260 files) from
  # manamesh-obsidianai_claude-state" (the open rooms' --resume sessions, 1000:1000). The
  # identity's live home is /var/lib/nixos-containers/obsidianai/var/lib/netbird-obsidianai/
  # config.json; ~/.claude's is /var/lib/nixos-containers/obsidianai/home/claude/.claude.
  #
  # If the identity is ever lost, the fallback is a fresh enrolment (taint the one-off key in
  # netbird/setup-keys.tf, apply, hand the container the new key once via
  # services.netbird.clients); the NEW peer must then be re-pinned by hand where the old one is
  # held by value — control/watchpi/gatus/config.yaml — and the six netbird/groups.tf
  # memberships that hold it by name re-applied. The pod's two docker volumes are deleted only
  # after that proof (Daniel's call; the credential-move rule).
}
