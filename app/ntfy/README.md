# app/ntfy — self-hosted push notifications, the estate's pager (ADR-0033, Phase 9)

The estate's **push channel** for alerts. [Gatus](../../control/watchpi/), in its pod on wallbee, POSTs
alerts to a topic here; Daniel's devices subscribe with the ntfy app; a dozen estate
machines publish pokes and subscribe to them (deploy-poke, the press, CI). Email (Mailgun,
sent by Gatus) is the independent companion channel that survives msa2 being down — ntfy
is the nicer push for the common case (ADR-0033).

Since 2026-11-23 a **docker pod** on the image ntfy's maker publishes (`compose.yaml`, ADR-0080's
2026-11-14 amendment, [[ntfy-docker]]): sidecar + ntfy + nginx in the sidecar's one netns, as
it was until 2026-08-31; a lane-1 nspawn container in between ([[service-shape-migrate-ntfy]]),
whose NixOS module the 26.11 release changed under it — on its own image, a release upgrade no
longer touches the pager. Only nginx is inbound on `wt0:443`; ntfy binds `127.0.0.1:2586`,
loopback only, as uid 1400.

## Version — the official image, moved by the press

`binwiederhier/ntfy` from Docker Hub, as a recipe (`image.nix`): **2.37.1** at the move, the
version the container ran from the unstable input — so the cutover changed the runtime and
nothing else. The press's walker moves it on every run within the version-tag class
(`v*.*.*`, majors included — `update-guide.md` §Vendor recipes). The `ntfy` subscribe CLI on
msa2/nas/kopia (deploy-poke, ci-stats) stays on the unstable input (`fromUnstable` in
flake.nix, ADR-0019): both follow upstream, the server by its tags, the CLI at lockfile
cadence.

The pod's nginx is the shared `nginx:alpine` recipe, nginx's mainline, where the container's
was nixpkgs' stable branch — the branch every pod runs.

## The mesh identity is load-bearing

The pod carries the **same peer `ntfy` and mesh IP `100.94.40.26`** the container and the
first pod held: at the move, `ntfy-identity-carry` (`modules/identity-carry.nix`) copied the
container's `config.json` into the sidecar's `nb-state` volume as `default.json`, before the
pod's first start, and does nothing at every start since. That is the design, not a nicety:
the IP is pinned by address in several files — count them,
`git grep -l '100\.94\.40\.26' -- ':!docs'` — and every DNS-name consumer keys on the peer.
The pod era's own volume, a copy of the same key from 2026-06-14 in an older form, was
deleted before the move at Daniel's go, so the carry took the live identity. The container's
copy stays in its tree, for a revert, until its leftovers' session ([[docker-lane-migration]]
#7). If the identity is ever lost, recovery is a fresh enrolment: mint a one-off setup key
(`netbird/setup-keys.tf`, then taint it), hand it to the pod (`netbird.keyFile`) in place of
`manamesh.identityCarry.ntfy` — the module refuses the two together — and **update every
pinned site in the same MR** if the IP comes back different, or the estate loses alerting
from the boxes that need it most.

## Access — the mesh is the only gate

There is **no app-level auth** (`auth-default-access: read-write` — the whisper /
static-site precedent, ADR-0004/0013; the invariants check pins it). Three grants, all
`scar_ntfy:443` (`netbird/policies.tf`):

- `acc_ntfy` — Daniel's devices only (the two admin stations `nixmain` and `nixsurfer`,
  and his phones `daniel-pixel11pro` and, until it retires, `daniel-pixel6`): his ops
  channel, never friend-facing. With no login, each of
  them can publish any topic. The empty `user.db` keeps per-topic auth a purely additive
  tightening if that ever changes.
- `srv_acc_monitor` — the watch-tower: Gatus's `/v1/health` probe and its alert publishes.
- `srv_acc_ntfy` — machine publishers *and* subscribers (one rule covers both — subscribe
  is an outbound GET to the same `:443`): kestra's games reaper, nas's pi-watchdog
  reverse dead-man, the forge's deploy webhook, and msa2/nas/kopia's deploy-poke
  subscriptions.

## Subscribing (Daniel, Android) — LIVE since 2026-06-18, re-set-up 2026-09-01

ntfy Android app → add server `https://ntfy.manamesh.org` (over the mesh; the **name**,
not the IP — the wildcard cert is for the name) → subscribe to **`manamesh-alerts`**
(Gatus down/resolved + the games reaper's stop announcements) and, since 2026-09-01,
**`manamesh-update`** (the press's run verdicts — the old press wrote them until its units
went on 2026-11-15, parts 2 and 3 of the rebuilt one will, and nothing publishes there in
between). **No login** (mesh-gated). Every other
topic (`manamesh-deploy`, `manamesh-builders`, `manamesh-ci-poke`, `manamesh-pibuilder`,
`obsidianai-scan`, `silverbullet-sync`, `<box>-deploy` for forgebee and wallbee) is machine-to-machine — not for the phone. **A poke's
message says nothing of what fired it**: every webhook that publishes one is declared with a fixed body,
`{"poke":"push"}` or `{"poke":"ci"}` (`hosts/msa2/gitlab-users.nix` for msa2's GitLab, forgebee's
`modules/forge-users.nix` for the forge; [[poke-hooks-publish-payload]], 2026-10-12), and a hand poke is
whatever `curl -d` sent. Until then a hook sent GitLab's whole event — commit texts, file names, authors'
addresses — and with no login every peer that reaches this server could read it for the twelve hours a
message is kept. Read a topic as any peer can, sizes only:
`curl -s 'https://ntfy.manamesh.org/<topic>/json?poll=1&since=12h' | jq -r 'select(.event=="message") | .message | length'`.
A hook made by hand in GitLab's UI still sends the whole event — and since 2026-10-12 the front door
refuses it (§The door rule). Instant
delivery is direct from this server (Android foreground service); **no
`upstream-base-url`** is set, so nothing leaves to ntfy.sh and attachments stay off (an
iOS subscriber would need the upstream relay — add it then, deliberately).

⚠ **A device reset silently unsubscribes, and nothing on the estate can red on it** —
publish is fire-and-forget, so a vanished subscriber looks identical to a delivered push
(measured 2026-09-01: the lane-1 cutover's proof alert published clean to a phone that
had recently been factory-reset, and only Daniel's own memory found the gap).
**Email is the deliberate mitigation** (the companion channel, ADR-0033) and it was doing
its job the whole time; subscriber-visibility machinery was considered and declined
(Daniel, 2026-09-01 — device-side gap, not the estate's). After any phone reset:
re-add the server and both topics above, then fire a test publish and see it arrive.
Push works only while NetBird is up (the server is mesh-only); **email is the backup**.

## The door rule

**A topic that only carries pokes takes at most a poke** ([[poke-topics-fixed-body-row]]; ADR-0008 and
ADR-0033, amended 2026-10-12). The pod's nginx answers **413** to a publish whose body is larger
than 128 bytes, on every address but three, and ntfy never sees it:

| Address | Who publishes there | Takes |
|---|---|---|
| `/manamesh-update` | the press — its reporter pages a hold (`hosts/msa2/press/report.py`, A HOLD'S PAGE), at the address its roster declares (`hosts/msa2/press/roster.nix`, `pages`) | a page — ntfy's own 128K |
| `/manamesh-alerts` | nas's Pi watchdog, the games reaper, msa2's stranger check (`lan-stranger`, `control/lan`) and its doors watch on the network gear (`lan-gear-doors`) | a page |
| `/` | Gatus, whose alerts are ntfy's JSON with the topic named inside | a page |
| every other address — the poke topics, and a topic nobody listed | the declared webhooks (13 or 15 bytes), a hand poke (`go`) | 128 bytes |

It is for one mistake. A GitLab webhook made by hand sends the whole event as its body — commit texts,
file names, authors' addresses, 2 to 15 KB — and with no login every peer that reaches this server
could read it for twelve hours. Refused, the hook is backed off by GitLab, and nothing of the event is
kept. The rule is two things in `config/nginx.conf` — the server's `client_max_body_size 128;` and a
`location = /<address>` for each page door — and its own check runs it: `checks.ntfy-door` puts the
pod's own nginx (the binary and main config of the image it loads, with the pod's `conf.d`) in front of
the pod's own ntfy (the image's binary, with `config/server.yml`) and reads every answer back from
ntfy itself (`tools/door-test.sh` says what it holds and what it cannot see).

- **A new publisher of pages needs a page door in `config/nginx.conf` first.** Without it its pages are
  answered 413, and the publishers here do not turn anything red for a page that was not taken — the
  press least of all. The check holds the six that exist to the list, each read from where it is
  declared: the press's roster, the watchdog's script, Gatus's config, the reaper's flow, the start
  lines of the stranger check and the doors watch.
- **A declared webhook that lost its template would be refused too.** GitLab backs it off, and its
  pokes stop until that GitLab's accounts unit next runs — a boot, or a change to its list — which
  sets the template again and re-arms the hook. The subscribers' timers cover meanwhile. Before the
  rule such a hook kept working, and published.
- **What it does not stop** — each fired by the check, said and not judged: ntfy's own JSON sent to
  `/` names its topic inside the body, so the root's page fits any topic; and a message carried in
  the address (`/<topic>/publish?message=…`) or in a header (`X-Message`) has no body to measure.
  Neither is a webhook's event — GitLab sends that as the body, and to `/` it lacks a topic and is
  answered 400. Against a peer that means to publish something, no size helps, and the rule is not
  for that (Daniel, 2026-10-12).
- **Reading a refusal:** `docker logs ntfy-nginx 2>&1 | grep 'too large body'` on msa2 names the
  client and the address (the image sends nginx's error log to docker's); a hook's own record is its
  *Recent events* in GitLab.

## Config that must not drift

`config/server.yml` is what `ntfy serve` reads — the container's settings key for key, back in
the pod era's file, comments and all. Every setting is pinned by `checks.ntfy-invariants` as
ntfy reads it, and the door in front of it is run by `checks.ntfy-door`. Two values are
contracts:

- **`message-size-limit: 128K`** — sized against two measured boundaries (GitLab webhooks
  POST whole payloads and an over-limit 400 feeds the webhook auto-disable; past ~64K the
  CLI subscriber drops silently anyway). The reasoning block travels with the setting.
  Since 2026-10-12 no declared webhook sends more than 15 bytes and the door rule above
  keeps a larger body off every poke topic, so the number is what the three page doors
  have; it stays where it was (Daniel: *"the char limit is that high on purpose"*).
- **attachments OFF** — `attachment-cache-dir: ""`, said rather than left to ntfy's default:
  the first pod never had them, and the container declared the same empty value against its
  module's enabling default.

## Data & backup

State on msa2 NVMe at `/var/lib/ntfy` (`cache.db` — a **rolling 12h buffer** of
recently-published messages — plus `user.db`, which holds ntfy's own anonymous user and no
other), bound into the app at the SAME path, owned by uid **1400**, which the app runs as
(compose's `user:` and `hosts/msa2/services.nix` tmpfiles — the lockstep rule; the first pod
ran as root, and the tmpfiles `Z` line re-owned the live tree at the 2026-08-31 switch).
Kopia-jobbed since 2026-08-18 (03:24 UTC) — not because the buffer is precious, but because
the press's backup window stops every service and needs a unit that captures ntfy then
**restarts it first**, so pages flow for the rest of the run (the press's keep-up list,
`manamesh.stopPods.keepUp` in `hosts/msa2/configuration.nix`, resolves ntfy to its unit in
whichever shape it runs). The nightly slot rides along (seconds, tiny tree).

## Signal

`services_ntfy` on Gatus probes `https://ntfy.manamesh.org/v1/health` through the front
door every 2 min (`[BODY].healthy == true`), alerting via email — the channel that does
not depend on this service. Inside msa2, docker's health check on `ntfy-app` (compose's,
ntfy's own `/v1/health`) turns a hung pager into `ntfy-app-unhealthy` on `hosts_msa2`, and a
container that keeps dying at start into `ntfy-app-restarting` (or the sidecar's or nginx's)
— `hosts/msa2/container-health-check.nix`. That took over from the container's inner-unit
sweep (`ntfy-inner-N-failed`) at the move; a pod that fails to start fails its unit, which
`hosts_msa2` counts.

## Ops, from msa2

```
docker ps --filter name=ntfy-                 # the three containers, the app's health in its status
docker logs --tail 20 ntfy-app                # the pager's own log
docker exec ntfy-nginx nginx -s reload        # what the cert path unit runs
systemctl status manamesh-pod-ntfy            # the pod's unit; ntfy-identity-carry runs before it
```

## The way back

A revert of the move brings the lane-1 container back on its own identity, which stays in
its tree (`/var/lib/nixos-containers/ntfy`), and on the same `/var/lib/ntfy`: the pod changed
neither. Its removal waits for Daniel's go, in the containers' leftovers session
([[docker-lane-migration]] #7).

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab](../gitlab/README.md), [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md), [silverbullet-sync](../silverbullet-sync/README.md)
<!-- graph:end -->
