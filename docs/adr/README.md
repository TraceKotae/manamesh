# Architecture Decision Records

The load-bearing decisions behind manamesh, and why. Start with [ADR-0001](0001-record-architecture-decisions.md) for the process and template.

> **Condensed for this public copy.** The status column gives each record's state at the cut, whether
> it was amended, and the records it amends, extends or supersedes — without the summary of every
> amendment that the private index carries. Eight long records are condensed as well — the seven the
> preface names, and ADR-0102 — and each links its full text: 0002, 0022, 0033, 0068, 0072, 0080, 0102
> and 0105. The [full index](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/README.md)
> is in the history, as the private repository had it at the cut.

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-netbird-hosted-business-as-code.md) | NetBird (hosted, Business) as the mesh, managed as code | Accepted, amended |
| [0003](0003-per-service-pod.md) | Per-service pod: app + db + nginx (TLS) + NetBird sidecar | Accepted, amended; amended by 0073 |
| [0004](0004-all-mesh-connectivity.md) | All-mesh connectivity; host vs. sidecar planes; per-box subnets; pinned UDP 51820; microseg | Accepted, amended |
| [0005](0005-pure-mesh-exposure-split-horizon-dns.md) | Pure-mesh exposure + split-horizon private DNS | Accepted |
| [0006](0006-in-house-tls-acme-dns01-wildcard.md) | In-house TLS via NixOS `security.acme` Cloudflare DNS-01 wildcard | Accepted, amended |
| [0007](0007-container-runtime-compose-systemd.md) | Container runtime: plain compose run by a NixOS systemd module | Accepted, amended; amended by 0073, 0075 |
| [0008](0008-gitops-deploy-pull-runner.md) | GitOps / deploy: self-hosted runner pull + `autoUpgrade` heartbeat | Accepted, amended; amended by 0020 |
| [0009](0009-secrets-sops-nix.md) | Secrets via sops-nix + Yubikey-backed admin & recovery keys | Accepted, amended |
| [0010](0010-image-pinning-renovate.md) | Image version pinning + Renovate | Accepted for its pinning half; the Renovate half superseded by 0073 (2026-08-18); amended by 0049 |
| [0011](0011-backups-kopia.md) | Backups with Kopia: graceful stop/start, msa2-orchestrated | Accepted, amended; amended by 0021, 0045 |
| [0012](0012-nginx-standard-proxy.md) | nginx is the standard reverse proxy / TLS terminator | Accepted, amended |
| [0013](0013-access-control-model.md) | Access-control model: group taxonomy, policy structure, setup-key membership | Accepted, amended; amended by 0089 |
| [0014](0014-storage-layout.md) | Storage layout: ZFS mirrors, NFS over the mesh, data placement | Accepted |
| [0015](0015-observability-alerting.md) | Observability and alerting (planned) | Superseded by 0033 |
| [0016](0016-repository-and-nix-layout.md) | Repository & multi-host Nix layout | Accepted, amended; amended by 0028, 0045, 0052 |
| [0017](0017-custom-image-build-and-gitlab-storage.md) | Custom-image build & publish + GitLab storage | Accepted — the build mechanism and its pull path retired 2026-09-03/04; the GitLab storage layout stands; amended by 0020, 0073, 0075 |
| [0018](0018-gitops-reconciliation-model.md) | GitOps reconciliation model | Accepted, amended; amended by 0020, 0021, 0022, 0070 |
| [0019](0019-netbird-from-unstable-overlay.md) | NetBird from nixpkgs-unstable via overlay, CLI-only | Accepted, amended |
| [0020](0020-gitops-engine-decoupled-deploy-path.md) | GitOps engine: deploy path decoupled from the estate (Actions gate + pull loop + Pi terraform) | Accepted, amended; amended by 0022, 0070 |
| [0021](0021-reboot-required-updates-orchestration.md) | Reboot-required updates: staged boot + storage-aware orchestration | Proposed, amended; amended by 0073 |
| [0022](0022-mesh-auto-reconcile.md) | Mesh control plane auto-reconciles from git | Accepted, amended; amended by 0076 |
| [0023](0023-public-dns-transactional-email.md) | Public DNS for transactional email (the one public footprint) | Accepted, amended |
| [0024](0024-self-hosted-github-runner-build-gate.md) | Self-hosted GitHub runner on msa2 for a fast build gate (with cloud fallback) | Superseded by 0057; amended by 0070 |
| [0025](0025-monorepo-mirror-and-registry-pull-path.md) | Monorepo mirror into GitLab + deploy-time registry pull path | Accepted — the mirror stands; the registry pull path retired 2026-09-04; amended by 0070 |
| [0026](0026-break-glass-fleet-shutdown-reaper.md) | Break-glass fleet shutdown: the reaper Pi (power-on = graceful estate poweroff) | Accepted, amended — the reaper Pi retired 2026-11-08; since 2026-11-14 the wall's button starts the ordered shutdown, and forgebee runs it |
| [0027](0027-recording-pipeline.md) | The recording pipeline: Craig → campaign repos → published sites | Accepted, amended; amended by 0030, 0038 |
| [0028](0028-livekit-foundry-av-stack.md) | The A/V stack: LiveKit SFU + Foundry world instances | Accepted, amended; amended by 0052 |
| [0029](0029-matrix-friends-only-comms.md) | Matrix: friends-only Synapse + Element X, calls on the estate SFU | Accepted; amended by 0048, and by 0030 from 2026-06-13 to 2026-12-03 |
| [0030](0030-obsidianai-assistant.md) | obsidianai: agentic Matrix→Claude-Code vault assistant | Accepted, amended; amended by 0034, 0038, 0055 |
| [0031](0031-custom-image-pin-bot.md) | Automated custom-image digest pins (pin-bot) | Superseded by 0073 (2026-08-18); amended by 0049 |
| [0032](0032-gitlab-ce-to-ee-migration.md) | GitLab CE → EE migration (same version, EE-Free) | Accepted |
| [0033](0033-observability-gatus-ntfy.md) | Observability & alerting: Gatus on the Pi + ntfy + Mailgun | Accepted, amended; supersedes 0015; replaced by 0103 once Gatus retires |
| [0034](0034-obsidianai-infra-readonly.md) | obsidianai read-only "infra" profile (chat about this config over Matrix) | Accepted, amended; amends 0030 |
| [0035](0035-vaultwarden-password-manager.md) | Vaultwarden: a self-hosted password manager on the mesh | Accepted, amended |
| [0036](0036-nextcloud-previews.md) | Nextcloud server-side previews + custom image (laptop-fleet thumbnails) | Accepted |
| [0037](0037-mullvad-exit-node.md) | Mullvad exit node: opt-in egress obfuscation for Daniel's devices | Accepted, amended; a scoped exception to 0005; amended by 0089 |
| [0038](0038-agentic-recording-notes.md) | Agentic recording notes via the obsidianai job portal | Accepted, amended; amends 0027, 0030 |
| [0039](0039-msa2-igpu-vaapi.md) | msa2 integrated GPU (Radeon 610M) as a shared VAAPI host capability | Accepted, amended |
| [0040](0040-jellyfin-media-server.md) | Jellyfin: a self-hosted media server on the mesh | Accepted, amended |
| [0041](0041-kestra-orchestration.md) | Kestra: declarative workflow orchestration on the mesh | Accepted, amended |
| [0042](0042-ytqueue-youtube-portal.md) | ytqueue: a sequential YouTube download-job portal | Accepted, amended; amended by 0064 |
| [0043](0043-tts-portal.md) | tts: a self-hosted text-to-speech job portal on the mesh | Accepted, amended |
| [0044](0044-taskmesh-task-sync.md) | taskmesh: bidirectional task sync with a git-markdown hub | Accepted, amended |
| [0045](0045-on-demand-game-servers.md) | On-demand game servers: manual-start pods, a games dashboard, and an idle reaper | Accepted, amended; amends 0011, 0016; amended by 0052, 0058 |
| [0046](0046-mailmesh-gmail-automation.md) | mailmesh: Gmail sorting on Kestra + agentic daily digest on the portal | Proposed, amended |
| [0047](0047-edgewalk-ci-artifact-archive.md) | edgewalk CI artifact archive: Kestra → host folder → Nextcloud external storage | Accepted |
| [0048](0048-whatsapp-bridge.md) | WhatsApp bridging: mautrix-whatsapp appservice inside the matrix pod | Accepted, amended; amends 0029 |
| [0049](0049-tiered-update-automation.md) | Tiered update automation: t0/t1/t2 queue + the update train | Superseded by 0073 (2026-08-18); amends 0010, 0031; amended by 0056, 0071 |
| [0050](0050-fable-first-portal-model-policy.md) | Fable-first portal model selection with scoped-usage fallback | Accepted; amends 0030, 0038; amended by 0051 |
| [0051](0051-per-room-model-selection.md) | Per-room model selection commands + the 95% Fable guard | Accepted; amends 0050 |
| [0052](0052-foundry-on-demand.md) | Foundry joins the on-demand game platform: dashboard worlds, runtime license exclusion | Accepted, amended; amends 0016, 0028, 0045; amended by 0058 |
| [0053](0053-matrix-media-retention.md) | Matrix media retention: expire local media unaccessed for a year | Accepted |
| [0054](0054-nextcloud-trash-retention.md) | Nextcloud trash-bin retention: purge trashed files after 180 days | Accepted |
| [0055](0055-obsidianai-transcription-lane.md) | obsidianai: the transcription lane no longer waits for the claude lane | Accepted, amended; amends 0030; amended by 0087, 0095 |
| [0056](0056-daily-update-cadence-safe-t1.md) | Daily update cadence + safe-t1 handover (the train's second dial) | Superseded by 0073 (2026-08-18); amends 0049; amended by 0059 |
| [0057](0057-dedicated-ci-host-nixci.md) | Dedicated CI host: every manamesh workflow runs on nixci | Accepted, amended; supersedes 0024; amended by 0070, 0101 |
| [0058](0058-hand-rolled-games-dashboard.md) | Hand-rolled games dashboard: OliveTin retired | Accepted, amended; amends 0045, 0052 |
| [0059](0059-ai-trio-build-input-automerge.md) | claude-code CLI discovery + AI-trio build-input automerge (the train's third dial) | Superseded by 0073 (2026-08-18); amends 0049, 0056 |
| [0060](0060-estate-nix-build-cache.md) | Estate nix build + binary cache: msa2 pre-builds fleet closures, harmonia serves them | Accepted, amended; amended by 0074, 0102 |
| [0061](0061-structure-first-automerge-widening.md) | Structure-first automerge widening: verification depth buys train freedom | Superseded by 0073 (2026-08-18); its verification structures stand |
| [0062](0062-wallpi-wall-display-host.md) | wallpi: Raspberry Pi 5 wall-display host (aarch64, standalone repo) | Accepted, amended; amended by 0074, 0099 — the wall moved to wallbee on 2026-11-11 |
| [0063](0063-docker-pool-renumbering.md) | Docker address pools renumbered off the LAN (172.16/12) | Accepted |
| [0064](0064-media-rescan-doorbell.md) | media rescan: a doorbell and a backstop replace the 5-minute NFS poll | Accepted; amends 0040, 0042 |
| [0065](0065-per-target-update-machinery.md) | Per-target update machinery: every manual lane earns automation or detection | Accepted, amended — its mechanisms retired with 0073 on 2026-08-18, its standing policies carried into the press |
| [0066](0066-fast-follow-train.md) | Fast-follow train: drain sessions, serial merges, per-class soak | Superseded by 0073 (2026-08-18) |
| [0067](0067-hub-control-plane.md) | The hub gains a control plane (and it writes to a spoke, not the hub repo) | Accepted, amended |
| [0068](0068-container-lan-default-deny.md) | Containers are denied private address space — no LAN path, no exception | Accepted, amended |
| [0069](0069-attended-update-sessions.md) | Attended update sessions — discovery at the button | Superseded by 0073 (2026-08-18); the attended-press principle carries forward; amends 0056, 0066 |
| [0070](0070-self-hosted-forge-for-architecture-repos.md) | Self-hosted forge: architecture repos move to GitLab EE on a dedicated Pi | Accepted, amended; amends 0018, 0020, 0024, 0025, 0057; extends 0062; amended by 0071, 0074, 0096 |
| [0071](0071-touch-driven-update-ownership.md) | Touch-driven updates: one press opens every lane; the forge pair gets an owner | Superseded by 0073 (2026-08-18); amends 0049, 0070 |
| [0072](0072-mesh-brokering-canary.md) | Mesh brokering canary: a restarted scratch peer is the probe | Accepted, amended; extends 0013, 0033 |
| [0073](0073-service-shapes-nix-native.md) | Service shapes: the estate goes nix-native, and one press updates it | Accepted, amended; amends 0003, 0007, 0010, 0017, 0021, 0031, 0049; amended by 0075, 0080, 0101, 0102 |
| [0074](0074-aarch64-builder-and-cache.md) | aarch64 hosts: what a builder and a cache actually buy | Accepted, amended; amends 0060, 0062, 0070; amended by 0099, 0102 |
| [0075](0075-store-built-images.md) | Store-built images: the image is a nix derivation, docker stays the runtime | Accepted, amended; amends 0007, 0017, 0073; amended by 0080, 0085 |
| [0076](0076-watch-tower-watchpi.md) | The watch-tower moves to watchpi — a mainline-NixOS Pi 3 | Accepted, amended; amends 0008, 0019, 0022, 0033 |
| [0077](0077-buildpi-native-aarch64-builder.md) | buildpi — the native aarch64 builder on the freed Pi 5 | Accepted — retired 2026-11-13, once no Pi 5 was left; amends 0060, 0074 |
| [0078](0078-pi-lane-prebuilt-systems.md) | The Pi lane — buildpi evals and builds, every aarch64 box downloads | Accepted, amended; amends 0060, 0074, 0077; amended by 0101 |
| [0079](0079-estate-garbage-collection.md) | Estate garbage collection — 90 days, keep two, one clock, wall-visible | Accepted, amended; amends 0073; amended by 0096 |
| [0080](0080-two-lane-service-shapes.md) | Two service lanes: nspawn NixOS containers where a nix path exists; store-built images for the rest | Accepted, amended; amends 0073, 0075; amended by 0095 |
| [0081](0081-estate-job-contract.md) | The estate's job contract — one shape every long-running thing emits | Accepted, amended |
| [0082](0082-msa2-discrete-gpu-oculink.md) | msa2 gains a discrete GPU: Radeon AI PRO R9700 over OCuLink, the kernel-only host posture | Accepted, amended; amends 0039; amended by 0083 |
| [0083](0083-gpu-consumer-shape.md) | How a service uses the GPU — one grant, one hold, one watch that cannot wake the card | Accepted, amended; amends 0082; amended by 0084 |
| [0084](0084-transcription-whisper-on-the-card.md) | Transcription: whisper large-v3 on the card, the CPU as its loud fallback | Accepted, amended; amends 0027, 0083 |
| [0085](0085-speech-higgs-on-the-card.md) | Speech: Higgs TTS 3 on the card, one voice per language, Kokoro the loud fallback | Accepted, amended; amends 0043, 0075, 0083, 0084 |
| [0086](0086-manyfold-model-library.md) | Manyfold: a 3D-model library for Daniel and Robin, single-user behind its mesh group | Accepted, amended |
| [0087](0087-obsidianai-answers-read-aloud.md) | obsidianai reads its answers aloud on request: `!tts`, a voice per language, a speech lane | Accepted, amended; amends 0055 |
| [0088](0088-imagegen-comfyui-session-on-the-card.md) | Image generation: ComfyUI on the card as a session, behind a door for Daniel alone | Accepted, amended; amends 0003, 0075, 0083 |
| [0089](0089-nixsurfer-second-admin-station.md) | nixsurfer becomes the estate's second admin station | Accepted, amended; amends 0013, 0037 |
| [0090](0090-authentik-sign-in-service.md) | Authentik: one sign-in for the estate's apps, behind two doors, and no GitLab ever | Accepted, amended |
| [0091](0091-silverbullet-pages-written-together.md) | SilverBullet: Markdown pages written together, behind its own login | Accepted, amended |
| [0092](0092-silverbullet-sync-vault-and-twin.md) | silverbullet-sync: a vault repo and its SilverBullet twin, kept equal by a worker of its own | Accepted, amended |
| [0093](0093-probepi-printers-peer-on-the-smart-home-wifi.md) | probepi: the printers' Pi 3 on the smart-home Wi-Fi, a host-class box of its own repo that runs from its SD card | Accepted, amended |
| [0094](0094-nextcloud-learns-of-writes-behind-its-back-from-a-ringer.md) | Nextcloud learns of files written behind its back from a ringer | Accepted, amended |
| [0095](0095-obsidianai-agent-box.md) | obsidianai's agent runs in a small VM of its own, one per run, behind two doors | Accepted, amended; amends 0030, 0055, 0068, 0080 |
| [0096](0096-estate-lib-shared-code-imported.md) | The code the repos share lives once, in estate-lib, and each repo imports it | Accepted, amended; amends 0070, 0079 |
| [0097](0097-which-kernel-each-box-runs.md) | Which kernel each box runs: msa2 on the newest line, the rest on their default, the Pi 5s on their vendor's `main` for now | Accepted, amended; amended by 0099 |
| [0098](0098-imagegen-reads-a-prompts-files-beside-comfyui.md) | imagegen reads a prompt's model files beside ComfyUI, so a first load on msa2's kernel line is not paid a page at a time | Accepted |
| [0099](0099-pi5s-leave-their-vendor.md) | The Pi 5s leave their vendor: nixpkgs' newest kernel, booted from the NVMe by a loader of the estate's | Accepted, amended; amends 0062, 0074, 0097 — not carried out: the Pi 5s retired instead |
| [0100](0100-no-crucial-hardware.md) | No Crucial hardware: no Crucial drive, memory or other part enters the estate | Accepted |
| [0101](0101-one-press-one-order.md) | One press, one order: every box stages, then the press reboots them one at a time | Accepted, amended; amends 0057, 0073, 0078; amended by 0102 |
| [0102](0102-the-press-in-three-parts.md) | The press in three parts, and msa2's store feeds every box and gate | Accepted, amended; amends 0060, 0073, 0074, 0101 — a design, built from 2026-11-14 to 2026-11-29 |
| [0103](0103-prometheus-victorialogs-replace-gatus.md) | Prometheus, VictoriaLogs, Alertmanager and Grafana replace Gatus | Accepted — a design, not yet built at the cut; supersedes 0033 once Gatus retires; amends 0076 |
| [0104](0104-no-licence-no-generation.md) | No licence, no generation: a model generates on the estate only under a licence that covers Daniel's private, non-commercial use here — a licence that excludes the EU only under a grant he holds | Accepted, amended |
| [0105](0105-each-box-looks-names-up-through-a-resolver-of-its-own.md) | Each box looks names up through a resolver of its own: unbound, no public fallback but NetBird's own names, a row and a health-check line; on a box, a NixOS service on the host | Accepted, amended |

Many records are amended in place, each amendment dated in the record itself. A new significant decision
is added here as a numbered ADR (ADR-0001 has the process); a decision that revises an earlier one keeps
both — the old ADR gets an "amended by" note, the new one an "Amends" header.
