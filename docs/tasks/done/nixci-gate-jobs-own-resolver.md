---
title: nixci's gate jobs look names up through nixci's resolver
description: "nixci's gate jobs ride Docker's default bridge, where a container cannot ask its host's resolver, so they keep Docker's pin to Cloudflare and Quad9; on networks of their own they would ask nixci's resolver through the host, as msa2's pods do"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0105, ADR-0070, ADR-0063"
opened: 2026-12-01
sessions: 1
closed: 2026-12-04
---

## What

nixci runs every gate's jobs in throwaway containers, and those look names up through Cloudflare and
Quad9, pinned in Docker's settings: on Docker's default bridge a container cannot ask the box's own
resolver, and without the pin Docker would hand it Google's pair instead. On networks of their own the
jobs would ask nixci's resolver through the host, as msa2's pods ask msa2's. The gate is the estate's
deploy path, so the jobs move only once every gate has run green on the new networks. With nixci's pin
the last on the estate, estate-lib's resolver module then refuses Docker's own servers on a box that runs
it, so a pin put back cannot quietly send a box's pods to a public resolver (Daniel, 2026-12-01).

## Done means

nixci's gate jobs look names up through nixci's resolver, every gate on nixci runs green that way, and a box that runs
the resolver cannot set Docker's own servers.

## Log
- 2026-12-01 — opened at session #12 of [[boxes-stay-on-mesh]], for Daniel's *"2. as recommended."* on the agent's
  plan: nixci's gate jobs keep Docker's pin while nixci itself takes a resolver of its own, and a task of their own
  moves them onto networks of their own, with a proof run of each gate (ADR-0105's amendment of 2026-12-01).
  - `[R]` nixci's runner sets no network mode and no `FF_NETWORK_PER_BUILD` (nixci's `modules/forge-runners.nix`), so
    every job rides Docker's default bridge, which has no resolver of Docker's own: Docker drops a loopback server from
    what it copies there and falls back to `8.8.8.8` and `8.8.4.4` (moby 29.9.3, `daemon/libnetwork/internal/resolvconf/
    resolvconf.go`, `TransformForLegacyNw`). On a network of its own a container asks Docker's resolver inside it,
    which asks the host's servers from the host's side (`TransformForIntNS`) — msa2's pods' road.
  - `[R]` The same file's header weighs per-job networks only for docker's address pools, which nixci pins to
    `172.16.0.0/12` in /24s (ADR-0063), the range its fence keys on; the jobs' two mesh names are pinned there too
    (`dockerExtraHosts`).
  - `[I]` What a job's services need on such a network — the Authentik flow walk's PostgreSQL, the kestra
    validation — is this session's to read.
- 2026-12-01 — the refusal joins this task at session #14 of [[boxes-stay-on-mesh]], for Daniel's *"3. b + a"* on the
  agent's plan: wallbee's and forgebee's pods drop Docker's pin and ask the box's resolver through the host, and the row
  `mesh_relays` cannot see where a pod's lookups go — a pin put back, or a pod on Docker's default bridge, would ask a
  public resolver and still draw Frankfurt, since Google passes the house's /24 on. Once this task moves the jobs, no box
  sets `virtualisation.docker.daemon.settings.dns`, so estate-lib's `own-resolver.nix` can refuse it with no waiver; the
  records say what the row cannot see meanwhile (`netbird/README.md`, «Relays»; ADR-0105's amendment of 2026-12-01).
- 2026-12-04 — **session #15 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan:
  *"1. a"* — the runner's pins of `forge.` and `gitlab.manamesh.org` go with Docker's; *"2. a"* — wallbee's and forgebee's
  estate-lib pins move in this session, so every repo whose boxes run docker carries the refusal; then *"go"*. The
  mechanism, GitLab's network per job in `[runners.feature_flags]`, is the documented way and was not asked.
  - `[M]` nixci, 12:46–12:55Z: no network mode and no flag in the runner's config; `daemon.json` `dns: [1.1.1.1,
    9.9.9.9]`, the pool `172.16.0.0/12` in /24s; networks bridge, host, none; no job running. Its host answered
    `forge.`, `gitlab.` and `nixcache.manamesh.org` through wt0 at the addresses the runner pins, the probe name `127.0.0.1`.
  - `[R]` msa2's CI lanes run on networks of their own (`manamesh-ci`, `manamesh-gate`), and no unit in manamesh, nixci,
    wallbee, forgebee or estate-lib runs a container on the default bridge (kestra's flows-sync takes the sidecar's
    namespace): nixci's jobs were the only ones there.
  - `[R]` GitLab Runner's docs: a network per job is the recommended mode, container links a docker legacy;
    `[runners.feature_flags]` outranks a CI variable, which outranks a runner's `environment`. NixOS's module writes the
    section only through `register`. `[M]` The pinned 19.6.1 against a stand-in GitLab on NixMain:
    `--feature-flags FF_NETWORK_PER_BUILD:true` writes the section; `FF_NETWORK_PER_BUILD=true` registers without a word
    and writes a key of that name; the JSON form is refused.
  - `[M]` NetworkManager on nixci logs at warn and wrote nothing for a job's bridge, which it shows `connected
    (externally)`; wallbee's and forgebee's lists take `br-*` as unmanaged. Left as it is: adding it would restart
    NetworkManager at a live switch on a box whose only link is its Wi-Fi, for no measured gain.
- 2026-12-04 — **the probe**: draft !2108 set the flag as a CI variable, never merged. `[M]` Pipeline 6121, 13:04–13:10Z:
  all 15 jobs green on networks of their own, authentik-walk `GREEN … every door behaves` with its PostgreSQL on its job's
  network; inside a job, 13:05Z, `nameserver 127.0.0.11`, `ExtServers: [1.1.1.1 9.9.9.9]`, `Overrides: [nameservers]` —
  Docker's pin still answering — the bridges `br-<12 hex>`, the addresses from `172.16/12`.
- 2026-12-04 — **landed: estate-lib !47** (`80bae7c`, merged 13:09:28Z, its gate green 13:10:39Z, msa2's copy carrying
  it): `own-resolver.nix` refuses `virtualisation.docker.daemon.settings.dns` on a box that runs it. `[M]` Fired at build
  with the assertion defeated: `not held: docker's own DNS servers set fails one more`; restored from HEAD.
- 2026-12-04 — **landed: nixci !109** (`8f82c10`, merged 13:19:35Z unsquashed): both entries set the flag in
  `[runners.feature_flags]`, and the check `runner-network-per-build` holds it — fired with the `=` spelling,
  `forge-gate's flags leave FF_NETWORK_PER_BUILD unset`. nixci has no poke; its tick, started by hand at 13:20:22Z with no
  job running, switched at 13:20:53Z, the runner restarted at 13:20:50Z, no failed unit.
  - `[M]` nix-diff against the running system: the runner's unit alone, beside what the revision moves at every landing.
  - `[M]` probepi's flake-check retried (job 57832, 13:23Z): on `runner-shtcusxf-6-0-57832`, `172.16.1.2`, still
    `ExtServers: [1.1.1.1 9.9.9.9]`; nixci's table, taken by hand mid-job with the job's bridge's four rules, walked clean by
    msa2's `lan_accept_check.judge`; the job green in 31 s, its network gone at its end.
- 2026-12-04 — **landed: nixci !110** (`6fc0476`, merged 13:24:16Z unsquashed): Docker's pin and the runner's two host
  pins gone, estate-lib at `80bae7c`. `[M]` The refusal fired on nixci's real configuration with the pin put back
  (`own-resolver.nix: docker's own DNS servers are set here`); restored. The tick at 13:24:17Z switched at 13:24:46Z: docker
  restarted at 13:24:38Z with no `dns` in its `daemon.json`, the fence that second (`DOCKER-USER -j MANAMESH-LAN`), the
  runner at 13:24:46Z; no failed unit.
  - `[M]` Inside wallbee !60's gate job (57833, 13:26:52Z, `172.16.1.2`): `ExtServers: [host(127.0.0.53)]`, `Overrides: []`,
    no mesh line in `/etc/hosts`; `probe.resolver.home.arpa` → `127.0.0.1`, which only nixci's unbound holds;
    `forge.manamesh.org` → `100.94.117.57`, `gitlab.manamesh.org` → `100.94.197.53`; `github.com` answered.
- 2026-12-04 — **landed: wallbee !60** (`c27ba4d`, merged 13:27:37Z) **and forgebee !54** (`07771a9`, merged 13:29:31Z),
  estate-lib at `80bae7c`. `[M]` nix-diff against each running system: the revision's derivations alone — `ed0e128`, beside
  the refusal, changes a comment. Read back: each applied, no failed unit, Gatus's and the forge's pods untouched.
- 2026-12-04 — **every gate on nixci green on the final setup**: wallbee !60 (pipeline 6126), forgebee !54 (3074, nixci's
  second entry), estate-lib, probepi and press-drill by a retried job (57835, 57836, 57837), and manamesh by !2108
  repointed at the final setup without the variable (pipeline 6128, 13:30–13:35Z, 15 jobs, authentik-walk `GREEN`). `[M]`
  In that walk, 13:30Z: the job `172.16.2.3` and its PostgreSQL `172.16.2.2` on one network, `ExtServers:
  [host(127.0.0.53)]`; `db` → `172.16.2.2`, Docker's resolver asked directly answering it as well — the runner also writes
  it into `/etc/hosts`. !2108 closed unmerged, its branch deleted.
- 2026-12-04 — **the records**, with this close: ADR-0105's amendment of 2026-12-04, «Relays», the estate map, the gate's
  header, `docs/runbook-nixcache.md` and `docs/runbook-backups.md`, the goal's Briefing, and manamesh's estate-lib pin at
  `80bae7c` — msa2's, nas's and kopia's systems the same derivations as main's (`[M]` evaluated). Left as they are, named:
  a container on Docker's default bridge asks Google's pair out of the row's sight — none on the estate does (`[R]`
  above); a runner killed mid-job leaves its job's network and nothing collects it — none was left after the two
  switches (`[M]` 13:23:56Z: bridge, host, none). The task closes.
