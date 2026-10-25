# 28. The A/V stack: LiveKit SFU + Foundry world instances

- Status: Accepted
- Date: 2026-06-12
- Deciders: Daniel
- Runbook: `docs/runbook-foundry-livekit.md` (world switching, version bumps, in-world A/V config — lands with the Foundry pod)
- Amended: 2026-06-19 — Foundry installs by **creds-based auto-download**, superseding the offline-cache-no-runtime-creds contract (see the *Decision* felddy paragraph). Version bumps no longer need a manually-seeded zip. See the Amendment section.
- Amended: 2026-07-23 — ADR-0052: the one-license bound moved **eval-time → runtime** (Foundry joined the ADR-0045 on-demand game platform; both worlds enabled as dashboard tiles, at most one RUNNING — games-control 409 + `exclusiveInstances` ExecCondition). The world flip is two dashboard clicks, no longer a PR. See the note under *Decision*.
- Amended: 2026-10-25 — the SFU binds and gathers on **`wt0` only** (`rtc.interfaces.includes`). IPv4 media had been dead for every client — the pod's docker `eth0` took the advertised IPv4 over — hidden while NetBird's IPv6 overlay carried every call. Clients are offered wt0's IPv4 and IPv6, superseding "exactly one host candidate". See the Amendment section.

## Context

The last linked Phase-8 services: **FoundryVTT** — two D&D worlds (`descent-into-avernus`, `pirate-campaign`), restored from the ManahelmEnd backups — and **LiveKit**, the SFU behind Foundry's `avclient-livekit` A/V module (and later Element/Synapse calls). The constraints that shape the design: the estate is mesh-only with split-horizon DNS (ADR-0004/0005) and nginx as the only TLS terminator (ADR-0012); WebRTC media is UDP and cannot ride an HTTP proxy; **both Foundry backups carry the SAME license key**, and the Foundry EULA ties one key to one *concurrently running* server; Foundry world data is LevelDB — a database in ADR-0014 terms; and toggles must be declarative-only (ADR-0016/0018), so "which world runs" has to be a git fact.

## Decision

**One stateless LiveKit SFU pod serves the whole estate.** Every Foundry world points its avclient module at `livekit.manamesh.org` with one shared API keypair (sops); rooms are namespaced per world, so even two parallel worlds could not collide. Synapse/Element later joins the same SFU (a second `LIVEKIT_KEYS` line at most). Stateless — the canonical ADR-0011 backup exemption, recorded in `app/livekit/README.md`.

**Signal and media split at the pod boundary.** The signal path is the standard H2S shape: nginx terminates the wildcard at :443 and proxies wss to `127.0.0.1:7880`. The media path is **direct to the sidecar's mesh IP** — a single-port UDP mux on :7882 plus an ICE-over-TCP fallback on :7881 (this refines the checklist's "UDP media range" to two policy lines). nginx is deliberately **not** in the media path: SRTP rides WireGuard (ADR-0004), there is nothing to TLS-terminate, and ADR-0012 governs HTTP. First UDP policy and first multi-port list in the estate (`acc_livekit_tcp` ["443","7881"], `acc_livekit_udp` ["7882"], both posture-floored).

**The mesh is the NAT traversal: no STUN, no TURN.** `rtc.use_external_ip: false`; `rtc.node_ip` = the sidecar's `wt0` IP, injected at every pod start by a config-render one-shot inside the pod netns (the IP exists only at runtime). Clients receive exactly one host candidate — the mesh IP — reachable iff an allowing policy exists. External candidates would only leak addresses nothing can reach.

**Foundry: one folder, two enable-toggled instances.** Implements ADR-0016's deferred `instances` mechanism in `modules/service-pod.nix`: per *enabled* instance one systemd unit (`manamesh-pod-foundryvtt-<inst>`) and compose project, parametrised purely by env (`INSTANCE`) — per-instance sidecar peer (`foundry-avernus`/`foundry-pirates`), hostname (`avernus.`/`pirates.manamesh.org`), and data dir; shared secrets (the license) ride pod-level `environmentFiles`. Both instances stay fully plumbed (groups, keys, records, data) whether enabled or not; a disabled world is just an offline persistent peer, so its A-record stays valid. Flipping worlds = a two-boolean PR.

**One license, one running world — enforced as code.** `maxEnabledInstances = 1` plus a NixOS assertion: enabling both worlds fails `nix flake check` and never reaches `deploy`. The EULA constraint becomes machine-checked instead of remembered. Parallel hosting later = buy a second license, bump the bound — the plumbing is already symmetric.

> **Amended 2026-07-23 (ADR-0052):** the bound moved to RUNTIME — both worlds are enabled as
> manual-start dashboard tiles (`autoStart = false`), and "at most one running" is enforced
> twice: games-control answers 409 to a start while the sibling runs, and `exclusiveInstances`
> renders an ExecCondition into both units. Still machine-checked, now at start time instead of
> eval time; a second license = drop `exclusiveInstances`.

**Foundry data lives on msa2 NVMe** (`/var/lib/foundry/<instance>`), not the NAS: worlds are LevelDB databases, and ADR-0014's "never a DB on NFS" prevails over ADR-0016's bulk-placement line (amended there). At ~7.5 GB total this is not bulk. Stateful → two distinct per-instance Kopia sources, wired in Phase 9.

**The public felddy image, digest-pinned, cache-seeded — no custom bake.** Craig was baked because upstream cooked for minutes at every boot and needed source patches; Foundry needs neither, and dndlog's "not pipeline-built → no 2-PR cadence" reasoning applies. The v14 entrypoint installs **offline** from the pre-seeded `/data/container_cache` zip (carried in the backups); foundry.com credentials live in sops and are wired in only for version bumps. Renovate is capped to the **14.x stream** — a core major is a one-way world migration, never a bot bump. The v13+ image runs **non-root and never chowns `/data`**: compose `user: "1000:1000"`, the tmpfiles rules, and the restore chown together form the ownership contract (the GitLab 0750-EACCES lesson, applied in advance).

## Consequences

- Players bookmark per-world names; "the table" (`avernus.`/`pirates.manamesh.org`) and "the notes" (`dndlog.manamesh.org/<slug>/`) share campaign slugs estate-wide.
- No third-party server ever carries a media packet — A/V is WireGuard peer-to-peer to our own SFU, which is the point of the security model.
- Switching worlds costs a PR + loop latency (~10 min) — the ADR-0016 declarative-only trade, accepted again here.
- The flipped-off world's sidecar peer sits offline in the mesh (persistent, identity in its per-instance `nb-state` volume); NetBird tolerates long-offline peers, and re-enabling reuses the same mesh IP, so DNS never flaps.
- `acc_livekit` membership is per-person-all-devices (A/V follows the human); `acc_foundryvtt` is per-seat (the game client). The groups stay separate even though audiences overlap.

## Alternatives considered

- **Baked Foundry image** (ADR-0017 lane) — rejected: the proprietary zip as a CI input needs its own artifact plumbing (no secrets in CI variables), and every update becomes a 2-PR dance, for zero gain over the seeded cache. Revisit if Foundry ever needs source patches.
- **Foundry's native multi-world single instance** (one server, `FOUNDRY_WORLD` flips) — rejected: merges both `Data/` trees (both backups carry colliding top-level dirs like `assets/`), unions module sets, and makes parallel hosting structurally impossible. ADR-0016 already chose per-instance.
- **UDP media port range** — rejected for the single-port mux: one ACL line, upstream-supported, nothing lost at this scale.
- **LiveKit embedded TURN / public STUN** — rejected: the mesh already solves reachability; external candidates add attack surface and confusion, never a working path.
- **Per-world acc groups** — deferred: one `acc_foundryvtt` mirrors the one-`acc_dndlog` precedent (player sets overlap); split only if audiences actually diverge.

## Amendment (2026-06-19): creds-based auto-download supersedes the offline-cache contract

**What changed.** The *Decision*'s "digest-pinned, cache-seeded — no custom bake …
the v14 entrypoint installs **offline** from the pre-seeded `/data/container_cache`
zip … with no runtime `FOUNDRY_*` creds by design; foundry.com credentials live in
sops and are wired in only for version bumps" is **superseded** on the credentials
point: the foundry.com account creds (`foundryvtt_username`/`foundryvtt_password`)
are now rendered **permanently** into the pod env (the `foundryvtt-shared.env` sops
template, alongside the license + admin keys, forwarded by `compose.yaml`), so
felddy **auto-downloads** the pinned distribution itself. The "no custom bake"
decision is untouched (still the stock felddy image).

**Why.** The offline-cache contract made every version bump a manual cache-seeding
step (place `foundryvtt-<ver>.zip` by hand, or temporarily wire creds then revert).
On 2026-06-19 the 14.364.0 Renovate bump (#237) merged with no matching cached zip
→ felddy looped "Unable to install Foundry Virtual Tabletop!" → never healthy →
Gatus red → reverted to 14.363.0 (#241). Daniel's call: felddy should obtain the
distribution itself rather than depend on a manually-cached file.

**Mechanism (preserves the rest of the model).**
- felddy's install precedence is presigned-URL → username/password → cache (felddy
  docs). With creds set and the image tag pinned, `FOUNDRY_VERSION` (its baked
  default = the image's version) drives the download; a bump fetches the matching
  zip automatically.
- **Pinning is unchanged (ADR-0010):** still tag+digest, *not* a floating `:14`;
  Renovate stays capped to the 14.x stream. "Auto-download the newest" = merge the
  Renovate PR → felddy fetches that exact pinned version. A core major (v15+) stays
  a deliberate one-way migration.
- **`CONTAINER_CACHE` is retained:** downloads cache to
  `/var/lib/foundry/<inst>/container_cache`, so steady-state boots re-use the cache
  and never re-fetch — creds are exercised only when felddy must obtain a
  distribution (a version change or fresh `/data`), not every boot. New
  `CONTAINER_CACHE_SIZE=3` bounds cache growth.
- **Fail-safe:** compose uses `${FOUNDRY_USERNAME:?}` / `${FOUNDRY_PASSWORD:?}`, so
  empty creds stop the pod at `compose up` (a clean activation failure the loop
  rolls back) rather than a confusing felddy download loop.

**Security trade-off (accepted).** The foundry.com account creds now sit
permanently in the pod's env — rendered to a root-only sops-template path (an
`EnvironmentFile`), never in git or the Nix store, exactly as the license/admin
keys already are. It is a marginal increase over the secrets the pod already holds;
the pod stays inbound-isolated (mesh-only, `acc_foundryvtt → :443`, no published
ports). The original "no runtime creds" posture bought a smaller standing credential
surface at the cost of recurring manual toil + the restart-loop fragility above —
the trade is reversed here in favour of hands-off, gate-driven version bumps.

**Verify-after-deploy still required.** The build gate and the deploy-pull
health-check do not exercise the container, so a download/credential failure is
invisible to the loop (the standing post-start-breakage lesson) — confirm
`https://<inst>.manamesh.org` after a bump; the revert is the fallback.

## Amendment (2026-10-25): the SFU binds and gathers on wt0 only

**What changed.** `app/livekit/config/livekit.yaml` sets `rtc.interfaces.includes: [wt0]`.
The *Decision*'s "Clients receive exactly one host candidate — the mesh IP" is superseded:
a client is offered wt0's two mesh addresses — the IPv4 as `rtc.node_ip`, NetBird's IPv6
overlay address as itself — and nothing else.

**Why.** The pod's netns holds two IPv4 addresses: docker's `eth0`, the sidecar's way out to
NetBird, enumerated first, and `wt0`. LiveKit turns an explicit `node_ip` into one catch-all
rewrite rule, so both became the same advertised candidate, and its ICE layer kept eth0's
socket behind it and skipped wt0's as a duplicate. A client's checks to the mesh IPv4 landed
on a socket that did not know the session and were dropped; the SFU's own checks left from
the docker address, which the client's WireGuard drops. ICE over TCP failed the same way. IPv6
escaped — one address, no rewrite — and NetBird's IPv6 overlay, a platform default no ADR
decided (ADR-0002 §Amendment 2026-08-24), carried every call: the Phase-8 Matrix gate already
captured its media over mesh IPv6 beside IPv4 ICE flows. It surfaced on 2026-10-25, when the
one player whose PC offered no IPv6 candidate could not connect at all ([[livekit-ipv4-media]]).
Reproduced with the pinned image in network namespaces shaped like the pod: without the filter
an IPv4-only client failed as he did; with it, it carried 1.3 Mbps over udp4.

**Consequences.** IPv4 works for every client again, so A/V no longer rests on the undeclared
IPv6 default. Which pair a dual-stack client picks is its own: after the landing an IPv4-only
probe, an IPv6-only one and a dual-stack one (which chose IPv4) all carried media. If NetBird
re-issues the overlay's IPv6 addresses while the SFU runs, as it did on 2026-08-24, the IPv6
candidate goes stale and IPv4 carries the call. Not taken: an IPv4-only SFU (`rtc.ips`), which would move every
working client onto the path restored here; and `rtc.ips.includes` naming the mesh ranges, which
would spell NetBird's ranges in a second place — `wt0` is the pod's own constant. The media path
still has no Gatus row, so nothing alerts when either family breaks.
