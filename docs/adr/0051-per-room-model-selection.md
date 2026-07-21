# 51. Per-room model selection commands + the 95% Fable guard

- Status: Accepted (amends 0050)
- Date: 2026-07-22
- Deciders: Daniel

## Context

ADR-0050 made portal model choice automatic: unpinned profiles floated
fable-first with a 60% scoped-week fallback. One day of live use showed the
real want is *deliberate* choice per conversation: pick the model per topic
room, keep a cheap default for throwaway rooms, and treat the automatic
fallback purely as a budget guard — not a planner. The briefing lane also
turned out not to need Fable (a daily digest is opus-grade work).

## Decision

- **`!model` command family** (`!model fable` / `!model opus`, short forms
  `!model-fable` / `!model-opus` / `!fable` / `!opus`, bare `!model` shows
  state):
  - In an **orchestrator room** (`#obsidianai-daily` etc.) it flips that
    profile's **sticky spawn default** — every workspace spawned *after* the
    command opens on that model. Per orchestrator room, persisted in the
    `worker_state` KV (`spawn_model:<vault>`), default `fable`.
  - In an **ephemeral workspace room** it switches **that room only**, in
    place (persisted on the room's conversation row — migration 005 adds
    `conversations.model`). `!new` keeps the room's choice; existing rooms
    are never touched by later spawn-default flips (the model is **stamped
    at room creation**).
- **The Fable guard moves 60% → 95% and is absolute.** Above 95% of the
  scoped Fable week, everything fable-flagged — Fable rooms included — is
  **forced** to opus (one Matrix notification each way, as before). Room
  choice governs below the bar; the guard exists only to protect the last
  5% for Daniel's interactive use. The account-wide pause gates (80/95,
  fail-open, `!unpause`) stay untouched.
- **Every reply in a Fable room carries the Fable week %** as a footer
  (`⚡ Fable week: N%`; when the guard forced opus: `… — running on Opus
  until the window resets`). Opus rooms get no footer.
- **The briefing lane re-pins `model: opus`** (Daniel 2026-07-22). With the
  recording profiles already pinned, no headless profile floats anymore —
  the floating path serves chat rooms only.

## Consequences

- Model choice is a per-conversation dial with a persistent per-profile
  default, visible in every Fable reply, instead of an invisible global
  policy; the meter plumbing (ADR-0050) is unchanged underneath.
- A room's model is honest history: what it was stamped/switched to is what
  its jobs ran (except above the guard, which the footer then says).
- The naive migration runner splits on every semicolon — migration comments
  must never contain one (bit during this build).
- Legacy rooms (`model` NULL) behave as Fable rooms — the pre-0051 floating
  default, now visible via the footer.

## Alternatives considered

- **Global spawn default across all profiles.** Rejected (Daniel): the
  command's room is the natural scope — daily and infra can want different
  defaults.
- **Explicit room choice bypasses the 95% guard.** Rejected (Daniel):
  forced means forced — the last 5% is interactive headroom.
- **Model stamped per message (follow the dispatcher live).** Rejected: the
  example semantics are stamp-at-spawn — a later `!opus` in the dispatcher
  must not retroactively flip rooms already opened on Fable.
