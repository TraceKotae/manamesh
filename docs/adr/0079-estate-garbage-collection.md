# 79. Estate garbage collection: 90 days, keep two, one clock, wall-visible

- Status: Accepted — design round with Daniel 2026-08-22 (the four calls: 90d for
  both stores; keep 2 generations minimum; the machinery's first run is the proof,
  no manual prune; nas/kopia join now). Same session: one clock fleet-wide and
  visibility as part of the delivery.
- Date: 2026-08-22
- Deciders: Daniel
- Amends: [0073](0073-service-shapes-nix-native.md) (rule 5's "docker retention
  ≥ 90 days" becomes this mechanism; the retention floor is now derived, not
  declared twice)
- Anchors: [0075](0075-store-built-images.md) (store growth "bounded by generation
  retention and GC" — this is that GC), [0018](0018-gitops-reconciliation-model.md)
  (the quiet window the clock sits in), [0011](0011-backups-kopia.md) (the backup
  window it stays clear of), [0067](0067-hub-control-plane.md) (where the receipts
  render)
- Amended 2026-10-28 by [0096](0096-estate-lib-shared-code-imported.md) — **the verbatim copies
  leave.** The collector script, and every other piece two repos run, lives once in
  `architecture/estate-lib`, which each repo imports as a flake input (Daniel: *"its time to go
  down the "proper" route"*). The fan-out duty below holds for the copies that still exist, until
  each set has moved ([[estate-lib-copies]]).
- Since 2026-12-01 **the collector's copies are gone** ([[estate-lib-gc]]): the module and script the
  Decision names live once in estate-lib, `estate-gc.nix` and `estate-gc/`, and each repo that runs
  them imports them; the box hands in its horizon, its docker phase, the units besides the pods whose
  images to keep and its Gatus row. The suite runs in the script's own build, on every box, where the
  Consequences name `estate-gc-tests`, and the fan-out duty left with the copies.

## Context

Two stores rot and nothing collected either. The nix store: only msa2 ever had a
`nix.gc` (weekly, 30d — inherited from the retired CI runner, ADR-0024); nas and
kopia had accumulated every generation since June, and ADR-0075 turned image
versions into multi-GiB store closures (gitlab-ee ~3.8 GiB each) whose growth that
ADR explicitly left "bounded by generation retention and GC". Docker's image store:
never GC'd anywhere — measured on msa2 2026-08-16: 293 images, 33 active,
**314 GB, 84% reclaimable**, six ~7 GB kestras, sixteen orphaned digest-pulled
whisper images ([[docker-retention-90d]]).

The trap that kept this a design question instead of a one-liner: ADR-0073 makes
revert-the-commit the undo for compose-pinned services, and that works only while
docker still holds the previous image. The obvious `docker image prune` filters on
the image's **vendor build date** (`--filter until=`), so a freshly pulled rollback
image can look ancient — the naive prune deletes exactly the image a rollback
needs, and the failure appears mid-recovery.

## Decision

**One collector, one rule, one clock** — `modules/estate-gc.nix` +
`modules/estate-gc/estate_gc.py`, enabled fleet-wide in `modules/base.nix`:

- **Generations: 90 days, keep 2.** A profile generation survives while it is
  younger than 90 days OR among its profile's newest two — current plus one back
  always remain, however quiet the quarter (Daniel's floor). Then `nix-store
  --gc`. This replaces msa2's `nix.gc` (same Mon 02:30 slot, widened 30→90d) and
  is the first GC nas/kopia ever get.
- **Docker images: the keep-set is derived from the retained generations.** Keep
  every image any surviving generation can ask for — the rendered `<NAME>_IMAGE`
  pod-unit env (store-loaded, ADR-0075) and every literal compose `image:` pin
  (sidecars + unmigrated residue), walked across `/nix/var/nix/profiles/system-*`
  plus the booted/current system — plus images of existing containers, plus
  anything tagged or loaded within 90 days (`LastTagTime`, the stamp docker
  actually records at pull/load — not the vendor build date). Everything else is
  deleted, `rmi` without `-f`. The rollback coupling is by construction: there is
  no second retention number to drift. msa2 only (the estate's only docker host).
- **Volumes are never pruned.** A volume prune while a pod happens to be down
  would eat `nb-state` — a mesh peer identity. Counted into the receipt instead;
  reclaiming a named volume stays a deliberate act.
- **One clock: Mon 02:30 local, every host, `Persistent=true`.** Inside the
  deploy quiet window, clear of the 03:00 backup window. The kopia box is asleep
  at 02:30 and runs the missed timer right after its RTC wake — that is what
  "same time" means for a scheduled-availability host.
- **Fail-closed the soft way** (the press picker's discipline): an unreadable
  input — empty profile list, unparsable pod unit, referenced-but-missing compose
  file, empty keep-set, docker absent — holds that phase by name: nothing more is
  deleted, the reason lands in the receipt, and the unit exits red so the
  failed-units check sees it. Never a silent no-run.
- **Visibility is part of the delivery** (Daniel). Every run writes a one-line
  JSON receipt (`/var/lib/estate-gc/receipt.json`); nas and kopia embed it
  verbatim in their existing hubstats blobs, msa2's hoststats names the keys
  (`gc` on `/api/host`), and the wall's ledger card grew fixed cleanup rows —
  freed bytes + age when green, the receipt's own reason when held, **overdue**
  in red when the newest receipt outlives the weekly cadence plus a day (the rot
  detector for a dead timer). A host that never ran says "no run yet".
- **No manual prune.** The 265 GB backlog is the machinery's first run — the
  pruning is the proof (receipts recorded in [[docker-retention-90d]] at close).
- `boot.loader.systemd-boot.configurationLimit = 20` fleet-wide: the ESP holds
  menu entries for the newest 20 generations; older retained generations stay
  switchable via `nix-env`. Bounds the ESP, not the rollback.

## Consequences

- msa2's effective generation retention **widens** 30d → 90d: the store carries
  more (ADR-0075's per-version closures × ~13 weeks), accepted knowingly against
  1.8 T — the rollback guarantee is the point, reclaim is second.
- The docker keep-set parser is a contract with `modules/service-pod.nix`'s
  rendered units (`<NAME>_IMAGE` env, `WorkingDirectory`/`-f` compose path). Its
  suite (`estate-gc-tests`, in `nix flake check`) pins that contract; a module
  reshuffle that breaks the parse HOLDS the docker phase red rather than
  deleting on a wrong keep-set.
- The five standalone boxes (forgepi, nixci, watchpi, buildpi, wallpi) carry the
  module in their own repos ([[pi-gc-rollout]], same 2026-08-22 session) — with a
  deliberate boundary, decided by Daniel when investigation corrected the premise
  that the Pis had no GC: **the Pi lane keeps its local, measured generation
  horizons** (forgepi/nixci/watchpi 30 d; buildpi 14 d — its 238 GB disk fills,
  and forgepi/buildpi write every generation onto a 1 GiB firmware boot
  partition, so wider is not safer there). Uniform everywhere: the keep-2 floor
  (a floor only ever adds protection), the Mon 02:30 clock, the receipt, and the
  90 d docker belt where docker exists (forgepi gains the keep-set prune — its
  loaded GitLab images had accumulated with no prune at all). Visibility for the
  always-on four is a weekly Gatus push (`gc` group, 200 h leash — a rot detector
  for a silently dead timer; the fast failure half was already covered by
  `hosts_*` failed-units). **wallpi runs the module with no Gatus row**: powered
  off nightly, it is the box that proved a low-cadence tile freezes red with no
  way to lift itself (the retired `hosts_wallpi` lesson).
- GitLab's container registry (~16 GB on the NAS) keeps its own careful GC story
  (ADR-0017) and keeps shrinking as migrations retire self-built images — the
  tail of [[service-shape-migrate-rest]], not this mechanism.
- **The collector script exists as verbatim copies in six repos** (manamesh +
  the five standalone boxes) — drift is the price of standalone-by-design. The
  fan-out duty: a change to `estate_gc.py` starts in manamesh (where the suite
  lives), then propagates to each repo's copy by hand in the same working
  session, and every copy's module header carries its sync date. A copy whose
  behaviour matters differently per box (horizon, docker, push, wait) differs
  in its *module arguments*, never in the script body.
- Until the estate's history crosses the retention line (~Sep 2026), every run
  legitimately deletes nothing — the live proof of the DELETE branch itself is
  deferred and tracked ([[estate-gc-first-reclaim]]).
