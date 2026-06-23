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

1. **B-code** (this folder + root CI include + PIN_MAP): merge → the mirror builds the `exit` image
   → the pin-bot opens `pin/exit`.
2. **Merge `pin/exit`** → the real digest lands in `compose.yaml`.
3. **B-enable**: `hosts/msa2/services.nix` wires the sops secrets + `manamesh.pods.exit.enable =
   true` + `DOCKER_CONFIG`; create `app/exit/secrets.yaml`. Merge → the pod deploys, the sidecar
   enrolls as peer `exit`.
4. **Cycle C** (`netbird/`): the `0.0.0.0/0` + `::/0` routes + the Mullvad-DNS nameserver group.

## Verify (on the phone)

Enable the `exit` exit node in the NetBird app (Android: reconnect once — the DNS-at-establishment
race). Then: `am.i.mullvad.net` shows the Mullvad IP (`mullvad_exit_ip: true`); a DNS-leak test
shows Mullvad's resolver; toggling the exit off restores the real IP;
`docker exec exit-egress ip link set mlv0 down` must make traffic **fail**, never show msa2's home IP.

## Notes

- IPv6 is routed best-effort; if the pod netns lacks IPv6, v6 fails **closed** (kill-switch), never
  leaks. The `::/0` route still points devices' v6 at the exit.
- The pod has **no inbound mesh surface** (`scar_exit` is identity-only); nothing reaches it.
- Whole-stack lifecycle only (ADR-0003): restart the pod, never one container.
