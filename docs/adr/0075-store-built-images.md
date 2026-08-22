# 75. Store-built images: the image is a nix derivation, docker stays the runtime

- Status: Accepted — locked with Daniel in the 2026-08-18 design session, validated the
  same day against the pinned nixpkgs (`02e08985`) and the production digests; the open
  call (gitlab-ee) decided by Daniel 2026-08-18.
- Date: 2026-08-18
- Deciders: Daniel
- Amends: [0073](0073-service-shapes-nix-native.md) (the three-shape taxonomy becomes two;
  the nspawn form retires unbuilt), [0007](0007-container-runtime-compose-systemd.md)
  (compose *stays* the only runtime after all — what 0073 opened, this closes),
  [0017](0017-custom-image-build-and-gitlab-storage.md) (the registry's self-built half
  retires service by service as migrations land)
- Anchors: [0013](0013-access-control-model.md) (per-service mesh identity — untouched, the
  sidecar mold is exactly why this amendment is cheap),
  [0060](0060-estate-nix-build-cache.md) (store-built images ride the ordinary
  build-and-cache path with no per-service wiring)
- Amended by: [0080](0080-two-lane-service-shapes.md) (2026-08-22 — "the runtime does
  not move" is revised: module-covered services get a second lane, nspawn NixOS
  containers; docker + this ADR's image mechanism remain as the vendor-image lane)

## Context

ADR-0073's Shape 2 conflated two decisions: *nix builds the software* and *systemd-nspawn
runs it*. Pressure-testing "what is Shape 2 actually buying?" in the 2026-08-18 session
separated them: every measured benefit — updates become pointer moves, `nix flake check`
builds the services, content-addressing replaces the pin cycle, rollback rides generations —
comes from the first half. The second half (nspawn) bought nothing the estate wanted and
cost a second runtime: new secrets/TLS bind rules, a `container@*` enumeration beside
`manamesh-pod-*` in every tool that lists pods, and a migration step per service that moves
identity, state and probes for no user-visible gain.

Validated the same day, on the workstation, against the pinned nixpkgs and production
digests (evidence in [[service-shape-migration-procedure]]): whisper's runtime deps exist at
the pinned rev (faster-whisper 1.2.1 exactly); a `streamLayeredImage` build is assembly-only
(~9 s, 939.5 MiB closure); the tag is content-derived and moves when contents move;
`nix-prefetch-docker` output is literally `pullImage`'s argument set; a vendor-base +
nix-layer image (nextcloud's shape) builds in 4 s with the vendor's Env merging through.

## Decision

### Two shapes, not three

| | shape | test |
|---|---|---|
| **0** | host service | needs no mesh identity of its own |
| **—** | store-built image | needs mesh identity: a docker container whose **image is a nix store artifact**, under the unchanged compose + sidecar mold |

Shape 1 stops existing as a category. Vendor vs self-built is just the derivation's body:

- **built from nixpkgs** (`dockerTools.streamLayeredImage`) — thin services whose deps
  nixpkgs carries (whisper, the pilot);
- **vendor base + nix customisation layer** — where the vendor's packaging is the value
  and the estate adds a layer (nextcloud);
- **pure `pullImage`** — the vendor's image, verbatim, as a fixed-output derivation.

**gitlab-ee rides `pullImage` like everything else** (Daniel, 2026-08-18). The ~3.8 GiB
uncompressed store cost per version was weighed against a named-residue compose pin and
uniformity won: one mechanism, no residue category, a bad digest fails at nixci's gate with
nothing touched, rollback rides generations for every service identically. Consequence:
**the one-press resolve pass writes only `pullImage` argument sets in nix — never compose
lines** — and the declared-pin lint's target is simply "no raw `@sha256:` registry reference
outside a derivation".

### The runtime does not move

docker + compose + netbird sidecar + `modules/service-pod.nix` stay exactly as they are.
`virtualisation.oci-containers` was considered and **rejected**: it wins only the image
loading and costs the whole pod mold — the sidecar netns, whole-stack lifecycle, the
instances machinery, `app/<svc>/` as the unit of a service.

The loader is one option on the existing mold: `manamesh.pods.<name>.images = [ <drv> ]`.
Each derivation is a stream script; `ExecStartPre` pipes it into `docker load` (idempotent —
already-present layers are a fast no-op), the module renders `<NAME>_IMAGE=name:tag` into
the unit's environment, and compose interpolates `${WHISPER_IMAGE}`. A failed load fails
the unit loudly — the deploy health gate sees it (that is the replacement failure signal
for the retired `:build` job's red).

### Config overlay is Env-only

Measured from `stream_layered_image.py` at the pinned rev: a derived image's config
inherits **only `Env`** from a base image. A vendor-base derivation must restate
`Entrypoint`/`Cmd` explicitly (nextcloud's, extracted from the pulled base tar:
`["/entrypoint.sh"]` / `["php-fpm"]`). This is a rule every vendor-base migration follows,
recorded here so it is not rediscovered per service.

### What dissolves for a migrated service

Rebuild detection, registry push, digest pins and pin-writing — **content-addressing is the
pin**. nixci gates the image as an ordinary derivation inside the host toplevel (a yanked
or garbled upstream fails at the gate, not at deploy); msa2 builds it and harmonia serves
it like any other store path; the NixOS generation carries the drv + tag, so rollback is
the generation switch it already was for host config. Registry pull credentials
(`DOCKER_CONFIG`) leave the unit with the registry reference.

## Amendment (2026-08-21): path-ruled version discovery — the picker

[[update-one-press]] deliberately deferred version discovery: prefetch answers "what
digest is this tag now", never "does a newer version exist". That stays the rule for
ordinary services — with ONE scoped exception, decided in the [[gitlab-update-path]]
design round (Daniel, 2026-08-21): **services whose upgrades carry path rules get
their versions chosen by the press**, because without discovery the press can never
move them at all (their versions live in the tag), and their hops must be *chosen*
lawfully, not merely taken.

The mechanism (the **picker**, in `update-press.py`'s resolve): read the current
version from the service's `pullImage` recipes, read what upstream published and what
the path rules allow, take **the highest version reachable in one legal jump** per
press, and write the recipes — several stops behind simply means several presses.
Fail-closed the soft way: any unreadable input *holds that service by name* while the
rest of the press proceeds. The admission tickets remain the merge backstop and the
one-way doors the switch backstop — the picker is a third layer above them, never a
replacement. gitlab is the first path-ruled service (required stops + runner pairing,
both instances moved to the same version); nextcloud's no-major-skip rule is the
known second customer and joins as a rule function + recipes, not a redesign.

## Consequences

- **ADR-0073's twelve rules survive with two edits**: rule 4's `container@*` enumeration
  retires unbuilt (there is only `manamesh-pod-*`), and rule 5 (docker retention ≥ 90 days)
  now protects only images still *pulled by* compose — for store-built services the
  generation + store hold the rollback artifact, so [[docker-retention-90d]] shrinks to the
  unmigrated residue and the sidecar images.
- **[[update-one-press]]'s resolve pass simplifies**: `nix flake update` moves every
  store-built image; one `nix-prefetch-docker` pass refreshes `pullImage` argument sets;
  there is no compose-write path.
- **The store grows by vendor image closures** (gitlab-ee ~3.8 GiB/version, nextcloud base
  ~1.5 GiB/version, uncompressed), bounded by generation retention and GC — accepted
  knowingly against docker's measured 314 GB unmanaged baseline.
- **Per-service version lag becomes nixpkgs' lag** for nixpkgs-built bodies (whisper:
  fastapi 0.136.3 vs pip's 0.141.1 at migration) — accepted; version *policy* stays a
  pinned attribute per ADR-0073 rule 7.
- The migration procedure collapses: identity, state, secrets, TLS and the compose mold
  are untouched by an image-source swap, so a migration is the image derivation, the
  compose interpolation line, the `images` entry, and the same-change deletion of the old
  build machinery — with probe continuity intact (rule 8).
