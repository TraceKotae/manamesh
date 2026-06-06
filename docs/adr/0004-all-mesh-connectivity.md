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
