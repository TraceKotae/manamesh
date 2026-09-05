# 7. Container runtime: plain compose run by a NixOS systemd module

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — restarts are stack-level, never per-container
- Amended: 2026-09-05 — the module owns a stop leash, and reads one compose key to derive it

## Context

All hosts run NixOS declaratively; all services are dockerized. The repo convention is a self-contained `app/<svc>/` folder holding *everything* for a service, and the guiding values are "simple for the admin," "no scaffolding," and "prefer artifacts we can actually test." We must choose how NixOS runs the containers.

## Decision

Each service's `app/<svc>/compose.yaml` is the **real, runnable source of truth** — `docker compose up` works standalone for testing. A small reusable NixOS module (`modules/service-pod.nix`) runs that compose file as a **systemd unit**, wiring in the bind-mounts (NAS data, the wildcard cert), the NetBird sidecar, startup ordering, and restart policy. Each host enables the services it runs with a one-line entry.

## Consequences

- The compose file is portable and **directly testable in isolation** — matching "test its function" and "no scaffolding" (no code-generation step).
- Each service folder is self-contained; the host config stays a thin list of "what runs here."
- Lifecycle, dependencies, and mounts remain declarative and managed by systemd/NixOS.
- Nix doesn't introspect the compose contents (no Nix-level type-checking of the compose). Accepted — the trade is simplicity and testability.
- Pod startup ordering (sidecar before app) needs care; the module encodes it once.
- The unit manages the **whole compose stack** as one unit; lifecycle actions (including restarts) are **stack-level, never a single container** — the shared netns (ADR-0003) makes per-container restarts unsafe.

## Amendment 2026-09-05 — the stop leash, and the one compose key Nix now reads

**What was wrong.** The module set no stop timeout, so every container got compose's
undeclared default of **10 s** and was SIGKILLed at it. Measured on msa2 across eight
consecutive stop passes: 4–7 containers force-killed *every* time, without exception —
and not only at shutdown. The nightly backups stop a pod to snapshot it (ADR-0011), so
nextcloud (03:05), gitlab (03:20) and craig (03:50) were force-killed nightly, which made
"each service is gracefully stopped → snapshotted" untrue for exactly the copy you restore
from. gitlab stops cleanly in **7.6 s** idle (exit 0) but takes **~10.5 s** under a
whole-estate stop pass: it lost the 10 s race 8 times in 9.

**Decision.** `modules/service-pod.nix` owns a **stop leash**: an estate floor of **60 s**,
raised per pod by the maximum `stop_grace_period` that pod's own `compose.yaml` declares.
The leash is passed as `docker compose down --timeout <leash>`, and the unit's
`TimeoutStopSec` is derived from the same expression (`leash + 60 s`). A container that
*cannot* stop on a signal is declared at its seat with `stop_signal:` and a written reason,
rather than being silently truncated — under a long leash an undeclared offender costs a
visible minute instead of an invisible 10 s (Daniel's call, 2026-09-05: a long leash to
catch offenders, not a tight timer that mostly gets away with it).

**Why the flag can only be a maximum.** `--timeout` is a blunt override in *both*
directions — measured on msa2's daemon with a three-service fixture: `stop -t 5` stopped a
service declaring `30s` at 5.07 s, and `down --timeout 45` made a service declaring `3s`
wait the full 45.3 s. So a flat leash would silently void a declaration; the module takes
the max, and *refuses at eval* a declaration below the floor (which the flag would stretch
upward anyway, leaving a number in the file that nothing honours).

**⚠ This narrows the "Nix doesn't introspect the compose contents" consequence above.**
The module now reads exactly one key, `stop_grace_period`, from each pod's compose file.
That is a deliberate departure, taken because the alternative had already failed in the
tree: `app/minecraft/compose.yaml` declared `stop_grace_period: 120s` with the comment
*"never clip the save (ADR-0045)"* while its unit ran on systemd's 90 s default — two
numbers that had to agree, with nothing checking them, and the declared 120 s therefore
**unreachable**. Deriving both from one expression makes that drift impossible. The reader
is deliberately brittle rather than clever: it matches only plain-seconds (`90s`) at the
start of a line, and **throws** on any form it cannot parse (`2m`, `1m30s`) rather than
letting a value drop silently out of the maximum and clip the save it was protecting.
No other compose key is read, and none should be without amending this again.

## Alternatives considered

- **compose2nix** (generate NixOS services from compose) — keeps compose authoring but adds a codegen step; rejected to avoid scaffolding now, reconsider if Nix-native lifecycle control is wanted.
- **arion** (compose written in Nix) — most "pure Nix," but the folder would hold a Nix file instead of a portable `compose.yaml`; rejected against the folder/testability convention.
- **`virtualisation.oci-containers`** — native but expresses containers in Nix, not compose; same departure as arion.
