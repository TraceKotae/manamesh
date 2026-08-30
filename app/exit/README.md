# app/exit — Mullvad exit node (ADR-0037)

Lets Daniel's devices **opt in** to route their internet traffic out through **Mullvad** for
obfuscation. A per-service pod on msa2 (ADR-0003) — nothing host-installed; the routing layer is
contained to the pod's network namespace.

## Shape

Two containers sharing one netns:

```
  phone --mesh(wt0)--> [ forward + SNAT + kill-switch ] --> mlv0 --> Mullvad --> internet
         NetBird routing peer                               Mullvad WireGuard (egress)
```

- **`sidecar`** — stock `netbird` image (the pod's mesh peer + the **routing peer**). Advertises
  `0.0.0.0/0` + `::/0` (`netbird/routes.tf`, cycle C). IPv4 forwarding is on via compose sysctls.
- **`egress`** — custom image (`Dockerfile`: alpine + wireguard-tools + iproute2 + nftables). Its
  `entrypoint.sh`, in the shared netns: waits for `wt0`, brings up Mullvad as a raw WireGuard
  interface `mlv0`, routes **only** `iif wt0` forwarded traffic into a dedicated table → `mlv0`,
  SNATs it, and installs a **kill-switch** (forwarded traffic may leave only via `mlv0`; a dead
  tunnel fails closed — no WAN leak). The sidecar's own NetBird underlay + Mullvad's handshake keep
  the netns default route (→ msa2 WAN), so devices still hole-punch **Direct**.

## Secrets (`app/exit/secrets.yaml`, sops)

- `exit_nb_setup_key` — the sidecar's NetBird setup key (from `netbird/`, cycle A; read on the Pi:
  `sudo manamesh-tofu output -raw setup_key_exit`).
- `exit_mullvad_private_key` — the Mullvad WireGuard **private key** (the lone app secret). The
  non-secret server selection (`MULLVAD_ADDRESS` / `_PEER_PUBLIC_KEY` / `_ENDPOINT`) is git-visible
  in `compose.yaml`. Rotatable any time by regenerating a key on mullvad.net.

Current server: **Gothenburg `se-got-wg-001`** (`185.213.154.66:51819`). Swap by editing the three
`MULLVAD_*` values in `compose.yaml` (and the key in sops if you regenerate) and redeploying.

## Deploy order (custom image → pin → enable)

1. **B-code** (this folder + root CI include): merge → the mirror builds the `exit` image.
2. **Pin the digest**: write the built image's `:tag@sha256` into `compose.yaml` by hand
   (from the registry / build-job log) — manual until the one-press update job lands
   (ADR-0073; pin-bot retired 2026-08-18).
3. **B-enable**: `hosts/msa2/services.nix` wires the sops secrets + `manamesh.pods.exit.enable =
   true` + `DOCKER_CONFIG`; create `app/exit/secrets.yaml`. Merge → the pod deploys, the sidecar
   enrolls as peer `exit`.
4. **Cycle C** (`netbird/`): the `0.0.0.0/0` + `::/0` routes. (The mesh pushes **no** resolver — see **DNS** below; ADR-0037 amended 2026-07-14.)

## Verify (on the phone)

Enable the `exit` exit node in the NetBird app (Android: reconnect once — the DNS-at-establishment
race). Then: `am.i.mullvad.net` shows the Mullvad IP (`mullvad_exit_ip: true`); a DNS-leak test
shows Mullvad's resolver **only if you've set Mullvad DoT client-side** (see **DNS** below);
toggling the exit off restores the real IP;
`docker exec exit-egress ip link set mlv0 down` must make traffic **fail**, never show msa2's home IP.

## Enable / disable for a device

Two independent layers — *availability* (declared in git, the approval gate) and *use* (a runtime
toggle on the device):

**Make it available to a device** (one-line PR — the approval gate, ADR-0002):
- Append the device's enrolled peer to `acc_exit.peers` in `netbird/groups.tf` (it must already be a
  mesh peer). After the next Pi reconcile (~5 min) it receives the `0.0.0.0/0` + `::/0` route as a
  *selectable* exit node.
- Revoke: remove it from `acc_exit.peers` — the route drops on the next reconcile.

**Use it on the device** (runtime, opt-in — account Auto-Apply is OFF, so it is NEVER automatic):
- NetBird client → *Exit nodes* / *Use exit node* → select `exit`. On Android, disconnect +
  reconnect once (the DNS-at-establishment race).
- Stop using it: toggle the exit node **off** in the client — immediate, no config change.

Only `0.0.0.0/0` + `::/0` (internet) is steered; mesh traffic (`100.x`) never goes through the exit.

## DNS

The mesh pushes **no resolver** to `acc_exit` devices (as of 2026-07-14; ADR-0037 amended). Only the
`manamesh.org` zone is distributed — mesh names resolve; every other name uses the **device's own
resolver**, on- or off-exit. With the exit ON, those queries ride the Mullvad tunnel like all other
traffic (the resolver sees a Mullvad IP, not yours).

Why no mesh-pushed Mullvad DNS: `194.242.2.x` answers plain Do53 **only inside a Mullvad tunnel** —
publicly it is DoT/DoH-only (verified 2026-07-14: `udp/53` + `tcp/53` off-tunnel return nothing; only
`:853` DoT answers). NetBird can push only plain `udp/53`, so a mesh-pushed Mullvad resolver is dead
whenever the exit is OFF — it broke `nixsurfer` on systemd-resolved (Android had hidden it by falling
back to its own resolver). See the ADR-0037 2026-07-14 amendment.

**Want guaranteed no-log Mullvad DNS regardless of exit state?** Set it on the DEVICE as **DoT** —
publicly reachable, works on and off exit, no dependency on this pod:
- NixOS (systemd-resolved): `DNS=194.242.2.2#dns.mullvad.net` + `DNSOverTLS=opportunistic`; confirm
  `manamesh.org` names still resolve on the `netbird` link before switching to strict.
- Android: Settings → Private DNS → `dns.mullvad.net`.

## Availability — do NOT put the admin machine (nixmain) on it

The exit is a **single routing peer** (no HA) and the pod runs **on msa2**, so it is *down* whenever
the pod crashes/redeploys, the Mullvad tunnel drops, a deploy quarantines, **or msa2 itself is down**.

A device with the exit *enabled* when it goes down loses general internet until it recovers or you
toggle the exit off: the `0.0.0.0/0` route points at a dead peer and the kill-switch fails **closed**
(no leak, but no internet either). Mesh traffic (`100.x`) and DNS still work — DNS no longer rides the
exit at all (the device uses its own resolver, or client-side Mullvad DoT) — but web/egress is gone.

⚠️ **`nixmain` (the admin workstation) must NOT be in `acc_exit` for now.** It is the machine you
would use to diagnose and fix the estate, and because the pod lives on msa2 a *msa2-down* incident
takes the exit down at the same moment — so an exit-dependent nixmain could lose internet exactly
when you need it to fix things. Keep the admin machine's egress independent and reliable.

The phone pilot is safe because using the exit is **opt-in and occasional**: if it's down you simply
don't enable it. Before any device *relies* on the exit continuously, add HA (a second routing peer
on another box) and/or move the exit off msa2.

## Monitoring

Row **`exit`** on `status.manamesh.org` (`control/watchpi/gatus/config.yaml`; since 2026-08-30 —
the exit had no row before, and nothing read the egress image's own healthcheck): Gatus pings the
peer's mesh IP every 2 min (`icmp://100.94.252.105`, the estate's first ICMP row) under
`srv_acc_monitor_exit_icmp`, and pages by email + ntfy when it stops answering. **Liveness only** —
it proves the routing peer is up on the mesh (pod running, peer enrolled, msa2 up), not that the
Mullvad tunnel behind it is: a dead tunnel still shows only as an opted-in device with no internet.
Until the lane-1 migration lands its handshake watchdog ([[service-shape-migrate-exit]]), the
tunnel's state is read by hand on msa2: `docker inspect exit-egress --format '{{.State.Health.Status}}'`.

## Notes

- IPv6 is routed best-effort; if the pod netns lacks IPv6, v6 fails **closed** (kill-switch), never
  leaks. The `::/0` route still points devices' v6 at the exit.
- The pod has **no service port**: ICMP is the only thing that reaches it — the devices'
  routing-peer reachability grant, and Gatus's liveness ping (`srv_acc_monitor_exit_icmp`,
  2026-08-30 — see **Monitoring**).
- Whole-stack lifecycle only (ADR-0003): restart the pod, never one container.
