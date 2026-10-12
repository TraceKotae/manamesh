# app/ntfy — self-hosted push notifications, the estate's pager (ADR-0033, Phase 9)

The estate's **push channel** for alerts. [Gatus](../../control/watchpi/) on the Pi POSTs
alerts to a topic here; Daniel's devices subscribe with the ntfy app; a dozen estate
machines publish pokes and subscribe to them (deploy-poke, the press, CI). Email (Mailgun,
sent by the Pi) is the independent companion channel that survives msa2 being down — ntfy
is the nicer push for the common case (ADR-0033).

Since 2026-08-31 a **lane-1 nspawn container** (`container.nix`, ADR-0080,
[[service-shape-migrate-ntfy]]; a docker pod — sidecar + ntfy + nginx — before that): ntfy
(`services.ntfy-sh`), nginx, the NetBird client and resolved as four ordinary systemd units
in one netns; no image, no sidecar, no digest. Only nginx is inbound on `wt0:443`; ntfy
binds `127.0.0.1:2586`, loopback only.

## Version — parity via the unstable input

`pkgs.ntfy-sh` comes **from `nixpkgs-unstable`** (`fromUnstable` in flake.nix — the
netbird/claude-code pattern, ADR-0019): the frozen 26.05 release carries 2.26.0 while the
pod ran v2.27.0, and a stable-sourced cutover would have been a minor *downgrade* of the
pager against DBs the newer version wrote. From unstable the container landed at **exact
parity (2.27.0)** and the server now moves at lockfile cadence with the press — as does the
`ntfy` subscribe CLI on msa2/nas/kopia (deploy-poke, pibuilder-fetch, ci-stats): matched
client and server, always. `checks.ntfy-invariants` floors the version at 2.27.0, so losing
the overlay line reds the gate instead of silently downgrading.

The inner nginx is nixpkgs' **stable branch** (1.30.x) where the pod's `nginx:alpine` tag
was mainline (1.31.x) — a branch change at the cutover, not a regression; every lane-1
member makes the same move.

## The mesh identity is load-bearing

The container carries the **same peer `ntfy` and mesh IP `100.94.40.26`** the pod held
(identity seeded once from the pod's `nb-state` volume at the migration). That is the
design, not a nicety: the IP is hard-pinned in five files (`hosts/nas/configuration.nix`,
`hosts/kopia/configuration.nix`, `hosts/nas/pi-watchdog.nix`, `app/kestra/compose.yaml`,
`app/obsidianai/container.nix` — the task file's table), and every DNS-name consumer keys
on the peer. If the identity is ever lost, recovery is a fresh enrolment: mint a one-off
setup key (`netbird/setup-keys.tf`, then taint it), place a `config.json`-less container
in enrolment via `NB_SETUP_KEY` — and **update all five pinned sites in the same MR** if
the IP comes back different, or the estate loses alerting from the boxes that need it most.

## Access — the mesh is the only gate

There is **no app-level auth** (`auth-default-access: read-write` — the whisper /
static-site precedent, ADR-0004/0013; the invariants check pins it). Three grants, all
`scar_ntfy:443` (`netbird/policies.tf`):

- `acc_ntfy` — Daniel's devices only (the two admin stations `nixmain` and `nixsurfer`,
  and `daniel-pixel6`): his ops channel, never friend-facing. With no login, each of
  them can publish any topic. The empty `user.db` keeps per-topic auth a purely additive
  tightening if that ever changes.
- `srv_acc_monitor` — the Pi: Gatus's `/v1/health` probe and its alert publishes.
- `srv_acc_ntfy` — machine publishers *and* subscribers (one rule covers both — subscribe
  is an outbound GET to the same `:443`): kestra's games reaper, nas's pi-watchdog
  reverse dead-man, the forge's deploy webhook, and msa2/nas/kopia's deploy-poke
  subscriptions.

## Subscribing (Daniel, Android) — LIVE since 2026-06-18, re-set-up 2026-09-01

ntfy Android app → add server `https://ntfy.manamesh.org` (over the mesh; the **name**,
not the IP — the wildcard cert is for the name) → subscribe to **`manamesh-alerts`**
(Gatus down/resolved + the games reaper's stop announcements) and, since 2026-09-01,
**`manamesh-update`** (the press's run verdicts). **No login** (mesh-gated). Every other
topic (`manamesh-deploy`, `manamesh-builders`, `manamesh-ci-poke`, `manamesh-pibuilder`,
`obsidianai-scan`, `silverbullet-sync`, `<pi>-deploy`) is machine-to-machine — not for the phone. **A poke's
message says nothing of what fired it**: every webhook that publishes one is declared with a fixed body,
`{"poke":"push"}` or `{"poke":"ci"}` (`hosts/msa2/gitlab-users.nix` for msa2's GitLab, forgepi's
`modules/forge-users.nix` for the forge; [[poke-hooks-publish-payload]], 2026-10-12), and a hand poke is
whatever `curl -d` sent. Until then a hook sent GitLab's whole event — commit texts, file names, authors'
addresses — and with no login every peer that reaches this server could read it for the twelve hours a
message is kept. Read a topic as any peer can, sizes only:
`curl -s 'https://ntfy.manamesh.org/<topic>/json?poll=1&since=12h' | jq -r 'select(.event=="message") | .message | length'`.
A hook made by hand in GitLab's UI still sends the whole event, and nothing turns red for it yet
([[poke-topics-fixed-body-row]]). Instant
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

## Config that must not drift

The retired `config/server.yml` lives on as `services.ntfy-sh.settings` in
`container.nix`, comments and all. Two values are contracts, pinned by
`checks.ntfy-invariants` and proven live by `vmTests.…ntfy-state-ownership`:

- **`message-size-limit: 128K`** — sized against two measured boundaries (GitLab webhooks
  POST whole payloads and an over-limit 400 feeds the webhook auto-disable; past ~64K the
  CLI subscriber drops silently anyway). The reasoning block travels with the setting.
- **attachments OFF** — the pod never set a cache dir; the nixpkgs module *would* default
  one in (which enables the feature), so the container overrides it to the empty string.

## Data & backup

State on msa2 NVMe at `/var/lib/ntfy` (`cache.db` — a **rolling 12h buffer** of
recently-published messages — plus the empty `user.db`), bind-mounted at the SAME path,
owner uid **1400** on both sides (pinned in `container.nix` and `hosts/msa2/services.nix`
tmpfiles — the lockstep rule; the pod ran as root, and the tmpfiles `Z` line re-owned the
live tree at the cutover switch). Kopia-jobbed since 2026-08-18 (03:24 UTC) — not because
the buffer is precious, but because the press's backup window stops every service and
needs a unit that captures ntfy then **restarts it first**, so pages flow for the rest of
the run (`update-press.py` point 5.3; the press's keep-up list names ntfy in either
dialect). The nightly slot rides along (seconds, tiny tree).

## Signal

`services_ntfy` on Gatus probes `https://ntfy.manamesh.org/v1/health` through the front
door every 2 min (`[BODY].healthy == true`), alerting via email — the channel that does
not depend on this service. The lane-1 inner-unit sweep adds what the pod never had: a
failed inner `ntfy-sh`, `nginx` or `netbird-ntfy` reds `hosts_msa2` as
`ntfy-inner-N-failed`.

## Ops, from msa2

```
systemctl -M ntfy list-units --state=failed   # what hosts_msa2's sweep reads
journalctl -M ntfy -u ntfy-sh -n 20           # the pager's own log
systemctl -M ntfy reload nginx                # what the cert path unit runs
```

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab](../gitlab/README.md), [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md), [silverbullet-sync](../silverbullet-sync/README.md)
<!-- graph:end -->
