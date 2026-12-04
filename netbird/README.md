# netbird/ — Terraform for the NetBird mesh (ADR-0013)

Groups (`host_*`, `scar_*`, `frd_*`, `acc_*`, `srv_acc_*`, …), per-peer setup
keys, one-way per-protocol policies, posture checks (the `acc_baseline` floor on
human policies), and the `manamesh.org` split-horizon DNS zone — all applied
with the `netbirdio/netbird` provider.

Authored in **Phase 2** (see `../implementation-checklist.md`). The service user and its
first API token were made by hand on the dashboard; renewing the token is the next section.

## The applier

One box applies this root and `dns/`: **forgebee**, the box that hosts the forge, since 2026-11-11
(ADR-0022's amendment; watchpi until then, [[applier-on-forge]]). Every 30 minutes its
`manamesh-reconcile` pulls `deploy`, plans both roots and applies a plan that holds a difference;
`manamesh-drift-plan` plans once a day and only alerts. A run that fails leaves its unit failed
and `hosts_forgebee` red. Operating it — the units, tofu by hand (`manamesh-tofu`,
`manamesh-tofu-dns`), where the states are — is forgebee's README, «The mesh's Terraform»; what
this page keeps is what a change to the mesh needs.

**A policy that cuts a host off can block the fix for itself.** Work reaches the forge over the
mesh, so a change here that takes a box's or a station's reach away can leave nothing able to
push the revert. Host-level breakage still heals itself — quarantine and rollback are local and
need no network — but the mesh does not: review a removed grant for who loses the forge.

- **Stopping it** for a change made by hand — a dashboard edit, a peer renamed through the API —
  is a hold: `sudo manamesh-applier hold <why>` on forgebee, then the change, then
  `sudo manamesh-applier release`. While held, no tick pulls, plans or applies; `hosts_forgebee`
  names a hold left standing six hours. It replaces "stop the timers" in every procedure here.
- **The state is read by field, never by line.** tofu writes it as one line, and it holds every
  setup key in the clear: a `grep`, `head` or `cat` over `terraform.tfstate` prints all of them — a
  grep for three field names did on 2026-11-11, into an agent's transcript, and the one key still
  live had to be replaced. `sudo manamesh-applier facts` prints size, date, tofu's version, serial
  and counts; a key is read with `sudo manamesh-tofu output -raw <name>`, redirected into a file.
- **The states are backed up** every night with the forge's job, as they are (Daniel: *"as is."*):
  root on kopia, msa2 and nas can read their setup keys there, besides root on forgebee. A disk
  that loses them is a restore, forgebee's README, «Restoring the states from kopia» — no longer
  every object imported again by hand (ADR-0022, the amendment on the states' backup).

## The API token

Everything here runs on one token: `secrets/netbird-token.yaml`, on the service user `terraform`,
Admin role (`variables.tf` says why). NetBird gives a token 365 days at most, and nothing warns
before it runs out: that day the applier's reconcile fails and the Gatus rows `netbird-msa2`, `-nas`,
`-kopia` and `-client-updates` go red. `tools/netbird-token.sh list` says when. Peers never read it. Its readers
are on two boxes: on forgebee, the reconcile and the daily drift plan open the file on each run; on
wallbee, Gatus's pod opens it only when it starts (`modules/gatus-pod/secrets.nix` in wallbee's
repo), and its config fetch restarts the pod when the value it opens has changed. The tool does its
work on forgebee since watchpi retired ([[pi-consolidation]] #3).

To renew it, while the old one still works:

1. `tools/netbird-token.sh mint`, from a checkout on a branch. On forgebee the old token makes the
   new one, which is tried and written into the file with forgebee's own key, so the value is only
   ever in that box's memory and in the file.
2. The recipient check (`docs/runbook-sops.md`), commit, land. `merge-watch` does not watch forgebee
   or wallbee.
3. On forgebee, `sudo systemctl start manamesh-reconcile`, which waits for the tick and fails with
   it; `sudo manamesh-applier status` then names a pass recorded after the start — a tick that
   changes nothing writes no line of its own. Then on wallbee `sudo systemctl start gatus-config`:
   it fetches `deploy`, opens the new value and restarts the pod (`gatus-config: a secret
   changed`); the four rows answer at their next round, five minutes at most.
4. `tools/netbird-token.sh list`, twice, more than five minutes apart: the old token's last use
   stands still while the new one's moves. A token still moving means a reader nobody listed, so
   find it before going on.
5. `tools/netbird-token.sh retire <old token's id> <the commit before the landing>`. It deletes
   the old token and reads back that NetBird refuses the old value and accepts the new one. A token
   it once issued gets `404 invalid token: pat: … not found`; a value it never issued gets a 401.

A token that has already expired cannot make its successor. Make the new one on the dashboard
with the owner's login, and put it in the file at a hidden prompt (`docs/runbook-sops.md`).
Stop `cliphist`'s `wl-paste --watch` first: on NixMain what you copy lands on the plain disk, in
`~/.cache/cliphist/db`, and is wiped only at the next login.

## How the provider moves — attended, never by the press ([[tofu-providers-attended]])

The `netbirdio/netbird` provider is the one version class on the estate that the press does
not touch, by decision (ADR-0075 §Amendment 2026-09-02): a provider that models a SUBSET of
a whole-object API clears every field it does not model, and only when it WRITES — the
2026-08-24 incident turned mesh IPv6 off with nothing red (ADR-0002 §Amendment 2026-08-24).
So a bump is a hand MR under the **full-object diff rule**, and the mechanism already refuses
to auto-apply one: the applier's reconcile runs `tofu plan` with no `init`, so a lock that names a
provider the box has not downloaded fails the tick BY NAME until someone runs the init.

1. **Pin + locks on a workstation, no secrets.** Edit `version` in `provider.tf`, delete
   `.terraform.lock.hcl`, then
   `nix shell --inputs-from . nixpkgs#opentofu -c tofu -chdir=netbird providers lock -platform=linux_amd64`
   — the platform of the gate (nixci) and of the applier (forgebee), both amd64 since 2026-11-11;
   the arm64 hashes the lock carried were watchpi's. `tofu providers lock` refuses to move a
   version the lock already pins, hence the delete. Diff the provider's resource docs between the two tags for every resource type
   this root uses (`grep -h -oE '^resource "[a-z_]+"' netbird/*.tf | sort -u`).
2. **Read the plan before it can apply.** On the applier (forgebee), as root, plan from a scratch
   copy of its state with the MR's `provider.tf` + lock — never from the applier's checkout:
   `install -d -m 700 /run/nb-plan && cp -r /var/lib/manamesh/repo/netbird/. /run/nb-plan/`, drop the
   MR files in, then inside `/var/lib/manamesh/repo`:
   `SOPS_AGE_KEY_FILE=/var/lib/manamesh/age.key sops exec-env secrets/netbird-token.yaml 'tofu -chdir=/run/nb-plan init && tofu -chdir=/run/nb-plan plan -detailed-exitcode'`.
   `sops` and `tofu` are on no root PATH there, `sudo -i`'s included — only inside
   `manamesh-tofu`'s wrapper, so take its PATH first (steps 3 and 5 too):
   `export PATH="$(sed -n 's/^export PATH="\(.*\):\$PATH"$/\1/p' "$(readlink -f "$(command -v manamesh-tofu)")"):$PATH"`
   (measured on watchpi 2026-10-24, [[meglaptop-decommission]]; forgebee's wrapper has the same
   line). The copy carries the state, setup-key values included — hence `/run`, which is memory —
   and is deleted once the plan is read.
   A plan that wants to update resources you did not edit is the trap showing itself — stop
   and read every attribute; the expected plan is exactly the writes the MR makes on purpose.
3. **Dump the full objects before** (`/api/groups`, `policies`, `setup-keys`, `routes`,
   `dns/zones` + each zone's records, `posture-checks`, `accounts`, `networks`, `peers`) with
   the same `exec-env`; keys sorted, one file per endpoint. Every endpoint must have returned
   `200` with a count — a `404` is unread, not empty.
4. **Merge, then init before the next tick,** on the applier: `sudo manamesh-tofu init` (pulls
   `deploy`, inits this root); for `dns/`, `sudo manamesh-tofu-dns init`.
   No hand step before it any more: since 2026-09-03 the reconcile fetches and
   `reset --hard`s, so anything `init` writes into the tracked lock files is discarded at the
   next tick instead of making the pull refuse ([[watchpi-applier-pristine-checkout]]; the
   old advice was to `git checkout --` the two files first, after a dirty lock cost 2 min
   36 s of "forge dark?" on 2026-09-02). Step 1 locking the applier's platform is what keeps
   `init` from writing at all — that part still matters. The OpenTofu state and the provider dirs
   live in the same checkout as ignored files and `reset --hard` never touches those; never
   `git clean -x` there.
   Then `sudo systemctl start manamesh-reconcile` and read its journal: the apply must be the
   MR's deliberate writes and nothing else, and a tick that writes nothing prints no line of its
   own.
5. **Dump again and diff, field by field, against the API — never against the provider's
   schema.** Touched objects may differ only in the fields the MR changed; every other object
   is byte-identical. A field already at its zero value taught you nothing; say which fields
   were non-zero. The proof is one deliberate write per resource type whose object has nested
   parts (a policy's rules, the posture check's checks) — a no-op plan proves nothing about
   the next enforcement. Record the diff in the task Log.

## A reconcile that fails at the plan wrote nothing

The applier's reconcile plans on every tick, and a plan reads every object in the account — about
150 API calls. When NetBird's hosted API answers some of them `504` the plan fails by name
(`error code 504, error unmarshalling body`, on resources the change never touched), nothing is written,
the unit stays `failed` and the applier's host row — `hosts_forgebee`, `hosts_watchpi` until 2026-11-11 —
reds `1-failed-units` until a later run succeeds — measured 2026-09-17 at the imagegen name's landing:
one tick lost, red for one report. The next tick retries by itself; to end the red sooner, check that
the API answers again (a full dump, step 3 above, all `200`) and start it by hand on the applier —
`sudo systemctl start manamesh-reconcile` — then read its journal exactly as for any other landing:
the plan and the apply of what it still had to write, or no line of its own when nothing was left.
A plan that fails on the resources the MR DID touch is a different matter:
that is the change, not the weather.

## Verifying a grant landed ([[dnd-table-seats]])

A peer's `acc_*` membership is what the API answers, so verify from it — dump `/api/peers`
**before** the apply, dump it again after, and diff every peer's group set, not just the one
you meant to change. One changed line out of N is the evidence that the write was the write
you intended; a provider that models a subset of a whole-object API clears what it does not
model, and only when it WRITES (ADR-0002 §Amendment 2026-08-24), so the peers you did *not*
touch are the interesting half of the diff.

Membership is not reach, though. Probe the granted name from a peer that already holds the
same capability (`curl -o /dev/null -w '%{http_code} %{ssl_verify_result}'`) — that proves
the destination is up and the door opens, which membership alone never does. **Do not reach
for `accessible_peers_count`**: it reads `0` for every peer on `/api/peers`, including ones
that demonstrably reach services, so the list endpoint does not populate it at all. It is
unread, never "this peer can reach nothing".

Nor is the API the client. A grant reaches a peer only when NetBird's management pushes it a
new network map, and while that service is in trouble the API is right and the peer is not:
on 2026-10-21 megbook's grant stood in `/api/peers` and in `/api/peers/<id>/accessible-peers`
at once, yet its client held an empty map (`Peers count: 0/0`) for 28 minutes, a reconnect
did not hurry it, and `connected`/`last_seen` read stale for every peer, watchpi and nixmain
included ([[megbook-install]]). So before suspecting the change, read the client
(`netbird status -d`; nixmain's own `Management:` line said `Disconnected … upstream connect
error`) and NetBird's status (`https://status.netbird.io/api/v2/summary.json`, which named a
*Management Service* incident).

**Without the API** — a dump needs the token: a YubiKey touch on a station, or root on the
applier — the applier's own record answers most of it ([[nixsurfer-station-parity]]). On forgebee,
before the merge, `sudo manamesh-tofu plan -concise -detailed-exitcode`: exit 0, `No changes`, says
the mesh matches the repo on every field the provider models — the before-state. After it,
`sudo systemctl start manamesh-reconcile`, then read that run in the unit's journal: the plan
names every object it will write and every element it adds or removes, the apply ends
`Resources: N added, M changed, K destroyed`, the root ends `reconcile: netbird — applied at <sha>`,
and `/var/lib/manamesh/state/tofu-applied` holds that sha in full. The plan by hand again, exit 0,
is the after-state. A tick that finds nothing to change writes no line of its own
([[reduce-log-noise]]), so "no changes" is read from the plan's exit, never from a line that is not
there. What this cannot see is a field the provider does not model on the objects it wrote; that is
what the dumps are for.

The daily `manamesh-drift-plan` on the applier is the standing drift signal. It sees only what the
half-hourly reconcile has not already put back when it runs at 05:00, and nothing Terraform does not
manage; [[mesh-drift-gatus]], the work that would show the rest, waits for the new monitoring stack
(ADR-0103).

## Who changed what: NetBird's activity log ([[mesh-drift-gatus]])

NetBird keeps a record of every change to the account: what changed, who changed it and when. The
applier's token reads it — on forgebee as root, as for the dumps above — at `GET /api/events/audit`,
which returns the account's whole history as one list, with no filter and no paging (1,407 events,
the oldest from 2026-06-06, read 2026-11-26). Filter it with `jq` on the box and print counts or the
fields you need, never the list: its entries carry people's names and email addresses.

- `activity_code` says what changed — `policy.update`, `group.add`, `account.setting.…` — and
  `initiator_id` who. Every change made with this token is logged as the service user `terraform`,
  whether the reconcile made it or a hand on forgebee did: a retired box's peer deleted, the token's
  own rotation. A change on the dashboard shows the person who made it; a peer joining with a setup
  key and NetBird's billing show no user at all.
- The hosted service logs codes its public source does not list (`billing.*`,
  `notification.channel.*`), so a reader keyed on that list takes an unknown code as one to look at.

## The posture floor ([[ipad-zero-peers]])

`acc_baseline` (`posture-checks.tf`) admits a human peer to its `acc_*` policies only on a
non-EOL OS. NetBird evaluates it on its own servers and fails a check it cannot evaluate
closed, logged nowhere we can read: the peer stays `connected`, its groups stand, and it
receives no peers at all — its app reads 0 peers. So the sign of a refusal is a connected
human peer whose `/api/peers/<id>/accessible-peers` is empty while a group-mate's is not;
then read its `os` and `kernel_version` on `/api/peers` against the floor. Until 2026-11-03
the floor also checked the client version, and NetBird's iOS app 0.4.1 reports
`ci-cb7ca8ef` there (netbirdio/ios-client#238): Robin's iPad held every grant and reached
nothing for five weeks (ADR-0002's amendment of that date).

Clients stay current by updating instead. The account's Settings » Clients holds
auto-update `latest` with **Force**, set by hand on the dashboard — account settings stay
out of tofu (ADR-0002, 2026-08-24) — and Gatus's `netbird-client-updates` row reds when
either drifts. NetBird's updater reaches Windows and macOS PKG installs only; it checks
every 30 minutes and restarts the client to install. Phones update from their stores, the
estate's boxes by the press.

## The routed networks ([[probepi-printing]], [[lan-power-plugs]], [[plugs-on-wallbee]])

`networks.tf` holds the estate's two NetBird *Networks*: probepi routes each printer's address
on 31, and wallbee each power plug's on 36 (a *resource*) — buildpi until 2026-11-12 — and a
policy whose destination is that resource's `res_*` group opens its ports (ADR-0013's and
ADR-0093's amendments of 2026-10-17; ADR-0004 #8 and #9). A seat receives a resource's route only
through such a policy, and each network has one router: a dark router takes its network's pages
with it. A third, `hue`, routed the Hue bridge on 31 through probepi from 2026-11-21 until the
bridge moved alone onto network 23, which reaches nothing local (ADR-0093 #10 and #11,
[[hue-internet-only]]).

- **A `res_*` group is never edited in place.** NetBird puts a resource into its group when
  the resource is created, and the provider reads it back into the group's `resources`; its
  group update sends what it read in a shape its own request cannot carry (provider 0.0.10,
  `group_resource.go`: the update decodes each element as an object, the schema holds
  strings — read in the source, not fired). The resource's `groups` is the only writer, and a
  group that must change is replaced.
- **Membership is not reach here either.** On a member seat the routes stand on `wt0`
  (`ip route show table all | grep -E '192\.168\.3[16]\.'`); on the router, `netbird-rt-fwd`
  in NetBird's own nftables table holds the accepts (probepi's runbook, "The printers'
  routes"; wallbee's README, "The plugs' route and the look at the gear").

## Relays: how a client gets the one it uses ([[mesh-home-relay-far-away]])

Two peers that cannot reach each other directly talk through one of NetBird's relay servers, and
on this estate that is every container's path but the one to its own host and the CI street's
(ADR-0068, its #3), and every path of the watch-tower (ADR-0076's amendment of 2026-11-12). Each
client is handed a relay when it connects and keeps it until it connects again, and which server it
gets depends on the DNS resolver it asks, not on the client. Read 2026-11-15 and 2026-11-29, clients
0.71.4, 0.76.1 and 0.82.0; upstream's 0.84.0 picks the same way.

- **What hands a client its relay.** NetBird's servers give every client one URL,
  `rels://relay.netbird.io:443`, and Route 53 answers that name by where the asking resolver seems
  to be: the client's subnet when the resolver sends one (Google's 8.8.8.8 and Quad9's 9.9.9.11
  do), the resolver's own address when it does not (Cloudflare's 1.1.1.1 and Quad9's 9.9.9.9) —
  and some of those addresses map to Chicago or Madrid. Asked from the house's own address it
  answers Frankfurt. An answer lives 60 s, so clients that connect together through one resolver
  land on one server. Plain Quad9 answers Madrid every time, and systemd-resolved, after any
  failure, walks its list and stays on whichever server answers — so draws cluster: after a blip on
  2026-11-28, msa2 drew Madrid for a while.
- **Which resolver a client asks.** A host's own client asks the host's resolver. On msa2, nas,
  kopia, nixci, wallbee, forgebee and probepi that is resolved, which asks the box's own unbound for every
  name but the mesh's, and for NetBird's own names Google or Quad9's 9.9.9.11 when unbound does not
  answer or refuses — a refusal moves them as silence does, measured on probepi with its clock five
  days behind (2026-12-04) — both pass the house's /24 on (ADR-0105; estate-lib's `own-resolver.nix`, with this
  repo's addresses in `modules/own-resolver.nix` and each box repo's in its `configuration.nix`).
  A pod asks the same, on msa2, wallbee and forgebee, and so does each of nixci's gate jobs, from a
  docker network the runner makes for it: Docker asks the servers in the host's own `resolv.conf`
  from the host's side (Docker 29.9.3; a sidecar's `/etc/resolv.conf.original.netbird` names
  `host(127.0.0.53)`, and so does a job's `/etc/resolv.conf`). On Docker's default bridge a container
  has no such road — Docker drops a loopback server there and hands it Google's pair — which is why
  nixci's jobs kept a pin to `1.1.1.1` and `9.9.9.9` in Docker's settings until 2026-12-04
  ([[nixci-gate-jobs-own-resolver]]). A lane-1
  container asks a resolved of its own, which asks an unbound of the container's own — the same
  module, run inside it, its lookups leaving through msa2's NAT from the house's address
  (ADR-0105's amendment of 2026-11-30); msa2 refuses a container with a NetBird client and none.
  The names a box's timesyncd asks for are the only ones unbound looks up without checking their
  signatures: unbound holds every signature's dates against the box's clock, so a box whose clock
  is wrong at its start — probepi, which has no clock chip, after a long power cut — could otherwise
  never look up its time servers and set it (ADR-0105's amendment of 2026-12-04).
- **How long it lasts.** Until the client starts again; until `netbird down` and `netbird up`,
  which draw again without restarting its container; or until its connection to the relay drops,
  when it looks the name up afresh and logs no new pick (`shared/relay/client/guard.go`).
- **Which relay a pair uses.** Both ends use the relay of the peer whose WireGuard key sorts
  higher (`client/internal/peer/worker_relay.go`), so a path stays near only if both peers hold a
  near relay.
- **What a far relay costs.** Two peers in the house cross the relay twice a round trip: from msa2,
  about 22 ms through Frankfurt, 82 through Madrid and 214 through Chicago (2026-11-29).
- **Reading it.** `netbird status -d` — in a sidecar `docker exec <sidecar> netbird status -d`, in a
  lane-1 container `nixos-container run <container> -- netbird-<client> status -d` (the client is
  named for the service, so claudeusage's is `netbird-claude-usage`), on a host
  `netbird-mesh status -d`. The first `rels://` line under
  `Relays:` is the client's own relay and each peer's `Relay server address` the one its path uses;
  the server's name says its city (`streamline-de-fra1-3` is Frankfurt). The client's log has one
  `chosen home Relay server` line for each pick, which names the server in 0.80.0 and later
  (0.76.1 and 0.71.4 log only the URL). `netbird status --json` lists the same relays under
  `relays.details`, the client's own the first `rels://` entry.
- **Watched.** The Gatus row `mesh_relays` turns red when a box's own lookup answers no public
  name, or when a NetBird client there holds a relay outside Frankfurt, the one city allowed
  (Daniel, 2026-11-30) — by box, client and zone, read every five minutes
  (`hosts/msa2/mesh-relay-reporter.nix`). It reads msa2's own agent, its pods' sidecars and each
  lane-1 container that runs a resolver of its own — that container's lookup too, asked from
  inside it — and nas, kopia, nixci, wallbee, forgebee and probepi, from what each asks of itself
  every five minutes and writes where msa2 reads its facts (estate-lib's `mesh-relay-facts.nix`,
  which on a box that runs docker reads its pods' sidecars too: Gatus's on wallbee, the forge's on
  forgebee; probepi's beside its pihealth facts on wt0:8733). **What it cannot
  see** is where a container's lookups go: it reads the box's own lookup and each sidecar's relay,
  and a container on Docker's default bridge, where Docker falls back to Google's pair, would stay
  green — a pod's sidecar there would still draw Frankfurt, since Google passes the house's /24 on,
  and a gate job draws no relay at all. A pin put back in
  Docker's settings cannot merge: estate-lib's `own-resolver.nix` refuses Docker's own servers on a
  box that runs it (Daniel, 2026-12-01: *"3. b + a"*; [[nixci-gate-jobs-own-resolver]]). Read a
  container's road by hand: a sidecar's `/etc/resolv.conf.original.netbird`, or a running gate
  job's `/etc/resolv.conf`, names `host(127.0.0.53)`, and the probe name `probe.resolver.home.arpa`,
  which only the box's unbound holds, answers inside it.

## What answers on a client's port ([[container-p2p-same-box]])

Read and measured on msa2 on 2026-11-29 (client 0.82.0, kernel 7.3.1), in all 29 workload
namespaces and on the host:

- **Kernel WireGuard holds udp/51820**, and NetBird a raw socket to which a kernel filter passes
  STUN packets for that port alone (`sharedsock/stun_filter_linux.go`). A stranger gets nothing:
  junk, a STUN request without credentials or with wrong ones, and a handshake from an unknown key
  went unanswered, while a public STUN server and a peer that knew the key answered the same probes.
- **A client's policy holds inside every tunnel, direct or relayed.** Its rules key on `wt0` and on
  the address inside the tunnel, never on the path: a port the grant lacks was dropped on a direct
  tunnel between two containers, on a direct one to msa2 and on a relayed one. A pod filters nothing
  on its docker side; msa2's fence is the boundary there (ADR-0068).
- **A container can forge only addresses of its own docker network.** msa2's strict reverse-path
  check (ADR-0068 #13) drops any other source, routed or bridged. That is what keeps NetBird's trust
  in a STUN server's mapped-address answer, which it takes on the source address alone
  (`client/iface/udpmux/universal.go:186-196`), from being abused from a container.
