# app/claude — Claude-as-a-service

The estate's one door to Claude (Phase 8 item 2 / P0,
`docs/plan-phase8-recording-pipeline.md`): a thin FastAPI queue around the
pinned `claude` CLI. Every pipeline stage that needs an LLM (session notes,
wikilinker, dm-analysis — and anything later) consumes THIS pod; none of them
ever holds a credential.

## The contract

| | |
|---|---|
| `POST /v1/generate` | `{prompt, model?, effort?, timeout?}` → long-poll → `{text, model, duration_s, session_id, usage}`. `model` accepts `opus`/`sonnet` aliases or canonical ids. |
| `GET /health` | `{status, busy, queue_depth, window, selftest}` — answers during a running generation. `selftest` carries `{status, checked_at, age_s, …}`; see the selftest table below. |
| `GET /v1/models` | the allowlist with permitted efforts. |
| Reach | `http://claude:8200` from any CI job — the name resolves to the **runner's forwarder** on `manamesh-ci` (`app/gitlab-runner/config/ci-forward.conf`), which carries the request here **over the mesh** under `srv_acc_claude → scar_claude:8200` ([[ci-reach-via-runner]], 2026-08-30). Gatus probes `:8200` via `srv_acc_monitor_claude_tcp`. Those two grants are the whole access list: the pod joins no docker street and has no local door (ADR-0068 #2). ⚠ The mesh IP is held by value in the forwarder's config and in `control/watchpi/gatus/config.yaml` — re-pin both if the peer re-enrols. |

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
the verdict — the P0 gate (and the permanent manual `claude:gate` CI job)
reads it.

It runs at startup **and every `CLAUDE_SELFTEST_INTERVAL` (default 24h)**. It
used to be startup-only, which was a false green: the verdict was a fossil from
the last pod start, so a token that died mid-life would leave `/health` cheerily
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
(`asyncio.Lock` + single-thread executor; `--workers 1` is load-bearing).
The old pipeline's `usage_gate.py` runs server-side now (`app/usage.py`): the
queue head holds before dispatch while the subscription's 5h window sits at
≥ 80% utilization, so consumers just see a longer long-poll — exactly
whisper's busy semantics. FAIL-OPEN: if the (undocumented) usage endpoint
rejects the setup-token or breaks, work proceeds and a truly shut window
surfaces as the CLI's own limit error, forwarded as 503 **with the reset
time**.

> **Probed 2026-06-12 (P0.0):** the endpoint answers **403
> `permission_error: OAuth token does not meet scope requirement
> user:profile`** for a `claude setup-token` credential — so with this token
> class the gate is permanently fail-open and the CLI-error path above IS the
> usage handling. The gate code stays: it costs one log line, and if the
> token's scopes ever grow it self-activates.

## The credential boundary

`CLAUDE_CODE_OAUTH_TOKEN` (1-year `claude setup-token`) lives in sops
(`app/claude/secrets.yaml`) and reaches ONLY this pod's environment via the
`claude-pod.env` template (hosts/msa2/services.nix). It is never a GitLab CI
variable, never in git, never in the Nix store. Renewal: mint a fresh token
(`claude setup-token`), re-encrypt, redeploy — calendar note ~2027-06.

## Operations

- **Image**: pipeline-built (`claude:<short-sha>`), digest-pinned in
  compose.yaml — bumps are manual until the one-press update job lands (ADR-0073;
  pin-bot retired 2026-08-18). The CLI version is pinned in the Dockerfile —
  its print-mode flags are the API contract; bump deliberately, the selftest
  + `claude:gate` catch drift.
- **State**: `claude-state` named volume (CLI session files). Reconstructible,
  backup-exempt. The netbird identity persists in `nb-state` (standard).
- **Diagnostics**: GitLab → manamesh/manamesh → Pipelines → Run pipeline
  (main) → start `claude:gate` manually: health + a real opus-4-8 generation +
  below-floor rejection, from inside a CI job.
- **Pod restarts kill in-flight long-polls** (any edit under app/claude/
  restart-triggers the pod at the next switch) — merge such changes when
  `/health` shows `busy:false, queue_depth:0`; clients retry.

<!-- graph:begin -->
## Estate graph

- Consumed by: [gitlab-runner](../gitlab-runner/README.md)
<!-- graph:end -->
