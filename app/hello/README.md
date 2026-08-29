# app/hello — the pod layer's canary, and the pattern every pod copies

`hello` is a live service with no users. It serves a trivial page over the mesh at
`hello.manamesh.org`, and it exists so that two things are always being proven:

1. **The pod mold works.** Sidecar + a sibling nginx sharing its network namespace, the
   in-house wildcard terminated inside the pod, split-DNS resolving, and the whole stack
   started by one systemd unit — that is the shape (ADR-0003/0012/0016), and hello is the
   minimal instance of it. `new-service-onboarding.md` §2 says to copy the sidecar block
   from this folder's `compose.yaml`.
2. **A breakage in that mold gets a CLEAN red.** Every other pod would red too — with its own
   application's health mixed into the verdict. hello has no application to blame, and its
   probe never churns on deploys, so a red here means the pod layer and nothing else.

⚠ **Its Gatus row carries msa2's only `*.manamesh.org` expiry check**
(`control/watchpi/gatus/config.yaml:85-91`) — one cert serves every service, so it is checked
once, here, rather than alarming N times.

**Decided 2026-08-29 (Daniel, [[hello-shape-decision]]): hello stays a pod, permanently.**
[[estate-nix-native]] ends at 13 lane-1 containers and **14 pods**, so the pod mold is half
the estate and not a shrinking residue — the canary is for the shape that stays. What is still
owed is its lane-2 body: the `nginx:alpine` digest in `compose.yaml` becomes the shared store
recipe ([[nginx-alpine-drv]]). The sidecar already reads one (`${NETBIRD_IMAGE}`).

**Do not `docker compose down -v` this pod.** The `nb-state` volume holds its mesh identity;
dropping it deregisters the peer, and the DNS record plus `admin_hello_tcp` (`netbird/policies.tf`)
are declared against that name. Lifecycle is the pod's systemd unit, like every other pod.

## How it started — the Phase 1 gate (2026-06, historical)

This folder began as the spike that proved the one load-bearing assumption the whole estate
rides on (ADR-0016 pod pattern; ADR-0018 feasibility #1):

> A NetBird **sidecar** shares its network namespace with **nginx**, and that nginx is
> reachable from another peer on the **sidecar's mesh IP** — with no published host port.

It also answered whether netstack (userspace) mode could serve a netns-sharing sibling: it
cannot — ICMP only, TCP refused — which is why every sidecar in the estate runs kernel mode
with `NET_ADMIN` + `/dev/net/tun` (ADR-0003, and the note in `compose.yaml`). The gate passed
on 2026-06-10, and `curl https://hello.manamesh.org` has returned a browser-trusted 200 over
the mesh since. The pod was never torn down, and the reasons above are why.
