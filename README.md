# manamesh

> **About this copy.** This is a curated, read-only copy of the private monorepo that runs my
> self-hosted estate: its real configuration and its history, cut from `main` on 2026-12-06. Every
> commit is one of the private repo's, rewritten: its date, author and message are its own, save
> what was taken out of every commit or replaced in it. Taken out: the encrypted secrets; the
> session task logs under `docs/tasks/`, which by the repo's own rule are not documentation, so a
> commit that changed only those is gone, and a `[[name]]` in the docs names one of them; a few
> personal services and bulky measurement records. Replaced: the names, handles and email
> addresses of family and friends, and their devices' names, are pseudonyms; the home network's
> identifiers (Wi-Fi names, MAC addresses) are documentation values; and the name and subject of
> one private project, the research vault in `app/obsidianai/`, are stand-ins: where its fixtures
> and docs speak of a garden plan, building materials or the civil code, the private repo names
> the real subject. Some passages are also shortened. The commits on top of the cut are this copy's
> own: this preface; the ADR index and ADR-0002, 0022, 0033, 0068, 0072, 0080, 0102 and 0105
> condensed, each saying so at its top and linking its full text; and two goals of the task board,
> put back as they stood at the cut (below, «The task board»). Commit ids written into the docs, and a
> few in messages, point at the private repo and do not resolve here. It will not build as-is. It is
> here to be read.

**Three files to start with:** [ADR-0002](docs/adr/0002-netbird-hosted-business-as-code.md), the
choice of NetBird and what running it has taught me, in three dated amendments;
[`netbird/dns.tf`](netbird/dns.tf), a trade-off decided in its own comments; and
[`netbird/README.md`](netbird/README.md), how the mesh is applied, watched and measured.

## NetBird in this estate

The setup before this one ran on Tailscale, and in May 2026 I tried OpenZiti and then NetBird, each
self-hosted, for a few weeks. This estate was built on NetBird's hosted service from its first
commit, for the reasons [ADR-0002](docs/adr/0002-netbird-hosted-business-as-code.md) gives: an
open-source control plane I could host myself later, a Terraform provider that covers policies,
setup keys, DNS and posture, split-horizon DNS built in, and posture checks and peer approval on
a mid tier.

No service has a public DNS record or an open port: every path between workloads is a NetBird
policy, save a few local paths ADR-0068 names. Where to look:

| What | Where |
|---|---|
| **The mesh as code.** 108 groups, 77 one-way policies, the posture floor, DNS, networks, routes and every setup key, in OpenTofu, applied from git every 30 minutes. The dashboard is break-glass, and the next reconcile reverts it, except for account-wide settings: the provider writes that object whole and once cleared a setting it does not model, so those stay out of Terraform until it models them all. | [`netbird/`](netbird/), [ADR-0002](docs/adr/0002-netbird-hosted-business-as-code.md), [ADR-0022](docs/adr/0022-mesh-auto-reconcile.md) |
| **What the 108 groups are.** Mostly not people: the count grows with services. 33 are services, each its own peer; 25 say which devices may use a service, and 20 which services may call one; 16 are devices, 8 hosts and 5 LAN devices behind routing peers, and one is the admin group. | [`netbird/groups.tf`](netbird/groups.tf) |
| **Capability groups over default-deny.** Identity groups (`host_*` per box, `scar_*` per service, `frd_*` per person's device) reach services only through capability groups (`acc_*`, `srv_acc_*`), one policy per protocol, behind a device posture floor. | [ADR-0013](docs/adr/0013-access-control-model.md), [`netbird/policies.tf`](netbird/policies.tf) |
| **A mesh identity per service, not per host.** A NetBird sidecar in each pod's network namespace, or the client inside each NixOS container. | [ADR-0003](docs/adr/0003-per-service-pod.md), [ADR-0080](docs/adr/0080-two-lane-service-shapes.md), [`modules/service-pod.nix`](modules/service-pod.nix) |
| **Split-horizon DNS.** Friendly `*.manamesh.org` names exist only inside the mesh. NetBird hands out a whole zone to a group, not single names, so every peer in a service's audience resolves every name; zones per audience were not worth their upkeep, since names are not the boundary, policies are. | [ADR-0005](docs/adr/0005-pure-mesh-exposure-split-horizon-dns.md), [`netbird/dns.tf`](netbird/dns.tf) |
| **No LAN path for containers.** They are denied private address space. | [ADR-0068](docs/adr/0068-container-lan-default-deny.md) |
| **Watching the mesh.** A scratch peer restarted as a brokering canary; every five minutes, each NetBird client on the compute box is asked which relay it holds; 83 Gatus checks over the mesh. | [ADR-0072](docs/adr/0072-mesh-brokering-canary.md), [`hosts/msa2/mesh-relay-reporter.nix`](hosts/msa2/mesh-relay-reporter.nix), [ADR-0033](docs/adr/0033-observability-gatus-ntfy.md) |
| **A resolver of each box's own.** Only NetBird's own names fall back to a public resolver, so a box's DNS can never take it off the mesh. | [ADR-0105](docs/adr/0105-each-box-looks-names-up-through-a-resolver-of-its-own.md) |

What running it has shown me, measured on the estate:

- A client keeps the relay it is first handed until its relay connection drops, and every client is
  handed the same name, which Route 53 answers by where the asking resolver seems to be. Through public resolvers that hide the
  house, clients now and then drew Madrid or Chicago, and two peers in the house then took about 82
  or 214 ms a round trip, against 22 through Frankfurt. Each box now looks names up itself
  ([ADR-0105](docs/adr/0105-each-box-looks-names-up-through-a-resolver-of-its-own.md)).
- A power cut while the client first writes `active_profile.json` can leave the file empty, and the
  0.71.4 client then refuses to start on every boot.
- A peer restarted while the management service is unreachable cannot log in, so a routine
  restart during an outage takes that service off the mesh.

## Reported upstream

- **Linux kernel.** Since 7.2, mmap read-ahead stays off for an open file after scattered page
  faults, so a large model loads from the NAS a page at a time. I traced it to two commits and
  reported it to linux-mm and the regressions list with a 115-line program that shows it; two
  patches followed within four days ([the report](https://lore.kernel.org/all/20261105192517.228523-1-tracekotae@gmail.com/),
  [`hosts/msa2/dgpu.md`](hosts/msa2/dgpu.md)). The same day I asked stable to take an amdgpu fix for
  slow model loads on 6.18; it shipped in 6.18.63 and 6.12.117
  ([the request](https://lore.kernel.org/all/20261105192503.228363-1-tracekotae@gmail.com/)).
- **SilverBullet.** A member who could edit a synced space could write the space's `.git/config`
  and `.gitattributes` through the server's file API, and the server's own Git sync would then run
  a command of their choosing. Reported privately on 2026-10-11, fixed the next day in 2.12.1; the
  estate's own fence, built before the fix, is in [`app/silverbullet/`](app/silverbullet/).
- **Quartz.** Three bugs in how it renders links and Markdown, each fixed upstream:
  [quartz#2643](https://github.com/jackyzha0/quartz/issues/2643) with a fix proposed,
  [github-flavored-markdown#2](https://github.com/quartz-community/github-flavored-markdown/issues/2)
  and [obsidian-flavored-markdown#12](https://github.com/quartz-community/obsidian-flavored-markdown/issues/12).
- **Nix.** [NixOS/nix#16961](https://github.com/NixOS/nix/issues/16961): a download still waiting in
  curl's queue times out, and Nix then turns the whole binary cache off for a minute; with a
  reproduction ([`docs/runbook-nixcache.md`](docs/runbook-nixcache.md)).

## The task board

Two goals of the estate's task board are in [`docs/tasks/`](docs/tasks/README.md), as they stood at the
cut, scrubbed like the rest, one passage shortened, and otherwise unedited:
[boxes-stay-on-mesh](docs/tasks/boxes-stay-on-mesh.md), worked box by box, where the NetBird findings
above come from; and [monitoring-stack](docs/tasks/monitoring-stack.md), planned ahead of its build.
Start at a goal's own file — its What, Briefing and Sessions. A task's Log is working notes for the
next session, not a cold read.

## How it is run

One person, me, with heavy AI assistance (Claude Code). I set the goals and make the calls, and the
ADRs' full records and the commit messages quote them; the agents do most of the investigating,
writing and landing, under the working rules in [`CLAUDE.md`](CLAUDE.md). The safety lives in
machinery, not in trust: the forge gate builds every host's system before anything reaches `deploy`
([`ci/forge-gate.yml`](ci/forge-gate.yml)), guards refuse plaintext secrets and key material on
every merge, and the estate takes one change at a time.

Everyone at the table agreed to our D&D sessions being recorded. This also lets me share some fun
statistics from the transcripts with the players after a session.

---

<details>
<summary><b>The estate's own map</b>: the private repo's README, as it stood at the cut</summary>

One repository for a small home estate of self-hosted services — Nextcloud, GitLab, Matrix, a D&D recording pipeline, an AI vault assistant, and more — shared with a handful of friends over a private **NetBird** mesh. There is **no public attack surface**: services publish no public DNS and open no ports, and you reach them only as an authorized peer on the mesh. Everything is **declarative NixOS + Docker** and **GitOps** — the estate is changed by merging to `main`, after which the hardware converges itself.

Every load-bearing choice — with its reasoning, alternatives, and consequences — is written down as an **Architecture Decision Record** in [`docs/adr/`](docs/adr/) ([index](docs/adr/README.md); start at [ADR-0001](docs/adr/0001-record-architecture-decisions.md)). This README summarizes those decisions and maps the repo; **the ADRs are the source of truth.**

## Architecture

### Mesh, not the internet

- The mesh is **NetBird (hosted, Business)**, configured entirely as Terraform — groups, setup keys, policies, DNS, and posture checks ([ADR-0002](docs/adr/0002-netbird-hosted-business-as-code.md)). The dashboard is break-glass only and is auto-reverted on the next reconcile ([ADR-0022](docs/adr/0022-mesh-auto-reconcile.md)).
- Services are reachable **only over the mesh**, under friendly `*.manamesh.org` names served by **split-horizon** NetBird DNS to authorized groups — no public records, no open ports ([ADR-0005](docs/adr/0005-pure-mesh-exposure-split-horizon-dns.md)). The estate's single standing public footprint is transactional-email DNS ([ADR-0023](docs/adr/0023-public-dns-transactional-email.md)).
- Each box looks names up through **a resolver of its own** — unbound, asking the root servers itself — so Route 53 sees the house and hands NetBird's clients their relays in Frankfurt, and no outside company sees the estate's lookups; only NetBird's own names fall back to a public resolver, so a box's resolver can never take it off the mesh. msa2, nas, kopia, nixci, wallbee, forgebee and probepi, and each of msa2's lane-1 containers runs one of its own, from estate-lib's `own-resolver.nix` with each repo's addresses (this repo's in `modules/own-resolver.nix`), and the pods on msa2, wallbee and forgebee and nixci's gate jobs ask their box's, each from a docker network of its own — docker sets no servers of its own on a box that runs one, which the module refuses; and the names a box's timesyncd asks for are the only ones looked up without checking their signatures, so a box whose clock is wrong at its start — probepi has no clock chip — can still set it ([ADR-0105](docs/adr/0105-each-box-looks-names-up-through-a-resolver-of-its-own.md)).
- Access is a **capability-group model** over default-deny: identity groups (`host_*`, `scar_*`, `frd_*`) are granted reach through capability groups (`acc_*`, `srv_acc_*`), one policy per protocol, with per-audience device **posture floors** ([ADR-0013](docs/adr/0013-access-control-model.md)). Traffic rides two planes — host agents for infrastructure, per-service sidecars for service traffic — over pinned WireGuard, with a micro-segmented underlay beneath the overlay ([ADR-0004](docs/adr/0004-all-mesh-connectivity.md)).

### Services are pods

- Each service is a **pod**: the app + its database + an nginx TLS terminator + a NetBird **sidecar**, sharing one network namespace; the sidecar is that service's only mesh peer ([ADR-0003](docs/adr/0003-per-service-pod.md)). nginx is the one reverse proxy and TLS terminator everywhere ([ADR-0012](docs/adr/0012-nginx-standard-proxy.md)). The one exception is a pod with no mesh identity at all, which only msa2's own host reaches: obsidianai's two doors (below) are the first ([ADR-0095](docs/adr/0095-obsidianai-agent-box.md) §4).
- TLS is **browser-trusted but never public**: a single in-house `*.manamesh.org` wildcard from Let's Encrypt via ACME **DNS-01**, bind-mounted read-only into each pod ([ADR-0006](docs/adr/0006-in-house-tls-acme-dns01-wildcard.md)).
- Containers run as **plain `compose.yaml`** driven by a generic NixOS systemd module — the compose file is the real, runnable source of truth, and a host turns a service on with one `enable` line ([ADR-0007](docs/adr/0007-container-runtime-compose-systemd.md), [ADR-0016](docs/adr/0016-repository-and-nix-layout.md)).

### GitOps that can't brick itself

- The deploy path is deliberately **decoupled from the estate it deploys** ([ADR-0020](docs/adr/0020-gitops-engine-decoupled-deploy-path.md)): the forge's gate ([`ci/forge-gate.yml`](ci/forge-gate.yml), [ADR-0070](docs/adr/0070-self-hosted-forge-for-architecture-repos.md)) runs `nix flake check` — which *builds* every host's toplevel, not just evaluates it — and fast-forwards a `deploy` branch, which the forge lets only Maintainers push and nobody force-push (its jobs run on the dedicated `nixci` runner, [ADR-0057](docs/adr/0057-dedicated-ci-host-nixci.md); there is no cloud lane). Each host then **pulls and rebuilds** that branch, only ever as a fast-forward of what it applied ([[deploy-gate-only]]) — poked by the forge within seconds of the fast-forward, with a 30-minute fallback timer, and waiting out a briefly dark forge (16 × 30 s before the unit fails by name — sized when forgepi, which held the forge until 2026-11-09, rebooted itself after every landing, [[forge-away-puller-reds]]) — with a detached apply, storage-aware health-check, and **auto-rollback** ([ADR-0008](docs/adr/0008-gitops-deploy-pull-runner.md)). forgebee, the box that hosts the forge, applies the mesh Terraform on its own timer ([ADR-0022](docs/adr/0022-mesh-auto-reconcile.md)) — since 2026-11-11, the watch-tower Pi's job until then ([[applier-on-forge]]). No part of the loop depends on a box it deploys.
- Reconciliation is tiered: **hosts pull-only**, **mesh plan-then-apply**, **containers self-heal** via restart policy ([ADR-0018](docs/adr/0018-gitops-reconciliation-model.md)). Reboot-required changes (kernel, initrd, dbus) are **staged and orchestrated** in a maintenance window — never live-switched ([ADR-0021](docs/adr/0021-reboot-required-updates-orchestration.md)).
- Every pod image is **a nix derivation** — a vendor image declared as a `pullImage` recipe pinned by digest, or an image built from the images' own package set (`imagePkgs`: a nixpkgs input of their own on the hosts' branch, so a release bump of the hosts moves no image — since 2026-11-24, [[images-own-pin]]) — loaded from the store at pod start ([ADR-0075](docs/adr/0075-store-built-images.md)); no compose file carries a hand-typed pin since 2026-09-02. Both CI tool images are nix builds too since 2026-09-03 — the recording pipeline's `dnd-worker` and the published sites' `quartz` (Quartz at a pinned rev with its npm closure baked in) — docker-loaded onto msa2's daemon by a loader unit at every converge and named by the CI templates under a fixed tag with `pull_policy: never`, no registry in the path ([[ci-tool-images-nix]], [[ci-image-quartz-builder]]); the forge gate itself runs in nixci's runner default since 2026-09-04 — `forge-gate:nix`, a nix build of nixci's own nixpkgs with static tools outside `/nix`, loaded on that box at every converge over a `/nix` volume that is only a cache ([[gate-image-nix-cache]], ADR-0070 §5's amendment) — so no gated repo names a job image; nothing builds an image on GitLab CI any more, and the rootless-BuildKit-to-registry lane is retired — its build role and push canary on 2026-09-03, its deploy-token pull path on 2026-09-04 after a full press ran green without the token; the registry stays live, unused ([ADR-0017](docs/adr/0017-custom-image-build-and-gitlab-storage.md), [ADR-0025](docs/adr/0025-monorepo-mirror-and-registry-pull-path.md); [[registry-machinery-retire]]). The old update machinery (Renovate, the tiered update train, the pin-bot) was retired 2026-08-18 per [ADR-0073](docs/adr/0073-service-shapes-nix-native.md); its replacement — **the press**, a wall button that emits one commit per repo moving flake inputs and every declared image recipe together, then activates the estate under one backup + reboot ladder — is live ([update-guide.md](update-guide.md); the arc's record is docs/tasks/done/estate-nix-native.md). GitLab itself updates by press along its official upgrade path, one legal hop at a time ([ADR-0075's amendment](docs/adr/0075-store-built-images.md)); every other recipe moves by the press's walker since 2026-09-03 (a tracked tag or a version-tag shape per recipe), and the CI, runner and Kestra job images by the same walk since 2026-09-04 (a `# tracked:` marker on the line; the declared-pin lint holds every image line to a marker and its waiver list is empty); the arc closed 2026-09-06 on a proof press whose receipt named every surface as moved, current, or held with a reason ([[autoupdate-proof-press]]) — **one press moves everything but minecraft**, proven; since 2026-09-13 the Higgs speech engine's image moves by hand too, by Daniel's rule for it — updates that don't break the setup or are needed for security ([ADR-0085](docs/adr/0085-speech-higgs-on-the-card.md) §3) — and since 2026-09-17 so does the imagegen engine's, with ComfyUI's source and its wheel tree ([ADR-0088](docs/adr/0088-imagegen-comfyui-session-on-the-card.md) §3); and the Kestra engine is held on 1.x, moved by hand, until Kestra retires — 2.0's CLI dropped the command the gate validates flows with (ADR-0065's 2026-09-13 amendment), and since 2026-11-26 Kestra leaves the estate instead of moving to 2.x ([[kestra-retire]]); and since 2026-11-21 Quartz, which builds the published sites, is pinned and moved by hand — three heads of its branch in thirteen days each stopped a press at its gate ([[quartz-pinned]], ADR-0075's 2026-11-21 amendment); and since the same day Craig's image, which its makers tag by branch name only and never by version ([[craig-image-updates]], ADR-0075's amendment of that day).

- **aarch64 boxes never build their own updates** ([ADR-0078](docs/adr/0078-pi-lane-prebuilt-systems.md), the Pi lane, live 2026-08-22): msa2's cache builder builds the one Pi left, probepi, its complete system under emulation, harmonia serves it msa2-signed, and the lane's manifest on msa2:8732 names it (ADR-0078's amendments of 2026-11-13, [[pi-consolidation]] #6 and #8) — **buildpi**, the native builder that built the Pi 5s' systems, retired with the last of them that day — and the box downloads with `--max-jobs 0` (compiling is impossible by construction) and switches — a converge costs the 1 GB class ~25 s and ~67 MB instead of 7½ min and a swap storm. The press merged the Pi repos in a **round 2** of their own from 2026-08-25 ([[press-arch-round-split]]) until it was deleted on 2026-11-13 with the Pis' retirement ([[pi-round-retired]], ADR-0078's amendment): since 2026-11-28 the rebuilt press takes it in as it takes the x86 boxes: its self-update is estate-lib's, which stages a press's landing and takes msa2's system whole, and part 3 boots that stage once through its lane ([[probepi-in-the-press]], ADR-0102's amendment of that day). Since 2026-08-25 the lane also runs the other way: **each Pi serves its own `pihealth/v1` facts on `wt0:8733`** — which system it BOOTED versus the one it has since switched to — relayed to `/api/host.pis`, so "has that box actually taken the update, and is it running it?" is a GET rather than an SSH round ([[pi-kernel-lag-visibility]], ADR-0078 §Amendment). probepi runs a **tryboot** fallback of its own, on U-Boot — the Pi 5s ran the firmware's until the last of them retired on 2026-11-13 ([[pi-tryboot-fallback]], [[probepi-fallback-fired]]) — and never boots an untried generation: the default is the last *committed* one, `reboot-tryboot` tries a new one exactly once, and a boot that panics, hangs or fails health falls back by itself. Since 2026-08-28 every Pi **reboots itself into each landing's trial** (`tryboot-self-reboot`, once per toplevel — [[pi-self-reboot-on-kernel]]), so a kernel or initrd move takes effect without a hand — and since 2026-08-28 the vendor kernel input (`nixos-raspberrypi`, the vendor's `main`) moves by press too, release-guarded ([[pi-vendor-input-on-press]], ADR-0078 §Amendment 2026-08-28) — and since 2026-09-02 every input of every Pi repo, sops-nix included ([[pi-repos-resolve-all-inputs]]). Break-glass = the old on-box path by hand, documented and drilled (each Pi repo's runbook).

  > `merge → CI builds every host & fast-forwards deploy → the forge pokes each host, which pulls + rebuilds (seconds; ≤30 min fallback; auto-rollback on failure); forgebee applies the mesh Terraform (~30 min)`

### Secrets

- **sops-nix**: secrets are encrypted at rest in git, decrypted **unattended at boot** by each host's age key, and edited via **two YubiKeys** (admin + recovery) plus an offline break-glass key ([ADR-0009](docs/adr/0009-secrets-sops-nix.md)). Per-service secrets live in `app/<svc>/secrets.yaml`; shared/infra secrets in `secrets/`.

### Storage & backups

- **ZFS mirrors** on `nas` and `kopia` (declarative via disko); `/tank` is served to `msa2` over the mesh by **NFSv4.2**. Databases and latency-sensitive data sit on msa2 NVMe; bulk and media on the NAS ([ADR-0014](docs/adr/0014-storage-layout.md)).
- Backups are **Kopia** with no per-engine dump logic: each service is gracefully stopped → snapshotted → started, orchestrated from msa2 into the ECC-protected `kopia` repo, on a scheduled-availability window ([ADR-0011](docs/adr/0011-backups-kopia.md)).

### Eyes, and a kill switch

- **Observability** is an *outside* observer: **Gatus** on the Pi black-box-probes every service over the mesh and watches cert expiry, while hosts push white-box health to it behind a **dead-man's switch**; alerts fan out to email (Mailgun) and self-hosted **ntfy** ([ADR-0033](docs/adr/0033-observability-gatus-ntfy.md), supersedes ADR-0015).
- **Break-glass shutdown** is one run on forgebee that powers every box off in the order `control/estate-off/order.json` keeps — msa2 first until it is dark, nas only after it, forgebee last. A button on the wall's hub pages starts it, behind a second tap and thirty seconds any touch cancels, and so does a hand on forgebee; forgebee asks every box every half hour whether it would take its shutdown, and `hosts_forgebee` is red when one would not (`docs/runbook-reboot-round.md`; [ADR-0026](docs/adr/0026-break-glass-fleet-shutdown-reaper.md), [[fleet-off-button]]). The reaper Pi, which did this when switched on, retired on 2026-11-08.

## Services

The bread-and-butter app **Nextcloud** is a plain pod on the pattern above; **`dndlog`, `vault`, `claude-usage`, `claude`, `obsidianai`, `exit`, `status`, `games` and `hub` are lane-1 services** — nspawn NixOS containers with their NetBird client inside, no image and no sidecar ([ADR-0080](docs/adr/0080-two-lane-service-shapes.md), spike delivered 2026-08-23, vault second on 2026-08-23, claude-usage — the first running estate code — on 2026-08-26, vaultwarden — the first stateful one, its secret decrypted inside — from 2026-08-29 to 2026-11-25, claude — the LLM door, the estate's most-bumped version pin retired, reachable over the mesh only — on 2026-08-30, obsidianai — the vault assistant, eight secrets in-container, two tied units, the last npm pin gone — on 2026-08-30, exit — the Mullvad exit node, the estate's only forwarding peer: a second WireGuard tunnel, policy routing and a kill switch declared inside the container, and the tunnel's first failure signal — on 2026-08-30, status — the dashboard's doorman, a pass-through to Gatus with no state and no secret, the mold's floor and the first service proven without a row of its own — on 2026-08-30, games — the friends' games dashboard: the vendor image's envsubst trick replaced by one sops-rendered nginx include line owned by the web server's user, the site and the Minecraft pack served straight from the store, the first container under a master switch — on 2026-08-30, hub — the wall itself: games' include-template twice over, and the demand contract — the first WRITABLE host contract to cross the boundary — changing hands to the inner nginx's uid on both sides — on 2026-08-30, jellyfin — the media server: the first network mount as a unit relationship and the first device across the boundary, VAAPI declared instead of clicked — from 2026-08-31 to 2026-11-22, ntfy — the pager: exact version parity via the unstable input with the gate flooring the version, the module's DynamicUser wall opened by one declared door, and the cutover push-blind for ~30 measured seconds while Gatus stayed green — from 2026-08-31 to 2026-11-23). **Lane 2 — docker running a nix-built image — is the default for a new service** (Daniel, 2026-09-27: both lanes are weighed, and lane 1 wins only on a big advantage — ADR-0080's amendment), **and since 2026-11-14 the lane-1 services a release upgrade can break leave the hosts' release**, one at a time and before 26.11: a third-party app moves to it on its official image, the estate's own code builds from a package set of its own — the nix-built images since 2026-11-24 ([[images-own-pin]]), obsidianai's app inside its container — and exit and the containers that are little more than nginx stay ([[docker-lane-migration]], ADR-0080's amendments of that date and of 2026-11-23) — `jellyfin` first, a pod on its official image since 2026-11-22, its peer, tree and device carried over ([[jellyfin-docker]], ADR-0040's amendment of that date), `ntfy`, the pager, since 2026-11-23, its peer, tree and front door carried over ([[ntfy-docker]], ADR-0033's amendment of that date), and `vaultwarden`, the password vault, since 2026-11-25, its peer, tree, settings and front door carried over and its one secret rendered on its host like every pod's ([[vaultwarden-docker]], ADR-0035's amendment of that date) — each identity by one line of `modules/identity-carry.nix`: `whisper` and `tts` live there by decision (and whisper is the estate's first GPU consumer since 2026-09-09 — large-v3 on the R9700 in an engine child that lets the card sleep, the CPU as its loud fallback, the container locked down; [ADR-0084](docs/adr/0084-transcription-whisper-on-the-card.md)), and tts got there by *reversing* this ADR's own lane-1 designation, because the pod's engine ships only as an image and a shared-netns pod takes the lane of its least nix-native member. How many services follow into lane 1 is therefore an open count, not the "~15 module-ready" the first audit produced — that number came from name-matching packages rather than asking what each pod actually runs. The rest have their own ADRs:

- **GitLab** — also runs as **EE-Free** ([ADR-0032](docs/adr/0032-gitlab-ce-to-ee-migration.md)) and doubles as the in-house image-build + registry engine ([ADR-0017](docs/adr/0017-custom-image-build-and-gitlab-storage.md)).
- **Matrix** — friends-only Synapse with federation off and Element Call routed to the estate's own SFU ([ADR-0029](docs/adr/0029-matrix-friends-only-comms.md)).
- **A/V stack** — a LiveKit SFU plus Foundry VTT world instances, with no third-party media path ([ADR-0028](docs/adr/0028-livekit-foundry-av-stack.md)).
- **Recording pipeline** — Craig records D&D sessions; GitLab CI turns each session into transcripts, LLM notes, and published sites ([ADR-0027](docs/adr/0027-recording-pipeline.md)).
- **obsidianai** — an agentic Matrix→Claude-Code assistant over the campaign vaults, with a read-only **infra** profile that answers questions about this very repo ([ADR-0030](docs/adr/0030-obsidianai-assistant.md), [ADR-0034](docs/adr/0034-obsidianai-infra-readonly.md)). Its agent runs in a small VM per run with two doors and nothing else ([ADR-0095](docs/adr/0095-obsidianai-agent-box.md)): **obsidianai-squid**, the way to the public web that refuses the estate and the house, and **obsidianai-gateway**, the door to the model that holds the subscription token so no box does — two pods on msa2 with no sidecar since 2026-10-23 — and the box itself, **obsidianai-box**, a VM started for each request on a socket only obsidianai's container sees, booted hourly by its self-test: every run of the agent happens there since the cutover of 2026-10-25, and the container runs none. The gateway also holds the Todoist token, so the daily room's box reaches Todoist on a stand-in.
- **Manyfold** — the 3D-model library for Daniel and Robin: printable models on the NAS, backed up together with their database, single-user behind its mesh group ([ADR-0086](docs/adr/0086-manyfold-model-library.md)).
- **imagegen** — ComfyUI on msa2's card, for Daniel alone: the card's third consumer and the first used by a person, so it holds the card for a session — from his Start to six hours after his last prompt, or five minutes after the tab closes — while whisper and the speech engine wait their turn; the engine container has no network and its image moves by hand ([ADR-0088](docs/adr/0088-imagegen-comfyui-session-on-the-card.md)).
- **Authentik** — the estate's sign-in service: one account per person for the estate's apps, a password and a phone code, at `auth.manamesh.org`; its administrator signs in only with Daniel's hardware keys, at a second door only the admin stations reach; and no GitLab server may ever trust it, which the gate enforces on the mesh ([ADR-0090](docs/adr/0090-authentik-sign-in-service.md)).
- **SilverBullet** — Markdown pages written together in the browser, on a phone too and offline, at `silverbullet.manamesh.org`; its spaces behind its own login, a local administrator kept for recovery, its people signing in through Authentik, every account and every space declared; a second space on a hostname of its own holds the Research DE vault's notes as a clone of the vault's twin repo, which its server pushes itself with a GitLab account of its own ([ADR-0091](docs/adr/0091-silverbullet-pages-written-together.md)).
- **silverbullet-sync** — the worker that keeps a vault's repository and its SilverBullet twin equal, so a vault can be edited in SilverBullet beside Obsidian and obsidianai: woken by every push, working on git's objects in a repository of its own, a clash shown in the SilverBullet page and never in the vault repo; no door; Research DE is its first vault, and what its passes find is the Gatus row `services_silverbullet-sync` ([ADR-0092](docs/adr/0092-silverbullet-sync-vault-and-twin.md)).

## Repository layout

```
flake.nix              nixosConfigurations.{msa2,nas,kopia}; netbird-only unstable overlay; the images' own nixpkgs; sops devShell  (ADR-0016, 0019, 0080)
hosts/<host>/          per-host hardware + the pods and users it runs (services.nix, *-users.nix)
modules/               reusable NixOS: service-pod, netbird-host, deploy-pull, kopia-client, backup-jobs, …
app/<svc>/             one self-contained pod per service — runnable compose.yaml + config + secrets.yaml  (ADR-0003, 0007)
netbird/               Terraform for the mesh: groups, setup keys, policies, split-horizon DNS, posture     (ADR-0002, 0013)
dns/                   Terraform for the one public footprint: transactional-email DNS                      (ADR-0023)
ci/                    GitLab CI: the forge gate + the recording pipeline                                   (ADR-0027, 0070)
control/<device>/      off-estate devices: watchpi (Gatus's config, which its pod on wallbee reads; the retired box's OS = architecture/watchpi), estate-off (the estate's shutdown order), lan (the home network's intended shape) (ADR-0022, 0033, 0026, 0076, 0004)
secrets/               sops-encrypted shared/infra secrets (per-service secrets live in app/<svc>/)         (ADR-0009)
sites/                 static site sources published by the recording pipeline
docs/adr/              the decisions — start here
docs/                  the central docs shelf — placement law + index in docs/README.md
```

## Hosts & deploying

Three flake hosts, plus standalone boxes in repos of their own — nixci and the Pis (each owns
its box; this repo owns their mesh identity and, for watchpi, the Gatus config). Code that more
than one of these repos runs lives once, in `architecture/estate-lib` on the forge — public, code
only — and each repo imports it as a flake input that the press moves; nixci and forgebee, hosted on
msa2's GitLab, read its read-only copy there, which the forge's push mirror writes and the press
holds to one commit with the rest ([ADR-0096](docs/adr/0096-estate-lib-shared-code-imported.md)):

| Host | Role |
|------|------|
| **msa2** | compute — runs every service pod, terminates TLS, orchestrates backups, mirrors the repo to GitLab; carries the estate's GPU, a Radeon AI PRO R9700 over OCuLink ([ADR-0082](docs/adr/0082-msa2-discrete-gpu-oculink.md); operating knowledge and rules in [`hosts/msa2/dgpu.md`](hosts/msa2/dgpu.md)); the one box on nixpkgs' newest kernel line, every other box on its default ([ADR-0097](docs/adr/0097-which-kernel-each-box-runs.md)) |
| **nas** | ZFS mirror + NFS server; serves `/tank` over the mesh |
| **kopia** | ZFS mirror holding the ECC-protected Kopia backup repo; always on — its scheduled wake was removed on 2026-08-18 (`hosts/kopia/configuration.nix`) |
| **wallpi** (own repo: `architecture/wallpi`) | Pi 5 kiosk that drove the wall display (ADR-0062) until 2026-11-11, when the wall's panel moved to wallbee and stayed (Daniel); retired on 2026-11-13 — powered off since 2026-11-11 and unplugged, off the mesh, read by no watcher and built by nothing, its repo archived; its drive wiped and read back empty on 2026-11-15 ([[pi-consolidation]] #3, #22) |
| **forgebee** (own repo: `manamesh/forgebee` on msa2's GitLab) | Beelink MINI-S13 (x86, nixci's mold) hosting the forge — GitLab EE at `forge.manamesh.org` (ADR-0070) — since 2026-11-09, moved from forgepi with its data and its mesh address ([[forge-on-beelink]]); takes every merge to its repo by itself within seconds, woken through ntfy, and refuses a landing that moves its GitLab ([[forgebee-updates-itself]]); applies the mesh's Terraform — `netbird/` and `dns/`, every 30 minutes — since 2026-11-11, in watchpi's place, and is stopped for a change by hand with a hold, `manamesh-applier hold` ([[applier-on-forge]], ADR-0022); in the press since 2026-11-25 — part 3 reboots it last, through its own unit, which stops the forge and snapshots it first ([[forgebee-in-the-press]], [[press-boxes-after-msa2]]) |
| **wallbee** (own repo: `architecture/wallbee`) | Beelink MINI-S13 for the wall and Gatus ([[pi-consolidation]]): it is the wall's box since 2026-11-11 — the hub full-screen on the wall's panel, a screen that a button on the hub's home page switches off and a touch wakes, the box itself running through the night ([[wall-on-watchtower-box]], ADR-0062's amendment of that date); takes every merge to its repo by itself within seconds, woken through ntfy, and reports as `hosts_wallbee`, with a heartbeat, a row that also says when the wall's page has stopped ([[wallbee-updates-itself]]); runs docker since 2026-11-12, and on it Gatus, the outside observer (ADR-0076): a pod whose sidecar carries the watch-tower's mesh identity, watchpi's, since that evening's cutover — the peer is still `watchpi`, at the address every box pushes to — and that reaches every peer through NetBird's relays (Daniel; [[watchtower-on-beelink]], ADR-0076's amendment of that date) — that identity goes into kopia every night from msa2's window, taken while the pod runs ([[watchtower-identity-backup]]); since 2026-11-12, buildpi's two jobs on 36 too: it routes the power plugs' pages to Daniel's two desks and looks at the network gear's doors from 36 — a box on no smart plug, so a plug switched off never cuts its own way back ([[plugs-on-wallbee]], ADR-0004's amendment #9) |
| **forgepi** (own repo: `manamesh/forgepi` on msa2's GitLab) | Pi 5 that hosted the forge until 2026-11-09; retired on 2026-11-11 — powered off, off the mesh, read by no watcher and built by nothing, its repo archived; its drive, with the forge's old data, wiped and read back empty on 2026-11-15 ([[forgepi-retired]], [[pi-consolidation]] #22) |
| **watchpi** (`control/`, own repo: `architecture/watchpi`) | Pi 3 that ran Gatus, the outside observer (ADR-0076), until 2026-11-12, when Gatus's pod on wallbee took its mesh identity over ([[watchtower-on-beelink]]); it applied the mesh Terraform until 2026-11-11 ([[applier-on-forge]]). Retired on 2026-11-13 — off and unplugged since the cutover, no sops recipient, built by nothing, its repo archived; the peer `watchpi` lives on in Gatus's pod, cut to the reach its rows use, and the box's SSD and card were wiped and read back empty on 2026-11-15 ([[pi-consolidation]] #3, #22) |
| **buildpi** (own repo: `architecture/buildpi`) | Pi 5 that was the native aarch64 builder and the Pi lane's orchestrator (ADR-0077/0078) until probepi's systems moved to msa2's cache builder; retired on 2026-11-13 — powered off and unplugged, off the mesh and HouseWiFi, read by no watcher, its repo archived; its drive wiped and read back empty on 2026-11-15 ([[pi-consolidation]] #8, #22) |
| **probepi** (own repo: `architecture/probepi`) | Pi 3 on the smart-home Wi-Fi (VLAN 31), the only estate box there — the printers' peer: it carries printing and scanning from Daniel's seats to the printers over the mesh and reads the 3D printers' progress for the wall (ADR-0093), and since 2026-11-21 carries the Hue bridge's HTTPS to Daniel's and Robin's phones (its #10); runs from its SD card; takes its systems from msa2's cache builder, built under emulation, since 2026-11-13 (ADR-0078's amendment; `docs/runbook-nixcache.md`, «The Pi manifest»); in the press since 2026-11-28 — part 1 builds its system on msa2 with the others, part 2 merges its repo and reads its stage through the press's lane, part 3 reboots it after nixci, into the staged trial once ([[probepi-in-the-press]], ADR-0102's amendment of that day) |

All NixOS hosts share the baseline in `modules/base.nix` (systemd-boot, key-only SSH over the mesh only — a host's LAN side takes the mesh's port and nothing else, [ADR-0068](docs/adr/0068-container-lan-default-deny.md) #6, as the five boxes in their own repos do, #7, and msa2 reads every box's list back, #9, what each forwards from the LAN included, #10; FORWARD's policy is DROP on every box, #11; reverse-path filtering strict on the box and in every container it runs, #13 — and root's console password, #8), run Nix with the settings every x86 box of the estate shares from estate-lib's `nix-settings.nix` — HTTP/2 off, so each download from cache.nixos.org gets a connection of its own ([ADR-0096](docs/adr/0096-estate-lib-shared-code-imported.md)'s amendment of 2026-11-10); every x86 box but msa2, and the Nix of every gate lane, asks msa2's cache before cache.nixos.org and trusts cache.nixos.org's key alone for it, so msa2's store feeds them what it already holds while each still builds its own system ([ADR-0102](docs/adr/0102-the-press-in-three-parts.md), decision 2, built 2026-11-14; [`docs/runbook-nixcache.md`](docs/runbook-nixcache.md)), write no line of systemd's about a run that goes well of a unit a timer starts every 15 minutes or more often — what the unit prints itself and every line about a run that fails stay (estate-lib's `quiet-timers.nix`, [[reduce-log-noise]]) — and track **stable nixpkgs** (currently `nixos-26.11`) with a **netbird-only unstable overlay** ([ADR-0019](docs/adr/0019-netbird-from-unstable-overlay.md)). Day to day you don't deploy by hand — you merge, and hosts converge (see the GitOps flow above). For bootstrap or break-glass:

```sh
nixos-rebuild switch --flake .#<host>                      # existing box
nixos-anywhere --flake .#<host> --target-host root@<ip>    # fresh box
```

A host whose mesh is down has no network way in, so it is reached **at its console**: root logs in there with that host's passphrase — Daniel's, one per host; the repo holds only its hash (`secrets/hosts/<host>-console.yaml`) — and rescue and emergency mode ask for the same. sshd refuses every password. kopia has no display output: slot a graphics card first. An older generation needs no login — pick it in the systemd-boot menu — and under all of it is a boot USB stick at the box, Daniel's break-glass for when everything is broken.

## Secrets (sops + YubiKey)

Secrets are sops-encrypted to the host age keys + **both YubiKeys** + the offline break-glass key (ADR-0009). ⚠️ **On nixmain, run every `sops` command inside the flake devShell** — `age-plugin-yubikey` isn't on its base `PATH`, so a bare `sops …` fails (*"age-plugin-yubikey: executable file not found"*; the local `~/.config/sops/age/keys.txt` is **not** a recipient of the service files). On **nixsurfer**, the second admin station (ADR-0089), the plugin is a system package so plain `sops …` works — but everything that opens the estate there lives in a YubiKey-opened store, so an empty `~/.ssh` or a glab token that has vanished means the store is **closed, not broken**: run `nixsurfer-unlock`. Operating either station, and the store's recovery, is [`docs/runbook-admin-station.md`](docs/runbook-admin-station.md). **Touch the YubiKey when it blinks** — decrypt/edit/set/updatekeys all need a touch; pure encrypt does not:

```sh
nix develop --command sops app/<svc>/secrets.yaml                     # edit interactively
nix develop --command sops set app/<svc>/secrets.yaml '["k"]' '"v"'  # set one key (value is JSON)
nix develop --command sops updatekeys app/<svc>/secrets.yaml          # a recipient was ADDED in .sops.yaml
```

A recipient that **leaves** — a lost YubiKey, an exposed key — is not `updatekeys`, which keeps the data key the leaving key has already held: it is `tools/sops-rekey.sh`, one touch per file ([`docs/runbook-sops.md`](docs/runbook-sops.md), "When a recipient changes"). The break-glass key is made, tested and used on an offline stick only ([`docs/runbook-breakglass.md`](docs/runbook-breakglass.md)).

The devShell also brings `age` / `ssh-to-age` / `jq`; system-level `pcscd` must be up for the YubiKey (see `flake.nix`).

⚠️ **On a fresh clone, run `nix develop` once before your first commit.** That shellHook is what points `core.hooksPath` at `.githooks/`, so until it has run the ADR-0009 pre-commit guard is not armed and a new clone has no local secret guard at all (measured 2026-08-31 at the re-clone). Landing is guarded either way: the forge gate's `sops-guard` and `private-key-guard` jobs enforce the same two rules — ciphertext at sops-managed paths, no raw key material anywhere — for every merge, and neither depends on a local step. Since 2026-09-26 `sops-guard` asserts the harder half as well ([[sops-recipient-guard]]): every file `.sops.yaml` governs carries **exactly** the recipients its `creation_rule` declares, and no ciphertext sits outside the policy — the wrong-recipients failure that is correct ciphertext to every other check and only fails at the target box's activation. It reads public keys, so it needs no YubiKey; `tools/sops-recipients.py` is the same check by hand (`docs/runbook-sops.md` step 6).

## Where to look next

- **[`docs/adr/`](docs/adr/)** — the decisions and their rationale ([index](docs/adr/README.md)).
- **[`implementation-checklist.md`](implementation-checklist.md)** — the phased build plan and gates.
- **[`new-service-onboarding.md`](new-service-onboarding.md)** — adding a service, in either ADR-0080 lane; **[`service-offboarding.md`](service-offboarding.md)** — fully retiring one; **[`box-offboarding.md`](box-offboarding.md)** — retiring a box; **[`new-user-onboarding.md`](new-user-onboarding.md)** — enrolling a friend's devices.
- **[`docs/README.md`](docs/README.md)** — the documentation map: where any doc lives, how docs are written, and the index of the central shelf (runbooks, plans, reference).
- **`update-guide.md`** — the update mechanism: **the press**, live since 2026-08-18 (ADR-0073 retired the old machinery the same day). It was built again in three parts ([ADR-0102](docs/adr/0102-the-press-in-three-parts.md)) and lives in [`hosts/msa2/press/`](hosts/msa2/press/README.md): part 1 on msa2 decides what moves and builds every box's system, with a Gatus row of its own; part 2 merges it and every box stages it; part 3 backs every box up and reboots it onto it — each part started by a hand from the press's menu on the wall, part 1 too since 2026-11-30, when its daily timer went (ADR-0102's amendment of that day; the press starting itself waits for boot counting, [[press-starts-itself]]). Its first run was whole on 2026-11-29, in ADR-0102's decision 10's steps, GitLab's hop the last. Every pod image is a recipe; the press's walker moves every recipe but minecraft and the two card engines' images — Higgs and imagegen (and, until Kestra retires, the Kestra engine) (parts 1 and 2, 2026-09-03: the floating-tag class, the netbird sidecar and the version-tag class); the CI and Kestra YAML homes are part 3 (docs/tasks/done/estate-nix-native.md is the arc's record — closed 2026-09-06 on the proof press, [[autoupdate-proof-press]]).

</details>
