---
part-of: [obsidianai]
see-also: [obsidianai-squid]
adr: [0095, 0068, 0075, 0063]
---

# app/obsidianai-gateway — the model's door for the agent box, holding the token (no door of its own)

The vault assistant's agent is moving into a small VM per run with no network card and two doors
([ADR-0095](../../docs/adr/0095-obsidianai-agent-box.md) §4). This is the second: **nginx, holding
the Claude subscription token so that no box ever does.** A box's CLI is pointed here
(`ANTHROPIC_BASE_URL`) with a stand-in of its own run; the gateway puts the real token in its place
on the way to the API, for `/v1/messages` and its `count_tokens` alone. Anything else it refuses: no
stand-in or one it does not list — 401; any other path — 403; any method but POST — 403. The rig ran
a Haiku turn through it on a stand-in, and the subscription answered (session 13,
[[obsidianai-egress-open]]). The other door is [`app/obsidianai-squid`](../obsidianai-squid/README.md).

**It holds the Todoist token the same way** (since 2026-10-25, [[obsidianai-gateway-todoist]]): a run
whose profile names Todoist — the daily room's alone — gets a second stand-in, of a list of its own,
which opens the three calls the room's `todoist` command makes and nothing else: list
(`GET /todoist/api/v1/tasks`, its query passed on), create (`POST /todoist/api/v1/tasks`) and close
(`POST /todoist/api/v1/tasks/<id>/close`), each on to `api.todoist.com` with the real token in the
stand-in's place. No Todoist stand-in or one it does not list — 401, a run's model stand-in among
them; any other method — 403; any other Todoist path — 403. A Todoist stand-in never opens the
model's door either (401). The `todoist` command in the box reaches this door through Claude Code's
Bash sandbox's own proxy, which connects to the box's loopback itself
([`app/obsidianai-box`](../obsidianai-box/README.md)).

**The agent's box reaches it** through a relay on msa2 ([`app/obsidianai-box`](../obsidianai-box/README.md),
since 2026-10-23) — every box, a chat room's and a headless lane's. Until session 22 the box's one user
is its own self-test, which never sends anything on to the API, and nor does the doors' check.

## Shape

- **A pod with no sidecar** (`sidecar = false`, `modules/service-pod.nix`): no mesh identity, no
  published port; only msa2's own host reaches it, at `172.30.1.2:8081` on its own bridge — declared
  once, in `hosts/msa2/obsidianai-doors.nix`. The check asks from a pod's side and from the
  obsidianai container's on every look: neither is answered.
- **One seat**, nginx from the flake's nixpkgs (`image.nix`) — the build the rig measured, moved by
  every press — and a CA bundle; **no shell**. uid 2000, a uid of its own (the 100-step convention):
  through `/proc/<pid>/root` a process of the same uid reads what is bound into the seat, so no
  account or process on msa2 may share it — an assertion refuses an account, and the check reads the
  processes. Read-only, no capabilities, IPv4 alone.
- **What it answers** is `config/nginx.conf`, `config/forward.conf` (the model's two paths) and
  `config/todoist.conf` (the Todoist calls). The API's and Todoist's names are resolved through
  docker's resolver as they move, so the gateway starts even before a name can be resolved. What
  goes on to Todoist is the path nginx judged, its `/todoist` prefix taken off by `proxy_pass` — never
  the request as it was sent ([[nginx-path-rules-estate]]'s class).
- **The gate runs the files** (`checks.obsidianai-doors`) against a stand-in API and a stand-in
  Todoist behind TLS of a CA made there: every refusal, each token put in its stand-in's place with
  the stand-in (and `X-Api-Key`) gone, the three Todoist calls with the path Todoist is sent, a path
  with `..` as sent judged and sent normalised, a reload's new lists, and a certificate from a CA it
  does not trust (502). A press that moves nginx into answering otherwise reds its own merge request.

## The tokens (Daniel's D1, 2026-10-23: *"copy"*)

The token is `claude_code_oauth_token`, the same one the assistant's worker keeps for its own
one-turn calls (ADR-0095 §4). Its copy here is in `secrets.yaml` (msa2 and the admin keys) — the
third encrypted copy, beside `app/claude/secrets-container.yaml` and
`app/obsidianai/secrets-container.yaml`, so **a renewal edits all three** (`app/obsidianai/runbook.md`).

The Todoist token is `todoist_token` in the same file: it began as a copy of the container's,
nothing minted or rotated for it (Daniel, 2026-10-25: *"without a new credential"*), and is the only
copy since the cutover took the `todoist` command and its token out of the worker's container
([[obsidianai-box-cutover]]) — **a renewal edits this file alone**.

sops renders the one nginx line that sets each, root's, 0400. The gateway's unit copies both lines at
every start into `/run/obsidianai-gateway/secret/` — `auth.conf` and `todoist-auth.conf`, memory,
0400 to uid 2000 — and the seat binds the folder. **Never an environment variable**: docker keeps a
seat's environment in its own record on msa2's disk, and `docker inspect` prints it. Never a bind of
the path sops manages, which would keep the old value after a rotation: the pod restarts whenever
this folder's `secrets.yaml` changes, and the copies are made again. Where each token is, then — the
check reads every place on every look: sops' two files under `/run/secrets` (root), its copy (uid
2000), nginx's memory. Not in docker's record of either door, not in any of their processes'
environment or command line, not in any other file under the doors' folders, and never in a box.

## Each run's stand-in

A run's stand-in is written by root into `/run/obsidianai-gateway-standins/standins.map` — a line
`"Bearer <stand-in>" <run name>;` — the one way `hosts/msa2/obsidianai-doors/doors_files.py` writes
it: under the folder's lock, a whole new file renamed into place. A run whose profile names Todoist
gets a second, written the same way into `todoist.map` beside it; the log's `box=` names the run by
whichever list holds the stand-in a request carried. A write that changes either list then leaves a
flag beside them, `.reload`. The path unit `obsidianai-gateway-standins.path` starts a reload whenever
the flag is there, and the reload takes the flag before it signals nginx (SIGHUP), so the writer needs
no docker socket and no write goes unread: one that lands while a reload is running leaves the flag
again, and systemd starts another when that one ends. A reload's limit is 60 starts in 60 s, far above
real traffic; if it is ever hit, the reload and its path unit both fail, and no new stand-in is listed
until they are started again:
`systemctl reset-failed obsidianai-gateway-standins.service obsidianai-gateway-standins.path 'obsidianai-box@*'`,
then `systemctl start obsidianai-gateway-standins.path obsidianai-gateway-standins.service`. The check
tells a listed stand-in from an unlisted one without asking the API or Todoist anything: a GET to
`/v1/messages` with a listed stand-in, a DELETE to `/todoist/api/v1/tasks` with a listed Todoist
stand-in, is refused for its method (403); an unlisted one never gets that far (401). The check writes one of its own and drops it on every look; the box's launcher
writes one per run, boots the box while the gateway is reloaded, and lets the box's job begin only once
the stand-in is listed (`hosts/msa2/obsidianai-box/launcher.py`). A writer counts its stand-in listed — or dropped — only after three answers
running: for a moment after a reload, nginx's worker on its way out can still take a connection on
the old list (the gate saw it, 2026-10-23). The list lives in memory: a reboot ends every run anyway.

## On msa2

| What | Where |
|---|---|
| the pod | `manamesh-pod-obsidianai-gateway`, seat `obsidianai-gateway` at `172.30.1.2:8081` |
| each request, one line | `/var/log/obsidianai-gateway/access.log` — time, run, method, path, status, the API's status, sizes, seconds; never a header |
| nginx's own messages | `/var/log/obsidianai-gateway/error.log`; what it says before reading its configuration, `journalctl -u manamesh-pod-obsidianai-gateway` |
| the stand-ins, and their reloads | `/run/obsidianai-gateway-standins/standins.map` and `todoist.map` (2000:2000 0400), `.reload` there only for the moment before a reload takes it; `journalctl -u obsidianai-gateway-standins -b` |
| the tokens' copies | `/run/obsidianai-gateway/secret/auth.conf` and `todoist-auth.conf` — gone when the pod stops, made again at its start |

The logs are kept 30 days (logrotate, daily, then SIGUSR1), in no journal and no backup — there is
nothing else to keep, so there is no Kopia source.

**Its failure signal** is the Gatus row `services_obsidianai-doors` — `obsidianai-doors-check`, every
15 minutes; every row with `journalctl -u obsidianai-doors-check -b`. No docker health check (the
image has nothing to run one with): a crash loop reds `hosts_msa2` as `obsidianai-gateway-restarting`,
and a failed reload or path unit reds it as failed units, alongside the row's `-not-listed` tokens.
No check calls Todoist with the token: a token Todoist stops taking shows as the `todoist` command's
error in the daily room's reply, as it did before the gateway.

## What it does not do

- It reads no request body: a create's fields reach Todoist as the box sent them — a project or a
  label besides the title — and a close may name any of the account's tasks, as the room's command
  could before the gateway. What it holds to is the three calls.
- It cannot tell a run's honest turn from a wasteful one: a box spends the subscription through its
  stand-in while its run lasts, and the worker's usage gate still holds back new runs.

<!-- graph:begin -->
## Estate graph

- Related: [obsidianai-box](../obsidianai-box/README.md), [obsidianai-squid](../obsidianai-squid/README.md)
<!-- graph:end -->
