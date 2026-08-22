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
  [[service-shape-migrate-rest]] shrinks this set; the declared-pin lint keeps the
  waiver list honest. Since 2026-08-22 the target shape is **two lanes (ADR-0080,
  spike-gated on [[nspawn-first-container]])**: services with a nix path become
  nspawn NixOS containers — no pin at all, `nix flake update` moves them; vendor-
  image services keep the `pullImage` recipe lane described throughout this guide.
- **Kestra server ↔ CLI lockstep by hand** (`app/kestra/compose.yaml` ↔
  `hosts/msa2/services.nix` `kestraImage`) — unenforced until its migration.
- **Pi vendor (nixos-raspberrypi) + sops-nix bumps** wait on the reboot-symmetry
  tree (the Kernels section above): nobody bumps kernels by hand, so the vendor
  input holds until [[pi-reboot-round]] lets the press move it unattended.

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
