---
part-of: [obsidianai]
see-also: [obsidianai-gateway]
adr: [0095, 0068, 0075, 0063]
---

# app/obsidianai-squid — the agent box's one way to the web (no door of its own)

The vault assistant's agent is moving into a small VM per run that has no network card and two
doors ([ADR-0095](../../docs/adr/0095-obsidianai-agent-box.md) §4). This is the first: **squid,
the box's way to the public web.** It lets a run fetch from the public internet — WebFetch and the
sandboxed Bash alike, the four chat rooms only — and refuses, before it connects, everything that is
the estate or the house: every address that is not globally routable (loopback, RFC 1918, the mesh's
`100.64.0.0/10`, link-local, docker's networks, msa2 itself, IPv6's own non-global ranges), and the
router's own internet-side addresses, which are global and would pass. Every request is logged under
its run's name, which is where a reply's `🌐 Fetched:` lines will come from (session 22). The other
door, the model's, is [`app/obsidianai-gateway`](../obsidianai-gateway/README.md).

**The agent's box reaches it** through a relay on msa2 ([`app/obsidianai-box`](../obsidianai-box/README.md),
since 2026-10-23) — a chat room's box only; a headless lane's has no relay here. Until session 22 the
box's one user is its own self-test, and the doors' check asks it every 15 minutes.

## Shape

- **A pod with no sidecar** — the first, with the gateway (`sidecar = false`,
  `modules/service-pod.nix`): no mesh identity, no published port. Only msa2's own host reaches it,
  over its own bridge at a declared address (`hosts/msa2/obsidianai-doors.nix`, the one place the
  doors' addresses are written). Another pod, a lane-1 container, the LAN and the mesh have no path
  to it — the check asks from a pod's side and from the obsidianai container's on every look.
- **One seat**, squid 7.x from the flake's nixpkgs (`image.nix`; every press moves it), as uid
  1900 — a uid of its own, the 100-step convention — read-only, no capabilities, IPv4 alone.
- **What it refuses** is `config/squid.conf`, carried over from the rig, which asked it from inside
  the VM on msa2: 0 holes in 49 targets, twice ([[obsidianai-egress-open]]). It reads no TLS: a
  tunnel is logged as its host alone. msa2's container fences (`hosts/msa2/container-egress.nix`)
  stand behind it.
- **The gate runs this file** (`checks.obsidianai-doors`): the same squid build, the pod's own
  configuration with its paths rewritten, every refusal fired against literal addresses and a hosts
  file of its own. A squid that reads a line differently reds the press's merge request — the rig
  met one: `::ffff:0:0/96` read as every IPv4 address there is.

## The router's own addresses

squid would pass the house's internet-side addresses — they are global — and until now only the
router's own rule against TCP to itself stood behind (the rig, 2026-10-22). Daniel: *"ideally we
dont rely on the routers rule"*, and the address comes *"from the router, not 3rd party."* So
`obsidianai-squid-router` on msa2 reads them from the router's own SNMP every five minutes, with
the gear watch's code and credential (`hosts/msa2/lan-gear-doors/lan_gear_doors.py`, imported), and
writes them to the list squid's `routerwan` line reads; a changed list is followed by a SIGHUP.
Daniel's D3 (2026-10-23, *"as recommended"*):

- **squid does not start without a list** — its unit refuses, by name. When the reader writes the
  first list there has ever been and squid's pod failed for the want of one, it starts the pod.
- **A failed read keeps the last list**, and the doors' row goes red once it is 15 minutes old.
- The list is IPv4: the router's table is, and squid has no IPv6 to reach a v6 address with.
- **An address is written nowhere but the list** — no journal line, no state file, no Gatus text
  names one. Interfaces name them (`pe-wan1_poe`, `inf.7` on 2026-10-23).
- The router's rule stays as the second layer.
- **To fire the refusal by hand** (done 2026-10-23): stop the pod, move the list aside, start the pod
  with `systemctl start --job-mode=ignore-dependencies manamesh-pod-obsidianai-squid` — it refuses, by
  name — then `systemctl start obsidianai-squid-router`, which writes the list and starts the pod. A
  plain start pulls the reader in first, which writes the list again; and a runtime mask does not hold
  a NixOS unit back — its file in `/etc` outranks one in `/run`.

## Each run's name

squid asks every client for a name and password (407 otherwise). A run's are written by root into
`/run/obsidianai-squid/logins/logins.htpasswd` — `name:apr1-hash` — and squid's helper reads the file
again when it changes, so a run is added while squid runs. Every writer takes the folder's lock and
renames a whole new file into place (`hosts/msa2/obsidianai-doors/doors_files.py`, the one way it is
written). "Changes" is the whole second of the file's mtime: a name written in the second of the
helper's last read stayed unseen, refused 407, until a later write — so every write moves the mtime
a second past the old file's. A name dropped stays good for up to a minute (`credentialsttl`). The check writes one of
its own (`doors-check`) and drops it on every look; the box's launcher writes one per run and drops it
when the run ends (`hosts/msa2/obsidianai-box/launcher.py`).

## On msa2

| What | Where |
|---|---|
| the pod | `manamesh-pod-obsidianai-squid`, seat `obsidianai-squid` at `172.30.0.2:3128` |
| each request, one line | `/var/log/obsidianai-squid/access.log` — time, run, client, method, URL, status, squid's verdict, the address it went to (`-:-` = never connected), sizes |
| squid's own messages | `/var/log/obsidianai-squid/cache.log`; what it says before reading its configuration, `journalctl -u manamesh-pod-obsidianai-squid` |
| the router's list | `/var/lib/obsidianai-squid/router/wan.acl` (root:1900 0640); the last read, `/var/lib/obsidianai-squid-router/state.json`; `journalctl -u obsidianai-squid-router -b` |
| the runs' names | `/run/obsidianai-squid/logins/logins.htpasswd` (root:1900 0640, in memory) |

The logs are kept 30 days (logrotate, daily, then SIGUSR1) and are in no journal and no backup —
the pod holds nothing else, so there is no Kopia source. A fetched URL can carry what the agent read:
the log is root's and squid's alone, and `strip_query_terms` (squid's default) keeps query strings
out of it.

**Its failure signal** is the Gatus row `services_obsidianai-doors`: `obsidianai-doors-check` asks
both doors every 15 minutes what they let through (`hosts/msa2/obsidianai-doors/doors_check.py` names
every row and what it cannot see). Read every row with `journalctl -u obsidianai-doors-check -b`. No
docker health check: a crash loop reds `hosts_msa2` as `obsidianai-squid-restarting`.

## What an open way out cannot keep in

Whatever a run reads can leave by the public web — squid's log says so afterwards, it does not stop
it ([[obsidianai-egress-open]]'s written answer). squid keeps the estate and the house out of a
run's reach; the box keeps the run's secrets out of squid's, because it holds none (ADR-0095 §2).

<!-- graph:begin -->
## Estate graph

- Related: [obsidianai-box](../obsidianai-box/README.md), [obsidianai-gateway](../obsidianai-gateway/README.md)
<!-- graph:end -->
