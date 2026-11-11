# 60. Estate nix build + binary cache: msa2 pre-builds fleet closures, harmonia serves them

- Status: Accepted
- Date: 2026-07-31
- Revised: 2026-08-18 — **the builder is summoned, never polled.** The 15-min discovery
  timer, the 6 h same-rev backoff and the staleness alarm retire together;
  `nixcache-summon` (the update press, the `manamesh-builders` poke, a hand, or the one
  aimed weekly clock for nixsurfer's Renovate) is the only trigger and carries the
  verdict. See §"Revision 2026-08-18" below.
- Deciders: Daniel ("ideally we make it scalable somehow — so we can point all nix
  machines at it and msa2 does the building"; v1 consumer = nixsurfer only, with a guide
  for onboarding the rest)
- Amended by: [ADR-0074](0074-aarch64-builder-and-cache.md) (2026-08-17) — the cache gains
  **aarch64** consumers (msa2 builds for them under binfmt), and its purpose is narrowed: it
  serves what nobody else has, never a mirror of paths `cache.nixos.org` already carries,
  because the mesh peers that matter are relayed. ⚠ Nothing in this ADR ever said the cache
  was x86_64-only — it makes no statement about architecture at all. Two later documents
  cited it for that claim anyway; both are corrected by 0074.
- Amended by: [ADR-0078](0078-pi-lane-prebuilt-systems.md) (2026-08-21) — **invariant 1
  is deliberately narrowed.** For the aarch64 hosts the cache becomes a real dependency
  of their *updates* (buildpi builds each Pi's complete system, harmonia serves it, the
  box only downloads): a dead msa2 or buildpi pauses Pi updates, never running systems —
  break-glass is the retained on-box lane, by hand. The x86 fleet keeps invariant 1
  verbatim; msa2 stays the sole signer and writer.
- Amended by: [ADR-0102](0102-the-press-in-three-parts.md) (2026-11-11) — **every x86 box and
  every gate takes from the cache.** Each asks harmonia first and cache.nixos.org second, on
  cache.nixos.org's key alone, so invariants 1 and 2 stand as written and msa2 stays the sole
  signer; the cache mirrors what cache.nixos.org serves (ADR-0074's decision 1, replaced). A
  design, not yet built. The laptops' lane is unchanged.

## Context

**The trigger is nixsurfer.** The Surface laptop's own ADR-0005 chose "build locally on
cache.nixos.org, pin the Surface kernel" and explicitly reserved one upgrade path: *"if
the local kernel build becomes annoying, Daniel stands up a manamesh-owned nix cache
service; nixsurfer adds one substituters + trusted-key line."* That trigger has fired.
ADR-0005 assumed kernel bumps would be deliberate and rare, but nixsurfer's weekly
Renovate `lockFileMaintenance` (its ADR-0015) moves **both** nixpkgs-26.05 (kernel point
releases) **and** nixos-hardware master (linux-surface patches) — and the patched Surface
kernel is the one artifact no public cache has. Result: a near-weekly, hours-long,
thermally-throttled kernel compile on an 8 GB tablet (fleet-logs kernel weeks 06-26 and
07-05 both show a first-attempt `build-failed`, then ~2¾–3 h to success).

**The estate already wants this for other reasons.** ADR-0057's consequences record that
the nixci gate "loses the 32-core warm store: `nix flake check` on the N100 is
substitution-bound"; ADR-0024 and ADR-0026 both name an in-house binary cache as the
rejected-for-then accelerator. nas and kopia are "weak CPU" hosts that build their own
toplevels every deploy (kopia inside its RTC-wake power window). msa2 measures 16C/32T
(Ryzen 9 9955HX), ~72 GiB RAM free, ~1.6 TB NVMe free, always-on — and already builds its
own closure every deploy tick, warming exactly the store a cache would serve.

## Decision

One msa2 **host** service (`hosts/msa2/nixcache.nix`, switch `manamesh.nixcache.enable`)
with two halves:

- **Builder** — `nixcache-build` timer (06–23 UTC, :07/15 min, off the deploy/train
  grids): for each entry in a declarative **target registry** (the games-control
  allowlist shape), ls-remote cheap-gate → clean detached checkout of the branch tip
  (clean tree ⇒ identical `self.rev` ⇒ identical drv hashes ⇒ the consumer's own build
  becomes pure substitution) → `nix build <attr> --out-link /var/lib/nixcache/roots/<n>`
  (the GC root; the existing Mon 02:30 `nix.gc` prunes superseded paths). Serial per
  target; 6 h same-rev retry backoff; every failure path exits 0. Repos are pulled with
  **per-repo read-only GitHub deploy keys** (deploy keys are one-repo-only) over
  ssh.github.com:443 (ADR-0004 single-port egress), sops file
  `secrets/hosts/msa2-nixcache.yaml` (msa2 + admin set, **not** the Pi). Resource caps
  (CPUWeight 20, idle IO, MemoryHigh 32G) bind because root `nix build` runs on the local
  store in the unit's own cgroup — pods always win contention.
- **Cache** — `services.harmonia.cache` serving `/nix/store` with on-the-fly narinfo
  signing (key `nixcache.manamesh.org-1`, generated 2026-07-31; public half is committed
  in consumer configs). Port 5000, bound on all interfaces, **wt0-interface firewall** +
  mesh policy as the boundary (the games-control shape — no bind-vs-netbird boot race).
  `priority = 30` beats cache.nixos.org's 40, so consumers try the mesh first; paths msa2
  already holds (its own deploys' substitutions included) also arrive at mesh speed.
  Whatever msa2's store has **is** the cache: no push step, no second copy.

**Mesh/DNS**: group `srv_acc_nixcache` (machine grant, no posture — the fetch is a
background root operation; a posture-blocked fetch would only silently force local
builds) → `host_msa2:5000`; Gatus probes via a dedicated
`srv_acc_monitor_nixcache_tcp` (the claude-usage precedent). DNS name
`nixcache.manamesh.org` → msa2's mesh IP — a **recorded deviation** from "only H2S gets
DNS": the substituter URL is a fleet-wide contract (the cache can move hosts without
touching consumers), and roaming laptops get an instant NXDOMAIN off-mesh instead of a
connect-timeout stall. `srv_acc_nixcache` joins the zone's distribution groups so
membership alone suffices to resolve it.

**Consumers** add one block (recipe: `docs/runbook-nixcache.md`):
`extra-substituters = [ "http://nixcache.manamesh.org:5000" ]` +
`extra-trusted-public-keys` + `connect-timeout = 5` + `fallback = true` +
`narinfo-cache-negative-ttl = 60`. Plain HTTP is deliberate: integrity is the ed25519
narinfo signature, transport is the WireGuard mesh — the no-third-party-TLS stance.
**v1 scope: nixsurfer is the only consumer and the only build target** (its repo-side
change is nixsurfer ADR-0020); every further machine follows the runbook, serially.

**Invariants** (the design's spine):
1. **Never a dependency** — every machine keeps a complete standalone build path; cache
   or mesh down ⇒ behavior identical to before this ADR.
2. **Never a gate** — Renovate automerge, the deploy train, and login consent neither
   wait for nor know about the builder. Best-effort accelerator, full stop.
3. **Fleet-owned machines only** in `srv_acc_nixcache` — flake eval copies **private repo
   source trees** into the store and harmonia serves the whole store; this grant is read
   access to the estate's private repos. Never friend devices.
4. **One writer/signer (msa2)** — a second producer (e.g. CI push) is the moment to
   reconsider attic, not before.

**Trust note**: consumers start trusting msa2-signed binaries. msa2 is already the estate
core and NixMain's admin key already roots every fleet machine, so the effective trust
graph is unchanged — but it is now explicit, and rotation is cheap (new key name `-2`,
publish both trusted keys fleet-wide, retire `-1`).

**Backup**: `/var/lib/nixcache` is exempt, explicitly (onboarding §10) — clones of GitHub
repos plus rebuildable roots/state; a loss self-rebuilds on the next tick.

## Consequences

- nixsurfer's kernel weeks become a ~minutes download (the pending 2-bump update is the
  live proof case); msa2 absorbs the compile at ~20 min background cost, capped below pod
  priority. Store cost ≈ one closure per target (~15–25 GB first build, ~1–3 GB weekly
  delta, 30-day GC tail) against ~1.6 TB free.
- Scaling is table-driven: a new build target = one registry entry + one deploy key; a
  new consumer = one nix.settings block + one `peers` append. Serving capacity is
  effectively unbounded (read-only HTTP + signatures).
- A consumer racing ahead of the builder (login before the :07 tick) degrades to a local
  build — never worse than today. `narinfo-cache-negative-ttl = 60` keeps a mid-build
  retry from being masked for an hour.
- msa2's journal now sees upstream build breakage first (`nixcache-build` logs), but by
  invariant 2 nothing acts on it; Gatus watches serving only, and builder staleness is a
  recorded KNOWN-DEFERRED gap.
- The onboarding checklist's pod norms are deviated from knowingly: host service (must
  read `/nix/store` + the nix DB and share the store with the builder; sidecar isolation
  would add nothing — the games-control precedent), S2S-with-DNS (above), no nginx
  (harmonia is the app, not a proxy; TLS adds nothing signatures don't).

## Alternatives considered

- **Remote builders (`nix.buildMachines` over SSH into msa2).** Rejected: puts the mesh
  and msa2 in the *live* update path (nixsurfer's engine is deliberately
  mesh-independent) and requires an on-device credential into the estate core — breaking
  the stolen-laptop guardrail (nixsurfer ADR-0006). Same rejection as nixsurfer
  ADR-0005's "no msa2 in the loop".
- **Build on nixci in repo CI, push to a cache.** Rejected: a kernel build parks the
  estate's one serial runner (ADR-0057) for an hour-plus mid-train; and nixsurfer's gate
  is deliberately GitHub-hosted (its ADR-0015).
- **Attic (push-based, tokens, chunking, GC).** Rejected for now: one producer writing
  its own store makes harmonia strictly simpler (no push protocol, no storage copy, no
  DB); revisit only at multi-producer (invariant 4).
- **nix-serve(-ng).** Works, but harmonia is the maintained modern option with the
  hardened upstream module, multi-key signing and tunable priority already in nixpkgs.
- **Cachix / any hosted cache.** Rejected: third-party custody of the fleet's binary
  trust + against the no-public-footprint stance (same grounds as nixsurfer ADR-0005).
- **Trigger by webhook instead of polling.** Rejected: needs inbound reachability msa2
  deliberately doesn't have; a 15-min ls-remote poll matches the estate's
  pull-and-reconcile philosophy and costs one git round-trip.
- **Do nothing / pin harder on the laptop.** Rejected: the weekly kernel churn rides
  security-relevant nixpkgs/nixos-hardware bumps; freezing them trades heat for staleness.

## Revision 2026-08-18 — summoned, never polled

Decided by Daniel in the session that confirmed the emulated builder as the estate's shape
(done/investigate-native-aarch64-builder). The polling model above was designed for a world
of unannounced revs — Renovate merges, train landings, weekly lock maintenance. ADR-0073
deletes that world: after the train retires, every new rev is produced by the **update
press** or by an **attended hand-landing**. A discovery poll scans for events that no
longer occur unannounced, and its measured cost was never the issue (~20 s CPU/day over 67
ticks) — its problem is what it drags along:

- **The timer goes.** `nixcache-build` keeps its name and its whole per-target block; only
  the trigger changes. `nixcache-summon` is the single entry point: it queues behind any
  in-flight build, runs a fresh pass, and exits with the verdict (0 = every target
  ok/current, 1 = a target failed, named) — the answer the press's next step consumes.
- **The 6 h same-rev backoff goes.** Its subject was unattended repetition. Every run is
  now summoned by someone who reads the verdict, and an attended retry after a fix must be
  immediate — the backoff outliving the human was the failure mode that opened
  [[nixcache-on-demand]], and it also silently parked interrupted builds (a stop or reboot
  mid-build) for 6 h.
- **The staleness alarm goes, per the estate's own rule.** `no-tick-for-8h` measured
  lateness against a cadence that no longer exists; an on-demand signal has no cadence to
  be late against (the summonable-probe rule — a heartbeat for this was rejected twice on
  2026-08-13). Death is discovered at the next attended summon, which parks and pings the
  flow that summoned it. What remains on the tile is the **sticky last outcome**: a
  `.failed` marker names its target and stays red until a later summon clears it. The
  serving half keeps its untouched pull probe (`services_nixcache`), and the tile's 2 h
  Gatus heartbeat keeps watching the reporter's round-the-clock 30-min pushes — that pair
  alarms on msa2/reporter death, never on builder cadence.
- **The poke** (`hosts/msa2/nixcache-poke.nix`): msa2 subscribes to the mesh-only ntfy
  topic `manamesh-builders` on the deploy-poke mold and starts a summon per message —
  the path for hand-landed commits (a Pi repo's CI, or Daniel from anywhere on the mesh).
  One deliberate departure from the mold: **no quiet-hours check**, because no fallback
  timer converges after a dropped poke — a drop would be a silent never-built. Night
  politeness is the build unit's cgroup caps, which bind at any hour.
- **One aimed clock is the deliberate exception** (`nixcache-renovate-summon`, added the
  same day): a weekly summon Fri 08:37 UTC, 20 min after nixsurfer's usual Renovate
  automerge — the one rev producer that is unattended *and* cannot poke (GitHub-hosted,
  no mesh ntfy reach). It is a clock aimed at a known external event, not a discovery
  poll: anchored UTC because the hosted app's run cadence is UTC even though its window
  filter is Berlin, non-`Persistent` so a missed Friday falls back like any other
  unsummoned commit, and it dies with the nixsurfer lane.
- The "trigger by webhook" rejection above **stands** — that was inbound reachability,
  and the poke is an outbound subscription carrying zero capability.

Consequences: a consumer landing a commit without a summon is no longer picked up within
15 min — post-[[pi-nixpkgs-decouple]] that means a Pi holds at its last good rev with a
named refusal until someone summons (on forgepi that refusal reds `hosts_forgepi`), so the
Pi repos' CI should publish the poke on push to main. This also supersedes ADR-0074's
two-15-min-clocks landing-race note (§"What decoupling actually costs"): the builder has
no discovery clock now — the landing rule becomes *summon, read the verdict, then merge*.
