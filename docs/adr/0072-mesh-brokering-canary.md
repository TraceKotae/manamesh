# 72. Mesh brokering canary: a restarted scratch peer is the probe

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0072-mesh-brokering-canary.md)
> adds the measurements, the drills and the calls as they were made.

- Status: Accepted; amended 2026-08-13, 2026-08-29 and 2026-10-05
- Date: 2026-08-12
- Deciders: Daniel
- Extends: [0033](0033-observability-gatus-ntfy.md) (the push pattern gains a mesh-capability
  check), [0013](0013-access-control-model.md) (one more `scar_*` identity, with minimal reach)
- Anchors: [0068](0068-container-lan-default-deny.md) (container peers are relay-only — the probe
  rides that path on purpose), [0002](0002-netbird-hosted-business-as-code.md)

## Context

On 2026-08-11 at 22:00 UTC NetBird's hosted signal plane degraded: most new signal streams were
refused, while every established WireGuard tunnel kept flowing. Every Gatus probe rides established
tunnels, so the estate stayed green for the whole episode of more than two hours — the NetBird API
checks too, whose `connected == true` reads established state. Meanwhile any peer that needed a fresh
handshake was cut off: the hub's pod restarted on an ordinary deploy and was unreachable for its users
for hours, with no red anywhere. The client's own `netbird status` said `Signal: Connected` while its
stream died every 20 s, so status is not evidence; and the relays were up throughout, but relayed
connections are still brokered through signal, so relays being up is not the property either.

The class: **the mesh's ability to form new connections had no observer.** It is also what a NetBird
version bump is most likely to break.

## Decision

A scratch peer whose deliberate restart is the probe, and a host reporter that publishes the verdict
out of band:

- **`app/meshcanary/`** — a sidecar-only pod on msa2 with its identity persisted: no app container, no
  inbound policy, no DNS record. Its whole reach is Gatus's `/health`, through `srv_acc_gatus_tcp`.
- **`hosts/msa2/meshcanary-reporter.nix`**, every 5 minutes: restart the sidecar — the agent's memory
  is gone, so its next connection must be brokered through signal — then try Gatus from inside its
  network namespace for up to 120 s, and push the verdict to the `mesh_handshake-canary` endpoint from
  the host, whose own established tunnel survives a brokering outage. A red arrives with its reason;
  msa2 itself going dark shows as the tile's heartbeat running out.
- **One fully failed tick pages.** The 120 s of retries inside a run are the damping, not a threshold
  (the amendment of 2026-08-13).
- **A red holds the estate's updates, by design** — the update train's veto then, and since, the press,
  whose part 3 stands on this row before it touches anything (`hosts/msa2/press/estate.py`): merging
  anything during a brokering outage restarts pods, and a restart trades a working tunnel for one that
  cannot be brokered. The alert text says so too.

## Alternatives considered

- **A canary peer on the Pi** — rejected: the Pi's units were hand-installed, and a peer that
  re-enrolls over and over needs a reusable setup key, breaking the one-off convention for no gain.
  msa2 reuses the pod and reporter molds whole, and mirrors the real casualty class: msa2's sidecars
  restarting.
- **Counting signal-stream errors in the sidecars' logs** (none an hour normally, 272–429 an hour in
  the outage) — rejected, not deferred: an upstream rewording of the log line would zero the counter
  silently and forever. The capability probe cannot rot that way: it exercises the real path every
  tick, and its silence has a dead-man.
- **NetBird's API checks** — already there, and proven blind: they read established state.

## Consequences

- About 288 deliberate restarts a day of a peer nobody uses: churn in NetBird's activity log, and
  brief offline windows. Its key is not ephemeral, so those windows never reap the identity.
- The tile is the function-grade probe of a NetBird update: the estate's other canary, hello, proves
  the mesh serves; this one proves it still connects (ADR-0080's residents list).
- A replacement signal fires once on purpose before it is trusted; this tile's red is fired by the
  drill the amendment of 2026-10-05 names.
- A red `mesh_handshake-canary` with `hosts_msa2` and the deploy tiles green reads: the estate is
  fine — **restart nothing mesh-facing** until it clears.

## Amendments

### 2026-08-13 — one failed tick pages

As accepted, the tile paged after two failed ticks by ntfy and four by email. A drill a day later
proved that on a heartbeat tile any threshold above 1 breaks the silence half: a missed heartbeat
inserts one failed result per interval, so thresholds multiply the interval, and an inserted failure
can satisfy the next tick's freshness check — a race that may never fire. A silent reporter must page,
and a tick whose every brokering attempt failed for a full 120 s is page-worthy on its own.

### 2026-08-29 — no canary-ahead for NetBird updates

The plan to land NetBird updates on hello first, as a version canary, is dead: the update machinery
behind it retired on 2026-08-18, and since 2026-08-28 one shared image recipe serves every sidecar, so
a bump moves every pod together or none. The tile stays the update's function-grade probe.

### 2026-10-05 — a try counts only over the canary's own route

The probe had never asked what this ADR says it asks. The reporter asked Gatus from inside the
restarted sidecar at once, before the fresh agent had its routes, so the request left by the pod's
default route and went out through msa2's own established tunnel — measured on msa2 that day, and very
likely so from the first tick. A signal outage, the one fault the canary exists for, would have left
the tile green, and the drill of disconnecting the pod's network could not tell, since it cuts both
paths. Now the probe (`hosts/msa2/meshcanary-probe.nix`) makes a try only once the route to Gatus
leaves by another interface than the pod's default route: with no such route in 120 s the tile says
`no-own-route-in-120s`, and with one and no answer `no-fresh-handshake-in-120s`. Every branch is fired
at build against a stub docker (`checks.meshcanary-probe-tests`), and the old behaviour fails eight of
its nine cases. The probe does not lean on ADR-0068's fence. Its red was fired the same day by the
drill that makes the fault — the canary's line taken out of `srv_acc_gatus_tcp`'s sources for one
landing: the tile went red, its page naming the class, while msa2's own rows stayed green, and green
again once the grant was back. A healthy tick now takes about 8.8 s, where it had taken 3.7, and each tick's answer is the unit's own
journal line, `meshcanary: fresh-handshake-ok`.
