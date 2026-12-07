# 80. Two service lanes: nspawn NixOS containers where a nix path exists; store-built images for the rest

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0080-two-lane-service-shapes.md)
> adds the research's findings in full, every migration's own record, and the calls as they were
> made.

- Status: Accepted — decided by Daniel on 2026-08-22 after a four-lane research round, and proven by
  a spike on 2026-08-23; amended twelve times, from 2026-08-23 to 2026-11-23. The title records the
  rule as first written: since 2026-09-27 a new service goes to docker unless nix offers a big
  advantage. At the cut, nine services run in lane 1 — dndlog, vault, claude-usage, claude,
  obsidianai, exit, status, games and hub — and every other pod-bearing service in lane 2.
- Date: 2026-08-22
- Deciders: Daniel
- Amends: [0075](0075-store-built-images.md) (the runtime does move, for services with a nix path;
  docker stays the runtime of the vendor-image lane, still with store-built images),
  [0073](0073-service-shapes-nix-native.md) (the nspawn form returns, as NixOS modules inside
  `containers.<name>`, never OCI images under nspawn)
- Anchors: [0013](0013-access-control-model.md) (per-service mesh identity, kept inside the
  container), [0003](0003-per-service-pod.md) (one network namespace per service survives; the
  sidecar container does not, in lane 1), [0060](0060-estate-nix-build-cache.md) (lane-1 systems
  build inside the host's), [0068](0068-container-lan-default-deny.md) (lane-1 egress keeps the
  no-LAN posture)

## Context

ADR-0075 kept docker as the runtime, on the finding that every measured benefit came from nix
building the software, and on the assumption that uniformity was cheap. A research session on
2026-08-22 re-opened the runtime deliberately (Daniel: *"the best shape, not the one most like
today"*), and its findings changed the inputs:

- **Coverage, measured against the pinned nixpkgs, not recalled.** Of 30 pod-bearing services, 17 had
  a NixOS module and a package — the whole Matrix stack, Jellyfin, Vaultwarden and factorio at exact
  version parity, Nextcloud, LiveKit, ntfy, GitLab and six static sites; about 11 were estate code or
  packageable; and only two, Kestra and ytqueue, were vendor-only.
- **nspawn's mechanics, verified in the module's source.** `containers.<name>` supports TUN devices,
  device grants and capabilities. Tailscale inside nspawn is proven prior art; NetBird inside nspawn
  had none — the one unproven pair, hence a spike. Each container's system is built inside the host's,
  so the forge gate builds every lane-1 service, its configuration included, before it merges. The
  sharp edges were named up front: an 11-character limit on container names, resolved needed inside,
  a `stateVersion` per container, and the host's `pkgs` shared to keep evaluation memory bounded.
- **The vendor-image door on nspawn is dead** — no maintained way runs an OCI image under it — so
  software that ships only as an image can never ride lane 1, and lane 2 is permanent, not
  transitional.
- **The other shapes, each with a named blocker**: podman and quadlet (one real win, and a single
  maintainer's community flake on every service's critical path); microvm.nix (RAM reserved per VM,
  times 30 services); NetBird's embeddable client (a bespoke proxy for every service not written in
  Go, and its userspace network stack breaks host-originated UDP, which LiveKit's media and the exit
  need); k3s (cluster state outside the system generations); Incus (guests updated imperatively); a
  bare network namespace per service (one host nginx cannot carry 30 identities).

The permanent residue was two services and the module-ready upside seventeen: two dialects bought far
more than they had been priced at.

## Decision

### The ladder — one question per rung, asked in order

| lane | test | what it is |
|---|---|---|
| **0** | needs no mesh identity of its own | a plain NixOS host service (retired 2026-09-29) |
| **1** | a first-class nix path exists: a NixOS module, or estate code | an **nspawn NixOS container**, `containers.<name>` with a private network and a TUN device; inside, three ordinary units — the service, NetBird's client (the service's mesh identity, on its own `wt0`) and resolved. No image, no sidecar container, no docker. |
| **2** | everything else — a vendor OCI image is the artifact | ADR-0075 unchanged: docker and compose beside a NetBird sidecar, the image a store-built derivation |

Since 2026-09-27 the ladder no longer decides by itself: both lanes are weighed (the amendments below).

- **Named lane-2 residents**: GitLab and its runner (Daniel: the omnibus package buys upgrade machinery
  and support), Kestra (its sandbox is a container runtime), ytqueue, and Foundry and Minecraft (their
  instance, licence and manual-start machinery is pod-shaped). The shared NetBird sidecar recipe serves
  lane 2 for good.
- **The spike is the first lane-1 migration**: dndlog, a static site with no state — one unproven
  thing, not three. Five proofs, all required: the peer's identity carried over and persistent;
  reachability over `wt0`, TLS terminated inside the container; a failure signal fired once on purpose —
  msa2's health publisher reads each container's inner units, since `container@` stays green while one
  fails; the cost measured; and rollback by one generation switch.
- **Rules carried and added.** Everything that enumerates services — the press's stop step, the deploy
  health gate, the reaper, the garbage collector's keep-set — speaks both `manamesh-pod-*` and
  `container@*` from the first migration on. Rules 1–3 and 6–8 of ADR-0073 apply to lane 1 as written.
  Lane-1 hygiene: names of 11 characters at most, resolved inside, a start timeout sized per service, the
  host's `pkgs` shared, and one egress NAT unit per host that honours ADR-0068's no-LAN posture, its
  /24s allocated downward from the top of ADR-0063's `172.16/12`, away from docker's upward-growing pool. **A cable is not a local door**: a lane-1 container is reached over the mesh only (ADR-0068 #2), its
  service ports opened on `wt0` and never on every interface, and a consumer on the host with no identity
  of its own — a CI job — borrows its runner's. **In a shared-namespace pod, the lane
  is set by its least nix-native member**, and a library in nixpkgs is not a nix path to a server.

## Consequences

- The press moves lane-1 services by `nix flake update`, with no recipe to keep.
- The gate gets teeth: a lane-1 configuration error fails `nix flake check` before it merges.
- nixpkgs' packaging replaces the vendor's for lane-1 services: different bugs, nixpkgs' pace.
- **Two dialects for good** — the named price, bounded by every enumeration speaking both from its
  first consumer on.
- The migrations ran one per session, from 2026-08-23 to 2026-09-02, and two reversed this ADR's
  designation: tts and Matrix landed in lane 2. What they taught, as rules the next migration follows:
  - A writable host contract that crosses into lane 1 changes hands: a bind mount carries raw uids, so
    the writer's uid must match on both sides — and a NixOS unit's sandbox (`ProtectSystem=strict`)
    must allow the write too, as the arc's first failed landing, the hub's, found with about 35 minutes
    dark.
  - The container's name is not the peer's name: the 11-character limit binds the container, while the
    inner hostname keeps the peer's name, its DNS label and its Gatus row.
  - A recorded blocker is a hypothesis with a date on it: measure it at pickup.
  - A task's one-line description of a service is a hypothesis until the service's folder and ADR have
    been read.

## Amendments

### 2026-08-23 — the spike holds, vault goes second, and tts lands in lane 2

dndlog ran as the first lane-1 container with all five proofs: its identity carried over without
re-enrollment, at about 10 MiB of closure and a second of evaluation, rollback in about 76 s. The first
container on a host changes dhcpcd's configuration, so that one landing goes by reboot. vault, dndlog's
twin, went second, and its mold showed that egress NAT must be one unit per host: per-service copies
would have flushed each other. tts, designated next, landed in lane 2 instead — its engine ships only
as an image, and one namespace cannot hold two runtimes.

### 2026-08-29 — the two canaries stay lane-2 pods

hello and meshcanary stay pods because lane 2 is permanent: something must keep proving the pod runtime
healthy with a clean red, and meshcanary does the same for brokering (ADR-0072). Moving either would
remove a signal, not move a service.

### 2026-09-01 — Matrix stays in lane 2, with a nix path present

A first-class nix path existed and was measured, and lane 2 won anyway: moving the estate's most
user-visible, most finely tuned pod meant a database restore across C libraries and a long settings
translation, for nothing the posture requires — the update axis is not a lane property, since a recipe
tracks the vendor directly. What lane 2 gives up is recorded for a later revisit: configuration checked
by the gate, per-unit reds, and two secrets that could retire.

### 2026-09-01 — Nextcloud stays in lane 2, at version parity

Its version blocker expired before the migration ran, and lane 2 was chosen anyway, on Matrix's
grounds, for the estate's heaviest user-visible state. For a future revisit: nixpkgs drops old majors,
so a lane-1 Nextcloud more than one major behind would walk its hops through older nixpkgs revisions.

### 2026-09-02 — factorio joins the residents on the merits

Its recorded blocker, a token for the expansion, was measured false at pickup, so lane 2 is a choice:
the games pods' contract, factorio's stable channel, and all three game servers in docker.

### 2026-09-02 — Minecraft lands as designated, the one service with no automatic updates

Daniel: *"minecraft should NOT receive any automatic updates"*. Its recipe is a declared pin at the
running digest, and the decision lives in the recipe's header with the pin.

### 2026-09-27 — lane 2 is the default, and lane 1 has to earn its place

Daniel: *"the 'nix pulls, docker runs' shape is preferred, even if a nix module exists. Both lanes
should be looked at when setting up a new service and nix only wins if it has a big advantage over
docker run."* A new service weighs both lanes and takes docker unless lane 1 shows a big advantage,
named in its task and its ADR; a NixOS module existing is not one by itself. The services already in
lane 1 are not re-decided by it.

### 2026-09-29 — rung 0 retires, and one question decides for every app

Daniel: *"this keeps it simple. 'We go with docker unless nix offers a big advantage'."* An app with
no mesh identity of its own is weighed the same way; in docker it is a pod, and every pod has a sidecar
unless it needs none. Still, *"This does not mean I want to migrate existing lane 1 containers."*

### 2026-10-23 — the first pods with no sidecar (ADR-0095 §4)

obsidianai's agent reaches the world through two doors, squid and the model gateway, which nothing on
the mesh, the LAN or another pod reaches — only msa2's own host. They are the first pods with
`sidecar = false`, which loads no sidecar image and refuses a setup key. A pod anyone else has to reach
is a service, and keeps its sidecar.

### 2026-10-23 — a small VM for a job, beside the two lanes (ADR-0095 §1)

obsidianai's agent runs each run in a VM of its own under cloud-hypervisor, for a kernel of its own and
a launcher with no privilege. A job's sandbox, not a service, it takes neither lane: its guest is a
NixOS system of this flake, which the press moves like an image, and since the gate cannot boot it, a
self-test on msa2 is its failure signal.

### 2026-11-14 — the services already in lane 1 move to docker too, on images apart from the hosts' release

Read against NixOS 26.11's parent, a release bump changes every lane-1 container whole, and seven of
the fifteen items the read found came from services sharing the hosts' release; the twelve vendor
images pinned by digest did not move at all. Daniel wanted a release bump that *"just"* changes the
underlying system, and took the agent's proposal: *"yes lets adopt this direction."* A third-party app
runs its upstream's official image, pinned by digest and moved by the press; the estate's own code runs
a nix-built image on a package set that is not the hosts' release; and lane 1 stays where NixOS
integration is the service's value — exit, whose tunnel, policy routing and kill switch are NixOS's own
networking. One service at a time, Jellyfin first.

### 2026-11-23 — the moves land before 26.11, obsidianai's own code leaves the release inside its container, and the containers that are little more than nginx stay

Nothing technical waited for 26.11. Daniel: *"The whole goal is about moving stuff out of the press
that doesnt need to depend on nix so major rollovers (like 26.05 -> 26.11) can happen easier without
needing on the run fixes."* So ntfy and vaultwarden move to their official images before msa2's move, and the nix-built images take
a package set of their own, held to the hosts' revision until the hosts move. obsidianai stays in lane 1 — a pod would give
up its secrets, which only the container's own key reads, and the tie between its api and worker that
systemd holds — while its Python app builds from the images' package set; the container's NixOS stays on the hosts'
release, and so does its agent box's guest. status, games, hub, claude
and claude-usage stay in lane 1 beside exit and, for now, dndlog and vault: *"right now they are at low risk of
breaking since its basically just nginx."* The images' package set reaches a new release by one change
by hand, after the hosts have landed on it.
