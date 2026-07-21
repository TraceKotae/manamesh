# 50. Fable-first portal model selection with scoped-usage fallback

- Status: Accepted (amends 0030, 0038; amended by 0051 — the threshold is 95%
  since 2026-07-22, the floating default is room-scoped, and briefing re-pinned
  to opus)
- Date: 2026-07-21
- Deciders: Daniel

## Context

The Claude subscription now includes **Fable** (Anthropic's Mythos-class tier
above Opus) with its **own scoped weekly limit**, separate from the account-wide
5h/7d windows. Verified live 2026-07-21 against `/api/oauth/usage`:

- `five_hour` / `seven_day` are unchanged and still match the `limits[]` entries
  (`session` / `weekly_all`) — the existing obsidianai usage gate (ADR-0038:
  pause at ≥80% 5h / ≥95% 7d) still reads the right numbers.
- The Fable week is exposed **only** as a scoped entry in `limits[]`:
  `{"kind": "weekly_scoped", "group": "weekly", "percent": N,
  "scope": {"model": {"id": null, "display_name": "Fable"}}}`. There is no flat
  `seven_day_fable` key, and the old flat per-model keys
  (`seven_day_opus`/`seven_day_sonnet`) are now null. `scope.model.id` is null,
  so the display name is the only identifier.
- The estate setup-token + the pinned CLI (2.1.170) run `claude-fable-5`
  (proved with a one-off ping from the obsidianai pod).

All portal (obsidianai worker) jobs ran `opus` (ADR-0030 default; ADR-0038
recording profiles pin `opus`/`high`). With Fable available, the portal should
use the stronger model — but the scoped Fable week is a budget Daniel also
spends interactively, so the portal must yield it before it runs dry, and the
recording pipeline's cost/quality profile was validated on opus and is
batch-heavy (back-catalog runs), so it should not draw the Fable window down.

## Decision

- **Floating model, fable-first.** A vault profile **without** an explicit
  `model:` now *floats*: the worker resolves its model per job via a
  usage-aware picker — `claude-fable-5` while the scoped Fable week is at
  ≤60%, `opus` above that. An explicit `model:` is a **pin** (unchanged
  semantics). The interactive chat profiles (daily/dnd/infra) and the briefing
  lane float; the recording-pipeline profiles
  (avernus/pirates/dm_analysis/meetings) stay **pinned `opus`** — the
  dnd-transcription-pipeline exclusion.
- **Fallback is notified, both ways.** Crossing >60% sends one Matrix
  notification (the existing orchestrator-room `send_notification` path, like
  the pause/resume gate messages) and switches floating jobs to opus; dropping
  back ≤60% (the weekly reset) notifies and resumes Fable.
- **Blind = opus, silently.** If the Fable reading is unavailable (meter down
  with no cached body, or a meter image that predates `seven_day_fable`), the
  picker chooses opus and only logs: the safety valve cannot run blind, and
  Gatus already owns the meter-down alert.
- **The old gates stay.** The account-wide pause thresholds (5h ≥80 / 7d ≥95,
  fail-open, `!unpause` override) are untouched and apply on top — at >60%
  Fable the portal keeps working on opus; at ≥80/95 account-wide it pauses as
  before.
- **The meter owns the raw shape.** `app/claude-usage` normalizes the scoped
  limit into a first-class `seven_day_fable` window (matching
  `display_name == "Fable"` case-insensitively, or a `claude-fable*` id; a
  flat key takes precedence if Anthropic ever adds one). Consumers keep
  reading typed keys, never `raw_limits`.

Deploy order: meter first (old consumers ignore the new key), then obsidianai
(a picker seeing no `seven_day_fable` falls back to opus, so the reverse skew
is also safe — just inert).

## Consequences

- Portal answers (chat, briefing) get the strongest model by default, and the
  scoped Fable budget is protected by an automatic, visible fallback instead
  of jobs failing when the window runs dry.
- The recording pipeline's economics are unchanged (pinned opus), and
  `model:` in `vault-profiles.yaml` now reads as "pinned here" vs "floats".
- One more meter contract field to keep aligned with Anthropic's undocumented
  endpoint; the scoped-limit match is name-based (`"Fable"`) because the API
  gives no id — if the shape churns, the picker degrades to opus (safe) until
  the meter is fixed.
- `!usage` grows a "7-day Fable" line, so the number the picker gates on is
  visible on demand.

## Alternatives considered

- **Parse `raw_limits` in obsidianai** (no meter change). Rejected: the meter
  exists precisely to normalize the undocumented shape in one place; two
  parsers drift.
- **Notify via Kestra** instead of Matrix. Rejected: the worker already has
  the orchestrator-room notification path (pause/resume uses it); Kestra adds
  a hop for no gain.
- **Pause floating jobs at >60% Fable** instead of falling back. Rejected:
  Daniel wants the work done — opus is the proven baseline, and the pause
  gates already exist for real exhaustion.
- **Fail open to Fable when the meter is blind** (mirror the pause gate).
  Rejected: the pause gate fails open to keep jobs *running*; the picker can
  keep jobs running on opus while blind, so there is no availability cost to
  the conservative choice — only protection for the scoped budget.
