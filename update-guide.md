# Applying Updates

**Posture (since 2026-08-18, live since the first full press that evening):** the
estate updates by **the press** — `manamesh-update.service` on msa2, fired by the hub
wall button (a timer waits on [[boot-counting]]). One press resolves `nix flake
update` across all six repos (manamesh + nixci/wallpi/forgepi/watchpi/buildpi, the
Pi repos moving only the estate nixpkgs input — the six-repo section below), plus the **path-ruled picker** (below) over the
declared `pullImage` recipes, into one MR per repo that moved; gates them, sha-merges
manamesh under the **stage-only marker** (hosts `boot`, nothing activates), backs up
everything, then activates by reboot waves nas → kopia → msa2 and drains Gatus green.
The mechanism is [[update-one-press]] (its Log holds every press's receipt); the arc
is [[estate-nix-native]]; the machinery it replaced (Renovate, the train, the
pin-bot) retired 2026-08-18 per ADR-0073. Being days behind between presses is the
accepted state.

## GitLab — both instances update by press ([[gitlab-update-path]], ADR-0075 amendment)

Two GitLab EE omnibus pods: `gitlab.manamesh.org` on msa2 and the forge
(`forge.manamesh.org`) on forgepi. Since 2026-08-21 their pins live as **pullImage
recipes** — `app/gitlab/image.nix` + `app/gitlab-runner/image.nix` here,
`app/forge/image.nix` in `manamesh/forgepi` — not in compose; the pod loads the
image from the nix store (`modules/service-pod.nix` `images`). The recipe's
`finalImageTag` is *vendor tag + digest's first 12 hex* — the tag IS the pin.

- **Versions move by the press's picker** (`update-press.py` `resolve_gitlab`): it
  reads BOTH instances' current pins (the forge's from its repo's `main`), takes the
  highest version reachable in **one legal hop** (never past an unvisited required
  stop; landing on one is legal), pairs msa2's runner to the same major.minor, and
  pre-checks the nixci gate-daemon floor (same major, ≤2 minors behind, ahead OK).
  Anything unreadable, or a failed floor, **holds gitlab by name** — the rest of the
  press proceeds. Instances behind the target move independently, so a held side
  heals on the next unheld press.
- **Enforcement stays three-layered**: the picker proposes only legal hops; the
  admission tickets (`ci/gitlab-upgrade-ticket.sh` here, forgepi's
  `ci/upgrade-ticket.sh`) gate every MR — press-made or hand-made — and parse BOTH
  pin homes; the one-way doors (msa2's deploy preflight, forgepi's self-update
  preflight) prove migrations-drained + a fresh backup pair at the switch. Inside a
  press stage-only landing the msa2 door runs its checks but lifts only the
  reboot-required refusal (`press_stage`, deploy-pull's 5th hook arg) — the ladder's
  backups cover the reboot.
- **Hand MRs stay first-class**: write any legal version into the recipes (keep the
  tag's digest suffix in step — the ticket REDs a stale one); the picker continues
  from wherever your hand put it.
- **A skewed pair has a leash**: `forge-version-watch` on msa2 tolerates
  forge-vs-pin skew for 7 days, then reds — the watchdog for a parked forge hop.

## The press moves six repos ([[press-six-repo-resolve]], closed 2026-08-22)

One press resolves manamesh + five siblings — nixci, wallpi, forgepi, watchpi
(prebuilt lane), buildpi (on-box lane: the builder must not need the builder; its
self-update DEFERS visibly until its own pibuilder-built system is served, then
switches by pure substitution — proven on the first round: "0 glue derivations
build locally"). Each sibling gets its own gated, sha-pinned MR on its own GitLab;
the receipt names every repo's outcome. First full round ran 2026-08-22
(07:49–09:27Z; receipts in the done/ chronicle).

## Kernels — nobody bumps them by hand (Daniel, 2026-08-22)

The standing posture: **manual kernel bumps do not happen.** watchpi (mainline)
gets kernel moves with every nixpkgs press but runs the old kernel until a reboot;
the vendor Pis' kernels sit at the pinned vendor input until the automation lands.
Both lags are EXPECTED and must become visible, not silent — the queued tree:
[[pi-kernel-lag-visibility]] (booted≠current on the hub, display-only) →
[[pi-tryboot-fallback]] (firmware A/B; a failed boot self-reverts) →
[[pi-reboot-round]] (kernel-delta-triggered reboots + the vendor input joins the
press). Until it lands: kernel-behind is a known state, and an attended reboot
after a kernel-moving press is the interim answer.

## The Pi lane — buildpi builds, the boxes download (ADR-0078, live estate-wide since 2026-08-22)

Since 2026-08-21/22 every aarch64 host rides the **prebuilt
lane**: `buildpi` clones, **evals and builds** each Pi repo's complete system natively
(its `pibuilder` module; triggered by the existing `manamesh-builders` poke each Pi
merge already fires, plus a fallback tick), msa2 pulls the closure over the ssh-ng
dispatch lane and GC-roots it (`hosts/msa2/pibuilder-fetch.nix` — in msa2's store =
served by harmonia, msa2-signed; ADR-0060's one-signer rule unchanged), and the box's
self-update just **looks its rev up in buildpi's manifest (`:8732`), downloads with
`--max-jobs 0` and switches** — no on-box eval, no on-box build, no vendor-cachix
wait, no alignment hold.

- **The press neither probes nor holds any Pi** (every Pi `SIBLINGS` entry carries
  `lane = "prebuilt"` since 2026-08-22): resolve → gate → merge, and the lane lands
  it afterwards, hours later at worst. The ADR-0074 alignment probe is DELETED —
  release-proven 2026-08-22 03:04Z when wallpi landed 5880666, the rev the probe
  had held on, without compiling anything on-box.
- **A prebuilt converge costs the box ~25 s and ~67 MB** (watchpi's maiden run,
  2026-08-22: 24.6 s wall / 67.1 MB peak / no swap, vs 7m38s / 509 MB / 219 MB
  swap on-box — the 1 GB motivation, measured closed). The blind window is the
  ~6 s activation, nothing more.
- **Transfer speed is relay-speed and that is normal**: buildpi's mesh legs run via
  NetBird relay by posture (only nas/kopia/msa2 are P2P-direct today), so a
  full-closure msa2 fetch takes ~25 min (~3.4 MB/s single-stream, ~30 ms per-path
  round-trips). Do not diagnose it as a bottleneck; the lane is asynchronous by
  design and nothing user-facing waits on it.
- **Watch it on the wall**: the ledger card's *pi builder* section — one row per
  target (building pulses, failed/stale red with the reason, served is the quiet
  state). Paging: `hosts_buildpi`, the `nixcache` row, and the `pibuilder` Gatus row
  asserting the manifest's `all_ok`/`stale` rollups.
- **An unserved rev is a visible defer, never a red on the Pi** — the box logs the
  awaited rev and retries on its tick; the red belongs to the builder.
- **Break-glass (the narrowed ADR-0060 invariant)**: a dead msa2/buildpi pauses Pi
  *updates* only. Any Pi can still take an update by hand the old way — clone its
  repo on the box, `nixos-rebuild switch --flake` — or via the watchpi runbook's
  msa2-side `nix copy` lane (drilled post-cutover 2026-08-22). All four aarch64
  hosts are consumers since 2026-08-22 ([[buildpi-prebuilt-systems]], closed).

## Still manual until their own migrations land

- **Unmigrated services' pins** (`tag@sha256:` in compose) move by deliberate MRs —
  [[service-shape-migrate-rest]] shrinks this set; the declared-pin lint keeps the waiver
  list honest. Since 2026-08-22 the target shape is **two lanes (ADR-0080)**: services
  with a nix path become nspawn NixOS containers — no pin at all, `nix flake update`
  moves them (lane 1 opened 2026-08-23 with `dndlog`); vendor-image services keep the
  `pullImage` recipe lane described throughout this guide.
- **Kestra server ↔ CLI lockstep by hand** (`app/kestra/compose.yaml` ↔
  `hosts/msa2/services.nix` `kestraImage`) — the declared-pin lint compares the two
  literally, so a *skew* reds; neither side *moves*.
- **Pi vendor (nixos-raspberrypi) + sops-nix bumps** wait on the reboot-symmetry
  tree (the Kernels section above): nobody bumps kernels by hand, so the vendor
  input holds until [[pi-reboot-round]] lets the press move it unattended.

## The coverage inventory — what nothing updates (surveyed 2026-08-23)

Plain version: **the press moves the NixOS half of the estate and the two GitLabs.**
Everything that arrives as a vendor container image, and everything that lives outside a
nix derivation, is a version somebody typed once and nothing has offered to change since.
That is the accepted state (ADR-0073 — "days behind" is not a defect), but it was never
written down as one list. This is that list, grouped by the thing it belongs to, so the
set is *countable* rather than remembered, and so [[service-shape-migrate-rest]] can be
ordered by what actually rots.

**Two kinds of fact are mixed here, deliberately.** *Nothing moves this* is durable — it
changes only when a migration lands, and it is why the row exists at all. *Behind* is a
2026-08-23 snapshot of how far the pin had actually drifted; it rots by the day, so
re-measure before acting on any number here (the recipe is at the end).

**⚠ Renovate did not cover all of this either** — that was one reason it retired. Its
`enabledManagers` were `nix`, `docker-compose`, `dockerfile`, `pip_requirements` and four
custom regexes (claude-code's npm pin; the kestra CLI pin in `services.nix`; the kestra
and renovate pins in `ci/forge-gate.yml`) — recovered from the retirement commit
`0275c69^:renovate.json`. Anything below marked **⊘ never covered** was outside that set
*before* 2026-08-18 as well, so its clock started long before the press existed. Two
package rules also switched real services off by name: `itzg/minecraft-server` and
`registry.manamesh.org/**`.

### What DOES move on a press — the contrast

- Every package and kernel on **msa2 / nas / kopia** and on **nixci** (full `nix flake
  update`, all inputs).
- The **nixpkgs userland** of wallpi / forgepi / watchpi / buildpi (those repos resolve
  `nixpkgs` only — see §7).
- The **netbird host agent**, via the unstable overlay (ADR-0019). Measured on msa2:
  `netbird-client-0.77.0`.
- **whisper** — `dockerTools.streamLayeredImage`, so its versions are nixpkgs' at the
  lock rev (`app/whisper/image.nix`).
- **dndlog** — lane 1, an nspawn NixOS container with no image at all
  (`app/dndlog/container.nix`).
- **gitlab / gitlab-runner / forge** — `pullImage` recipes moved by the path-ruled picker.
- **yt-dlp inside ytptube** — the one thing that updates *itself*
  (`YTP_YTDLP_AUTO_UPDATE: "true"`), outside the repo and outside any gate.

⚠ **Lane 2 does not, by itself, buy a service updates.** `prefetch_pins()` in
`update-press.py` refreshes declared `pullImage` argument sets — "what digest is this tag
now", the base-security stream — and today the only recipes are gitlab's, so the pass is
the picker. Version discovery ("does a newer kestra exist?") is the ⭐ in
[[update-one-press]] and is deliberately unbuilt. A migrated vendor service therefore
gains a digest stream and stays version-frozen until something proposes the version.

### 1 · The fleet images every pod carries

The two pins that are not one service's problem but the estate's.

| Pin | Copies | Last touched | Behind (2026-08-23) |
|---|---|---|---|
| `netbirdio/netbird:0.77.0` sidecar | **27** `app/*/compose.yaml` | 2026-08-17 | upstream **0.77.1** (2026-08-21) |
| `nginx:alpine` (TLS edge) | **15** `app/*/compose.yaml` | 2026-07-20 | tag re-pushed 2026-08-20; our digest is **not** the current one |

The sidecar is the sharper one: the **host** agent moves every press while the **sidecar**
does not, so agent-vs-sidecar skew is now structural rather than accidental. The decided
fix is one shared `pullImage` drv consumed by every pod's `images` (Daniel, 2026-08-18 —
recorded in [[service-shape-migrate-rest]]); until it lands, a fleet sidecar bump is a
27-file edit. `nginx:alpine` is a floating tag frozen by digest: it carries no version
number, so "behind" is invisible without resolving the tag.

### 2 · Shared datastores

| Pin | Where | Last touched | Behind |
|---|---|---|---|
| `postgres:18-alpine` | matrix (×2), kestra, nextcloud | 2026-08-16 | **current** — our digest *is* the live `18-alpine` |
| `postgres:18` | craig | 2026-08-16 | **current** |
| `redis:8-alpine` | nextcloud | 2026-08-02 | tag moved 2026-08-20 |
| `redis:8` | craig | 2026-08-07 | tag moved 2026-08-20 |

Postgres being current is residue of Renovate's last digest refresh (2026-08-16/17), not a
mechanism. All four are floating majors frozen by digest, so the drift is silent; and a
postgres **major** is a dump/restore migration either way — the reusable runbook is
[`app/craig/update-mechanism.md`](app/craig/update-mechanism.md) §8.

### 3 · Vendor application images — one per service

Every row: **no mechanism**. "Behind" is the 2026-08-23 snapshot.

| Service | Pin | Behind |
|---|---|---|
| vaultwarden | `vaultwarden/server:1.37.1` | **1.37.2** (2026-08-22) |
| matrix (synapse) | `ghcr.io/element-hq/synapse:v1.158.0` | **v1.159.0** (2026-08-18) |
| matrix (bridge) | `dock.mau.dev/mautrix/whatsapp:v0.2608.0` | current |
| matrix (call auth) | `ghcr.io/element-hq/lk-jwt-service:**latest**@sha256:…` | pinned 2026-06-12; upstream **v0.6.0** (2026-08-19) |
| kestra | `kestra/kestra:v1.3.33` (×3 homes) | **v1.3.34** (2026-08-18) |
| kestra (exec sandbox) | `quay.io/podman/stable@sha256:…` | pinned 2026-06-27; `stable` now **v5.8.4** (2026-08-21) |
| ytqueue | `ghcr.io/arabcoders/ytptube:v2.6.7` | **v2.7.0** (2026-08-20) |
| ytqueue (PO-token) | `brainicism/bgutil-ytdlp-pot-provider:1.3.1` | **1.3.2** (2026-08-21) — must major-match ytptube's bundled plugin |
| foundryvtt | `ghcr.io/felddy/foundryvtt:14.365.0` | **v14.367.0** (2026-08-19) |
| minecraft | `itzg/minecraft-server:2026.6.1-java21` | **2026.8.1-java21** — two releases; **⊘ Renovate-disabled by name** |
| tts (engine) | `ghcr.io/remsky/kokoro-fastapi-cpu:**latest**@sha256:…` | pinned 2026-08-16; upstream **v0.8.0** (2026-08-15) |
| jellyfin | `jellyfin/jellyfin:10.11.11` | current |
| ntfy | `binwiederhier/ntfy:v2.27.0` | current |
| livekit | `livekit/livekit-server:v1.13.5` | current |
| factorio | `factoriotools/factorio:stable-2.0.77` | current |

**The `:latest`-pinned-by-digest pair (lk-jwt-service, kokoro) is the worst shape in the
estate.** There is no version in the reference to compare, so neither a human reading the
compose file nor any tag-diffing tool can see the gap; only resolving the tag shows it.
Both should acquire a real version tag at their migration.

### 4 · Our own images — the layers under our code

Our code moves on merge (CI rebuilds, digest re-pinned by hand since the pin-bot retired).
What does **not** move is everything the code is built *on*.

| Image | Base | Baked toolchain that nothing tracks |
|---|---|---|
| claude, claude-usage, obsidianai | `python:3.14-alpine` (current) | `@anthropic-ai/claude-code@2.1.232` → npm **2.1.241** (a custom regex covered this; it is gone with Renovate) |
| tts-app, dnd-worker | `python:3.14-slim` (current) | — |
| exit | `alpine:3.24` (current) | — |
| craig | `ubuntu:24.04` ×2 — **tag moved 2026-08-19** | ⊘ upstream Craig git SHA `b03e1f51` → HEAD **1bad4848** (2026-08-03); ⊘ Node **18.18.2**, yarn 1.22.22, pm2 5.4.3 |
| craig-export | `debian:bookworm-slim` (current) | — |
| nextcloud | `nextcloud:34-fpm` — same version (34.0.3, measured live), newer rebuild | — |
| quartz-builder | `node:24-bookworm` (current) | ⊘ `ARG QUARTZ_REF=v5.0.0` — current, but read from a `git clone -b`, which no manager sees |

Six `requirements.txt` files carry the app-level Python pins (exact in claude/tts, ranges
elsewhere) and nothing refreshes any of them. Two — `app/claude/app/requirements.txt`,
`app/tts/app/requirements.txt` — still open with *"Renovate's pip_requirements manager
bumps these"*, false since 2026-08-18. Correct both at their service's migration.

### 5 · The CI lanes that build everything — ⊘ never covered

Renovate's `gitlabci` manager was **not** enabled, and `ci/*.yml` is not a `.gitlab-ci.yml`
path anyway. These pins have had no updater at any point.

| Pin | Sites | Last touched | Behind |
|---|---|---|---|
| `moby/buildkit:rootless` | 15 lines — `app/gitlab-runner/config.toml` (all three lanes), 9 service CI files, `ci/gitlab-canary.yml`, the lint fixture | **2026-06-09** | tag moved 2026-08-04 |
| `python:3.11-slim` | 5 CI files (dnd-worker, obsidianai, claude-usage, tts, fixture) | 2026-06-13 | tag moved 2026-08-16 |
| `python:3.12-alpine` | claude CI, `ci/diagnostics.yml`, `sites/landing` CI | 2026-06-11 | tag moved 2026-08-16 |
| `node:22-bookworm` | `ci/recording-{pipeline,publish,meetings}.yml` | 2026-06-12 | tag moved 2026-08-05 |
| `alpine:3.21` | `app/exit/.gitlab-ci.yml` | 2026-06-23 | the service's own Dockerfile is on **3.24** — the CI lane is three minors behind its own product |
| `nixos/nix:2.34.8` | `ci/forge-gate.yml` | 2026-08-08 | **2.35.2** (2026-08-12) |
| `kestra/kestra:v1.3.33` | `ci/forge-gate.yml` | 2026-08-13 | the third copy of the kestra pin (asserted in-job against compose) |

This is the oldest cluster in the estate: **every custom image is built by a buildkit from
2026-06-09.**

### 6 · Kestra flow task images — including the one class no lint sees

Eight flows run `containerImage: docker.io/library/python:3.13-alpine`. Seven are
digest-pinned (tag moved 2026-08-11) and waived; ⊘ none was ever Renovate-visible — the
waiver file names them precisely because they are "neither compose nor nix; the class that
is easy to miss".

**Two carry no digest at all**, and that is a hole in the guard rather than a pin:

- `app/kestra-flows/taskmesh-smoke.yaml` → `docker.io/library/python:3.13-alpine`
- `app/kestra-flows/exec-isolation-probe.yaml` → `docker.io/library/alpine:3`

`ci/declared-pin-lint.py` matches `@sha256:<64 hex>`, so a **bare tag produces no hit,
needs no waiver, and passes green**. Both flows are manual-trigger probes, so the blast
radius is small — but the lint's own promise ("no raw image digest without a home") has a
floor it cannot see. Fixing the class means teaching the lint bare tags too, not editing
these two files.

### 7 · The sibling repos' non-nixpkgs inputs

The press resolves `nixpkgs` only in the four Pi repos (`update_inputs = [ "nixpkgs" ]`,
`hosts/msa2/update-press.nix`); nixci resolves everything. Measured from each repo's
`flake.lock` on `main`, 2026-08-23:

| Repo | Frozen input | Locked | Upstream |
|---|---|---|---|
| wallpi, forgepi, buildpi | `nixos-raspberrypi` | 2026-07-07 | **at the `nixos-26.05` branch tip** — frozen mechanism, zero debt today |
| wallpi, forgepi | `sops-nix` | 2026-07-04 | 2026-08-13 — **40 days behind** |
| buildpi, watchpi | `sops-nix` | 2026-08-13 | at tip (these repos are young; the freeze has not bitten yet) |
| wallpi, forgepi, buildpi | the vendor's own `nixpkgs` | 2026-07-04 | this is what `sops-nix` builds against, while the system's userland rides a 3-day-old rev |
| wallpi, forgepi, buildpi | `argononed` / `nixos-images` / `flake-compat` (vendor transitives) | 2024-10-22 / 2025-05-20 / 2025-12-29 | ride the vendor input |

The vendor input sitting at branch tip is luck, not coverage: nothing would move it if it
advanced, and the ADR-0074 rule returns in full at a release-branch change (26.05 → 26.11).

### 8 · Kernels, firmware, and the boxes outside nix

Kernels are the declared posture (§Kernels above) — repeated here only as measured state:

- Pi 5s (wallpi/forgepi/buildpi): vendor kernel **6.18.34** (build `20260604`) on all
  three, moving only with the frozen vendor input.
- watchpi: booted **6.18.44**, current system **6.18.45** — mainline moves every press and
  the delta lands at the next reboot. This is the visible half of the kernel posture.
- forgepi and buildpi had `/run/current-system` ≠ `/run/booted-system` at survey time —
  a live switch happened, a reboot is still owed for the boot-path components. Their
  kernel *version* is identical either side (6.18.34), so that reboot carries no kernel
  delta. buildpi's booted system dated 2026-07-04: the on-box lane's visible defer
  (ADR-0078 decision 5), not a fault.

Below the kernel, nothing has a mechanism at all — all measured 2026-08-23:

| Surface | State | Mechanism |
|---|---|---|
| Pi bootloader EEPROM | no `rpi-eeprom-update` present on any Pi | **none** — whatever was flashed at commissioning |
| Pi VideoCore firmware | ships with `nixos-raspberrypi` | rides the frozen vendor input |
| x86 CPU microcode | **no microcode derivation in any host's system closure**; msa2 `0xb404024`, nas `0x3a`, kopia `0x8701030` | **none** — whatever the BIOS carries |
| BIOS / UEFI | msa2 **1.02** (2025-06-16), nas **1820** (2025-05-15), kopia **P3.40** (2024-01-18) | **none** |
| rpi3-reaper | Raspberry Pi OS; `apt` runs on each boot, and the box is normally **powered off** | self-updating, but only during a drill or a kill — months of gap by design (ADR-0026) |
| OC200 / router / switch | not declarative in any form | **none** — [[triangle-containment]] |

### 9 · Infrastructure-as-code providers — ⊘ never covered

Renovate's `terraform` manager was not enabled.

| Provider | Locked | Upstream | Note |
|---|---|---|---|
| `netbirdio/netbird` | **0.0.9**, exact, lock 2026-08-09 | **v0.0.10** | the mesh's entire declarative surface rides this |
| `cloudflare/cloudflare` | **4.52.7**, constraint `~> 4.0` | **v5.23.0** (2026-08-05) | the constraint holds a whole major back and nothing revisits it |

OpenTofu itself is a nixpkgs package on watchpi and moves with the press.

### 10 · Application content — mods, worlds, models, apps

| Content | State | Mechanism |
|---|---|---|
| Minecraft modpack | 61 mods, sha512-pinned by packwiz, last moved **2026-07-05** | ⊘ by PR only — and the server image is Renovate-disabled by name, so the whole stack is hand-driven ([`app/minecraft/`](app/minecraft/README.md)) |
| Factorio mods | `UPDATE_MODS_ON_START: "false"`, vanilla | nothing installed to update |
| Foundry systems / modules | updated in-app by a human, outside the repo | ⊘ none in the repo (the felddy image auto-downloads only the pinned **core** distribution) |
| whisper model | `large-v3` in the HF cache | frozen by design |
| kokoro voices | bundled in the engine image | frozen with the image |
| Nextcloud apps | all bundled; `occ app:update --showonly` reported none, and NC is **34.0.3** = current (measured on msa2) | no separate surface today |
| Jellyfin plugins | none installed (only MusicBrainz/Tmdb configurations) | no surface today |

### Re-measuring this

The classification above is stable; the numbers are not. To refresh them:

1. **Last-touched per pin** — `git blame` each line carrying `@sha256:` under `app/`,
   `ci/`, `hosts/`, `sites/`. That is the honest "when did a human last move this".
2. **Digest drift for floating tags** — resolve the tag through the registry and compare
   to the pinned digest; a match means current, a mismatch means behind with no version
   to show for it.
3. **Version drift** — the vendor's tag list or GitHub releases, per row in §3.
4. **Flake inputs** — read `lastModified` out of each repo's `flake.lock` and compare with
   the upstream branch tip; the sibling locks are readable over the API without cloning.
5. **The boxes** — `/sys/class/dmi/id/bios_{version,date}`, `grep microcode /proc/cpuinfo`,
   `nix-store -q --requisites /run/current-system | grep -i microcode`, and
   `readlink /run/{booted,current}-system` on each host.

## During a press — reading the board (measured 2026-08-20/21, Daniel's option-4 call)

Converge-window reds are **load, not outage**: a box switching its own generation
starves its publisher (watchpi's measured worst case: 7m38s converge on 1 GB, Gatus
starved, multi-row red storm, self-cleared), and heartbeat rows lapse during the
deploy-poke churn, then clear on the next 5-min push. Rule: reds that appear while a
box is converging/rebooting and clear within ~2 heartbeat leashes are noise — verify
by timestamps after the run, never by colors during it. A red that OUTLIVES its box's
converge is real (2026-08-21's example: nas's boot-time `kopia-connect` losing the
5.6/5.7 wave race and staying `failed` — see [[update-one-press]] Log). watchpi-specific:
its own converge is the estate's blind window — when its repo joins the press resolve,
order it so that window overlaps no other box's apply. The structural fix (no on-box
assemble at all) is the Pi lane above (ADR-0078, [[buildpi-prebuilt-systems]]) — this
blind-window caution dissolves at watchpi's cutover.
