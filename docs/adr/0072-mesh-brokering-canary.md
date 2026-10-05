# 72. Mesh brokering canary: a restarted scratch peer is the probe

- Status: Accepted
- Date: 2026-08-12
- Deciders: Daniel (queued from the live outage, "queue it"); shape settled in the
  2026-08-12 build session
- Extends: [0033](0033-observability-gatus-ntfy.md) (the push/external-endpoint pattern
  gains a mesh-capability check), [0013](0013-access-control-model.md) (one more scar_*
  identity, minimal reach)
- Anchors: [0068](0068-container-lan-default-deny.md) (container peers are relay-only —
  the probe deliberately rides that path), [0002](0002-netbird-hosted-business-as-code.md)

## Context

On 2026-08-11 22:00 UTC NetBird's hosted signal plane degraded: envoy refused most new
signal streams while every **established** WireGuard tunnel kept flowing. Every Gatus
probe rides established tunnels, so the estate stayed green for the whole 2h+ episode —
including the `mesh` group's `netbird-*` API checks, whose `connected == true` reads
established state. Meanwhile any peer needing a **fresh** handshake was cut off: the hub
pod restarted on an ordinary deploy at 23:36 and was unreachable for users for hours,
zero reds. The client's own `netbird status` said `Signal: Connected` while its stream
died every 20 s — status is not evidence. Relays were 4/4 available throughout: relayed
connections are still *brokered* through signal, so relays-up is not the property either.

The class: **the mesh's ability to form NEW connections had no observer.** It is also the
capability a netbird version bump is most likely to break, which makes this probe the
named admission ticket for [[netbird-lane]] (the fleet leaving the manual update lane).

## Decision

A scratch peer whose deliberate restart is the probe, and a host reporter that publishes
the verdict out-of-band:

- **`app/meshcanary/`** — a sidecar-only pod on msa2 (standard mold, one-off key,
  identity persisted in `nb-state`). No app container: the probe runs via `docker exec`
  with the busybox wget already in the netbird image. No inbound policy, no DNS record;
  its entire reach is `srv_acc_gatus_tcp` → Gatus `/health` on rpi5.
- **`hosts/msa2/meshcanary-reporter.nix`** (tts-lane mold, every 5 min): `docker restart`
  the sidecar — the agent's in-memory state is gone, so its next connection **must** be
  brokered through signal — then poll `wget http://100.94.131.135:8080/health` from
  inside its netns for up to 120 s, and push the verdict to the
  `mesh_handshake-canary` external endpoint **from the host**, whose own established
  tunnel survives a brokering outage. A red therefore arrives as `success=false` with an
  error string; msa2 itself going dark is the tile's 16 m dead-man heartbeat.
- **Paging**: threshold 1/1 on both channels — a single fully-failed tick pages, and the
  120 s of in-run retries (not the threshold) are the flake damping. *Amended 2026-08-13
  ([[heartbeat-threshold-audit]]): as accepted this bullet read "ntfy after 2 consecutive
  failed ticks (~12 min), email at the default 4", written one day before the kestra-lane
  dead-man drill proved that on a `heartbeat:` tile any threshold >1 breaks the silence
  half — a missed heartbeat inserts ONE failed result per interval tick, so thresholds
  multiply the interval, and the inserted failure can satisfy the next tick's freshness
  check, making counts >1 a race that may never fire. The original damping assumed "msa2
  itself going dark is the tile's 16 m dead-man heartbeat" still held underneath; it did
  not. A silent reporter must page — this tile is [[netbird-lane]]'s admission probe —
  and a tick whose every brokering attempt failed for a full 120 s is page-worthy alone.*
  The 2026-08-11 evidence (one successful brokering at 23:39 amid hundreds of failures)
  still reads the same way: a tick is judged by its whole 120 s retry window, never by a
  single attempt.
- The tile joins the update train's estate-red veto like every endpoint — **by design**:
  merging anything during a brokering outage restarts pods, and a restart trades a
  working tunnel for an unbrokerable one. That operational rule lives in the alert text.

## Alternatives considered

- **rpi5-side canary peer** (the task sketch): rejected — rpi5's units are hand-installed
  (only data files ride the GitOps pull), and a repeatedly re-enrolling container peer
  there needs a reusable setup key, breaking the one-off convention for no gain. msa2
  reuses the pod + reporter molds whole and mirrors the actual casualty class (msa2
  sidecars restarting).
- **Signal-stream error counter** over sidecar logs (`disconnected from the Signal
  Exchange`, 0/h baseline → 272–429/h during the outage): rejected, not deferred — an
  upstream rewording of the log line silently zeroes the counter forever, the
  quiet-failure class the estate keeps re-learning. The capability probe cannot rot that
  way: it exercises the real path every tick and its silence has a dead-man.
- **NetBird API checks**: already present, proven blind (they read established state).

## Consequences

- ~288 deliberate restarts/day of a scratch peer: churn in NetBird's activity log and
  brief offline windows for one peer nobody consumes. `ephemeral = false` on the key so
  those windows never reap the identity.
- The canary's own sidecar rides the netbird **fleet** update lane (`update/t2`); hello
  remains the version canary (ADR-0065). When [[netbird-lane]] builds, canary-ahead
  applies to hello, and *this* tile is the fleet landing's function-grade probe.
  - **Amended 2026-08-29** ([[meshcanary-shape-exemption]]): everything after the semicolon is
    dead. hello was never made a version canary by any live mechanism — the Renovate/train
    construct behind it retired 2026-08-18 (ADR-0065's header) — and canary-ahead became
    *structurally impossible* on 2026-08-28, when one shared `pullImage` recipe replaced 25
    compose pins: a bump now moves every pod together or none. The first clause still holds,
    and the tile is still the fleet landing's function-grade probe. What the two canaries are
    is now recorded in ADR-0080's residents list: hello proves the mesh SERVES, this proves it
    still CONNECTS.
- The replacement-signal rule applies: the tile must fire once on purpose before the
  task closes — drill: `docker network disconnect` the sidecar's bridge (persists across
  the reporter's restarts), watch red + page naming the class, reconnect, watch green.
- A `mesh_handshake-canary` red with `hosts_msa2` green and deploy tiles green reads:
  the estate is fine, **do not restart anything mesh-facing** until it clears.

*(Amended 2026-10-05 — **the probe had never asked what this ADR says it asks; a try now
counts only over the canary's own route.** Found in the orientation of session 8 of
[[research-silverbullet]], which was about to close the path behind it ([[container-mesh-as-host]],
ADR-0068 amendment #4). The reporter restarted the sidecar and asked Gatus from inside it at
once. Measured on msa2 that day: at the 14:36Z tick the reporter had finished, green pushed, at
14:36:40.892Z; the restarted agent had its routes at 14:36:41.255Z and carried its first packet
to its peer at 14:36:41.793Z. The request had left by the pod's default route, been forwarded by
msa2 and gone out of msa2's own mesh interface over msa2's established tunnel — msa2's connection
table held it, from the canary's street address, completed. All 520 runs the journal still held
(from 2026-10-03 19:15Z) took 3.7–4.3 s, where a first try that fails costs five seconds more;
[[mesh-handshake-canary]]'s record has 3.3 s ticks on the first day, 2026-08-12, so it was very
likely so from the start — inferred, since nothing older can be read. A signal outage, the one
fault this canary exists for, would have left the tile green. The drill above could not tell:
disconnecting the bridge cuts the canary's own tunnel and the path through msa2 alike. **What
changed:** the probe is `hosts/msa2/meshcanary-probe.nix`, and a try is made only once the route
to Gatus leaves by another interface than the pod's default route — asked that way so that no
interface name is typed here; without such a route in the 120 s the tile says
`no-own-route-in-120s`, and with one and no answer `no-fresh-handshake-in-120s` as before. Every
branch is fired at build against a stub docker (`checks.meshcanary-probe-tests`), the old
behaviour among them: it fails eight of the nine cases. The probe does not lean on ADR-0068's
fence, which has a lever and a known way to be unhooked. **The red this ADR owed itself, fired
the same day** — the rule above says the tile must fire once on purpose, and its drill could not
make the fault: two `netbird/` landings took `scar_meshcanary` out of `srv_acc_gatus_tcp`'s
sources and put it back (Daniel: *"ok, yes"*). With its own way to Gatus gone and msa2's in
place the canary kept management and signal and had no peer; the tick that began 16:40:14Z made
every one of its tries over its own route, and the tile was red at 16:42:44Z,
`no-fresh-handshake-in-120s`, the page naming the class in that second, while msa2's own rows
stayed green. Five red ticks later the Pi had applied the grant again and the tile was green at
17:07:44Z, in a tick that had begun without it. Until that day the same drill would have left
the tile green. To fire it again, that is the drill: the canary's line in that policy, out for
one landing. A healthy tick is slower than it was, by the seconds the fresh agent needs — about
8.8 s where it had been 3.7; each tick's answer is the unit's own journal line,
`meshcanary: fresh-handshake-ok`.)*
