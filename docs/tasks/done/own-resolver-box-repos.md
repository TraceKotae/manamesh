---
title: forgebee, wallbee and nixci look names up through resolvers of their own, and so do their pods
description: "forgebee, wallbee and nixci ask public resolvers, and each repo pins its containers to Cloudflare and Quad9 because NetBird's lookup on the host is out of their reach; each box runs unbound from a module the box repos share, and their pods ask it through the host as msa2's do"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 2
adr: "ADR-0068, ADR-0096, ADR-0105"
opened: 2026-11-29
sessions: 2
closed: 2026-12-01
---

## What

forgebee, wallbee and nixci look names up through public resolvers, and their containers — the forge and the
watch-tower among them — are pinned to Cloudflare and Quad9 because they cannot reach the host's own lookup. Each box
gets a resolver of its own, from one piece of configuration the box repos share, and its containers ask it through the
host, as msa2's do — nixci's gate jobs, which ride Docker's default bridge, in a task of their own
([[nixci-gate-jobs-own-resolver]]). The work lands in each box's repo.

## Done means

forgebee, wallbee and nixci and their pods look names up through resolvers of their own.

## Log
- 2026-11-29 — opened at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log), for
  Daniel's *"3. id say all boxes"* (*"unbound"*); grouping the three box repos into one session is the agent's.
  - `[R]` Each repo sets `virtualisation.docker.daemon.settings.dns = [ "1.1.1.1" "9.9.9.9" ]` (forgebee's and
    wallbee's and nixci's `configuration.nix`), because NetBird rewrites the host's `resolv.conf` to a stub on its mesh
    interface. That setting is an override, which Docker asks from inside the container; a server in the host's own
    `resolv.conf` it asks from the host's side (moby `docker-v29.9.2`) — the road msa2's pods take.
  - `[M]` 2026-11-29 on forgebee: the forge sidecar's `ExtServers: [1.1.1.1 9.9.9.9]`, and it held Madrid; the host's
    `resolv.conf` named NetBird's stub `100.94.200.1`; NetworkManager runs `dns=default`, `rc-manager=resolvconf`;
    Docker 29.9.2 and systemd 260.5. The host agents of all three run client 0.71.4; wallbee's Gatus sidecar 0.82.0,
    forgebee's forge sidecar 0.76.1. msa2's agent pairs with all three P2P on the LAN.
  - `[I]` For the pods to ask the box's own resolver, the host's `resolv.conf` has to name a resolver that stays put
    while NetBird starts and stops — msa2 gets that from resolved, which NetBird programs instead of rewriting the file,
    and which on msa2 needed the agent unhardened. How each box gets there is this session's to read.
  - Each box repo lands by hand, once `tools/estate-sync.sh` says the estate is in sync; estate-lib is the repos'
    shared input, moved by the press.
- 2026-12-01 — **session #12 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan:
  *"1. a as recommended"* — the session splits: estate-lib takes the module, the facts and the look, manamesh runs them
  from there, and nixci runs the resolver; wallbee and forgebee with their pods' sidecars are #14; *"2. as
  recommended."* — nixci's gate jobs keep Docker's pin, and [[nixci-gate-jobs-own-resolver]] moves them; *"3. a as
  recommended"* — each box takes it staged, the squash message carrying the press's marker, and its lane's `reboot`
  sent from msa2 boots it; *"4. a as recommended"* — the row alone shows a box's resolver failing; then *"go"*. The
  agent's reading that estate-lib may hold the public pair, unobjected, was wrong: its README's rule and its gate's
  `no-addresses` refuse any address, so each repo hands the addresses in (ADR-0105's amendment of 2026-12-01).
  - `[M]` forgebee, wallbee and nixci, 2026-12-01 by 10:36Z: `/etc/resolv.conf` names NetBird's stub on the box's own
    wt0 address — the agent, 0.71.4, unhardened, is the box's resolver; no resolved, no unbound; NetworkManager
    `dns=default`, `rc-manager=resolvconf`; each on its Wi-Fi (`wlo1`), its cables unavailable, the lease naming
    `1.1.1.1 9.9.9.9`; polkit loaded; Docker 29.9.3, its settings in dockerd's `--config-file` with `dns: [1.1.1.1,
    9.9.9.9]` and `live-restore: false`. Relays then, all Frankfurt: the agents `de-fra1-9`, `-3`, `-5`, the forge's
    sidecar (0.76.1) and Gatus's (0.83.2) `de-fra1-9` — their resolv.conf's upstream `127.0.0.11`, `ExtServers: [1.1.1.1
    9.9.9.9]`. nixci runs no sidecar.
  - `[R]` NixOS's resolved module sets `networking.networkmanager.dns = "systemd-resolved"` (26.05, both pins read);
    NetworkManager.conf(5), 1.56.0: `[main] systemd-resolved` sends each connection's servers to resolved beside any
    `dns=` mode, true unless set. msa2's shape, 10:36Z: resolved's global `127.0.0.1`, wt0 its own address with
    `netbird.cloud ~manamesh.org ~94.100.in-addr.arpa …`, `-DefaultRoute`, the delegate `127.0.0.1 8.8.8.8 9.9.9.11`.
  - `[I]` The agent picks how it programs the box's DNS when it starts, so after a live switch it would keep writing to a
    `resolv.conf` resolved has replaced, and the host would lose the mesh's names until it restarts — the reason for the
    stage, with docker's restart on the pod boxes.
- 2026-12-01 — **estate-lib's half, built** on its branch `own-resolver-shared`: `own-resolver.nix`, `mesh-relay-facts.nix`
  and `mesh-relay-check/` from manamesh, the addresses and the mesh's zone handed in, NetworkManager set to `dns=none`
  and `systemd-resolved=false` above NixOS's own line and refused when forced back, the facts reading a docker box's
  sidecars (`--pods`), and the suite run in the checker's build (94 tests: the 83 moved, 11 new).
  - `[M]` Fired at build: `own-resolver-test.nix`'s 18 claims and NetworkManager's own file read back (`dns=none`,
    `systemd-resolved=false`; NixOS's `dns=default` without the module); `mesh-relay-facts-test.nix`'s 6 claims and each
    box's checker run. Each red on purpose and read back by name, the file restored from HEAD: the override dropped
    (`a box that runs NetworkManager sets it to leave DNS alone …`), the assertion made true (both forced-back claims),
    `--pods` dropped (`a box that runs docker reads its pods' sidecars …`), the checker's facts ignoring pods (two
    suite failures). `no-addresses` and the errexit lint pass over the new files.
  - `[M]` manamesh against that branch: msa2's, nas's and kopia's systems differ from main's only in the checker — its
    suite now in its build, its python pinned — and the units that name it, `mesh-relay-reporter` and
    `mesh-relay-facts`, now with `--mesh-zone manamesh.org` (nix-diff); no container's system, unbound's or resolved's
    settings move.
- 2026-12-01 — **landed: estate-lib !40** (`b8cdc6a`, merged 16:34:06Z, its main gate green 16:35:13Z, its copy on msa2's
  GitLab carrying it) **and manamesh !2061** (`e2a024b`, merged 16:46:52Z; msa2, nas and kopia applied by 16:53:20Z,
  merge-watch `LANDED`). Neither commit carries the session's attribution trailers — missed, and the branch was pushed.
  - `[M]` msa2's look at 16:52:41Z, on estate-lib's checker with `--mesh-zone manamesh.org`: `ok — lookup answered, in 9
    of 9 lane-1 containers; 30 near de-fra …; kopia: lookup answered, 1 near …; nas: lookup answered, 1 near …`; nas's
    facts written by the new checker at 16:51:57Z, its agent on `de-fra1-0`.
- 2026-12-01 — **nixci landed staged and rebooted: !105** (`a9cc06d`, merged 16:54:05Z under its commit's message, the
  press's marker in it). Built whole on nixmain first: kernel, initrd and modules the booted ones, so the kernel tick owed
  nothing.
  - `[M]` The tick by hand, 16:54:17–38Z: built in 20 s, `staged a9cc06d … — the press's reboot activates it`, no receipt.
    Before the reboot: management and signal connected, 4/4 relays, no job running; the lane's `status` from msa2 named
    the stage. The lane's `reboot`, sent from msa2 at 16:55:08Z: dark 16:55:15Z, tcp/22 back 16:55:49Z — 34 s.
  - `[M]` Read back, 16:56Z: a new boot id on the staged system, `running`, no failed unit. resolved asks `127.0.0.1`
    alone; wt0 carries `netbird.cloud ~manamesh.org ~94.100.in-addr.arpa …` at nixci's own address, `-DefaultRoute` — the
    0.71.4 agent programmed resolved as msa2's 0.83.2 does; `wlo1` and `enp1s0` carry no server, while NetworkManager
    still holds the lease's `1.1.1.1 9.9.9.9` and prints `dns=none`, `rc-manager=unmanaged`, `systemd-resolved=false`;
    the delegate `127.0.0.1 8.8.8.8 9.9.9.11`. With the cache bypassed `github.com`, `cache.nixos.org` and the probe name
    answered, NetBird's names through the delegate, `forge.manamesh.org` and `gitlab.manamesh.org` on wt0. Boot order:
    resolved +5.3 s, unbound +7.6 s, the agent +7.7 s, the runner +17.7 s; no failed lookup among the boot's 1,698 lines.
    The agent holds `streamline-de-fra1-5`, Frankfurt, drawn through unbound. Docker's pin kept for the jobs.
  - `[M]` The next tick, 16:56:35Z: `applied` is `a9cc06d`, the stage gone, no receipt. The facts' first run, 16:56:45Z:
    `lookup answered; the agent's relay streamline-de-fra1-5…; no sidecar running`, served on wt0:8733 and fetched from
    msa2.
- 2026-12-01 — **the row reads nixci**: msa2's look takes nixci's facts from its lan-facts server
  (`hosts/msa2/mesh-relay-reporter.nix`), by the road `hosts_lan-accept` reads; «Relays» and the estate map name nixci.
- 2026-12-01 — **landed: !2062** (`a5c812b`, merged 17:02:41Z, msa2 applied 17:05:28Z, merge-watch `LANDED`; nas's and
  kopia's systems unchanged). msa2's look by hand at 17:05:43Z: `ok — … nixci: lookup answered, 1 near, 0 not drawn yet`.
- 2026-12-01 — **the drill on nixci**, in its own transient unit, whose `ExecStopPost` started unbound and reloaded resolved
  whatever happened, and which waited for a flag so the row could be read meanwhile; no job running, management up.
  - `[M]` unbound stopped at 17:06:09Z: `github.com`, `cache.nixos.org` and the probe name `Connection refused` — no public
    server stands in; `api.netbird.io`, `relay.netbird.io` answered through the delegate, its current server `8.8.8.8`,
    reached over `wlo1` (the reply's link — `wlo1` itself carries no server); `forge.manamesh.org` on wt0. The agent,
    restarted at 17:06:09.4Z, was connected about 3 s later — management, signal — on `streamline-de-fra1-5`, Frankfurt,
    drawn through Google. The facts by hand, 17:06:32Z: `"lookup": false`.
  - `[M]` The row's red: msa2's look by hand at 17:07:01Z, `red nixci-resolver-silent — … nixci: lookup SILENT, 1 near`;
    Gatus took `UNHEALTHY` at 17:07:01Z. The flag at 17:07:11Z: unbound active and resolved reloaded that second, the
    delegate back on `127.0.0.1`, every name answering, no failed unit, the agent at 6/7 peers. msa2's look at 17:07:34Z
    `ok` with nixci answering, Gatus `HEALTHY` at 17:07:33Z — 32 s red. No Gatus row red after it (83 read).
- 2026-12-01 — **session #12 done**, its exit met: the resolver, the facts and the look run from estate-lib — msa2, nas
  and kopia on them, read back — and nixci looks names up through unbound of its own, which the row reads, each part
  fired once on purpose: estate-lib's refusals and its suite by build, nixci's silent lookup through the row's red, and
  a fresh agent through the delegate. Left as they are, named: estate-lib !40 and manamesh !2061 lack the session's
  attribution trailers; nixci's gate jobs keep Docker's pin ([[nixci-gate-jobs-own-resolver]], #15). #14, wallbee and
  forgebee with their pods' sidecars, is next: the facts read sidecars already (`--pods`), and both boxes drop Docker's pin,
  which restarts every pod — the forge's through forgebee's own reboot unit.
- 2026-12-01 — **session #14 of [[boxes-stay-on-mesh]] starts**, from NixMain: wallbee and forgebee, with their pods.
  Daniel's calls on the agent's plan: *"1. a"* — both reboots in this session, tonight, wallbee first; *"2. a"* — the
  drill on forgebee: unbound stopped about a minute in a unit that starts it again whatever happens, the row's red read
  and, inside the forge's pod, a public name failing while NetBird's names answer; *"3. b + a"* — the pods' road has no
  signal of its own, which the records say, and estate-lib's `own-resolver.nix` refuses Docker's own servers at build
  once nixci drops the last pin, in [[nixci-gate-jobs-own-resolver]]; then *"go"*.
  - `[M]` wallbee and forgebee at 19:56Z: `/etc/resolv.conf` NetBird's stub on the box's own wt0 address
    (`100.94.218.218`, `100.94.200.1`), `search netbird.cloud lan`; no resolved, no unbound; NetworkManager
    `dns=default`, `rc-manager=resolvconf`; polkit active on wallbee, loaded on forgebee; the agents 0.71.4 on
    `de-fra1-3` and `de-fra1-9`. The pods on compose networks of their own (`manamesh-gatus_default`,
    `manamesh-forge_default`), their sidecars — Gatus's 0.83.2, the forge's 0.76.1 — reading `ExtServers: [1.1.1.1
    9.9.9.9]`, `Overrides: [nameservers]`: Docker's pin. Docker 29.9.3, `live-restore: false`, `After=nss-lookup.target`
    on both. Nothing staged on either (`manamesh-press boxes`).
  - `[M]` msa2, the same evening, on Docker 29.9.3: `kestra-sidecar`'s `/etc/resolv.conf.original.netbird` names
    `ExtServers: [host(127.0.0.53)]`; unbound `Before=netbird-mesh.service nss-lookup.target`; the delegate's current
    server `127.0.0.1`.
  - `[R]` The estate-lib pin moves `c0c0a0f` → `b8cdc6a` in both repos, #12's commit alone between them. No unit on either
    box runs a container on Docker's default bridge, and neither repo names a `.lan` name, the search domain the lease
    named. forgebee's `modules/tls.nix` asks Cloudflare at `1.1.1.1:53` for the wildcard's propagation check, as msa2's
    does: the check must see the public `manamesh.org`, which the box's resolver sends to the mesh.
- 2026-12-01 — **wallbee landed staged and rebooted: !54** (`74df82b`, merged 21:25:05Z unsquashed — main's tip the commit
  itself, the press's marker in it; its gate's flake-check green). Built whole on nixmain first: kernel, initrd and modules
  the booted ones, the unit-path check passed, and the built system read: resolved asks `127.0.0.1` alone with no fallback
  list, the delegate `127.0.0.1 8.8.8.8 9.9.9.11` for `~netbird.io`, NetworkManager `dns=none` and `systemd-resolved=false`,
  unbound before `netbird-mesh` and `nss-lookup.target`, docker's `daemon.json` without `dns`, the facts with `--pods`.
  - `[M]` Staged at 21:25:24Z by the poke's tick, 19 s after the merge, which the lane's `status` named. The word from msa2
    at 21:26:36Z: dark at 21:26:39Z, sshd back at 21:27:17Z — 38 s dark, read from nixmain with no login. The next tick
    wrote `applied` and emptied the stage (read 21:29:36Z).
  - `[M]` Read back at 21:28:53Z, on the staged system with no failed unit: `/etc/resolv.conf` resolved's stub, `search
    netbird.cloud`; resolved asks `127.0.0.1` alone; wt0 carries `netbird.cloud ~manamesh.org ~94.100.in-addr.arpa` at
    wallbee's own address, `-DefaultRoute`; `wlo1` no server, while NetworkManager holds the lease's `1.1.1.1 | 9.9.9.9`;
    the delegate's current server `127.0.0.1`. With the cache bypassed `github.com`, `cache.nixos.org` and the probe name
    answered through unbound, NetBird's names through the delegate, `forge`, `gitlab` and `hub.manamesh.org` on wt0. Boot
    order: resolved +5.3 s, unbound +7.7 s, the agent +7.7 s, docker +14.5 s, Gatus's pod +25.8 s; the agent programmed
    wt0 at 21:27:16Z.
  - `[M]` The pod: Gatus and its sidecar healthy, the sidecar's `/etc/resolv.conf.original.netbird` naming `ExtServers:
    [host(127.0.0.53)]`, `Overrides: []`. Inside Gatus, busybox's `nslookup` through NetBird's stub (`100.94.182.150`)
    answered the probe name `127.0.0.1` — at 21:24:33Z, before the change, `NXDOMAIN`. The facts' first run, 21:28:34Z:
    lookup answered, the sidecar `gatus-sidecar`, the agent and the sidecar on `streamline-de-fra1-8`, Frankfurt. Gatus
    back with 83 rows, none failing (status.manamesh.org).
  - `[M]` One lookup failed in the boot's 1,914 lines: the poke's subscriber at 21:27:15Z, `Could not resolve host:
    ntfy.manamesh.org`, a second before the agent programmed wt0 — the same line opens the boot of 2026-11-29, so it is
    not this change's; the subscriber runs on and takes pokes.
- 2026-12-01 — **forgebee landed staged and rebooted: !46** (`47ec515`, merged 21:31:31Z unsquashed, main's tip the commit
  itself with the press's marker; its gate's flake-check green). Built whole on nixmain first, kernel, initrd and modules the
  booted ones, and the built system read as wallbee's.
  - `[M]` Staged at 21:31:46Z, 15 s after the merge. Before the word, at 21:33:03Z: no merge request open and no pipeline
    active in the forge's nine projects, `estate-sync.sh` `OK`, 83 rows passing. The word from msa2 at 21:33:19Z:
    `forgebee-press-reboot` took the mesh's Terraform states, stopped the pod (13 s), took GitLab's data in 1 min 3 s and
    the forge's mesh identity, and rebooted at 21:34:43Z; sshd dark 21:34:47Z–21:35:23Z, 39 s. The forge's page was away
    21:33:25Z–21:38:00Z, 4 min 35 s, `502` from 21:36:51Z. The tick after the boot wrote `applied` (read 21:38:22Z).
  - `[M]` Read back at 21:38:08Z, on the staged system with no failed unit: resolved asks `127.0.0.1` alone; wt0 carries
    the mesh's zone at forgebee's own address, `-DefaultRoute`; `wlo1` no server, NetworkManager holding the lease's pair;
    the delegate's current server `127.0.0.1`; public names and the probe name answered through unbound, NetBird's through
    the delegate, the mesh's on wt0. Boot order: resolved +5.2 s, unbound +7.5 s, the agent +7.6 s, docker +14.6 s, the
    forge's pod +44.8 s.
  - `[M]` The pod: the forge healthy, its sidecar's `/etc/resolv.conf.original.netbird` naming `ExtServers:
    [host(127.0.0.53)]`, `Overrides: []`. Inside the forge's GitLab container `getent hosts probe.resolver.home.arpa`
    answered `127.0.0.1` — at 21:24:34Z, before the change, it found nothing (rc 2). The facts' first run, 21:36:21Z:
    lookup answered, the sidecar `forge-sidecar`, the agent and the sidecar on `streamline-de-fra1-4`, Frankfurt.
  - `[M]` The poke's subscriber failed its first lookup at 21:35:21Z, as at both boots of 2026-11-29: not this change's.
- 2026-12-01 — **the row reads wallbee and forgebee: !2066** (`e260bf0`, merged 21:44:15Z, msa2 applied 21:46:51Z,
  merge-watch `LANDED`; nas's and kopia's systems unchanged): msa2's look takes each box's facts from its lan-facts server
  on wt0:8733. «Relays», the estate map and ADR-0105's amendment name both and say what the row cannot see of a pod's
  road; [[nixci-gate-jobs-own-resolver]] carries the refusal of Docker's own servers.
  - `[M]` msa2's look by hand at 21:48:13Z: `ok — … forgebee: lookup answered, 2 near, 0 not drawn yet; … wallbee:
    lookup answered, 2 near, 0 not drawn yet` — each box's agent and its pod's sidecar. Gatus: 83 rows, none failing
    (21:48:01Z). While the forge was dark, `services_forge` failed three checks (21:33:30–21:37:30Z) and
    `deploy_forge-gate-manamesh` and `deploy_forge-deploy-rule` one each (21:37:30Z), all passing by 21:47:30Z;
    `hosts_nixci` stayed green, and Gatus sent no page for them.
- 2026-12-01 — **the drill on forgebee**, in a transient unit whose `ExecStopPost` started unbound and reloaded resolved
  however it ended, capped at 10 minutes and waiting for a flag; the self-update, the applier and the estate-off check
  idle.
  - `[M]` unbound stopped at 21:50:43Z: `github.com` and `cache.nixos.org` `Connection refused` — no public server stands
    in; `relay.netbird.io` and `api.netbird.io` answered through the delegate, its current server `8.8.8.8`, reached over
    `wlo1`; `forge.manamesh.org` on wt0. Inside the forge's pod `getent hosts github.com` and the probe name failed (rc 2)
    while `relay.netbird.io` answered: the pod has the box's road and no other. The facts by hand, 21:51:04Z:
    `"lookup": false`, both relays still on `de-fra1-4`.
  - `[M]` The row's red: msa2's look by hand at 21:51:18Z, `red forgebee-resolver-silent — … forgebee: lookup SILENT, 2
    near`; Gatus failed `mesh_relays` at 21:51:17Z and sent its ntfy and email pages that second. The flag at 21:51:31Z:
    the unit gone and unbound active by 21:51:33Z, the delegate back on `127.0.0.1`, every name answering, the pod's
    `github.com` too, no failed unit. The facts at 21:51:35Z `"lookup": true`; msa2's look at 21:51:38Z `ok`, Gatus
    passing at 21:51:37Z — 20 s red, 83 rows passing after it.
- 2026-12-01 — **session #14 done**, its exit met: wallbee and forgebee look names up through unbound of their own, their
  pods through the box's resolved from the host's side — the probe name, which only the box's unbound holds, answering
  inside Gatus and the forge — and the row reads both, its red fired once on forgebee with the pod's road read during it.
  Left as they are, named: the poke's subscriber fails its first lookup at every boot, a second before the agent programs
  wt0, as before this change; whether docker's ten-second stop killed GitLab at this snapshot is unread
  ([[forge-gitlab-killed-at-stop]]); the refusal of Docker's own servers is [[nixci-gate-jobs-own-resolver]]'s, with
  nixci's gate jobs (#15). This task closes with it.
