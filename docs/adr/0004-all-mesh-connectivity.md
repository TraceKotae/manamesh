# 4. All-mesh connectivity: host vs. sidecar planes, per-box subnets, pinned UDP 51820, microseg sequencing

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel

## Context

The three hosts (msa2, nas, kopia) interconnect for storage (NAS NFS, data-heavy) and backups (kopia). That traffic is carried over the NetBird overlay rather than the bare LAN, for a uniform encrypted access model. Each box sits in its **own subnet**, with the router enforcing inter-subnet ACLs; the router supports **single-port rules only**. The home LAN runs **microsegmentation** (default-deny between subnets).

## Decision

- **Two planes.** Each host runs a **host-level NetBird agent** for infrastructure traffic — NFS, backups, admin SSH — over the overlay. Separately, msa2 runs **one sidecar agent per service** (ADR-0003) for friend-facing traffic. NFS is mounted by the msa2 *host* (host plane) and bind-mounted into pods as plain volumes; pods never mount the NAS over the mesh themselves.
- **Direct P2P pinned to one port.** NetBird host/host direct connections ride the fixed WireGuard port, so **pin it to UDP 51820** on every peer (`NB_WIREGUARD_PORT` / `WgPort`) and allow exactly **UDP 51820, bidirectional, between the storage subnets** on the router. Each box being the sole peer in its subnet avoids the same-port-behind-one-NAT collision that forces relays.
- **Outbound to NetBird cloud:** single-port rules — TCP 443 (management/signal/relay) and UDP 3478 (STUN), optionally UDP 80/443/5555 for traversal. **No inbound WAN ports** (NetBird hole-punches).
- **Sequencing:** bring the three boxes onto the mesh with microseg **off**, then enable microseg, then **verify** P2P is still Direct.

## Consequences

- Storage protocols (NFS/SMB/kopia/SSH) **never appear on the wire** between subnets — only WireGuard does. The underlay ACL is a single UDP port; the overlay (NetBird policy) governs who-talks-to-what.
- Overlay and underlay form complementary defense-in-depth.
- Only the nas–msa2–kopia triangle uses direct P2P (LAN speed); friends are relayed by design (acceptable — internet-bound anyway).
- Storage I/O traverses WireGuard on the NAS CPU. The NAS sustains 1G line rate, and kernel WireGuard (ChaCha20, no AES-NI needed) is expected to hold near gigabit — **to be confirmed by benchmark**. Tuning: NFSv4.2/TCP, `nconnect`, kernel WG; **no krb5p** (redundant atop WireGuard).

## Verification (run after enabling microseg)

Force re-negotiation first, so a stale stateful-firewall conntrack entry doesn't mask a broken rule:

1. `sudo netbird down && sudo netbird up` on each box.
2. `netbird status -d` → for each peer: **Direct**, endpoint `<peer-ip>:51820` (not Relayed). Cross-check `sudo wg show`.
3. `iperf3` across the link → near line rate (proves both "went direct" and "NAS CPU keeps up").

Repeat for msa2↔nas and msa2↔kopia. Relayed-after-re-handshake ⇒ the 51820 rule isn't effective both ways, or the port isn't actually pinned.

## Alternatives considered

- **Storage over the bare LAN** — faster (no crypto) but a separate unencrypted trust domain and a second access model. Rejected for a uniform encrypted overlay.
- **Open the ephemeral range (49152–65535)** — NetBird's catch-all for *unpinned* ports; impossible here (router does single ports) and unnecessary once 51820 is pinned.
- **One VLAN for the triangle** (no inter-box rules) — simpler, but rejected: each box gets its own subnet for isolation.

## Amendments

*(Amended 2026-10-15 #1 — **the direct lane is the estate's, not the triangle's.** Daniel,
2026-10-14, reversing his 2026-08-03 *"no P2P besides the trio"*: every network that holds
estate compute carries the mesh's port to every other, so any two estate boxes can pair
directly over the LAN, not only msa2, nas and kopia — the Pis included, which until now
relayed through Frankfurt. Networks are numbered by how a device attaches: **1x** behind the
router's own ports, **2x** on a switch port, **3x** on Wi-Fi; the estate's are 22 (the admin
port), 25 nas, 26, 27 kopia, 28 msa2 and **36 HouseWiFi**, the Pis' own Wi-Fi, which is
not a guest network and gives every box a key of its own bound to its MAC (PPSK). Two premises
above were never the gear's and are corrected here: the udp/51820 allow is a **switch** rule —
an IP-and-port group, `Tailscale Port for Switch VLANs` — not a router rule; and "each box the
sole peer in its subnet" no longer holds on 36, where several Pis share one subnet, which costs
nothing on the LAN (nothing NATs between 36 and the other estate networks, so host candidates
pair directly) and changes nothing for peers outside the house. What makes a shared segment
safe is not the segment: every box accepts nothing from the LAN but the mesh's port
(ADR-0068 #6 and #7, read back by #9), WireGuard answers no stranger, and a box's Wi-Fi key is
revoked alone. Every other pair of networks stays denied in both directions; a network born
in this rework is denied every private address but its own — the management LAN included —
through an IP group of its own (`Not 31`, `Not 36`), because a switch rule names at most ten
destination networks and the estate has nineteen. 36 joined the direct lane in the place of
21, a number with no network behind it, because the group holds eight entries. The rest of
the management LAN closes in session #6 of [[lan-topology-rework]] and is recorded here then.
The network's intended shape — networks, rules, ports, Wi-Fi — is
[`control/lan/README.md`](../../control/lan/README.md). Verified 2026-10-15 from NixMain on 36
with its own key: DHCP and the internet through 36; the controller, the router, the switch
and the access point filtered, the router's leg on 28 and the triangle's SSH as well; and
msa2, nas and kopia direct within five seconds, `192.168.36.2:51820` to each box's own
address. Each Pi proves it again as it moves (session #5). Task: [[lan-gear-additive]].)*

*(Amended 2026-10-16 #2 — **the power plugs join 36.** Daniel, 2026-10-16 (*"36 it is."*): the
two Shelly plugs that power the estate's boxes and its network gear leave the smart-home
network's shared key for HouseWiFi, each on a key of its own bound to its MAC, so a
stranger is turned away at the join instead of only being heard about. They are 36's first
members that run no estate firewall, so #1's premise — every box on the shared segment
accepts nothing from the LAN but the mesh's port — does not cover them: each answers its own
web API behind its password, and anything on 36 can reach that API. What still holds: nothing
outside 36 reaches them, a key is revoked alone, and nixci's job containers — the one thing on
36 that runs other people's code — reach no private address, because since nixci's `4f32e15`
every network docker makes there comes from the fence's own source range, as on msa2 and
forgepi. Verified 2026-10-16: both plugs on 36 at their reserved addresses, answering buildpi
and refusing it without the password. The plugs: `control/lan/README.md`. Task:
[[lan-power-plugs]].)*
