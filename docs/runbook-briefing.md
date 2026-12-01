# Runbook: the morning briefing (ADR-0046 cycle 3)

The estate's daily **morning report**: section producers drop text into
`campaigns/obsidianbuddy`, a deterministic assembler merges them into one note, the tts
portal speaks it, and the bot voice-messages the daily Matrix room. Email is the first
producer; the pipeline is deliberately **source-agnostic** — this runbook's main job is
the *add-a-source recipe*.

```
06:33  gmail-sort daily tier ── commits ids-only recording-jobs/pending/<date>__email.json
06:35  calendar-agenda ── commits briefing/sections/<date>/calendar.md      [source #2]
07:00  scanner (full-hour grid) ── enqueues email_digest        [briefing profile, serial FIFO]
~07:05 email_digest ── refetch ids READ-ONLY → the mail into the agent's BOX as data →
        NO-NETWORK agent (the gateway its only door) writes briefing/sections/<date>/email.md
        ── chains <date>__briefing.json (same commit + direct enqueue)
~07:10 briefing_assemble ── merges sections + the vaults' open conflict branches (read from
        GitLab then) → vault/Briefing/<date>.md (deterministic; repo CI publishes) ── AI call #2:
        English SPOKEN SCRIPT (German items translated,
        times/numbers untouchable, falls back to the raw strip on failure) ── tts
        target=briefing format=opus → /tank/media/briefings/<date>_morning-briefing.opus ──
        MSC3245 VOICE MESSAGE + text ping → the daily room
```

Two AI calls per morning, total: the email summary and the speech-script adaptation —
sections, merge, gap math and TTS are all deterministic. Everything after the committed
note is **best-effort**: a script/tts/Matrix failure costs (at most) the voice message,
never the briefing. The audio is a real Matrix **voice message** (ogg/opus + the MSC3245
fields), so playback survives app backgrounding/screen lock — a plain m.audio attachment
does not.

## The section contract (the whole expandability story)

A **source** is anything that commits a file to

```
briefing/sections/<date>/<source>.md        # <date> = YYYY-MM-DD, <source> = [a-z]+ stem
```

- Plain markdown **written to read well aloud** — short prose, simple bullets, no tables.
  The same text is both published and spoken; `[text](url)` links keep only their text in
  speech, bare URLs are stripped.
- Start with a `# <Source>` heading (it becomes a spoken sentence).
- Outside `vault/` → a section never publishes on its own; only the assembled note does.
- Same-day rewrite = overwrite the file (idempotent).
- Sections render in `SECTION_ORDER` (worker/handlers/briefing.py), unknown stems
  alphabetically after — **a new producer is included with zero assembler change**.

### The assembler's own section: vault changes to merge

One section is no source's file. At assembly the worker lists the assistant's work that waits for
Daniel to merge it: every vault repository's open `ai/conflict-*` branches — GitLab's, read with
`ls-remote`, each with a link to its merge request form, and any a worker clone alone keeps because
its push failed — as `# Vault changes to merge`, stem `vaults`, after the sources
(`_vaults_section` in `worker/handlers/briefing.py`). A repository it could not read is named in
the section, never skipped; with every repository read and nothing open there is no section, and a
branch leaves it once merged or deleted on GitLab — one a clone alone keeps, once deleted in that
clone by hand (`app/obsidianai/runbook.md`, «A branch kept in a worker's clone alone»). It is the
worker's and not a Kestra flow, the rule below, because the worker already holds the token that
reads every vault and a flow would need a new one (Daniel, 2026-10-29: *"morning briefing is a good
place so a)"*; [[obsidianai-one-run-per-repo]]).

### Adding a DETERMINISTIC source (weather, Todoist…)

One Kestra flow, no obsidianai change — **`app/kestra-flows/calendar-agenda.yaml` is the live
example** (source #2, 2026-07-05: today's Google Calendar agenda with gap narration, all prose
computed as pure code so times can never be hallucinated; a second example, the 06:37
`updates-briefing.yaml` Updates section, was retired 2026-08-18 with the update machinery it
spoke for — ADR-0073; the assembler treats sections as optional, so nothing else changed):

1. Fetch/format the text in a script task (exec sandbox, `networkMode: bridge`).
2. Commit it via the GitLab commits API from the WORKER netns
   (`io.kestra.plugin.core.http.Request`, `PRIVATE-TOKEN: {{ secret('MAILMESH_OBSIDIANBUDDY_TOKEN') }}`)
   to `briefing/sections/{{ date }}/<source>.md` — action `create` (loud 400 on a same-day
   collision, the estate norm) with an `action=update` input for deliberate manual re-runs.
3. Schedule it BEFORE assembly (see "when assembly runs" below) — calendar runs 06:35 Berlin,
   between the 06:33 enqueue and the 07:00 scan.

### Adding an AGENTIC source (news research…)

One obsidianai portal change (pin-bot cycle):

1. New suffix in `recording_scan._JOB_TYPE_BY_SUFFIX` (`"news": "news_digest"`) + the
   type in the backend `_RECORDING_JOB_TYPES` + a handler in `worker/handlers/` registered
   in `worker/main.py:HANDLERS`. Copy the `email_digest` shape: the inputs handed into its
   box as data (`_job_in_box`'s `extra`), its copy cut to its section's folder (`rules`), the
   agent writes ONLY its section, anything else fails the job, the section lands with the
   archived job-file in one commit (`_land_job`).
2. The agent runs in the **`briefing` profile** (config/vault-profiles.yaml): headless,
   obsidianbuddy, `tools` = Read/Write/Edit/Glob/Grep, offered through the CLI's `--tools`
   and checked against its init event on every run (since 2026-09-16; the older
   `allowed_tools` list restricted nothing) — and since 2026-10-25 in the agent's box
   (ADR-0095; [[obsidianai-headless-in-boxes]]): **no network** but the model's door, no
   secret, none of the vault's notes in its copy. That isolation is the point (untrusted
   inputs can't exfiltrate); don't run briefing agents in `daily`, and make any extra call
   that only rewrites text a one-turn call (`run_claude_oneshot` — the speech script's
   shape). A new list for this lane is Daniel's call and changes
   `src/tests/test_runner_tools.py` too.
3. An enqueuer commits `recording-jobs/pending/<date>__news.json` (a Kestra flow, a CI
   step — anything that can commit).

### Making a source REQUIRED (assembly waits for it)

Add its stem to `REQUIRED_SECTIONS` in `worker/handlers/briefing.py`. Missing required
section → assemble fails soft → the hourly scan re-enqueues → after
`recording_max_attempts` (3) the scanner escalates and notifies Daniel. Optional sources
just appear when present.

### When assembly runs

v1: the **email handler chains it** (drops `<date>__briefing.json` in its own commit +
direct-enqueues it), because email is the only section. **When a second producer lands**,
move the enqueue to a fixed-time Kestra trigger instead (e.g. 07:15 Berlin, committing the
same job file) so assembly stops being coupled to one producer; the required-sections
defer already handles any straggler. The assemble handler itself needs no change.

## Operations

- **Where things are**: sections + note in `campaigns/obsidianbuddy`
  (`briefing/sections/<date>/`, `vault/Briefing/<date>.md` → vault.manamesh.org/buddy);
  audio in `/tank/media/briefings` (kept 30 days, aged out by nas — `app/tts/README.md`; also in
  the daily room as a voice message); job files in `recording-jobs/{pending,done,failed}`.
- **Timing**: enqueue 06:33 Berlin → scan on the next full hour (07:00) → note+audio
  typically by ~07:15. The scanner grid is epoch-aligned (`recording_scan_interval` 3600 →
  :00); a failed cycle retries in 60 s.
- **What the email section reads**: gmail-sort's 06:33 snapshot — the mail that arrived
  since the previous morning's run and no early sender rule filed (the rules are the table
  at the top of `app/kestra-flows/gmail-sort.yaml`). Mail tagged late — in summer, what
  arrives in the ~1½ h before the run, while the sorter pauses 03–04 UTC; or a failed
  morning's mail — comes along the next morning (the snapshot reaches two days back, and
  nothing is read out twice). The estate's monitoring alerts are one of those
  rules since 2026-09-25: Gatus's mail files into the `Manamesh` label within ~5 min and
  is never read out — stale by morning, and paged live over ntfy anyway. The estate's
  other mail (GitLab, NetBird) is still briefed, then filed into `Manamesh` as well.
- **Quiet day**: zero briefing ids → the email handler writes a stub section
  deterministically (no agent tokens) and the report still assembles and speaks.
- **Usage gate**: the email agent respects the estate gate (80 % 5h / 95 % 7d) — a
  throttled morning delays the briefing rather than skipping it; assemble defers until the
  section exists.
- **Re-run a morning by hand**: re-drop the job file(s) into `recording-jobs/pending/`
  (commit to obsidianbuddy main) — or trigger the whole chain from Kestra:
  `POST /api/v1/executions/manamesh/gmail-sort -F tier=daily -F enqueue=on` (creds:
  rendered `kestra-app.env` on msa2). Same date = files/notes overwrite; the room gets a
  fresh ping.
- **Audio but no voice message**: check the backend log for `/notify-audio` errors (m.audio
  upload) and that the audio landed on `/data/briefing-audio/` (worker-side drop, kept 30 days).
  The copy in `/tank/media/briefings` is written by the tts portal regardless.
- **No briefing at all**: `journalctl -M obsidianai -u obsidianai-worker -u obsidianai-api`
  on msa2 (scanner + handler lines; obsidianai is a lane-1 container, ADR-0080), then the
  escalation trail — a job that failed 3× sits in `recording-jobs/failed/` with a room
  notification.
- **On the wall**: the briefing draws one `oai · briefing` strip walking **`briefing → speak`**
  ([[hub-briefing-speak-stage]]). `briefing` is the Claude work — sections, the note, the spoken
  script — and hands over when the render appears at the portal under the date-stamped name
  (`RENDER_FILENAME` in `worker/handlers/briefing.py`, read by hoststats' gate); `speak` then
  waits where the render waits and counts its pieces, `speak 2m · 5/33`, beside the card's own
  `tts · briefing · higgs` lane. Only a render created after this attempt was claimed counts, so
  a re-run never reads the render an earlier attempt left behind; and a reading queued at the
  portal never carries the usage-gate note.
- **Secrets/identity**: gmail READONLY refresh token + Google client in the obsidianai pod
  env (`MAILMESH_*_B64`, sops `app/mailmesh/secrets.yaml`); the modify token never leaves
  the Kestra sandbox (ADR-0046 scope split). GitLab commits ride `mailmesh-bot`
  (Maintainer on campaigns/obsidianbuddy only, PAT `mailmesh-enqueue` expires
  **2027-07-05** — re-mint via rails-runner, recipe in the ADR amendment).
- **TTS**: portal contract + targets in `app/tts/README.md`; the briefing voice/engine is
  the portal default — Higgs on the card, `boson_mabel` (ADR-0085) — and the English script
  keeps German items translated (ADR-0085 §6). The wedged-lane alarm (`services_tts-lane`)
  catches a stuck synthesis.
