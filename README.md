# manamesh

One repository for a small home estate of self-hosted services — Nextcloud, GitLab, Matrix, a D&D recording pipeline, an AI vault assistant, and more — shared with a handful of friends over a private **NetBird** mesh. There is **no public attack surface**: services publish no public DNS and open no ports, and you reach them only as an authorized peer on the mesh. Everything is **declarative NixOS + Docker** and **GitOps** — the estate is changed by merging to `main`, after which the hardware converges itself.

Every load-bearing choice — with its reasoning, alternatives, and consequences — is written down as an **Architecture Decision Record** in [`docs/adr/`](docs/adr/) ([index](docs/adr/README.md); start at [ADR-0001](docs/adr/0001-record-architecture-decisions.md)). This README summarizes those decisions and maps the repo; **the ADRs are the source of truth.**

## Architecture

### Mesh, not the internet

- The mesh is **NetBird (hosted, Business)**, configured entirely as Terraform — groups, setup keys, policies, DNS, and posture checks ([ADR-0002](docs/adr/0002-netbird-hosted-business-as-code.md)). The dashboard is break-glass only and is auto-reverted on the next reconcile ([ADR-0022](docs/adr/0022-mesh-auto-reconcile.md)).
- Services are reachable **only over the mesh**, under friendly `*.manamesh.org` names served by **split-horizon** NetBird DNS to authorized groups — no public records, no open ports ([ADR-0005](docs/adr/0005-pure-mesh-exposure-split-horizon-dns.md)). The estate's single standing public footprint is transactional-email DNS ([ADR-0023](docs/adr/0023-public-dns-transactional-email.md)).
- Access is a **capability-group model** over default-deny: identity groups (`host_*`, `scar_*`, `frd_*`) are granted reach through capability groups (`acc_*`, `srv_acc_*`), one policy per protocol, with per-audience device **posture floors** ([ADR-0013](docs/adr/0013-access-control-model.md)). Traffic rides two planes — host agents for infrastructure, per-service sidecars for service traffic — over pinned WireGuard, with a micro-segmented underlay beneath the overlay ([ADR-0004](docs/adr/0004-all-mesh-connectivity.md)).

### Services are pods

- Each service is a **pod**: the app + its database + an nginx TLS terminator + a NetBird **sidecar**, sharing one network namespace; the sidecar is that service's only mesh peer ([ADR-0003](docs/adr/0003-per-service-pod.md)). nginx is the one reverse proxy and TLS terminator everywhere ([ADR-0012](docs/adr/0012-nginx-standard-proxy.md)).
- TLS is **browser-trusted but never public**: a single in-house `*.manamesh.org` wildcard from Let's Encrypt via ACME **DNS-01**, bind-mounted read-only into each pod ([ADR-0006](docs/adr/0006-in-house-tls-acme-dns01-wildcard.md)).
- Containers run as **plain `compose.yaml`** driven by a generic NixOS systemd module — the compose file is the real, runnable source of truth, and a host turns a service on with one `enable` line ([ADR-0007](docs/adr/0007-container-runtime-compose-systemd.md), [ADR-0016](docs/adr/0016-repository-and-nix-layout.md)).

### GitOps that can't brick itself

- The deploy path is deliberately **decoupled from the estate it deploys** ([ADR-0020](docs/adr/0020-gitops-engine-decoupled-deploy-path.md)): a **secret-less** GitHub Actions gate runs `nix flake check` — which *builds* every host's toplevel, not just evaluates it — and fast-forwards a `deploy` branch (fast build on the dedicated self-hosted `nixci` runner, cloud fallback; [ADR-0057](docs/adr/0057-dedicated-ci-host-nixci.md)). Each host then **pulls and rebuilds** that branch — poked by the forge within seconds of the fast-forward, with a 30-minute fallback timer, and waiting out a briefly dark forge (16 × 30 s before the unit fails by name — forgepi reboots itself after every landing, [[forge-away-puller-reds]]) — with a detached apply, storage-aware health-check, and **auto-rollback** ([ADR-0008](docs/adr/0008-gitops-deploy-pull-runner.md)). The always-on Pi applies the mesh Terraform on its own timer ([ADR-0022](docs/adr/0022-mesh-auto-reconcile.md)). No part of the loop depends on a box it deploys.
- Reconciliation is tiered: **hosts pull-only**, **mesh plan-then-apply**, **containers self-heal** via restart policy ([ADR-0018](docs/adr/0018-gitops-reconciliation-model.md)). Reboot-required changes (kernel, initrd, dbus) are **staged and orchestrated** in a maintenance window — never live-switched ([ADR-0021](docs/adr/0021-reboot-required-updates-orchestration.md)).
- Every pod image is **a nix derivation** — a vendor image declared as a `pullImage` recipe pinned by digest, or an image built from the package set — loaded from the store at pod start ([ADR-0075](docs/adr/0075-store-built-images.md)); no compose file carries a hand-typed pin since 2026-09-02. Both CI tool images are nix builds too since 2026-09-03 — the recording pipeline's `dnd-worker` and the campaign sites' `quartz-builder` (Quartz at a pinned rev with its npm closure baked in) — docker-loaded onto msa2's daemon by a loader unit at every converge and named by the CI templates under a fixed tag with `pull_policy: never`, no registry in the path ([[ci-tool-images-nix]], [[ci-image-quartz-builder]]); the forge gate itself runs in nixci's runner default since 2026-09-04 — `forge-gate:nix`, a nix build of nixci's own nixpkgs with static tools outside `/nix`, loaded on that box at every converge over a `/nix` volume that is only a cache ([[gate-image-nix-cache]], ADR-0070 §5's amendment) — so no gated repo names a job image; nothing builds an image on GitLab CI any more, and the rootless-BuildKit-to-registry lane is retired — its build role and push canary on 2026-09-03, its deploy-token pull path on 2026-09-04 after a full press ran green without the token; the registry stays live, unused ([ADR-0017](docs/adr/0017-custom-image-build-and-gitlab-storage.md), [ADR-0025](docs/adr/0025-monorepo-mirror-and-registry-pull-path.md); [[registry-machinery-retire]]). The old update machinery (Renovate, the tiered update train, the pin-bot) was retired 2026-08-18 per [ADR-0073](docs/adr/0073-service-shapes-nix-native.md); its replacement — **the press**, a wall button that emits one commit per repo moving flake inputs and every declared image recipe together, then activates the estate under one backup + reboot ladder — is live ([update-guide.md](update-guide.md); the arc's record is docs/tasks/done/estate-nix-native.md). GitLab itself updates by press along its official upgrade path, one legal hop at a time ([ADR-0075's amendment](docs/adr/0075-store-built-images.md)); every other recipe moves by the press's walker since 2026-09-03 (a tracked tag or a version-tag shape per recipe), and the CI, runner and Kestra job images by the same walk since 2026-09-04 (a `# tracked:` marker on the line; the declared-pin lint holds every image line to a marker and its waiver list is empty); the arc closed 2026-09-06 on a proof press whose receipt named every surface as moved, current, or held with a reason ([[autoupdate-proof-press]]) — **one press moves everything but minecraft**, proven; since 2026-09-13 the Higgs speech engine's image moves by hand too, by Daniel's rule for it — updates that don't break the setup or are needed for security ([ADR-0085](docs/adr/0085-speech-higgs-on-the-card.md) §3) — and since 2026-09-17 so does the imagegen engine's, with ComfyUI's source and its wheel tree ([ADR-0088](docs/adr/0088-imagegen-comfyui-session-on-the-card.md) §3); and the Kestra engine is held on 1.x, moved by hand, until its 2.0 migration — 2.0's CLI dropped the command the gate validates flows with ([[kestra-2-migration]], ADR-0065's 2026-09-13 amendment).

- **aarch64 boxes never build their own updates** ([ADR-0078](docs/adr/0078-pi-lane-prebuilt-systems.md), the Pi lane, live 2026-08-22): **buildpi** evals and builds each Pi repo's complete system natively, msa2 pulls it over ssh and harmonia serves it msa2-signed, and the box downloads with `--max-jobs 0` (compiling is impossible by construction) and switches — a converge costs the 1 GB class ~25 s and ~67 MB instead of 7½ min and a swap storm. The press merges the Pi repos in **round 2** — only after the x86 round (msa2/nas/kopia/nixci) has certified green, so the forge and Gatus are never being updated while they certify — and then watches each box land from its own facts, to a verdict of its own ([[press-arch-round-split]], ADR-0078 amendment 2026-08-25); the lane does the landing, with live build progress on the wall and the `pibuilder` Gatus row paging on error/staleness. Since 2026-08-25 the lane also runs the other way: **each Pi serves its own `pihealth/v1` facts on `wt0:8733`** — which system it BOOTED versus the one it has since switched to — relayed to `/api/host.pis`, so "has that box actually taken the update, and is it running it?" is a GET rather than an SSH round ([[pi-kernel-lag-visibility]], ADR-0078 §Amendment). The pin's own age rides buildpi's manifest as `vendor_locked` ([[pi-vendor-input-age]]). The three Pi 5s run the **tryboot** module (wallpi, buildpi, forgepi — 2026-08-25, [[pi-tryboot-fallback]]) and never boot an untried generation: the firmware default is the last *committed* one, `reboot-tryboot` tries a new one exactly once, and a boot that panics, hangs or fails health falls back by itself. Since 2026-08-28 every Pi **reboots itself into each landing's trial** (`tryboot-self-reboot`, once per toplevel — [[pi-self-reboot-on-kernel]]), so a kernel or initrd move takes effect without a hand — and since 2026-08-28 the vendor kernel input (`nixos-raspberrypi`, the vendor's `main`) moves by press too, release-guarded ([[pi-vendor-input-on-press]], ADR-0078 §Amendment 2026-08-28) — and since 2026-09-02 every input of every Pi repo, sops-nix included ([[pi-repos-resolve-all-inputs]]); the cost per landing is ~1 min of wall on wallpi, ~40 s of manifest on buildpi and ~4 min of forge on forgepi, and every other Pi's self-update waits that out. Break-glass = the old on-box path by hand, documented and drilled (each Pi repo's runbook).

  > `merge → CI builds every host & fast-forwards deploy → the forge pokes each host, which pulls + rebuilds (seconds; ≤30 min fallback; auto-rollback on failure); watchpi applies the mesh Terraform (~30 min)`

### Secrets

- **sops-nix**: secrets are encrypted at rest in git, decrypted **unattended at boot** by each host's age key, and edited via **two YubiKeys** (admin + recovery) plus an offline break-glass key ([ADR-0009](docs/adr/0009-secrets-sops-nix.md)). Per-service secrets live in `app/<svc>/secrets.yaml`; shared/infra secrets in `secrets/`.

### Storage & backups

- **ZFS mirrors** on `nas` and `kopia` (declarative via disko); `/tank` is served to `msa2` over the mesh by **NFSv4.2**. Databases and latency-sensitive data sit on msa2 NVMe; bulk and media on the NAS ([ADR-0014](docs/adr/0014-storage-layout.md)).
- Backups are **Kopia** with no per-engine dump logic: each service is gracefully stopped → snapshotted → started, orchestrated from msa2 into the ECC-protected `kopia` repo, on a scheduled-availability window ([ADR-0011](docs/adr/0011-backups-kopia.md)).

### Eyes, and a kill switch

- **Observability** is an *outside* observer: **Gatus** on the Pi black-box-probes every service over the mesh and watches cert expiry, while hosts push white-box health to it behind a **dead-man's switch**; alerts fan out to email (Mailgun) and self-hosted **ntfy** ([ADR-0033](docs/adr/0033-observability-gatus-ntfy.md), supersedes ADR-0015).
- **Break-glass shutdown** is physical: a normally-off **reaper Pi** that, on power-on, gracefully powers the whole fleet down in order ([ADR-0026](docs/adr/0026-break-glass-fleet-shutdown-reaper.md)).

## Services

The bread-and-butter app **Nextcloud** is a plain pod on the pattern above; **`dndlog`, `vault`, `claude-usage`, `vaultwarden`, `claude`, `obsidianai`, `exit`, `status`, `games`, `hub`, `jellyfin` and `ntfy` are lane-1 services** — nspawn NixOS containers with their NetBird client inside, no image and no sidecar ([ADR-0080](docs/adr/0080-two-lane-service-shapes.md), spike delivered 2026-08-23, vault second on 2026-08-23, claude-usage — the first running estate code — on 2026-08-26, vaultwarden — the first stateful one, its secret decrypted inside — on 2026-08-29, claude — the LLM door, the estate's most-bumped version pin retired, reachable over the mesh only — on 2026-08-30, obsidianai — the vault assistant, eight secrets in-container, two tied units, the last npm pin gone — on 2026-08-30, exit — the Mullvad exit node, the estate's only forwarding peer: a second WireGuard tunnel, policy routing and a kill switch declared inside the container, and the tunnel's first failure signal — on 2026-08-30, status — the dashboard's doorman, a pass-through to Gatus with no state and no secret, the mold's floor and the first service proven without a row of its own — on 2026-08-30, games — the friends' games dashboard: the vendor image's envsubst trick replaced by one sops-rendered nginx include line owned by the web server's user, the site and the Minecraft pack served straight from the store, the first container under a master switch — on 2026-08-30, hub — the wall itself: games' include-template twice over, and the demand contract — the first WRITABLE host contract to cross the boundary — changing hands to the inner nginx's uid on both sides — on 2026-08-30, jellyfin — the media server: the first network mount as a unit relationship and the first device across the boundary, VAAPI declared instead of clicked — on 2026-08-31, ntfy — the pager: exact version parity via the unstable input with the gate flooring the version, the module's DynamicUser wall opened by one declared door, and the cutover push-blind for ~30 measured seconds while Gatus stayed green — on 2026-08-31). **Lane 2 — docker running a nix-built image — is the default for a new service** (Daniel, 2026-09-27: both lanes are weighed, and lane 1 wins only on a big advantage — ADR-0080's amendment): `whisper` and `tts` live there by decision (and whisper is the estate's first GPU consumer since 2026-09-09 — large-v3 on the R9700 in an engine child that lets the card sleep, the CPU as its loud fallback, the container locked down; [ADR-0084](docs/adr/0084-transcription-whisper-on-the-card.md)), and tts got there by *reversing* this ADR's own lane-1 designation, because the pod's engine ships only as an image and a shared-netns pod takes the lane of its least nix-native member. How many services follow into lane 1 is therefore an open count, not the "~15 module-ready" the first audit produced — that number came from name-matching packages rather than asking what each pod actually runs. The rest have their own ADRs:

- **GitLab** — also runs as **EE-Free** ([ADR-0032](docs/adr/0032-gitlab-ce-to-ee-migration.md)) and doubles as the in-house image-build + registry engine ([ADR-0017](docs/adr/0017-custom-image-build-and-gitlab-storage.md)).
- **Matrix** — friends-only Synapse with federation off and Element Call routed to the estate's own SFU ([ADR-0029](docs/adr/0029-matrix-friends-only-comms.md)).
- **A/V stack** — a LiveKit SFU plus Foundry VTT world instances, with no third-party media path ([ADR-0028](docs/adr/0028-livekit-foundry-av-stack.md)).
- **Recording pipeline** — Craig records D&D sessions; GitLab CI turns each session into transcripts, LLM notes, and published sites ([ADR-0027](docs/adr/0027-recording-pipeline.md)).
- **obsidianai** — an agentic Matrix→Claude-Code assistant over the campaign vaults, with a read-only **infra** profile that answers questions about this very repo ([ADR-0030](docs/adr/0030-obsidianai-assistant.md), [ADR-0034](docs/adr/0034-obsidianai-infra-readonly.md)).
- **Manyfold** — the 3D-model library for Daniel and Robin: printable models on the NAS, backed up together with their database, single-user behind its mesh group ([ADR-0086](docs/adr/0086-manyfold-model-library.md)).
- **imagegen** — ComfyUI on msa2's card, for Daniel alone: the card's third consumer and the first used by a person, so it holds the card for a session — from his Start to six hours after his last prompt, or five minutes after the tab closes — while whisper and the speech engine wait their turn; the engine container has no network and its image moves by hand ([ADR-0088](docs/adr/0088-imagegen-comfyui-session-on-the-card.md)).

## Repository layout

```
flake.nix              nixosConfigurations.{msa2,nas,kopia}; netbird-only unstable overlay; sops devShell  (ADR-0016, 0019)
hosts/<host>/          per-host hardware + the pods and users it runs (services.nix, *-users.nix)
modules/               reusable NixOS: service-pod, netbird-host, deploy-pull, kopia-client, backup-jobs, …
app/<svc>/             one self-contained pod per service — runnable compose.yaml + config + secrets.yaml  (ADR-0003, 0007)
netbird/               Terraform for the mesh: groups, setup keys, policies, split-horizon DNS, posture     (ADR-0002, 0013)
dns/                   Terraform for the one public footprint: transactional-email DNS                      (ADR-0023)
ci/                    GitLab CI: the forge gate + the recording pipeline                                   (ADR-0027, 0070)
control/<device>/      off-estate Pis: watchpi (Gatus config; box's OS = architecture/watchpi), rpi3-reaper (kill switch) (ADR-0022, 0033, 0026, 0076)
secrets/               sops-encrypted shared/infra secrets (per-service secrets live in app/<svc>/)         (ADR-0009)
sites/                 static site sources published by the recording pipeline
docs/adr/              the decisions — start here
docs/                  the central docs shelf — placement law + index in docs/README.md
```

## Hosts & deploying

Three flake hosts, plus five standalone-repo Pis (each owns its box; this repo owns
their mesh identity and, for watchpi, the Gatus config):

| Host | Role |
|------|------|
| **msa2** | compute — runs every service pod, terminates TLS, orchestrates backups, mirrors the repo to GitLab; carries the estate's GPU, a Radeon AI PRO R9700 over OCuLink ([ADR-0082](docs/adr/0082-msa2-discrete-gpu-oculink.md); operating knowledge and rules in [`hosts/msa2/dgpu.md`](hosts/msa2/dgpu.md)) |
| **nas** | ZFS mirror + NFS server; serves `/tank` over the mesh |
| **kopia** | ZFS mirror holding the ECC-protected Kopia backup repo; wakes on a schedule |
| **wallpi** (own repo: `architecture/wallpi`) | Pi 5 kiosk driving the wall display (ADR-0062); Pi-lane consumer |
| **forgepi** (own repo: `manamesh/forgepi` on msa2's GitLab) | Pi 5 hosting the forge — GitLab EE at `forge.manamesh.org` (ADR-0070); Pi-lane consumer |
| **watchpi** (`control/`, own repo: `architecture/watchpi`) | always-on Pi 3 — applies the mesh Terraform and runs Gatus, the outside observer (ADR-0076); Pi-lane consumer |
| **buildpi** (own repo: `architecture/buildpi`) | Pi 5, the native aarch64 builder and the Pi lane's orchestrator (ADR-0077/0078): builds every Pi's system ahead of the consumer, serves the build manifest |
| **rpi3** (`control/`) | the reaper — normally off; power-on = graceful fleet shutdown |

All NixOS hosts share the baseline in `modules/base.nix` (systemd-boot, key-only SSH) and track **stable nixpkgs** (currently `nixos-26.05`) with a **netbird-only unstable overlay** ([ADR-0019](docs/adr/0019-netbird-from-unstable-overlay.md)). Day to day you don't deploy by hand — you merge, and hosts converge (see the GitOps flow above). For bootstrap or break-glass:

```sh
nixos-rebuild switch --flake .#<host>                      # existing box
nixos-anywhere --flake .#<host> --target-host root@<ip>    # fresh box
```

## Secrets (sops + YubiKey)

Secrets are sops-encrypted to the host age keys + **both YubiKeys** + the offline break-glass key (ADR-0009). ⚠️ **On nixmain, run every `sops` command inside the flake devShell** — `age-plugin-yubikey` isn't on its base `PATH`, so a bare `sops …` fails (*"age-plugin-yubikey: executable file not found"*; the local `~/.config/sops/age/keys.txt` is **not** a recipient of the service files). On **nixsurfer**, the second admin station (ADR-0089), the plugin is a system package so plain `sops …` works — but everything that opens the estate there lives in a YubiKey-opened store, so an empty `~/.ssh` or a glab token that has vanished means the store is **closed, not broken**: run `nixsurfer-unlock`. Operating either station, and the store's recovery, is [`docs/runbook-admin-station.md`](docs/runbook-admin-station.md). **Touch the YubiKey when it blinks** — decrypt/edit/set/updatekeys all need a touch; pure encrypt does not:

```sh
nix develop --command sops app/<svc>/secrets.yaml                     # edit interactively
nix develop --command sops set app/<svc>/secrets.yaml '["k"]' '"v"'  # set one key (value is JSON)
nix develop --command sops updatekeys app/<svc>/secrets.yaml          # re-key after .sops.yaml change
```

The devShell also brings `age` / `ssh-to-age` / `jq`; system-level `pcscd` must be up for the YubiKey (see `flake.nix`).

⚠️ **On a fresh clone, run `nix develop` once before your first commit.** That shellHook is what points `core.hooksPath` at `.githooks/`, so until it has run the ADR-0009 pre-commit guard is not armed and a new clone has no local secret guard at all (measured 2026-08-31 at the re-clone). Landing is guarded either way: the forge gate's `sops-guard` and `private-key-guard` jobs enforce the same two rules — ciphertext at sops-managed paths, no raw key material anywhere — for every merge, and neither depends on a local step. Since 2026-09-26 `sops-guard` asserts the harder half as well ([[sops-recipient-guard]]): every file `.sops.yaml` governs carries **exactly** the recipients its `creation_rule` declares, and no ciphertext sits outside the policy — the wrong-recipients failure that is correct ciphertext to every other check and only fails at the target box's activation. It reads public keys, so it needs no YubiKey; `tools/sops-recipients.py` is the same check by hand (`docs/runbook-sops.md` step 6).

## Where to look next

- **[`docs/adr/`](docs/adr/)** — the decisions and their rationale ([index](docs/adr/README.md)).
- **[`implementation-checklist.md`](implementation-checklist.md)** — the phased build plan and gates.
- **[`new-service-onboarding.md`](new-service-onboarding.md)** — adding a service, in either ADR-0080 lane; **[`service-offboarding.md`](service-offboarding.md)** — fully retiring one; **[`new-user-onboarding.md`](new-user-onboarding.md)** — enrolling a friend's devices.
- **[`docs/README.md`](docs/README.md)** — the documentation map: where any doc lives, how docs are written, and the index of the central shelf (runbooks, plans, reference).
- **`update-guide.md`** — the update mechanism: **the press**, live since 2026-08-18 (ADR-0073 retired the old machinery the same day). Every pod image is a recipe; the press's walker moves every recipe but minecraft and the two card engines' images — Higgs and imagegen (and, until its 2.0 migration, the Kestra engine) (parts 1 and 2, 2026-09-03: the floating-tag class, the netbird sidecar and the version-tag class); the CI and Kestra YAML homes are part 3 (docs/tasks/done/estate-nix-native.md is the arc's record — closed 2026-09-06 on the proof press, [[autoupdate-proof-press]]).
