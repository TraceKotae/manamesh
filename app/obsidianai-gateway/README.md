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
- **What it answers** is `config/nginx.conf` and `config/forward.conf`. The API's name is resolved
  through docker's resolver as it moves, so the gateway starts even before a name can be resolved.
- **The gate runs both files** (`checks.obsidianai-doors`) against a stand-in API behind TLS of a CA
  made there: every refusal, the token put in a stand-in's place with the stand-in and `X-Api-Key`
  gone, a reload's new list, and a certificate from a CA it does not trust (502). A press that moves
  nginx into answering otherwise reds its own merge request.

## The token (Daniel's D1, 2026-10-23: *"copy"*)

The token is `claude_code_oauth_token`, the same one the assistant's worker keeps for its own
one-turn calls (ADR-0095 §4). Its copy here is in `secrets.yaml` (msa2 and the admin keys) — the
third encrypted copy, beside `app/claude/secrets-container.yaml` and
`app/obsidianai/secrets-container.yaml`, so **a renewal edits all three** (`app/obsidianai/runbook.md`).

sops renders the one nginx line that sets it, root's, 0400. The gateway's unit copies that line at
every start into `/run/obsidianai-gateway/secret/auth.conf` — memory, 0400 to uid 2000 — and the seat
binds the folder. **Never an environment variable**: docker keeps a seat's environment in its own
record on msa2's disk, and `docker inspect` prints it. Never a bind of the path sops manages, which
would keep the old value after a rotation: the pod restarts whenever this folder's `secrets.yaml`
changes, and the copy is made again. Where the token is, then — the check reads every place on every
look: sops' two files under `/run/secrets` (root), the copy (uid 2000), nginx's memory. Not in
docker's record of either door, not in any of their processes' environment or command line, not in
any other file under the doors' folders, and never in a box.

## Each run's stand-in

A run's stand-in is written by root into `/run/obsidianai-gateway-standins/standins.map` — a line
`"Bearer <stand-in>" <run name>;` — the one way `hosts/msa2/obsidianai-doors/doors_files.py` writes
it: under the folder's lock, a whole new file renamed into place. The path unit
`obsidianai-gateway-standins.path` sees the change and reloads nginx (SIGHUP), so the writer needs no
docker socket. The check tells a listed stand-in from an unlisted one without asking the API anything:
a GET to `/v1/messages` with a listed stand-in is refused for its method (403), an unlisted one never
gets that far (401). The check writes one of its own and drops it on every look; the box's launcher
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
| the stand-ins, and their reloads | `/run/obsidianai-gateway-standins/standins.map` (2000:2000 0400); `journalctl -u obsidianai-gateway-standins -b` |
| the token's copy | `/run/obsidianai-gateway/secret/auth.conf` — gone when the pod stops, made again at its start |

The logs are kept 30 days (logrotate, daily, then SIGUSR1), in no journal and no backup — there is
nothing else to keep, so there is no Kopia source.

**Its failure signal** is the Gatus row `services_obsidianai-doors` — `obsidianai-doors-check`, every
15 minutes; every row with `journalctl -u obsidianai-doors-check -b`. No docker health check (the
image has nothing to run one with): a crash loop reds `hosts_msa2` as `obsidianai-gateway-restarting`.

## What it does not do

- **Todoist** goes through this door too (ADR-0095 §4, C7) — not yet: its own task,
  [[obsidianai-gateway-todoist]], lands before the daily room moves into a box (Daniel's D2, *"b"*).
- It cannot tell a run's honest turn from a wasteful one: a box spends the subscription through its
  stand-in while its run lasts, and the worker's usage gate still holds back new runs.

<!-- graph:begin -->
## Estate graph

- Related: [obsidianai-box](../obsidianai-box/README.md), [obsidianai-squid](../obsidianai-squid/README.md)
<!-- graph:end -->
