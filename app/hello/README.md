# app/hello — Phase 1 gate spike

A throwaway pod that proves the **one load-bearing assumption** every manamesh
service rides on (ADR-0016 pod pattern; ADR-0018 feasibility #1):

> A NetBird **sidecar** shares its network namespace with **nginx**, and that
> nginx is reachable from another peer on the **sidecar's mesh IP** — with no
> published host port.

It also answers an open architectural question: **does this work in netstack
(userspace) mode, or does the sidecar need kernel mode (`NET_ADMIN` + `/dev/net/tun`)?**

## Run it

```sh
cd app/hello
cp .env.example .env          # paste a reusable, ephemeral NetBird setup key
docker compose up -d
docker compose logs -f sidecar   # wait for "Connected" / peer registered
```

Find the sidecar's mesh IP:

```sh
docker exec hello-sidecar netbird status -d    # look for the NetBird IP
# kernel mode also shows it as: docker exec hello-sidecar wg show
```

From a **second** NetBird peer (e.g. this host enrolled with the same key, or a
phone running NetBird), fetch over the mesh:

```sh
curl http://<sidecar-mesh-ip>/healthz   # -> ok
curl http://<sidecar-mesh-ip>/          # -> the hello page
```

Reaching it from another peer (not via a published port) = **gate passes**.

## Test both sidecar modes

1. `NB_USE_NETSTACK_MODE=false` (kernel) — expected to work via a real `wt0`.
2. `NB_USE_NETSTACK_MODE=true` (netstack) — set it, `docker compose up -d --force-recreate`,
   retest. If a sibling container is **not** reachable in netstack mode, the
   architecture must use kernel-mode sidecars; amend ADR-0003/0016 accordingly.

## Tear down

```sh
docker compose down -v        # also drops the nb-state volume (deregisters identity)
```

Then delete the ephemeral peer + setup key in the dashboard.
