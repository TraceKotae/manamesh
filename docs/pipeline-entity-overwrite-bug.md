# Pipeline bug: hand-edited entity files can be overwritten *unseen*

- **Status:** Analysis, not yet fixed. Found via code review 2026-06-24.
- **Component:** `app/dnd-worker` — the recording-pipeline `notes` stage.
- **Severity:** Medium — *silent* data loss, bounded to `vault/<Category>/*` entity
  files, under specific (but common) conditions.
- **Blocks:** safely letting players (or anyone) hand-edit entity files. This is the
  keystone for the player-notes-editing feature — fix this and you do **not** need to
  fence players out of the entity folders.

---

## TL;DR

The `notes` stage is *meant* to pull the latest entity file, show its content to the
LLM, and let the model decide whether to keep or supersede a hand-edit. That works —
**but only when the entity's name appears literally in the current transcript.**

The set of entities **shown** to the model (filtered by literal transcript substring)
and the set of entities **overwritten** (whatever the model emits) are computed by two
different keys, and they can diverge. When they diverge, the pipeline replaces an
entity file with a from-scratch regeneration the model produced **without ever seeing
the existing file** — so a hand-edit is lost and the AI never got to reason about it.

Root cause in one line: **inclusion (what the model sees) is not a superset of
overwrite (what gets replaced).**

---

## Background: how the `notes` stage handles existing content

Entry point: `app/dnd-worker/app/cli.py` → `cmd_notes()`.

1. `gitrepo.fetch_checkout_tip(repo, branch)` — move to the session branch tip (the
   branch was cut from `main` at ingest time).
2. `existing = notes.load_existing_content(repo, date_str, recording_id)` — reads the
   **full markdown of every entity file** under `vault/<Category>/` into
   `existing["entities"][category][name]`. (So the hand-edit content *is* read off disk.)
3. `notes.generate_session_notes(transcript, …, existing_content=existing)` — builds
   the prompt and calls the claude pod.
4. `notes.update_entity_files(repo, session_notes.entities)` — writes the entities the
   model returned.

Entity files written by the pipeline live under
`vault/{PlayerCharacter,NPC,Location,Organisation,Quest,Item}/<name>.md`
(`config.ENTITY_CATEGORIES`). Session-note files live under `vault/Sessions/` and are
**not** part of this bug (a session file is only rewritten on a deliberate re-ingest of
the same `recording_id`).

---

## What already works (the intended design)

In `generate_session_notes()` (`app/dnd-worker/app/notes.py`):

- `existing_content` is run through **`filter_entities_for_prompt()`**, which keeps an
  entity only if **`name.lower() in transcript_lower`** (a literal substring of the
  current transcript).
- For the entities that survive the filter, their **full markdown** is embedded in the
  prompt's `{existing_content}` block.
- The prompt (`app/dnd-worker/app/prompts/session-notes-prompt.txt`) then instructs:

  > "For existing entities (`new: false`), return **comprehensive updated content** —
  > merge existing details with any new information from this transcript. The entity
  > file will be replaced, so **include everything worth keeping**."

So when the entity name is literally in the transcript: the model sees the hand-edit,
is told to merge and keep everything, and any replacement is a deliberate model
decision. **This is the intended "AI pulls latest, sees the edit, makes the call"
behavior, and it is implemented correctly.**

---

## The bug: inclusion vs. overwrite asymmetry

Two different keys:

| Concern | Keyed on | Code |
| --- | --- | --- |
| What the model is **shown** | entity name is a **literal substring of this transcript** | `filter_entities_for_prompt()` (`notes.py`, match `name.lower() in transcript_lower`) |
| What gets **overwritten** | the **model emitted this entity** | `update_entity_files()` (`notes.py`, full `target.write_text(content)`) |

And the prompt actively pushes the model to emit names it was **not** shown content
for:

- The **full** entity index (all names, *unfiltered* — `build_entity_index()`) is in the
  prompt under: *"You MUST use these exact names — do not create spelling variants or
  duplicates."*
- Up to 3 previous sessions are included as context (`load_previous_sessions()`).

So if an entity is updated this session via **alias / pronoun / inference / a
transcription error** — i.e. its exact filename string is **not** in the transcript —
the model still emits it (it knows the name from the index / prior context), and
`update_entity_files()` **replaces the file** with content generated *without* the
existing (possibly hand-edited) file. The model never received it; the AI never
reasoned about it; the edit is gone.

### Second path: `is_new` unconditional overwrite

In `parse_response()`, `is_new` **defaults to `True`** (`is_new=item.get("new", True)`).
In `update_entity_files()`, `is_new == True` entities are written **unconditionally** —
the "skip minimal updates" guard only applies to `is_new == False`. So a model-emitted
"new" entity whose name **collides with an existing hand-edited file** clobbers it with
no guard and no context (e.g. a player hand-creates `NPC/The Hooded Figure.md`; a later
session's model independently emits "The Hooded Figure" as `new: true`).

---

## When it triggers (repro conditions)

Any one of these, for an entity that already has a hand-edited file:

1. **Oblique reference** — the session is about the NPC/location but the transcript only
   says "the count" / "the city" / "him"; the exact name is never transcribed. The model
   updates the entity anyway (from the index / previous-session context).
2. **Transcription error** — whisper renders "Strahd" as "Strad"/"Strahdt", so
   `"strahd"` is not a substring; the model writes the correctly-named file from the
   index. (Transcription noise *widens* the hole.)
3. **Name collision on a "new" entity** — model marks an entity `new: true` (or omits
   `new`) whose name matches an existing hand-created/edited file.

In all three the existing file's content is **absent** from `{existing_content}`, yet
the file is replaced. Note this is *silent*: because the session branch's regenerated
file evolves cleanly from its base, the `finalize` merge to `main` does **not**
conflict — so the conflict gate never fires.

---

## Root cause

The token-saving filter ("don't send the whole vault every generation") is reasonable
on its own. The defect is that it is **decoupled from the overwrite**: the pipeline can
replace a file whose prior content it never showed the model. **Inclusion must be a
superset of overwrite.**

---

## The fix (an invariant)

> **Never replace an existing entity file without first putting its current content into
> the model's context.**

Concrete changes (in `app/dnd-worker/app/notes.py`):

1. **Write-time guard in `update_entity_files()`** — before replacing an *existing*
   file, verify that entity's content was in `existing_content` (i.e. it was shown to
   the model). If not, do **not** blind-write: either skip + flag for review, or
   re-prompt with the file included so the model does a real merge. This alone closes
   the hole regardless of how the filter behaves.
2. **Couple the filter to reality** — `filter_entities_for_prompt()` should include any
   entity the model is liable to touch, not just literal transcript substrings. Cheapest
   correct options: include indexed entities matched in the transcript **or** the
   previous-session context; or, if a vault is small, drop the filter and send all
   existing content. (Token cost is the only reason the filter exists; measure it.)
3. **Honor `is_new` against disk** — if the target file already exists, treat it as
   `new: false` regardless of the model's flag, and route it through the
   see-then-merge path. Stop trusting the model's `new` field as authority over the
   filesystem.

The principle that makes all three coherent: **the set of files the model is shown ⊇ the
set of files the pipeline may overwrite.**

---

## Suggested test

Add a test that proves the alias/transcription-miss case no longer clobbers an unseen
file:

- Seed `vault/NPC/Strahd.md` with distinctive hand-written content.
- Run the `notes` path with a transcript that does **not** contain the string "Strahd"
  but whose generated entity JSON emits an `NPC` named "Strahd" (mock the claude client
  to return such a response).
- Assert: either `vault/NPC/Strahd.md` is left untouched, **or** the model invocation
  received the hand-written content in its prompt. It must never be replaced by content
  the model didn't see.
- Mirror it for the `is_new: true` collision case.

---

## Code reference points

(Line numbers as of 2026-06-24 — anchor on the function names, they're stable.)

- `app/dnd-worker/app/notes.py`
  - `load_existing_content()` — reads full entity-file content off disk (~520).
  - `build_entity_index()` — **all** entity names, unfiltered (~62).
  - `filter_entities_for_prompt()` — the literal-substring filter; match at
    `name.lower() in transcript_lower` (~81 / ~99).
  - `generate_session_notes()` — builds `{existing_content}` from the *filtered* set
    (~199–209), fills the prompt (~219–220).
  - `parse_response()` — `is_new=item.get("new", True)` (~300 and ~328).
  - `update_entity_files()` — full `target.write_text(content)` (~583); `is_new`
    unconditional write vs the `not is_new` "substantial content" guard (~571–586).
- `app/dnd-worker/app/cli.py` — `cmd_notes()`: `load_existing_content` (~207) →
  `generate_session_notes` (~208) → `update_entity_files` (~219).
- `app/dnd-worker/app/prompts/session-notes-prompt.txt` — "You MUST use these exact
  names" (~24); "comprehensive updated content … file will be replaced … include
  everything worth keeping" (~101).

---

## Why this matters now (context)

This was found while designing a workflow for **players to hand-edit session notes**
(branching/sync strategy, two-repo split, etc.). The premise of that feature — "players
edit, the pipeline respects their edits" — depends entirely on this invariant. With the
bug present, the only safe option is to fence players out of the entity folders; with it
fixed, players can edit entity files and the pipeline will always pull + reason about a
hand-edit before touching it. The same invariant carries into the two-repo split: any
reconcile/regeneration must see the player's version before replacing it.

Recommendation: **fix this before wiring anyone into entity-file editing.**

Not yet verified against real-world incidence in the live campaign repos — this is a
code-level structural finding. If you want confirmation, check the git history of a
long-lived entity file (e.g. a recurring NPC) for a pipeline commit that dropped
hand-written prose without a preceding merge conflict.
