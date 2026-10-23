# Architecture Decision Records

The load-bearing decisions behind manamesh, and why. Start with [ADR-0001](0001-record-architecture-decisions.md) for the process and template.

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-netbird-hosted-business-as-code.md) | NetBird (hosted, Business) as the mesh, managed as code | Accepted |
| [0003](0003-per-service-pod.md) | Per-service pod: app + db + nginx (TLS) + NetBird sidecar | Accepted (amended by 0073) |
| [0004](0004-all-mesh-connectivity.md) | All-mesh connectivity; host vs. sidecar planes; per-box subnets; pinned UDP 51820; microseg | Accepted (amended 2026-10-15 — the direct lane is every estate network's, the Pis' own Wi-Fi included, not the triangle's alone; networks numbered by how a device attaches; the 51820 allow is a switch rule; 2026-10-16 — the power plugs join 36, and the management LAN answers the admin port alone; 2026-10-17 — the router answers the networks as their gateway alone, over IPv4; 2026-10-18 — the smart-home network gives each device a key of its own, and a stranger on 36 or 31 is paged; 2026-10-23 — the gear's doors are watched from a box on each network, and an open one is paged) |
| [0005](0005-pure-mesh-exposure-split-horizon-dns.md) | Pure-mesh exposure + split-horizon private DNS | Accepted |
| [0006](0006-in-house-tls-acme-dns01-wildcard.md) | In-house TLS via NixOS `security.acme` Cloudflare DNS-01 wildcard | Accepted |
| [0007](0007-container-runtime-compose-systemd.md) | Container runtime: plain compose run by a NixOS systemd module | Accepted (amended by 0073, 0075) |
| [0008](0008-gitops-deploy-pull-runner.md) | GitOps / deploy: self-hosted runner pull + `autoUpgrade` heartbeat | Accepted (amended by 0020) |
| [0009](0009-secrets-sops-nix.md) | Secrets via sops-nix + Yubikey-backed admin & recovery keys | Accepted |
| [0010](0010-image-pinning-renovate.md) | Image version pinning + Renovate | Accepted, pinning half only — Renovate half superseded by 0073 (2026-08-18; amended by 0049) |
| [0011](0011-backups-kopia.md) | Backups with Kopia: graceful stop/start, msa2-orchestrated | Accepted (amended by 0021, 0045) |
| [0012](0012-nginx-standard-proxy.md) | nginx is the standard reverse proxy / TLS terminator | Accepted (2026-09-17: every estate nginx makes browsers re-check a page before reusing it) |
| [0013](0013-access-control-model.md) | Access-control model: group taxonomy, policy structure, setup-key membership | Accepted (amended by [0089](0089-nixsurfer-second-admin-station.md); amended 2026-10-17 — `res_*`, the group of a network resource, and a policy per resource) |
| [0014](0014-storage-layout.md) | Storage layout: ZFS mirrors, NFS over the mesh, data placement | Accepted |
| [0015](0015-observability-alerting.md) | Observability and alerting (planned) | Superseded by 0033 |
| [0016](0016-repository-and-nix-layout.md) | Repository & multi-host Nix layout | Accepted (amended by 0028, 0045, 0052) |
| [0017](0017-custom-image-build-and-gitlab-storage.md) | Custom-image build & publish + GitLab storage | Accepted — build mechanism, canary and deploy-token pull path retired 2026-09-03/04 ([[registry-machinery-retire]]); the GitLab storage layout stands (amended by 0020, 0073, 0075) |
| [0018](0018-gitops-reconciliation-model.md) | GitOps reconciliation model | Accepted (amended by 0020/0021/0022/0070; the 2026-07-22 image pre-pull retired 2026-09-04) |
| [0019](0019-netbird-from-unstable-overlay.md) | NetBird from nixpkgs-unstable via overlay, CLI-only | Accepted |
| [0020](0020-gitops-engine-decoupled-deploy-path.md) | GitOps engine: deploy path decoupled from the estate (Actions gate + pull loop + Pi terraform) | Accepted (amended by 0022/0070; 2026-09-14 a quarantine names the sha's own fault) |
| [0021](0021-reboot-required-updates-orchestration.md) | Reboot-required updates: staged boot + storage-aware orchestration | Proposed (amended by 0073; 2026-09-14 the finalize no longer quarantines its booted generation) |
| [0022](0022-mesh-auto-reconcile.md) | Mesh control plane auto-reconciles from git | Accepted |
| [0023](0023-public-dns-transactional-email.md) | Public DNS for transactional email (the one public footprint) | Accepted |
| [0024](0024-self-hosted-github-runner-build-gate.md) | Self-hosted GitHub runner on msa2 for a fast build gate (with cloud fallback) | Superseded by 0057 (amended by 0070) |
| [0025](0025-monorepo-mirror-and-registry-pull-path.md) | Monorepo mirror into GitLab + deploy-time registry pull path | Accepted — the mirror stands; the registry pull path retired 2026-09-04 ([[registry-machinery-retire]]; amended by 0070) |
| [0026](0026-break-glass-fleet-shutdown-reaper.md) | Break-glass fleet shutdown: the reaper Pi (power-on = graceful estate poweroff) | Accepted |
| [0027](0027-recording-pipeline.md) | The recording pipeline: Craig → campaign repos → published sites | Accepted (amended by 0030, 0038; amended 2026-10-07 — a session stuck for good holds a Gatus row red until somebody acts; audio that comes back as nothing fails the transcription) |
| [0028](0028-livekit-foundry-av-stack.md) | The A/V stack: LiveKit SFU + Foundry world instances | Accepted (amended by 0052) |
| [0029](0029-matrix-friends-only-comms.md) | Matrix: friends-only Synapse + Element X, calls on the estate SFU | Accepted (amended by 0030, 0048) |
| [0030](0030-obsidianai-assistant.md) | obsidianai: agentic Matrix→Claude-Code vault assistant | Accepted (amended by 0034, 0038, 0055; amended 2026-09-16 — each run offered only its profile's tools, and no auto-memory; amended 2026-10-03 — a push that loses the race for main is rebased and pushed again, and no git command downloads an LFS file) |
| [0031](0031-custom-image-pin-bot.md) | Automated custom-image digest pins (pin-bot) | Superseded by 0073 (2026-08-18; was amended by 0049) |
| [0032](0032-gitlab-ce-to-ee-migration.md) | GitLab CE → EE migration (same version, EE-Free) | Accepted |
| [0033](0033-observability-gatus-ntfy.md) | Observability & alerting: Gatus on the Pi + ntfy + Mailgun | Accepted (supersedes 0015) |
| [0034](0034-obsidianai-infra-readonly.md) | obsidianai read-only "infra" profile (chat about this config over Matrix) | Accepted (amends 0030; amended 2026-09-16 — the tools layer was not in force) |
| [0035](0035-vaultwarden-password-manager.md) | Vaultwarden: a self-hosted password manager on the mesh | Accepted |
| [0036](0036-nextcloud-previews.md) | Nextcloud server-side previews + custom image (laptop-fleet thumbnails) | Accepted |
| [0037](0037-mullvad-exit-node.md) | Mullvad exit node: opt-in egress obfuscation for Daniel's devices | Accepted (scoped exception to 0005; amended by [0089](0089-nixsurfer-second-admin-station.md)) |
| [0038](0038-agentic-recording-notes.md) | Agentic recording notes via the obsidianai job portal | Accepted (amends 0027, 0030; amended 2026-10-03 — a lost push race is rebased, no longer a failed job) |
| [0039](0039-msa2-igpu-vaapi.md) | msa2 integrated GPU (Radeon 610M) as a shared VAAPI host capability | Accepted |
| [0040](0040-jellyfin-media-server.md) | Jellyfin: a self-hosted media server on the mesh | Accepted |
| [0041](0041-kestra-orchestration.md) | Kestra: declarative workflow orchestration on the mesh | Accepted |
| [0042](0042-ytqueue-youtube-portal.md) | ytqueue: a sequential YouTube download-job portal | Accepted (amended by 0064; 2026-09-17 no app login under YTPTube 2.7, its bundled provider held off) |
| [0043](0043-tts-portal.md) | tts: a self-hosted text-to-speech job portal on the mesh | Accepted |
| [0044](0044-taskmesh-task-sync.md) | taskmesh: bidirectional task sync with a git-markdown hub | Accepted |
| [0045](0045-on-demand-game-servers.md) | On-demand game servers: manual-start pods, a games dashboard, and an idle reaper | Accepted (amends 0011, 0016; amended by 0052, 0058) |
| [0046](0046-mailmesh-gmail-automation.md) | mailmesh: Gmail sorting on Kestra + agentic daily digest on the portal | Proposed (amended 2026-09-16 — the email lane's tool limit enforced) |
| [0047](0047-edgewalk-ci-artifact-archive.md) | edgewalk CI artifact archive: Kestra → host folder → Nextcloud external storage | Accepted |
| [0048](0048-whatsapp-bridge.md) | WhatsApp bridging: mautrix-whatsapp appservice inside the matrix pod | Accepted (amends 0029) |
| [0049](0049-tiered-update-automation.md) | Tiered update automation: t0/t1/t2 queue + the update train | Superseded by 0073 (2026-08-18; amends 0010, 0031; was amended by 0056, 0071) |
| [0050](0050-fable-first-portal-model-policy.md) | Fable-first portal model selection with scoped-usage fallback | Accepted (amends 0030, 0038; amended by 0051) |
| [0051](0051-per-room-model-selection.md) | Per-room model selection commands + the 95% Fable guard | Accepted (amends 0050) |
| [0052](0052-foundry-on-demand.md) | Foundry joins the on-demand game platform: dashboard worlds, runtime license exclusion | Accepted (amends 0016, 0028, 0045; amended by 0058) |
| [0053](0053-matrix-media-retention.md) | Matrix media retention: expire local media unaccessed for a year | Accepted |
| [0054](0054-nextcloud-trash-retention.md) | Nextcloud trash-bin retention: purge trashed files after 180 days | Accepted |
| [0055](0055-obsidianai-transcription-lane.md) | obsidianai: the transcription lane no longer waits for the claude lane | Accepted (amends 0030; amended by 0087 — a third lane, speech) |
| [0056](0056-daily-update-cadence-safe-t1.md) | Daily update cadence + safe-t1 handover (the train's second dial) | Superseded by 0073 (2026-08-18; amends 0049; was amended by 0059) |
| [0057](0057-dedicated-ci-host-nixci.md) | Dedicated CI host: every manamesh workflow runs on nixci | Accepted (supersedes 0024; amended by 0070) |
| [0058](0058-hand-rolled-games-dashboard.md) | Hand-rolled games dashboard: OliveTin retired | Accepted (amends 0045, 0052) |
| [0059](0059-ai-trio-build-input-automerge.md) | claude-code CLI discovery + AI-trio build-input automerge (the train's third dial) | Superseded by 0073 (2026-08-18; amends 0049, 0056) |
| [0060](0060-estate-nix-build-cache.md) | Estate nix build + binary cache: msa2 pre-builds fleet closures, harmonia serves them | Accepted (amended by 0074) |
| [0061](0061-structure-first-automerge-widening.md) | Structure-first automerge widening: verification depth buys train freedom | Superseded by 0073 (2026-08-18; its verification structures stand) |
| [0062](0062-wallpi-wall-display-host.md) | wallpi: Raspberry Pi 5 wall-display host (aarch64, standalone repo) | Accepted (amended by 0074) |
| [0063](0063-docker-pool-renumbering.md) | Docker address pools renumbered off the LAN (172.16/12) | Accepted |
| [0064](0064-media-rescan-doorbell.md) | media rescan: a doorbell and a backstop replace the 5-minute NFS poll | Accepted (amends 0040, 0042) |
| [0065](0065-per-target-update-machinery.md) | Per-target update machinery: every manual lane earns automation or detection | Accepted — Renovate/train mechanisms retired 2026-08-18 (0073); standing policies carry into the press; kestra held on 1.x 2026-09-13 until its 2.0 migration; 2026-09-28 — the landing bar counts from the landing's boot and a red fails it at once |
| [0066](0066-fast-follow-train.md) | Fast-follow train: drain sessions, serial merges, per-class soak | Superseded by 0073 (2026-08-18) |
| [0067](0067-hub-control-plane.md) | The hub gains a control plane (and it writes to a spoke, not the hub repo) | Accepted (amended 2026-09-27 — a fourth verb, imagegen's release, on a unix socket only the hub container sees, with no bearer) |
| [0068](0068-container-lan-default-deny.md) | Containers are denied private address space — no LAN path, no exception | Accepted (amended 2026-08-04 — the scope is containers; 2026-08-29 — no local path between two workloads; 2026-09-29 — a container calls its own host on the mesh's port only; 2026-10-14 — a host's own LAN side takes the mesh's port only, on the flake hosts and then the five box repos; root logs in at the flake hosts' consoles, sshd refuses every password; every box's LAN side read back against the same rule; 2026-10-16 — what a box forwards from the LAN read back too; every box's FORWARD policy is DROP, and read back) |
| [0069](0069-attended-update-sessions.md) | Attended update sessions — discovery at the button | Superseded by 0073 (2026-08-18; the attended-press principle carries forward; amends 0056, 0066) |
| [0070](0070-self-hosted-forge-for-architecture-repos.md) | Self-hosted forge: architecture repos move to GitLab EE on a dedicated Pi | Accepted (amends 0018, 0020, 0024, 0025, 0057; extends 0062; amended by 0071, 0074; 2026-09-14 flake-check builds with nixVersions.latest; 2026-10-14 nixci is reached over the mesh or at its console, not the LAN) |
| [0071](0071-touch-driven-update-ownership.md) | Touch-driven updates: one press opens every lane; the forge pair gets an owner | Superseded by 0073 (2026-08-18 — the pair lane retired with the train; amends 0049, 0070; anchors 0069) |
| [0072](0072-mesh-brokering-canary.md) | Mesh brokering canary: a restarted scratch peer is the probe | Accepted (extends 0013, 0033) |
| [0073](0073-service-shapes-nix-native.md) | Service shapes: the estate goes nix-native, and one press updates it | Accepted (amends 0003, 0007, 0010, 0017, 0021, 0031, 0049; anchors 0013, 0020, 0060; amended by 0075, 0080) |
| [0074](0074-aarch64-builder-and-cache.md) | aarch64 hosts: what a builder and a cache actually buy | Accepted (amends 0060, 0062, 0070; anchors 0013, 0020, 0073) |
| [0075](0075-store-built-images.md) | Store-built images: the image is a nix derivation, docker stays the runtime | Accepted (amends 0007, 0017, 0073; anchors 0013, 0060; amended by 0080 — docker is now the lane-2 runtime, not the only one; amended by 0085 — minecraft is no longer the single hand-moved image) |
| [0076](0076-watch-tower-watchpi.md) | The watch-tower moves to watchpi — a mainline-NixOS Pi 3 | Accepted (amends 0008, 0019, 0022, 0033; anchors 0026, 0062, 0070, 0074) |
| [0077](0077-buildpi-native-aarch64-builder.md) | buildpi — the native aarch64 builder on the freed Pi 5 | Accepted (amends 0060, 0074; anchors 0013, 0062, 0070, 0076) |
| [0078](0078-pi-lane-prebuilt-systems.md) | The Pi lane — buildpi evals and builds, every aarch64 box downloads | Accepted (amends 0060, 0074, 0077; anchors 0020, 0062, 0076) |
| [0079](0079-estate-garbage-collection.md) | Estate garbage collection — 90 days, keep two, one clock, wall-visible | Accepted (amends 0073; anchors 0011, 0018, 0067, 0075) |
| [0080](0080-two-lane-service-shapes.md) | Two service lanes: nspawn NixOS containers where a nix path exists; store-built images for the rest | Accepted, spike-gated on [[nspawn-first-container]] (amends 0073, 0075; anchors 0003, 0013, 0060, 0068; amended 2026-09-27 — lane 2 is the default for a new service, lane 1 only on a big advantage; amended 2026-09-29 — rung 0 retired, an app with no mesh identity of its own is weighed the same way) |
| [0081](0081-estate-job-contract.md) | The estate's job contract — one shape every long-running thing emits | Accepted (anchors 0062, 0067; amended 2026-09-29 — a finished record carries `ended` and holds three minutes, the wall owning how long; 2026-10-23 — a record may name the face it is drawn with, the 3D printers' print the first) |
| [0082](0082-msa2-discrete-gpu-oculink.md) | msa2 gains a discrete GPU: Radeon AI PRO R9700 over OCuLink, the kernel-only host posture | Accepted (amends 0039; anchors 0080; amended by 0083) |
| [0083](0083-gpu-consumer-shape.md) | How a service uses the GPU — one grant, one hold, one watch that cannot wake the card | Accepted (amends 0082; anchors 0014, 0033, 0067, 0080; amended by 0084 — the first consumer, the hold declared, the lane-2 grant literal; §6 amended 2026-10-13 — imagegen's weights live on the tank, read there) |
| [0084](0084-transcription-whisper-on-the-card.md) | Transcription: whisper large-v3 on the card, the CPU as its loud fallback | Accepted (amends 0027, 0083; anchors 0019, 0062, 0068, 0075, 0080, 0082) |
| [0085](0085-speech-higgs-on-the-card.md) | Speech: Higgs TTS 3 on the card, one voice per language, Kokoro the loud fallback | Accepted (amends 0043, 0075, 0083, 0084; anchors 0011, 0014, 0046, 0075, 0080, 0082; §3 amended 2026-09-13 — the engine's image moves by hand) |
| [0086](0086-manyfold-model-library.md) | Manyfold: a 3D-model library for Daniel and Robin, single-user behind its mesh group | Accepted (anchors 0011, 0013, 0014, 0042, 0075, 0080; §4 amended 2026-09-13 — the library dataset deduplicates) |
| [0087](0087-obsidianai-answers-read-aloud.md) | obsidianai reads its answers aloud on request: `!tts`, a voice per language, a speech lane | Accepted (amends 0055; anchors 0030, 0043, 0046, 0051, 0083, 0085; amended 2026-10-03 — an answer is rewritten for listening by one Opus turn before it is read) |
| [0088](0088-imagegen-comfyui-session-on-the-card.md) | Image generation: ComfyUI on the card as a session, behind a door for Daniel alone | Accepted (amends 0003, 0075, 0083; anchors 0011, 0013, 0014, 0080, 0082, 0085, 0086; §2 amended 2026-09-27 — six hours idle, five minutes after the tab, and the wall ends a session; §7 amended 2026-10-13 — the weights live on the tank) |
| [0089](0089-nixsurfer-second-admin-station.md) | nixsurfer becomes the estate's second admin station | Accepted (amends 0013, 0037; anchors 0002, 0009, 0070; amended 2026-10-02 — the two stations hold the same mesh groups; 2026-10-17 — SSH into nixsurfer is allowed) |
| [0090](0090-authentik-sign-in-service.md) | Authentik: one sign-in for the estate's apps, behind two doors, and no GitLab ever | Accepted (anchors 0080, 0075, 0013, 0089, 0068, 0033, 0011, 0023, 0009; amended 2026-09-27/28 — only declared accounts, the seats' user name, the base URL, the press's line moves, mail for reset links only, the reset by mail, every version move walked and waited for, SilverBullet the first app with its address sent as verified, and every move walked in the gate before it merges) |
| [0091](0091-silverbullet-pages-written-together.md) | SilverBullet: Markdown pages written together, behind its own login | Accepted (anchors 0080, 0075, 0088, 0013, 0068, 0090, 0033, 0011, 0014; amended 2026-09-28 — no plain-http `/.proxy`; 2026-10-04 — git-lfs bound into the seats, the image unchanged; 2026-10-11 — the recipe's image runs in the gate and carries a landing bar, the look heals a failed sync status) |
| [0092](0092-silverbullet-sync-vault-and-twin.md) | silverbullet-sync: a vault repo and its SilverBullet twin, kept equal by a worker of its own | Accepted (anchors 0080, 0075, 0091, 0030, 0013, 0068, 0033, 0011, 0014; amended 2026-10-04 — the account also reads the monorepo mirror, and the hooks send a fixed body; the Gatus row exists, a failed pass is tried again, a late message is not a lost one; 2026-10-11 — code reaches a twin from SilverBullet alone: the worker turns away a file that brings a `space-lua` or `space-style` block, an inline `${…}` or a plug the twin does not hold) |
| [0093](0093-probepi-printers-peer-on-the-smart-home-wifi.md) | probepi: the printers' Pi 3 on the smart-home Wi-Fi, a host-class box of its own repo that runs from its SD card | Accepted (anchors 0004, 0068, 0076, 0078, 0013, 0070, 0026; amended 2026-10-17 — the routing: a NetBird Network probepi routes, a policy per printer, the relay stays; 2026-10-22 — the printers on the wall: probepi reads them over their own MQTT, msa2 fetches the reading; 2026-10-23 — a print is followed on the line until it ends) |
| [0094](0094-nextcloud-learns-of-writes-behind-its-back-from-a-ringer.md) | Nextcloud learns of files written behind its back from a ringer | Accepted (anchors 0088, 0064, 0033, 0068, 0014) |
| [0095](0095-obsidianai-agent-box.md) | obsidianai's agent runs in a small VM of its own, one per run, behind two doors | Proposed — Daniel's calls of 2026-10-23, built in sessions 20–27 of [[obsidianai-agent-sandbox]] (amends 0030, 0055, 0068, 0080 as the build lands; anchors 0033, 0034, 0038, 0045, 0046, 0063, 0067, 0075) |

All ADRs are Accepted except ADR-0015/0024 (superseded by ADR-0033/0057) and ADR-0021/0046/0095 (Proposed). New significant decisions are added here as numbered ADRs (ADR-0001 has the process); a decision that revises an earlier one keeps both (the old ADR gets an "amended by" note, the new one an "Amends" header).
