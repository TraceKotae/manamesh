# app/claude — Claude-as-a-service

The estate's one door to Claude (Phase 8 item 2 / P0,
`docs/plan-phase8-recording-pipeline.md`): a thin FastAPI queue around the official
`claude` CLI. Every pipeline stage that needs an LLM (session notes, wikilinker,
dm-analysis — and anything later) consumes THIS service; none of them ever holds a
credential.

**Since 2026-08-30 it is a lane-1 system container** (`container.nix`, ADR-0080,
[[service-shape-migrate-claude]]): no image, no sidecar container, no registry, no CI
lane, no npm pin — the CLI is nixpkgs-unstable's `claude-code` via the ADR-0019 overlay and
moves on every press; the Python env is nixpkgs' at the flake pin (`app.nix`, one
definition shared with the gate's `claude-tests` check).

## The contract

| | |
|---|---|
| `POST /v1/generate` | `{prompt, model?, effort?, timeout?}` → long-poll → `{text, model, duration_s, session_id, usage}`. `model` accepts `opus`/`sonnet` aliases or canonical ids. |
| `GET /health` | `{status, busy, queue_depth, window, selftest}` — answers during a running generation. `selftest` carries `{status, checked_at, age_s, …}`; see the selftest table below. |
| `GET /v1/models` | the allowlist with permitted efforts. |
| Reach | `http://claude:8200` from any CI job — the name resolves to the **runner's forwarder** on `manamesh-ci` (`app/gitlab-runner/config/ci-forward.conf`), which carries the request here **over the mesh** under `srv_acc_claude → scar_claude:8200` ([[ci-reach-via-runner]]). Gatus probes `:8200` via `srv_acc_monitor_claude_tcp`. Those two grants are the whole access list: `:8200` is open on `wt0` only, the container joins no docker street and has no local door (ADR-0068 #2). ⚠ The mesh IP is held by value in the forwarder's config and in `control/watchpi/gatus/config.yaml` — re-pin both if the peer re-enrols. |

**Errors:** `400` policy violation (below floor / unknown model / empty
prompt), `499` client gone while queued, `502` CLI failure, `503` usage window
exhausted (message carries the CLI's reset time), `504` per-request timeout.

## The model floor (Daniel, ratified)

Never below **claude-sonnet-4-6 at effort `high`** — enforced HERE, server-side:

- `claude-opus-4-8`: any effort (default consumer: notes + dm-analysis at `max`)
- `claude-sonnet-4-6`: `high` | `max` only (default consumer: wikilinker at `high`)
- anything else → 400.

The model is pinned per call via `--model` (env pinning proved unreliable in
the bee1 era); the response's `model` field is read back from the CLI's JSON
metadata (`modelUsage`), so a caller can ASSERT what actually ran. The
**selftest** does one tiny opus-4-8 round-trip and `/health.selftest` carries
the verdict — Gatus and the permanent manual `claude:gate` CI job
(`ci/diagnostics.yml`) read it.

It runs at startup **and every `CLAUDE_SELFTEST_INTERVAL` (default 24h)**. It
used to be startup-only, which was a false green: the verdict was a fossil from
the last start, so a token that died mid-life would leave `/health` cheerily
reporting `pass` for weeks. `selftest.checked_at` + the derived `age_s` let a
probe reject a *stale* verdict, so a wedged selftest task can't recreate that.

`selftest.status`:

| | |
|---|---|
| `pass` | the CLI ran and the pinned model answered |
| `limited` | usage window exhausted (`ClaudeError` 503). **Not a failure** — you cannot be told you hit a limit without authenticating first, so this *proves the credential is alive*. Kept distinct so monitoring never pages "Claude is down" for a burned 5h window. |
| `fail` | anything else: dead token, CLI drift, wrong model, timeout |
| `pending` / `off` | not yet run / `CLAUDE_SELFTEST=false` |

## Queue = usage gate

whisper's concurrency model verbatim: ONE generation at a time, FIFO
(`asyncio.Lock` + single-thread executor; `--workers 1` is load-bearing, and the
`claude-invariants` gate check pins it). The old pipeline's `usage_gate.py` runs
server-side now (`app/usage.py`): the queue head holds before dispatch while the
subscription's 5h window sits at ≥ 80% utilization, so consumers just see a longer
long-poll — exactly whisper's busy semantics. FAIL-OPEN: if the (undocumented) usage
endpoint rejects the setup-token or breaks, or the plan has no 5h limit to report
(`app/claude-usage/README.md`), work proceeds and a truly shut window
surfaces as the CLI's own limit error, forwarded as 503 **with the reset time**.

> **Probed 2026-06-12 (P0.0):** the endpoint answers **403
> `permission_error: OAuth token does not meet scope requirement
> user:profile`** for a `claude setup-token` credential — so with this token
> class the gate is permanently fail-open and the CLI-error path above IS the
> usage handling. The gate code stays: it costs one log line, and if the
> token's scopes ever grow it self-activates.

## The credential boundary

`CLAUDE_CODE_OAUTH_TOKEN` (1-year `claude setup-token`) reaches the container by
**sops inside the container** (`secrets-container.yaml`, decrypted with the container's
own age identity — the vaultwarden shape; `container.nix` has the why): the plaintext
never exists on msa2, and a re-encrypted token restarts `claude-api` by itself
(`restartUnits`). The SAME token is obsidianai's too, in ITS container envelope
(`app/obsidianai/secrets-container.yaml`, since 2026-08-30) — one token, two container
encryptions; the host-side copy (`app/claude/secrets.yaml`) retired with obsidianai's pod.
It is never a GitLab CI variable, never in git, never in the Nix store. Renewal (~2027-06):
mint a fresh token (`claude setup-token`), re-encrypt BOTH containers' files
(`docs/runbook-sops.md`), deploy.

## Operations

- **Versions**: the CLI is `pkgs.claude-code` (unstable overlay) and the Python env is
  nixpkgs' — both move on every press. The CLI's print-mode flags are the API contract
  (`_build_cmd` in `app/main.py`); the selftest and `claude:gate` catch drift on every
  start and on demand. Drift check by hand: `machinectl shell claude@claude` then
  `claude --version`.
- **No telemetry** (since 2026-12-04, [[claude-code-telemetry]]): the CLI reports nothing to
  Datadog — `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` in the container's managed settings
  (`/etc/claude-code/managed-settings.json`, `modules/claude-code-settings.nix`), which a hand run
  takes too, and in claude-api's environment, which every generation inherits; either alone
  holds, and `checks.claude-code-settings` holds both. Before it, the self-test's one call opened
  TLS to `http-intake.logs.us5.datadoghq.com`.
- **State**: `~/.claude` (session files) lives in the container's own tree
  (`/var/lib/nixos-containers/claude/home/claude`). Reconstructible, backup-exempt
  (`modules/backup-jobs.nix`). The netbird identity lives beside it under
  `var/lib/netbird-claude/` — if it is ever lost, the fallback is a fresh enrolment
  (taint the one-off key in `netbird/setup-keys.tf`, apply, hand the container the new key
  once) and a re-pin of the mesh IP in the two places that hold it by value.
- **Diagnostics**: `journalctl -M claude -u claude-api`; GitLab (mirror) → Pipelines →
  Run pipeline (main) → play `claude:gate`: health + a real opus-4-8 generation +
  below-floor rejection, from inside a CI job over the real path. ⚠ `main` on the mirror is
  a protected branch, so running a pipeline there needs **Maintainer** on
  `manamesh/manamesh` (a Reporter gets 403, a Developer *"insufficient permission to run a
  pipeline on 'main'"* — measured 2026-08-29); raise the role for the run and drop it after.
  History: the job sat behind the service's own CI lane (deleted with this migration) and its push-only include from 2026-08-13
  to 2026-08-30 and could not be played at all — a manual diagnostic must live in an
  always-included file, which `ci/diagnostics.yml` is.
- **Restarts kill in-flight long-polls** (any edit under `app/claude/` rebuilds the inner
  system at the next switch) — merge such changes when `/health` shows `busy:false,
  queue_depth:0`; clients retry.
- **One-off commands inside**: `systemd-run -M claude --collect --wait --pipe
  /run/current-system/sw/bin/…` with ABSOLUTE paths — a failed transient unit otherwise
  pages `hosts_msa2` ([[health-publisher-transient-units]]).

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab-runner](../gitlab-runner/README.md)
<!-- graph:end -->
