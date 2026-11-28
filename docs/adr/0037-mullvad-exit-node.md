# 37. Mullvad exit node: opt-in egress obfuscation for Daniel's devices

- Status: Accepted
- Date: 2026-06-23
- Deciders: Daniel
- Amended: 2026-06-23 — availability/SPOF caveat. The exit is a SINGLE routing peer and the pod runs on msa2, so it is down whenever msa2/the pod is; a device that has it enabled then loses egress until recovery (the kill-switch fails closed — no leak, no internet). Keep the admin workstation (`nixmain`) OUT of `acc_exit`; before any device relies on the exit continuously, add a second routing peer (HA) and/or move the exit off msa2. Enable/disable how-to + this caveat are in `app/exit/README.md`.
- Amended: 2026-09-20 (ADR-0089) — the rule now covers BOTH admin stations, not just `nixmain`: nixsurfer became the second one and left `acc_exit` the same day. Same reasoning, one more machine.
- Amended: 2026-07-14 — **DNS design reversed.** The "full leak prevention" mesh-pushed Mullvad resolver (below) never worked off-exit: `194.242.2.x` serves plain Do53 ONLY inside a Mullvad tunnel — publicly it is DoT/DoH-only (verified: `udp/53` + `tcp/53` to `194.242.2.2`/`.3` return nothing off-tunnel; only `:853` DoT answers, valid cert). NetBird can push only plain `udp/53`, so an `acc_exit` device had dead DNS for every non-mesh name whenever it toggled the exit OFF — Android masked it by falling back to its own resolver, systemd-resolved did not (it broke `nixsurfer`, the second exit device). **Fix: drop the `mullvad_dns` nameserver group** — the mesh pushes NO resolver; off-exit, non-mesh names use the device's own resolver and mesh names still resolve via the `manamesh.org` zone. Guaranteed no-log Mullvad DNS is now a CLIENT concern via **DoT** (`tls://194.242.2.2#dns.mullvad.net`; Android Private DNS = `dns.mullvad.net`) — publicly reachable on AND off exit, no exit-pod dependency. This also retires the `10.64.0.1`-vs-`194.242.2.2` alternative below: both are tunnel-only for Do53, and DoT is the actual answer.
- Amended: 2026-08-30 — **a liveness row.** The exit had no monitoring at all — no Gatus row, and nothing read the egress image's own tunnel healthcheck — so a dead pod or peer showed only as an opted-in device with no internet. `srv_acc_monitor → scar_exit` (ICMP) + the `exit` row (`icmp://`, the estate's first) now prove the routing peer answers; the tunnel's own failure signal lands with the lane-1 migration ([[service-shape-migrate-exit]]), which will amend the Decision's pod shape.
- Amended: 2026-08-30 — **the pod becomes a lane-1 container** ([[service-shape-migrate-exit]], ADR-0080). Same peer (identity seeded from the pod's volume, so the by-name route binding never moved), same isolation boundary (one nspawn netns, nothing host-installed on msa2), same mechanism restated as declarations: the NetBird client, the Mullvad tunnel (`networking.wireguard`, key from a sops file decrypted inside the container), the `iif wt0` steering rule, SNAT + the kill switch (`networking.nftables`, `table inet exit` verbatim) and — new — a handshake watchdog whose failure `hosts_msa2` reads. IPv6 is now actually forwarded (the pod's netns could never turn v6 forwarding on; it failed closed by accident). The custom image, its Dockerfile and its CI lane are gone; `app/exit/egress.nix` is the one definition, proven by `tests/exit-egress.nix` on real WireGuard links.
- Amended: 2026-11-28 — **the opt-in had never held, and now does** ([[robin-media-exit-optin]]). NetBird's API has no account-wide Auto-Apply; each exit route carries its own `skip_auto_apply`, and ours never set it. Provider 0.0.10 then sends nothing, NetBird stores `false`, and a client selects such an exit by itself: both routes read `false` on 2026-11-28, and Daniel's phone went out through Mullvad without being asked (Daniel: *"My phone no longer uses the mullvad tunnel mandatorily"*). Both routes now set it `true` — Daniel's pick, *"Off by default"*: the phone stays in `acc_exit` and is offered the exit, which stays off until it is selected there; a selection the device saved itself outranks the flag. The pod is unchanged. The Decision's "account-wide Auto-Apply stays OFF" named a switch that does not exist. The 2026-07-14 amendment's Android advice (Private DNS = `dns.mullvad.net`) yields to new-user-onboarding.md §3, which keeps Private DNS Off because a DoT hostname bypasses NetBird's resolver.

## Context

Every estate peer reaches the internet by *plain* outbound through its own (sidecar) network
namespace — there is no traffic steering, no NAT, no routing layer. ADR-0005 is deliberately
pure-mesh: mesh-internal exposure only, with unsteered egress. Daniel wants his *own* devices to be
able to send their internet traffic out through **Mullvad** for obfuscation — destinations should see
a Mullvad IP instead of the device's, and the local network / ISP should see only encrypted
WireGuard, not the destinations. This is the estate's first deliberate egress-steering requirement.

NetBird (the mesh, ADR-0002) implements this natively as an **exit node**: a peer that advertises a
default route (`0.0.0.0/0`, and `::/0` since NetBird 0.68 — the estate runs 0.71.4) which client
peers in the route's *distribution groups* may opt into. The provider (`netbirdio/netbird` 0.0.9)
already exposes `netbird_route` and `netbird_nameserver_group`, so the whole thing stays declarative
under ADR-0022 (the Pi auto-reconciles tofu; the dashboard is break-glass) — no provider bump, no
dashboard management.

## Decision

Add the exit node as a **per-service pod on msa2** (ADR-0003) *(a lane-1 nspawn container since
2026-08-30 — see the amendment; the netns boundary and everything below it are unchanged)* — never
host-installed software, so the routing layer is contained to one network namespace and cannot
touch the host, the deploy loop, or any other service. The pod is two containers sharing the
sidecar's netns:

- **`sidecar`** — the stock pinned `netbird` image, unchanged. It is the pod's sole mesh peer and the
  **routing peer**: a `netbird_route` for `0.0.0.0/0` (+ `::/0`) names this peer, so an opted-in
  device's default route tunnels here over the mesh.
- **`egress`** — a small custom image (ADR-0017: alpine + wireguard-tools + iproute2 + nftables). Its
  entrypoint, inside the shared netns, runs **Mullvad as a raw WireGuard interface** (`mlv0`; the
  private key is the pod's only new secret, sops per ADR-0009 — no Mullvad app or daemon) and chains
  the forwarded mesh traffic into it: per-netns IP forwarding, a dedicated routing table reached by an
  `iif wt0` rule (only *forwarded* traffic is steered — the sidecar's own NetBird underlay and
  Mullvad's handshake keep the real WAN, so devices still hole-punch Direct rather than relay), its
  own SNAT onto `mlv0`, and a **kill-switch** that drops forwarded traffic when the tunnel is down so
  nothing ever leaks out msa2's WAN.

Access is **opt-in per device** (the NetBird client's exit-node toggle; account-wide Auto-Apply stays
OFF) and scoped to one consumer group `acc_exit`. The NetBird-minimum policy (`acc_exit → scar_exit`
over ICMP, posture-gated like every human grant) makes the routing peer usable; the route itself
carries no `access_control_groups`, so a device's internet egress is not per-destination filtered —
by design, it is an exit node. **Full leak prevention:** a `netbird_nameserver_group` pushes Mullvad's
public no-log DNS (`194.242.2.2`) to `acc_exit` *(⚠ SUPERSEDED 2026-07-14 — see the amendment above:
that plain-Do53 push is unreachable off-exit; no resolver is mesh-pushed now, and Mullvad DNS is done
client-side as DoT)*, IPv6 is routed (`::/0`), and the kill-switch fails closed.

Pilot scope: the distribution group `acc_exit` holds **one device — Daniel's phone
(`daniel-pixel6`)**. Adding more of his devices later is a one-line `peers` append; friends are never
added (this is personal egress obfuscation, the acc_vault / acc_n8n posture).

## Consequences

- **First deliberate egress-steering in the estate — a scoped exception to ADR-0005**, limited to
  Daniel's own devices, opt-in, and contained to a single pod netns (the host, deploy loop, and other
  services live in different namespaces and are untouched).
- Throughput is bounded by msa2's home upload bandwidth and the egress container's WireGuard; a mobile
  device backhauls to home then out Mullvad (inherent to self-hosted-exit + commercial VPN).
  Mesh-internal traffic (the 100.x overlay) is unaffected — only `0.0.0.0/0` / `::/0` is steered.
- The NetBird underlay stays Direct because only forwarded traffic is policy-routed into Mullvad.
- Adds one always-on pod and a Mullvad-account dependency (a generated WireGuard key, rotatable in
  sops). The pod has no service port (`scar_exit` is reached by ICMP only — the devices' routing-peer
  grant and, since 2026-08-30, Gatus's liveness ping; see the amendment); nothing else reaches it.
- Verification is on the phone: `am.i.mullvad.net` shows the Mullvad exit IP, a DNS-leak check shows
  Mullvad's resolver *(only with client-side Mullvad DoT set)*, toggling the exit off restores the
  real IP *(the original "no off-state DNS breakage — resolver reachable both ways" was WRONG; see the
  2026-07-14 amendment)*, and dropping `mlv0` proves the kill-switch (traffic fails rather than
  leaking msa2's IP).

## Alternatives considered

- **Host-level routing on msa2** — rejected: violates "nothing is host-installed on msa2"; welds a
  recovery-hostile routing / second-VPN layer onto the most critical box, where a mistake can sever
  the mesh / deploy path used to fix it.
- **A dedicated exit box or VM** — rejected for now: the pod netns already provides the isolation a
  dedicated box would buy, with no new hardware or infra concept. Revisit if throughput outgrows
  msa2's uplink or the exit role needs its own failure domain.
- **Mullvad's app / daemon in the container** — rejected: a stateful, account-login daemon is
  heavyweight and non-declarative next to a raw WireGuard interface with the key in sops, which gives
  the identical tunnel.
- **Setting the pod's default route to Mullvad (no policy routing)** — rejected: it would force the
  NetBird underlay through Mullvad too, so devices could no longer hole-punch Direct to the exit
  (relay-capped throughput) and Mullvad's own handshake would need a routing exception.
- **In-tunnel Mullvad DNS (`10.64.0.1`)** — rejected in favour of the public `194.242.2.2`: the
  in-tunnel resolver is only reachable while the exit is on, so it would break DNS whenever a device
  toggles the exit off.
