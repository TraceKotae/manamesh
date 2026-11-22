{ config, lib, ... }:
# msa2 — Ryzen 9 / 2TB NVMe. Hosts every service pod (ADR-0016).
{
  imports = [
    ./services.nix
    ./container-nat.nix # ONE veth-egress unit for every lane-1 container — never a per-service copy (see its header)
    ../../app/dndlog/container.nix # FIRST lane-1 service (ADR-0080): nspawn container, no pod — [[nspawn-first-container]]
    ../../app/vault/container.nix # SECOND lane-1 service: dndlog's twin, the static-site mold extracted — [[service-shape-migrate-vault]]
    ../../app/claude-usage/container.nix # THIRD lane-1 service, the first running estate code: the application mold — [[service-shape-migrate-claude-usage]]
    ../../app/vaultwarden/container.nix # FOURTH lane-1 service, the first STATEFUL one and the first with a secret inside — [[service-shape-migrate-vaultwarden]]
    ../../app/claude/container.nix # FIFTH lane-1 service: the LLM door, the npm pin retired, no local door at all — [[service-shape-migrate-claude]]
    ../../app/obsidianai/container.nix # SIXTH lane-1 service: the vault assistant — eight secrets in-container, two tied units, the LAST npm pin gone — [[service-shape-migrate-obsidianai]]
    ../../app/exit/container.nix # SEVENTH lane-1 service: the Mullvad exit node — a routing peer, a second tunnel, a kill switch, and the tunnel's first failure signal — [[service-shape-migrate-exit]]
    ../../app/status/container.nix # EIGHTH lane-1 service: the dashboard's doorman — a pass-through to Gatus on the Pi, no content, no state, no secret; the mold's floor — [[service-shape-migrate-status]]
    ../../app/games/container.nix # NINTH lane-1 service: the games dashboard — a secret that is one nginx include line, rendered inside; the site and the pack served from the store; under the games master switch — [[service-shape-migrate-games]]
    ../../app/hub/container.nix # TENTH lane-1 service: the wall dashboard — the games include-template twice, and the demand contract (the first WRITABLE one) changes hands to the inner nginx uid — [[service-shape-migrate-hub]]
    ../../app/jellyfin/container.nix # ELEVENTH lane-1 service: the media server — the first network mount (unit-level, via tank.mount) and the first device across the boundary; VAAPI declared, not clicked — [[service-shape-migrate-jellyfin]]
    ../../app/jellyfin/vaapi-probe.nix # one-off, started by hand: VAAPI inside Jellyfin's official image on the iGPU, before the pod's cutover deletes it — [[jellyfin-docker]]
    ../../app/ntfy/container.nix # TWELFTH lane-1 service: the pager — first package riding the unstable input (version parity), first DynamicUser module unit meeting the pinned-uid rule, first cutover that is an actual chown — [[service-shape-migrate-ntfy]]
    ./storage.nix       # NFS mount of the NAS tank over the mesh (ADR-0014)
    ./tls.nix           # *.manamesh.org wildcard via ACME Cloudflare DNS-01 (ADR-0006)
    ./igpu.nix          # AMD iGPU (Radeon 610M) render node + VAAPI — shared host capability (ADR-0039)
    ./kernel.nix        # which kernel this box runs, and what a panic does (ADR-0097)
    ./dgpu.nix          # AMD discrete GPU (Radeon AI PRO R9700 over OCuLink): OverDrive bit for fan control; the driver already does the rest (ADR-0082)
    ./gitlab-mirror-watch.nix # the mirror is GitLab-native now; this only watches it (ADR-0070 §8)
    ./forge-version-watch.nix # the ADR-0071 pairing invariant's tooth: pair skew + upstream window
    ./gitlab-preflight.nix # the gitlab-ee one-way door: migrations drained + a fresh restore pair, before the switch
    ./gitlab-runner-verify.nix # the runner half of the on-demand canary's read-side dead-man
    ./nextcloud-users.nix # declarative NC accounts — the app half of the access matrix
    ./nextcloud-webhooks.nix # declarative NC webhooks: Media file events -> the media-rescan doorbell (ADR-0064)
    ./nextcloud-previews.nix # server-side preview providers (images+video, on-demand) for the laptop fleet (ADR-0036)
    ./recording-ingest.nix # share -> campaign-repo session branches (Phase 8 item 2)
    ./matrix-users.nix # declarative Matrix accounts — same access-matrix split (ADR-0029)
    ./gitlab-users.nix # declarative GitLab accounts + project access — the access-matrix split (Phase 8)
    ./authentik-declarations.nix # Authentik's blueprints applied and its invariants asserted, at switch and hourly (ADR-0090)
    ./silverbullet-users.nix # SilverBullet's accounts declared, and no other allowed — at switch and hourly (ADR-0091)
    ./backups.nix # Kopia stop->snapshot->start orchestrator + nas-side trigger (ADR-0011 Phase 9)
    ./health-publisher.nix # push host health to Gatus on the Pi (ADR-0033 Phase 9, Increment 3)
    ./backup-reporter.nix # push the night's Kopia backup status to Gatus — the ADR-0033 backup seam
    ./tts-lane-reporter.nix # push tts-portal lane health (wedged-job / stalled-worker) to Gatus (ADR-0043)
    ./gpu-hold-reporter.nix # push the R9700's hold health (failed wake / awake with nobody holding it) to Gatus (ADR-0083 §5)
    ./imagegen-lane-reporter.nix # push imagegen's session health (abandoned / wedged / engine-ended session, self-test) to Gatus (ADR-0088 §5)
    ./nextcloud-ring.nix # a storage's writer rings, and Nextcloud is told about the folders it changed; one Gatus row judges every ring (ADR-0094)
    ./meshcanary-reporter.nix # bounce the meshcanary sidecar + push fresh-handshake health to Gatus (ADR-0072)
    ./container-fence-reporter.nix # ask the container fence whether it holds — its hooks, one real knock — and push that to Gatus (ADR-0068)
    ./lan-accept-reporter.nix # read every box's LAN-side firewall back with the gate's walk and push the verdict to Gatus (ADR-0068 #9)
    ./lan-gear-doors.nix # look at the network gear's doors from 28, read every lookout's look hourly, page a door that answers off the record (ADR-0004 #7)
    ./obsidianai-doors.nix # the agent box's two doors: their addresses, the router's list squid refuses, the gateway's token copy, each run's credentials, their logs and the check (ADR-0095 §4)
    ./obsidianai-box.nix # the agent's box: a small VM per run on a socket only the obsidianai container sees, its relays to the two doors, and its hourly self-test (ADR-0095 §1, §5, §9)
    ./ytqueue-lane-reporter.nix # push ytqueue queue health (wedged serial lane) to Gatus (ADR-0042)
    ./recording-lane-reporter.nix # push whether a recorded session is stuck for good (a failed transcription, notes never asked for or given up on) to Gatus (ADR-0027)
    ./silverbullet-sync-reporter.nix # push what silverbullet-sync's passes found (a file turned away, a failing pass, an unheard push) to Gatus (ADR-0092)
    ./games-control.nix # games platform: master switch + the start/stop/status daemon (ADR-0045)
    ./nixcache.nix # estate nix build + binary cache: msa2 builds fleet closures on summon, harmonia serves them (ADR-0060)
    ./nixcache-reporter.nix # push the BUILDER's per-target verdict to Gatus — serving was probed, building was not (ADR-0074)
    ./omada-reporter.nix # push the omada snapshot's degraded verdict to Gatus — the WAN dials sat blank 12 h with the reason unread (2026-08-31)
    ./nixcache-poke.nix # mesh-triggered builder summon: ntfy manamesh-builders topic → nixcache-summon (ADR-0060 rev 2026-08-18)
    ./hub-demand.nix # the gate: hub collectors run only while someone is looking at their feed
    ./omada-stats.nix # Omada network stats export (OC200 Open API + gateway SNMP) for the hub dashboard card
    ./hoststats.nix # msa2 vitals + job-board export (file-contract sibling of omada-stats) for the hub dashboard
    ./speedtest.nix # daily WAN capacity baseline (cfspeedtest) feeding the hub's saturation colors
    ./kestra-stats.nix # Kestra running executions + schedule, for the hub's jobs card
    ./ci-stats.nix # Forge gate + in-house GitLab pipelines for the hub's jobs/delivery cards
    ./recording-stats.nix # the recording pipeline's story (cook→ingest→transcribe→notes→publish) for the hub's in-flight zone
    ./statuspage-stats.nix # a vendor's own status page (NetBird's) as in-flight lanes, read only while Gatus is red — [[netbird-status-on-wall]]
    ./bambu-stats.nix # the 3D printers' prints as in-flight lanes, read from probepi; a refused access code on ntfy — [[probepi-wall]]
    ./bambu-cams.nix # the printers' cameras for the hub's page: one connection to each on probepi for every viewer, on a socket only the hub container sees — [[printer-camera-hub-stream]]
    ./netlat.nix # WAN latency + jitter (ICMP, demand-gated) for the hub's third internet dial
    ./agenda-stats.nix # Google Calendar (Reclaim's blocks) + Todoist counts for the hub's agenda page
    ./board-stats.nix # manamesh's own task board, read out of the deploy checkout, for the hub's board page
    ./agenda-control.nix # the hub's write path: close a task, then ring taskmesh (ADR-0067)
    ./container-egress.nix # pods may not reach private address space (the MASQUERADE gave them the host's LAN reach for free) — ADR-0068
    ./update-press.nix # manamesh-update.service: the one-press update job ([[update-one-press]])
    ./update-control.nix # the wall's start of a part of the press: asks the part, then starts its unit (ADR-0102)
    ./press.nix # the rebuilt press, as far as it is built: part 1 builds every box's system here and keeps the run (ADR-0102)
    ./imagegen-control.nix # the wall's end-imagegen button: one verb on a unix socket only the hub container sees — [[imagegen-wall-release]]
    ./edgewalk-nix-cache.nix # the edgewalk lane's /nix volume: a cache the box creates and collects (estate-lib's nix-cache-volume.nix)
    ./ci-images.nix # the CI tool images' loader: store-built dnd-worker:ci onto this daemon at every converge, named by CI with pull_policy never — [[ci-tool-images-nix]]
    ./kestra-task-images.nix # the same mold at the exec sandbox's socket: the flows' task image into podman-in-a-container, because Kestra cannot pull by digest — [[kestra-task-images-loaded]]
    ./power.nix # amd-pstate EPP posture: stop millisecond background wakeups buying a 5.09 GHz boost (measured −10% idle draw)
  ];

  # Unfree packages, by NAME and nothing else — the first in any host closure
  # (2026-08-26, [[service-shape-migrate-claude-usage]]). `claude-code` is the official
  # Claude CLI, a binary Anthropic ships under its own terms; the claude-usage container
  # runs it for OAuth refresh and the claude container for every generation (the same
  # binary the docker pods installed from npm, so the posture is unchanged — only the eval
  # gate is new). Widen this list, never replace it
  # with allowUnfree = true: an unfree package arriving by transitive dependency should
  # fail eval and be named here on purpose.
  nixpkgs.config.allowUnfreePredicate = pkg: builtins.elem (lib.getName pkg) [ "claude-code" ];

  # CPU microcode from the OS ([[microcode-on-press]], 2026-09-02): the AMD blob is
  # prepended to the initrd and loaded early at every boot, so it moves with the press
  # like any other package. An initrd change is a reboot-required landing (ADR-0021) —
  # the press's ladder activates it. The license (`unfreeRedistributableFirmware`)
  # carries no `free` attribute, so it needs no entry in the unfree list above (measured).
  hardware.cpu.amd.updateMicrocode = true;

  # A pod's paths are the internet and the mesh ports NetBird grants it; the LAN in
  # between is denied, with no exception (ADR-0068). This started as a device list aimed
  # at the OC200 / router / switch web stacks — and that list was incomplete the day it
  # shipped, because the switch answers on a second management leg the controller's
  # inventory never reports. Containers get no P2P: the one LAN-direct peer any sidecar
  # had (githubpi, 471µs) now relays like every other. msa2 <-> nas <-> kopia is host
  # traffic and never traverses this FORWARD chain. See the module header.
  manamesh.containerEgress.enable = true;

  # Collect only what someone is looking at. The hub pod's nginx records each /api/*
  # request into /var/lib/hub-demand (its one writable mount), and every collector
  # below carries an ExecCondition against it — so an unwatched panel costs nothing.
  # The page's own poll IS the signal; nothing new is asked of the browser.
  manamesh.hubDemand.enable = true;

  # Omada stats export for the hub's network card: refreshes
  # /var/lib/omada-stats/latest.json every 2 min. Inventory/health from the OC200's
  # Open API, WAN throughput from the gateway's SNMP counters (the Open API has no
  # throughput endpoint on ANY controller version). See docs/runbook-omada-stats.md.
  manamesh.omadaStats.enable = true;
  # …and the hourly stranger check on HouseWiFi (36) and network 31, through the same
  # Viewer app: a device control/lan/members.nix does not name is paged on ntfy (LAN #15).
  manamesh.omadaStats.strangers.enable = true;

  # msa2 vitals + job board for the hub's dashboard card: /var/lib/hoststats/latest.json
  # every 30 s (cpu/load/ram/temp, the /tank NFS canary, deploy + kopia unit states,
  # container top-list). File-contract sibling of omadaStats above.
  # (Corrected 2026-08-17: this line claimed nixcache too. hoststats.nix has never
  # mentioned it — and a nixcache UNIT state would have said nothing anyway, since
  # nixcache-build exits 0 by design. The builder's real verdict is nixcache-reporter.nix.)
  manamesh.hostStats.enable = true;

  # Daily 06:12 UTC WAN capacity measurement (~25 s deliberate saturation); the
  # 14-day mean feeds the hub's per-direction saturation colors via omada-stats'
  # wan.ref_* embed. Approved 2026-08-01 (upload chokes first on this line).
  manamesh.speedtest.enable = true;

  # Kestra running executions + upcoming schedule for the hub's jobs card
  # (1-min timer; hoststats relays /var/lib/kestra-stats/latest.json).
  manamesh.kestraStats.enable = true;

  # The two pipelines that gate a change reaching the estate: the forge's gate (whose
  # green fast-forwards `deploy`, ADR-0070) and the in-house GitLab pipelines that
  # rebuild custom images. 1-min timer; hoststats relays /var/lib/ci-stats/latest.json.
  # Both instances now; each project reads with its own read_api project token.
  manamesh.ciStats.enable = true;

  # The recording pipeline's whole story, session by session — cook, ingest,
  # transcribe (track k/n), notes, publish ([[recording-story-wall]]). 1-min
  # demand-gated timer; hoststats relays /var/lib/recording-stats/latest.json.
  # One `hub-recstats` group token over the three campaign repos.
  manamesh.recordingStats.enable = true;

  # NetBird's own status page as in-flight lanes — an open incident walks
  # investigating · identified · monitoring · resolved ([[netbird-status-on-wall]]).
  # Read every 2 min and ONLY while Gatus is red and the wall is watched (Daniel,
  # 2026-09-15); hoststats relays /var/lib/statuspage-stats/latest.json into `jobs`.
  manamesh.statuspageStats.enable = true;

  # The 3D printers' prints as in-flight lanes, read every minute from probepi's looks at the
  # printers' own MQTT ([[probepi-wall]], ADR-0093) — never demand-gated, because a refused
  # access code is also said on ntfy; hoststats relays /var/lib/bambu-stats/latest.json.
  manamesh.bambuStats.enable = true;

  # The printers' cameras, live on the hub's page ([[printer-camera-hub-stream]], ADR-0093's
  # amendment #8): one connection to each camera on probepi however many watch, on a socket only the
  # hub container sees, let go ten seconds after the last viewer leaves.
  manamesh.bambuCams.enable = true;

  # Round-trip time + jitter to 1.1.1.1 (and this host's first hop as a LAN
  # tiebreaker), for the home screen's third internet dial. The WAN rings say how much
  # of the line is in use; this says whether using it is pleasant — and the two fill
  # together exactly when the line is bufferbloated. Ten echoes two seconds apart, once
  # a minute, and ONLY while the home screen is being looked at.
  manamesh.netlat.enable = true;

  # The agenda page's feed: /var/lib/agenda-stats/latest.json every 5 min — today's
  # Google Calendar (where Reclaim.ai time-blocks every ClickUp task, so the calendar
  # carries appointments AND task work) plus Todoist's due/overdue list and every
  # Todoist project's open tasks. Reuses the mailmesh calendar.readonly token and the
  # taskmesh Todoist token; no new secrets.
  # Unlike kestraStats it does NOT relay through hoststats — /api/host is a 10 s poll.
  manamesh.agendaStats.enable = true;

  # The estate's own task queue on the wall (docs/tasks/, the board law's grammar). The
  # source is the deploy checkout this host already converges from — no network, no
  # credential, no forge — so what the wall shows is the board the estate is RUNNING,
  # which lags `main` by the fast-forward gap. Two payloads on one demand feed: the board
  # and the closed-record chronicle a [[wiki-link]] reaches into.
  manamesh.boardStats.enable = true;

  # ADR-0067 — the hub stops being read-only. A one-verb control daemon on wt0:8721
  # (the games-control shape): the wall closes a task in Todoist, then rings
  # taskmesh-sync once per minute-of-quiet so the close propagates to ClickUp and
  # Reclaim without waiting for the hourly cycle. Proven here on the cheapest verb
  # because reaper/reboot controls are expected to reuse this exact shape.
  manamesh.agendaControl.enable = true;

  # ADR-0063: docker's default address pools must NEVER overlap the LAN again. The
  # built-in default carved 192.168.0.0/16 — bridges squatted LAN VLAN 1 and the wifi
  # VLAN, shadowing real hosts (OC200, the gateway, wallpi's wired subnet, nixmain's
  # P2P path) and severing whichever container drew a squatted host's exact IP (the
  # 2026-08-01 ytqueue incident). 172.16.0.0/12 × /24 = 4096 nets; neither the mesh
  # (100.94.0.0/16) nor the LAN (192.168.0.0/16) intersects it. Landing this only
  # RESTARTS dockerd (live-restore keeps containers up); existing bridges keep their
  # old subnets until each pod is stopped (compose down frees the net) and started
  # again — the one-time attended ADR-0063 bounce.
  virtualisation.docker.daemon.settings.default-address-pools = [
    { base = "172.16.0.0/12"; size = 24; }
  ];

  # Weekly GC is fleet-wide now (modules/estate-gc.nix, ADR-0079 — same Mon 02:30
  # slot the old `nix.gc` held, widened 30d -> 90d with a keep-2 floor). This host
  # adds the docker phase: the estate's only docker host, measured 2026-08-16 at
  # 314 GB / 84% reclaimable with no GC ever ([[docker-retention-90d]]). Images are
  # pruned against a keep-set derived from the retained generations (pod-unit
  # <NAME>_IMAGE envs + literal compose pins + existing containers + a 90d
  # tag-time belt), so the prune can never remove an image a rollback needs;
  # volumes are never pruned (nb-state = mesh peer identity).
  manamesh.estateGc.docker = true;

  # Estate nix build + binary cache (ADR-0060): pre-build the fleet closures (proving
  # lanes: nixsurfer = consented, nixci = unattended) + serve the store signed on :5000
  # (wt0-only; srv_acc_nixcache policy).
  manamesh.nixcache.enable = true;

  # The one-press update job (ADR-0073/0075, [[update-one-press]]): points 0-4 — press
  # -> one commit -> gated -> merged -> deploy advanced. Button-started only; the timer
  # waits on boot-counting.
  manamesh.updatePress.enable = true;
  manamesh.updateControl.enable = true;

  # The rebuilt press (ADR-0102), as far as it is built: part 1's run — on its schedule, the
  # one line in press/roster.nix, or by hand, `systemctl start manamesh-press-prepare` — which
  # builds all six boxes' systems from their repos' main and keeps the run, and the reporter of
  # its Gatus row. No press runs until all three parts are built; the unit above is the old
  # one and is not to be pressed (Daniel, 2026-11-10).
  manamesh.press.enable = true;

  # The wall's end-imagegen button ([[imagegen-wall-release]], ADR-0067's 2026-09-27 amendment):
  # the fourth wall verb and the first off the mesh — a socket systemd owns, mounted into the hub
  # container alone, so it needs no port, no policy and no bearer.
  manamesh.imagegenControl.enable = true;

  # The visibility pair `manamesh-stop-pods.service` never switches off: the hub (the wall
  # must survive whatever is happening) and ntfy (the pager). Declared HERE and not inside
  # the press's own block, because the pair is a property of the HOST — the wall and the
  # pager live on msa2 — and every caller of the stop unit wants them kept: the press's
  # 5.2, the estate's shutdown, and a hand shutdown. Hanging it off `updatePress.enable` would mean
  # turning the press off silently swept the wall and the pager into every future stop.
  # Names, not units: modules/stop-pods.nix resolves each to its current dialect at eval
  # (both have moved lane once already) and fails the build if one no longer resolves.
  manamesh.stopPods.keepUp = [ "hub" "ntfy" ];

  # aarch64 build bench (ADR-0074): the one option that lets this box build aarch64
  # derivations at all; the module sets `nix.settings.extra-platforms` itself
  # (`addEmulatedSystemsToNixSandbox` defaults true), so nothing else here has to know. Since
  # 2026-11-13 it builds probepi's systems (nixcache.nix, ADR-0078's amendment of that date).
  #
  # What it costs is bounded by what probepi asks for: it is mainline, so everything with a test
  # suite comes from cache.nixos.org and qemu runs only the estate's glue and two small compiles
  # (U-Boot's fallback, sops-install-secrets). Nothing toolchain-class is emulated — the Pi 5s'
  # vendor kernel and toolchains were, which is what buildpi was for until it retired
  # ([[pi-consolidation]] #8).
  #
  # ⚠ `preferStaticEmulators` stays at its default `false`, so `/run/binfmt/<sys>` resolves
  # only in the caller's mount namespace — this reaches HOST units (nixcache-build is one)
  # and NOT docker containers. msa2's gitlab-runner is a docker executor
  # (`app/gitlab-runner/config.toml:27`), so an aarch64 CI JOB on that lane would need the
  # static emulators; the build bench does not, and buying them here would be paying for a
  # capability nothing asks for.
  boot.binfmt.emulatedSystems = [ "aarch64-linux" ];

  # Idle power posture (hosts/msa2/power.nix carries the measurement). msa2 never truly
  # idles — hoststats beats every ~5 s, plus 22 container healthchecks — and the driver
  # default answered each of those with a 5.09 GHz boost. Measured −10% idle wall draw
  # and −6.7 W off the spike ceiling, for nothing this host's workloads want.
  # NOT a thermal fix: idle Tctl moved only −1.2 °C, and the case-air proxy not at all.
  manamesh.cpuPower.enable = true;

  networking.hostName = "msa2";
  disko.devices.disk.main.device = "/dev/nvme0n1";

  # Storage health gate (ADR-0014): the NAS tank automount must survive a deploy.
  manamesh.deployPull.extraHealthChecks = "systemctl is-active --quiet tank.automount";

  # Forge deploy credential (ADR-0070) — its own sops file, the kopia/nas twin. msa2
  # needs no networking.hosts pin: it runs systemd-resolved and gets the netbird zone
  # natively (the split-horizon block below), which is how its mirror and ci-stats have
  # been reaching the forge by name since the soak.
  sops.secrets.forge_deploy_token_user.sopsFile = ../../secrets/hosts/msa2-forge.yaml;
  sops.secrets.forge_deploy_token.sopsFile = ../../secrets/hosts/msa2-forge.yaml;
  manamesh.deployPull.deployTokenUserFile = config.sops.secrets.forge_deploy_token_user.path;
  manamesh.deployPull.deployTokenFile = config.sops.secrets.forge_deploy_token.path;

  # root's console password hash (modules/base.nix, ADR-0068 #8) — a file of its own, which
  # this host alone reads.
  sops.secrets.root-password-hash.sopsFile = ../../secrets/hosts/msa2-console.yaml;

  # Push the deploy loop's verdict (converged / staged / QUARANTINED) to Gatus `deploy_msa2` —
  # quarantine visibility + the landing signal for update verification (ADR-0033 push pattern).
  manamesh.deployPull.reportToGatus = true;

  # Split-horizon mesh DNS on the HOST (Phase 7 / ADR-0025): netbird needs a resolver it can
  # program, and with systemd-resolved it pushes ~manamesh.org -> wt0 (the nixmain-proven path).
  # msa2 must resolve registry./gitlab.manamesh.org itself for deploy-time `docker pull` of
  # custom images and the mirror watcher's ls-remote. Containers are unaffected: dockerd detects the
  # 127.0.0.53 stub and hands them the real upstreams (pods never needed mesh DNS).
  services.resolved.enable = true;
  # The hardened (non-root) agent can't program resolved — polkit denies the D-Bus call and
  # :53 needs CAP_NET_BIND_SERVICE (observed live: "failed to apply DNS host manager update …
  # Permission denied"). Unharden msa2 ONLY — same root posture as nixmain's working client;
  # nas/kopia keep the sandbox (no host-side mesh DNS need there).
  manamesh.netbirdHost.hardened = false;

  # Kopia backups (ADR-0011 Phase 9): msa2 is the orchestrator + a client (DB/app state on
  # NVMe). The per-service stop->snapshot->start UNITS always exist (so the initial
  # population / restore drills run by hand); `backups.enable` only ARMS the nightly timers
  # — held OFF until the supervised initial population is done, so an unattended 03:05 can't
  # fire the multi-hour 647G Nextcloud full as a surprise. Flipped to true in PR B.
  manamesh.kopiaClient.enable = true;
  manamesh.backups.enable = true; # PR B: nightly timers armed after the supervised initial population (2026-06-14)
}
