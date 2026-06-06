# 3. Per-service pod: app + db + nginx (TLS) + NetBird sidecar; one mesh peer per service

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-06 — added the whole-stack restart consequence
- Amended: 2026-06-06 — sidecar must run **kernel-mode** WireGuard (`NET_ADMIN`+`/dev/net/tun`); netstack can't serve a netns-sharing sibling (Phase 1 spike)

## Context

Services must be isolated from one another, reachable by friends only on specific ports, with TLS terminating on our own hardware (ADR-0002). We need a unit of deployment that (a) gives each service its own mesh identity for per-service ACLs, (b) keeps a service's components (app, database) talking locally without crossing the mesh, and (c) terminates TLS in-house.

## Decision

Deploy each service as a **pod**: the application, its database (if any), an **nginx** TLS terminator, and a **NetBird sidecar**, all **sharing one network namespace** — the sidecar owns the netns and the others join via `network_mode: "service:<sidecar>"`.

- The sidecar is the pod's **sole mesh peer**: it joins with its own setup key and group, giving the service a distinct NetBird identity that is ACL'd independently (ADR-0002, ADR-0005).
- The sidecar runs WireGuard in **kernel mode** — it carries `NET_ADMIN` + `/dev/net/tun` (and `net.ipv4.conf.all.src_valid_mark=1`) so NetBird creates a real `wt0` interface **in the shared netns** that a sibling can bind against. This is required, not incidental: **netstack (userspace) mode does not serve a netns-sharing sibling** — its gVisor stack answers ICMP and NetBird's own listeners but **refuses inbound TCP** to nginx, because the WireGuard-decapsulated traffic never reaches the real netns sockets nginx is bound to (validated empirically by the Phase 1 `app/hello` spike). `NET_ADMIN`+TUN is the standard in-container WireGuard grant and far short of `--privileged`.
- Inside the pod, components talk over `localhost`; the database is **never** exposed to the mesh. nginx binds `:443` on the mesh interface and proxies to the app on loopback. Only the port(s) nginx serves are reachable by other peers.
- Persistent data arrives as bind-mounted volumes — file storage from the NAS via the host plane (ADR-0004), databases on msa2's local NVMe.

## Consequences

- **Per-service zero trust:** a friend group reaches exactly this service on `:443` and nothing else; a compromised service cannot reach another except via an explicit mesh policy.
- **TLS terminates inside the pod**, on our hardware; no plaintext leaves the box.
- The pod maps 1:1 onto a self-contained `app/<svc>/` folder (compose + config), matching the repo convention (ADR-0007).
- One NetBird peer per service (plus host agents) consumes peer count — a non-issue on Business (ADR-0002). Multiple sidecars on msa2 use distinct WireGuard ports (ADR-0004).
- Shared-netns means co-located containers can't independently bind the same port — acceptable, since a pod is one service unit.
- **Sidecars carry `NET_ADMIN` + `/dev/net/tun`** (kernel-mode WireGuard) — a deliberate, bounded capability grant (not `--privileged`); netstack would avoid it but cannot serve the pod's inbound mesh traffic. Each service's `compose.yaml` therefore declares this on its sidecar.
- **Operate the pod as one compose stack.** The components share the sidecar's network namespace, so restarting one alone (sidecar *or* app) breaks the others' networking. Bring the pod up and down as a whole `docker compose` stack — **only ever restart the entire stack, never individual components** (the `service-pod.nix` unit does `compose up`/`down` on the stack — ADR-0007).

## Alternatives considered

- **NetBird agent inside each app container** — rejected: bloats images and couples the app image to the mesh client, complicating independent updates. The sidecar keeps the image clean and the client separately pinned.
- **One shared host agent routing to per-service Docker networks** — rejected: a single mesh identity for all services defeats per-service ACLs and turns one compromise into a pivot to all.
- **Per-service Docker network with host-published ports** — rejected: needs host port management and a host/public ingress surface; the sidecar exposes services only on the mesh.
