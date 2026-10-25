# livekit — the estate A/V SFU (Phase 8, ADR-0028)

One LiveKit server for every A/V consumer: each Foundry world's `avclient-livekit`
module today, Element/Synapse calls later. Rooms are namespaced per world, so even
two concurrently running worlds could not collide on one server + one API keypair.

## Contract

- **Signal**: `wss://livekit.manamesh.org` — nginx terminates the wildcard on :443
  and proxies `127.0.0.1:7880` (standard ADR-0012 shape). `:7880` itself is opened
  by **no policy**: mesh-unreachable by default-deny, loopback-only in practice.
- **Media**: DIRECT to the sidecar's mesh addresses, IPv4 and NetBird's IPv6 overlay
  alike — udp `:7882` (single-port mux) + tcp `:7881` (ICE fallback).
  `acc_livekit_udp` / `acc_livekit_tcp` are the entire boundary; nginx is
  deliberately not in this path (SRTP rides WireGuard, ADR-0004).
- **Advertised addresses**: the SFU binds and gathers on `wt0` alone
  (`rtc.interfaces.includes`), so a client is offered wt0's two mesh addresses and
  nothing else — the IPv4 as `rtc.node_ip`, injected at every pod start by the
  `config-render` one-shot (`config/render.sh`), and the IPv6 as itself; browsers
  pick the IPv6 pair when they have one. Without the filter the pod's docker `eth0`
  took the IPv4 offer over and IPv4 media was dead for every client (ADR-0028
  amendment 2026-10-25). `use_external_ip: false` and no TURN — the mesh IS the NAT
  traversal; the server asks no STUN server, but LiveKit still hands every client its
  default public ones (Twilio, Google), since none are configured — the `srflx`
  candidates in its log.
- **A join that fails** is in the SFU's own log, `docker logs livekit-server` on
  msa2 — read it soon after the session, msa2's journal rotates within days
  (`journalctl --system | head -1` shows how far back it reaches). Every join logs
  `participant active` with its candidates and the selected pair; one that never
  connects logs `ICE candidate pair stats`, and `requestsReceived: 0` on every pair
  means none of the client's checks reached a socket that knew the session. The
  advertised IPv4 is in the rendered config:
  `docker exec livekit-server cat /etc/livekit/livekit.yaml`.
- **API keys**: `LIVEKIT_KEYS` env (`<key>: <secret>` — the space is part of the
  format; secret >32 chars), rendered from sops (`livekit_api_key` /
  `livekit_api_secret`, hosts/msa2/services.nix). The same pair goes into each
  world's avclient-livekit module settings (app/foundryvtt/runbook-foundry-livekit.md).
  A future Synapse consumer gets its OWN line appended to LIVEKIT_KEYS (newline-
  separated pairs) — revocable per consumer.

## Image & updates

The pod is the shape (ADR-0003); the server image is a store-loaded `pullImage`
recipe — `image.nix` in this folder, loaded by the pod unit at start
(modules/service-pod.nix `images`); the sidecar/config-render/nginx seats ride the
shared estate recipes. The recipe header carries the lane-2 grounds (nixpkgs runs
behind the vendor here) and the exact hand-bump command. The press moves this pin on
every run by its version tags ([[press-recipe-versions]] part 2, 2026-09-03;
`update-guide.md` §Vendor recipes).

## Backup decision (onboarding §10)

**Backup-exempt by declaration**: LiveKit is stateless — rooms are ephemeral
runtime state, keys/config are sops+git. Nothing to snapshot. (The canonical
exempt case named by ADR-0011 alongside whisper.)

## Gate / debug snippets

Mint a join token (nixmain; livekit-cli ships the `lk` binary):

    nix shell nixpkgs#livekit-cli --command lk token create \
      --api-key <livekit_api_key> --api-secret <livekit_api_secret> \
      --join --room gate --identity $(hostname) --valid-for 1h

Join from a mesh browser: `https://meet.livekit.io/custom?liveKitUrl=wss://livekit.manamesh.org&token=<token>`
(the meet page is just a client; signal+media stay on the mesh). Media-path proof:
`tcpdump` inside the pod's netns during a two-party call — the command is in
[`app/foundryvtt/runbook-foundry-livekit.md`](../foundryvtt/runbook-foundry-livekit.md);
msa2's own `wt0` is a different peer and sees nothing.

<!-- graph:begin -->
## Estate graph

- Consumed by: [matrix](../matrix/README.md)
<!-- graph:end -->
