---
title: msa2 and its pods look names up through a resolver of msa2's own
description: "msa2 asks Cloudflare, Google and Quad9 by turns and its pods ask through it, so which one answers decides where NetBird's relays are drawn and an outside company sees every lookup; msa2 runs unbound, its pods reach it through Docker, NetBird's own names alone keep a public fallback so the resolver can never take the box off the mesh, and a switch that leaves the box unable to look names up rolls back"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0068, ADR-0080, ADR-0002, ADR-0105"
opened: 2026-11-29
sessions: 1
closed: 2026-11-30
---

## What

msa2 looks names up through public resolvers today, and its docker services ask through it. Which resolver answers
decides where NetBird's relay servers are drawn — now and then in Madrid or Chicago — and an outside company sees
every lookup. msa2 gets a resolver of its own that looks names up from the root servers itself, and its docker services
reach it through msa2 as they reach msa2's lookup today. Only NetBird's own names may still be asked of a public
resolver when msa2's does not answer, so the resolver can never take the box off the mesh, and a change that leaves the
box unable to look names up is rolled back by itself.

## Done means

Every NetBird client on msa2 outside lane 1 draws its relay through msa2's own resolver, and a resolver that stops answering is seen and cannot take the box off the mesh.

## Log
- 2026-11-29 — opened at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log has
  every read and Daniel's calls). Daniel: *"having internal resolvers is the only solution that fits my mindset"*,
  *"1. per box"*, *"3. id say all boxes"*, *"unbound"*, and, for a resolver that is down, *"as recommended."* — no
  public fallback, a Gatus row ([[mesh-relay-row]], this session's), a line in the deploy health check, and NetBird's
  own names (`netbird.io`) alone falling back to a public resolver that passes the house's /24 on. The split of the
  build into sessions — msa2 and its pods here, its lane-1 containers in [[own-resolver-lane1]] — is the agent's. The
  decision record ships with this task. What the session starts from:
  - `[M]` msa2's resolved has no server of its own and runs on systemd's built-in list, its current server `1.1.1.1`;
    after any failure it walks the list and stays on whichever answers, and plain Quad9 always draws Madrid
    (2026-11-28, 18:19–18:23Z, then the canary on Madrid).
  - `[R]` `[M]` msa2's pods already ask msa2's resolver: Docker asks the servers in the host's own `resolv.conf` from
    the host's side (moby `docker-v29.9.2`; the canary's `ExtServers: [host(127.0.0.53)]`), so a resolver behind
    resolved serves the host and all 20 pods with no door. NetBird's host agent programs resolved for the mesh zone
    (`hosts/msa2/configuration.nix`, unhardened for it); `[I]` its own lookups go through the stub too — read before
    relying on it.
  - `[R]` nixpkgs' unbound 1.26.2 takes its whole config from Nix, restarts 5 s after a failure and keeps the root's
    trust anchor with `unbound-anchor`; ADR-0080's rung 0: a service with no mesh identity of its own is a plain host
    service. systemd 260 (msa2: 260.5) has `dns-delegate`, the way to send `netbird.io` alone to the fallback.
  - `[R]` resolved keeps the fallback's server once it switched, so `netbird.io` may sit on the public resolver after a
    blip — by design, and only NetBird's names; Google (8.8.8.8) and Quad9's 9.9.9.11 pass the house's /24 on and drew
    Frankfurt every time (142 in 142 on 2026-11-15, 12 in 12 on 2026-11-29).
  - `[R]` The health check after a live switch covers sshd and the mesh client, not lookups
    (`modules/deploy-pull/health.nix`, with its harness and drill). `[I]` A line that needs the internet would roll back
    every change landed during a WAN outage — what "the resolver answers" means is this session's to design.
  - `[M]` The clients on Madrid that day — msa2's agent, the gitlab, gitlab-runner, kestra and ntfy sidecars — draw
    again only at their next start, or by `netbird down` and `netbird up` inside each.
- 2026-11-30 — **session #9 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan: on
  the lane, after asking *"this would mean granting all containers access to something on the host?"* — no: a pod
  never sends msa2 a DNS packet, dockerd asks resolved's stub on its behalf from the host's side, and unbound behind
  resolved on msa2's loopback adds no door — *"1 as recommended then."*: unbound as a NixOS service on the host, the
  big advantage ADR-0080 asks for named in the decision record; the proof that a switch rolls back, *"a"* — the health
  line's failure fired at build and the deployed health script run by hand while unbound is stopped, no deliberate
  rollback; the drill, unbound stopped for about ten minutes, *"ok"*; ACME's `dnsResolver = "1.1.1.1:53"`
  (`hosts/msa2/tls.nix`), *"as recommended"* — it stays, recorded as the one other public lookup msa2 makes; the row's
  near city, *"only frankfurt."*; then *"go"*. The row first ([[mesh-relay-row]]), then the resolver, is the agent's
  order. What the session read and measured before building:
  - `[R]` ADR-0080's rung 0, which the entry above leaned on, retired on 2026-09-29: an app with no mesh identity of its
    own is weighed like any other, docker unless nix offers a big advantage, named in its task and ADR.
  - `[R]` NixOS 26.05 has `services.resolved.dnsDelegates`, its files reload resolved (`reloadTriggers`,
    `stopIfChanged = false`); unbound 1.26.2's module restarts unbound when its config changes and runs `unbound-anchor`
    before each start (nixpkgs `2ced669b`).
  - `[R]` NetBird 0.83.2's cache of its own names resolves through the OS resolver whenever NetBird is not the system's
    — no match-all domain, as on msa2 (`client/internal/dns/mgmt/mgmt.go:334-423`) — so the host agent's own lookups
    reach resolved's stub, where a delegate sits; the entry above's `[I]`, to be measured after the landing.
  - `[R]` Every switch starts every active target again (`switch-to-configuration-ng/src/main.rs:1254`): an unbound
    stopped by hand comes back at the next landing, so the rollback cannot be drilled by stopping it before one.
  - `[M]` msa2, 17:20–17:28Z: systemd 260.5; resolved's Global server `1.1.1.1` off a built-in list of twelve, with 4229
    upstream timeouts counted since its start; wt0 holds `100.94.12.253` for `netbird.cloud ~manamesh.org` and the two
    reverse zones, no default route, kept in `/run/systemd/resolve/netif/12`; `127.0.0.1:53` free (resolved on
    `127.0.0.53` and `.54`, NetBird on `100.94.12.253`); no IPv6 route; nothing in the repo sets a nameserver. resolved
    forwards `*.home.arpa` and `*.internal` names and answers `.invalid` itself (its transaction counter: +1, +1, +0).
  - `[M]` Every NetBird client on msa2 outside lane 1 — the host agent and 20 sidecars, all 0.83.2 — held Frankfurt
    (`de-fra1-2` to `-8`); the Madrid ones of 2026-11-29 have drawn again since. Asked from the house, the zone
    `relay.netbird.io` (Route 53, four name servers of its own) answered Frankfurt six times in six, and its addresses
    name their UpCloud zone in reverse DNS (`…de-fra1.upcloud.host`). From NixMain the root (UDP with a 1139-byte
    DNSSEC answer, and TCP), `.io` and Route 53 answered directly; msa2 has no `dig`, so its own road to them is read
    when unbound first starts.
  - `[M]` The pods' road, read again: hello's sidecar names `127.0.0.11` with `ExtServers: [host(127.0.0.53)]`; CI jobs
    run on user-defined networks, Kestra's sandbox tasks with `--network none`; no container shares the host's
    namespace, none sat on docker's default bridge, and docker's settings name no `dns`.
- 2026-11-30 — **the resolver, built**, after the row landed (!2018, msa2 applied 18:47:52Z): `modules/own-resolver.nix`,
  on for msa2 — unbound on `127.0.0.1`, over IPv4 alone, with one name it answers itself for the health check
  (`probe.resolver.home.arpa`); resolved asking it alone, its built-in public list emptied; the delegate `netbird`
  sending `~netbird.io` to unbound, then `8.8.8.8` and `9.9.9.11`; unbound ordered before NetBird's agent from its own
  side; the health line; an assertion that refuses the module without NetBird's public fallback. ADR-0105 records
  Daniel's calls and names ADR-0080's big advantage; the estate map, «Relays» and msa2's comment — which said pods get
  "the real upstreams" — say what msa2 does.
  - `[M]` On msa2 before the merge request, 18:4xZ: `systemctl reload systemd-resolved`, what the landing does to
    resolved, kept wt0's mesh routing, and `forge.manamesh.org` answered through wt0 after it. The branch's system built
    on msa2 and dry-activated against the running one: it would reload `systemd-resolved` and `dbus-broker` and restart
    nothing — NetBird's agent, docker and the pods untouched; unbound starts through the targets, which the dry run
    does not list.
  - `[M]` Fired at build: the health line, in the health check's own script where no resolver answers — `line 5
    failed (exit 1): …/resolvectl query … probe.resolver.home.arpa` (`checks.own-resolver-health-line`); the
    assertion, with the delegate's public pair taken out — `Failed assertions: modules/own-resolver.nix: NetBird's
    names have no public fallback`, read back and the file restored.
- 2026-11-30 — **landed and read back; the session's exit met.** !2022 merged 19:23:41Z and msa2 applied it at 19:26:18Z,
  after !2020, the row's fix ([[mesh-relay-row]]'s Log):
  - `[M]` The switch: `switched to 4fde0ad9… and healthy` at 19:26:10Z — the new health line passed with unbound
    answering. unbound up at 19:26:08Z (`Root anchor updated!`, its first anchor written). resolved: Global `127.0.0.1`
    alone and no fallback list; the delegate `netbird` holds `127.0.0.1 8.8.8.8 9.9.9.11` for `~netbird.io` and stayed on
    `127.0.0.1` through the landing; wt0 as before. From the host, `cache.nixos.org`, `github.com` and
    `probe.resolver.home.arpa` answered, and `forge.manamesh.org` through wt0; from manyfold's sidecar (outside the
    zone's groups) and silverbullet's (inside), `github.com` and `auth.manamesh.org` both answered.
  - `[M]` NetBird's own names reach the stub: 20 s of `resolvectl monitor` at 19:26Z held `stun.netbird.io` and
    `turn.netbird.io` queries, A and AAAA — the `[R]` of this session's first entry, measured.
  - `[M]` The first draw through it: the canary, started 19:29:09Z, drew `streamline-de-fra1-2`, Frankfurt; the row's
    first look through unbound, 19:29:04Z, was green with all 21 near.
  - `[M]` **The drill** (Daniel: *"ok"*): unbound stopped from 19:29:41Z to 19:30:59Z, 78 s. The look at 19:30:05Z pushed
    `msa2-resolver-silent`; Gatus held it red at 19:30:04Z and 19:30:47Z (the timer's own look) and green at 19:31:01Z.
    The deployed health script, run by hand: `line 9 failed (exit 1): …resolvectl query … probe.resolver.home.arpa`,
    and exit 0 once unbound was back. `github.com` was refused (`Connection refused`) — no public fallback — while
    `api.netbird.io` and `relay.netbird.io` answered through the delegate, which had moved to `8.8.8.8`. msa2's agent
    stayed connected to Management and Signal with 6/6 relays, and a fresh peer joined in the middle of it: the canary,
    started 19:30:12Z, handshake ok at 19:30:18Z on `streamline-de-fra1-5`, Frankfurt, through Google.
    `handshake-canary`, `netbird-msa2`, `hosts_msa2` and `deploy_msa2` stayed green and no unit failed; the gitlab
    sidecar logged `events.gitlab.net` as SERVFAIL in the window. resolved, reloaded by hand afterwards, put the
    delegate back on `127.0.0.1`.
  - `[M]` unbound's own count at its stop: 399 queries in three and a half minutes, 373 from its cache, the median
    recursion 25 ms. It writes no line while it runs.
  - Left as designed: the clients that drew before 19:26Z keep their relays — Frankfurt, all 21 at every look — and draw
    through unbound at their next start. msa2's lane-1 containers are [[own-resolver-lane1]], next.
