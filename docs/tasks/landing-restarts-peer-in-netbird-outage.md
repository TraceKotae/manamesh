---
title: A landing restarts a mesh peer while NetBird's control plane is down, and nothing looks first
description: "A change that restarts a container or pod with a mesh identity of its own takes that peer off the mesh when NetBird's management is unavailable at that moment: the restarted client cannot log in. On 2026-10-12 a landing did that to ntfy for fourteen minutes, with the outage already red on four Gatus rows; merge-watch and estate-sync read deploy state only"
area: repo
type: change
parent: boxes-stay-on-mesh
status: queued
priority: next
size: 1
adr: "ADR-0002, ADR-0033"
opened: 2026-10-12
---

## What

Every container and pod on msa2 with a mesh name of its own runs its own NetBird client, and a client
that starts has to log in at NetBird's management service, which is NetBird's and not the estate's.
While that service is down the tunnels that are already up go on working, but a client that is
restarted gets no interface back — and the service behind it is gone from the mesh until NetBird
recovers. A landing restarts such a peer whenever it changes that peer's system. The landing tool asks
whether the estate has caught up with the repo before it merges and nothing about the mesh itself, so
on 2026-10-12 a landing went ahead thirteen minutes after the estate's own rows had turned red for a
NetBird outage, and ntfy — the pager, and every poke — was off the mesh for fourteen and a half
minutes. A press reboots every box and would do the same to the whole estate.

## Done means

A landing that would restart a mesh peer is held, with the reason said, while NetBird's management does not answer or the estate's mesh rows are red — fired once on purpose.

## Log
- 2026-10-12 — opened by the agent in session 25 of [[research-silverbullet]], after its own landing did
  this ([[poke-topics-fixed-body-row]]'s Log has the landing). What the session measured:
  - `[M]` The outage on the estate's own rows, read back from the phone's topic: Gatus paged
    `mesh/handshake-canary` at 16:22:28Z and `mesh/netbird-kopia`, `-nas` and `-msa2` at 16:25:48Z to
    16:25:51Z, each with `[STATUS] (503) == 200`. NetBird's status page dates its incident
    *Management availability* from 16:31:57Z, and wrote *identified … implementing a fix* at 16:52Z.
  - `[M]` The landing: !1168 merged 16:38:29Z, the gate green 16:40:49Z, msa2 applied — and
    `container@ntfy` restarted whole at 16:41:15Z, its nginx, ntfy and mesh client all *active since*
    that second. The session had told Daniel that only the container's nginx would restart; it had
    compared store paths and not asked what a changed container system restarts.
  - `[M]` 16:42Z to 16:44Z: from NixMain the pager's address refused at once; inside the container all
    three units active and ntfy healthy on its loopback, no `wt0`, and the client's own word
    *Management: Disconnected, reason: failed getting Management Service public key: … upstream connect
    error … connection timeout*. `api.netbird.io` answered 503 from the container, from msa2 and from
    NixMain, while the container reached the internet. Every other container's client on msa2 said
    *Management: Disconnected* too, with its tunnels up — NixMain: 28 of 35 peers connected.
  - `[M]` 16:49:25Z NixMain's client said *Management: Connected*; the container's did not. The session
    restarted that one unit (`systemctl -M ntfy restart netbird-ntfy`, 16:49:40Z): logged in after 35 s
    with its address and interface, and *Peers count: 0/0* for five more minutes. ntfy answered from
    NixMain again at 16:55:45Z. Not known: whether the client would have come back by itself as soon.
  - `[M]` What else the outage did to the estate's rows, traced after it: the mesh canary bounces its
    sidecar every five minutes, and from 16:25:28Z to 16:45:57Z docker had to kill that container by
    force each time — *failed to exit within 5s of signal 15* — so `hosts_msa2` said
    `container-force-killed`. `[R]` That token is read from the journal since the running generation
    switched in (`hosts/msa2/health-publisher.nix`), and the landing switched one in at 16:41: the kill
    of 16:45:57Z is inside it, and the row stays red until msa2 next activates a generation. It would
    hold a press at `6-gatus`.
  - `[R]` Why nothing held it: `tools/estate-sync.sh` reads the forge's `main` and `deploy` and the
    hub's deploy state, and `tools/merge-watch.sh` waits for its OK (`tools/README.md`). The press's
    own rule — read Gatus before the button (`update-guide.md`) — is prose, and for a press only.
  - `[I]` The agent's thoughts on the route, none of them tried: the landing tool already knows from
    the gate's log which boxes a change gives another system; whether it can tell that a *peer* restarts
    is not read. NetBird's management can be asked without a login (it answered 503 to a plain request),
    and the estate's own `mesh/*` rows say the same from the Pi. A press needs the same look, and more:
    it reboots every box.
- 2026-10-31 — [[landing-restarts-dhcpcd-live]] closed the same question for dhcpcd and udevd with
  `system.switch.inhibitors`, a fixed list and a standing refusal, which does not fit here: a peer is
  held only while NetBird is down, and any container's change can restart one. `[M]` The switch's
  own plan does name them: `dry-activate` on kopia, 2026-10-31 00:24:30Z, said *"would restart the
  following units: dhcpcd.service"*, and a no-op run there took 0.19 s. It also writes a secrets
  generation in RAM each run, gone at the next real activation (read on all three hosts afterwards).
- 2026-11-06 — leaves [[press-runs-itself]] #10 for a session of its own, #41, placed right after #10 by the agent —
  Daniel: *"4. lets split as recommended."* The press's half is #10's: it asks NetBird's management at point 0 and
  again before 5.2 stops the services. What is left here is every other landing, and the agent's case for its home:
  the host's own apply, which every landing passes through, whoever merged it — a hold in `merge-watch` would see only
  the agent's landings. `[R]` NetBird's REST API answers a request without a token with 401 when it is up
  (2026-11-06, `api.netbird.io/api/peers`, from NixMain), and answered 503 in the outage of 2026-10-12 (above).
- 2026-11-23 — moves to [[boxes-stay-on-mesh]] from [[press-runs-itself]], superseded that day by [[press-refinements]]: an ordinary landing's hold, which keeps a peer on
  the mesh — the agent's placement, taken with Daniel's *"Your points are good."* The press's own read of NetBird before it stops anything is
  [[press-refuses-on-red]] ([[pi-consolidation]] #62).
