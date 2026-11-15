# 87. obsidianai reads its answers aloud on request

- Status: Accepted — requested by Daniel on 2026-09-15; §3 (the voice) and §4 (the lane) are
  his choices from that session, §4 with his amendment that all work on the card is sequential,
  and the rest is the design shown to him before the build. Amended 2026-10-03: an answer is
  rewritten for listening before it is read (the amendment below). Amended 2026-11-06: each room
  picks the model that reads each language, `!tts-eng` / `!tts-ger` (the second amendment below)
- Date: 2026-09-15
- Deciders: Daniel
- Amends: [0055](0055-obsidianai-transcription-lane.md) (two worker lanes become three)
- Anchors: [0030](0030-obsidianai-assistant.md), [0043](0043-tts-portal.md),
  [0046](0046-mailmesh-gmail-automation.md), [0051](0051-per-room-model-selection.md),
  [0083](0083-gpu-consumer-shape.md), [0085](0085-speech-higgs-on-the-card.md)

## Context

The vault assistant answers in text. Daniel asked for a toggle, like the model choice, that
has the speech engine read each answer aloud and post it into the room as a follow-up
message. Every part already runs on the estate: the speech portal renders on Higgs
(ADR-0085), the bot posts voice messages for the morning briefing (ADR-0046), and obsidianai
is a portal client on the mesh already (`srv_acc_tts`).

Two questions had no answer. Higgs has one voice per language and the portal leaves choosing
it to the caller (ADR-0085 §2, §6), but a chat answer can be in German or English. And a
render runs at about 1× realtime and waits for the card behind whisper's jobs, one job at a
time estate-wide (ADR-0083 §4 as amended), while ADR-0055 puts every new job type in the
Claude lane.

## Decision

> **Amended 2026-10-03 (the amendment below §5): what is read is no longer the answer with its
> markup stripped.** One model turn rewrites the answer for listening first, and that is
> rendered. §2's rule is what reads the answer when that turn fails; §3's "no extra AI call" is
> true of the voice pick only; and §4's lane stays ungated although speech now spends Claude
> usage.
>
> **Amended 2026-11-06 (the second amendment below §5): the model is no longer always Higgs.**
> `!tts-eng` and `!tts-ger` pick, per room, the model that reads each language — higgs or kokoro.
> §2's `model: higgs` is now the default a room reads with until it picks, and §3's voices are
> Higgs's; §1's `!tts on` / `!tts off` are unchanged.

### 1 · `!tts`, scoped exactly like `!model`

`!tts on`, `!tts off`, and bare `!tts` to show the setting. In a main room it sets the default
for workspaces opened after it (`worker_state` key `spawn_tts:<vault>`, off until first set).
In a workspace it switches that room in place (`conversations.tts`, migration 006), and `!new`
keeps it. A workspace is stamped with the main room's defaults when it opens, model and speech
together, by one helper that all three ways of opening a workspace go through.

### 2 · The text stays as it is; speech follows it

When a room has it on, the router queues a `speak_reply` job after posting the answer's text.
The job turns the answer into prose: code blocks are dropped, `[[wikilinks]]` read as the
note's name, tables row by row, and links, emphasis and emoji are stripped. The footers are
never read. It sends the result to the portal with `model: higgs`, `format: opus` and
`target: ephemeral`, and the bot posts the audio as a voice message (MSC3245, the briefing's
shape).

### 3 · The voice is picked per answer, by its language

Daniel's choice. A small check counts the short words that give each language away, plus
words spelled with ä, ö, ü or ß. The majority picks `pick_de_prose_04` or `boson_mabel`, and
a tie is English, which covers an answer with no telling word at all. It needs no dependency
and no extra AI call.

### 4 · A third worker lane: speech

Daniel's choice, amending ADR-0055. `speak_reply` runs in its own serial loop with no usage
gate, so work that needs no card never waits behind a render. In the Claude lane the next
answer would wait for the previous answer's render, and the usage gate would pause speech that
spends no Claude usage. In the transcription lane a render would hold up opening workspaces.

**The lane runs nothing in parallel on the card.** All work on the GPU is sequential by design
(Daniel, the same session): a render and whisper's transcriptions, a voice message's included,
take turns there in arrival order whichever lane submitted them. Lanes stay opt-in: every other
job type still lands in the Claude lane by construction (`worker/lanes.py`).

### 5 · Best effort, never silent

A failed render fails its job, and the room gets one line: `🔇 Couldn't read that answer
aloud: <reason>`, the error's first line cut at 200 characters. The text answer is never
touched. The client waits up to 21 600 s, the portal's own ceiling for a render
(ADR-0085 §7). The portal has no cancel, so a client that gave up sooner would leave the
card rendering audio nobody fetches.

## Amendment (2026-10-03): an answer is rewritten for listening before it is read ([[obsidianai-spoken-answers]])

Read by §2's rule, a table came out as its cells in a row, and lists, figures and source lists
as they stood on the page. Daniel, 2026-10-03: *"make voice replies tts friendly. right now it
just reads out tables etc. A simple additional sonnet call to actually transform the answer into
tts frienldly text that then gets read out instead of the full answer."*

**What is read (§2).** Before the render, one model turn rewrites the answer as text to be
heard, and the portal renders that. The room's text is unchanged. The turn gets the answer as it
was written, markup included, and is offered no tools (`run_claude_oneshot`, the tool rule of
ADR-0030's 2026-09-16 amendment), so text an answer quotes from the web can at worst be read
aloud. §2's rule keeps two jobs: it strips whatever markup the rewrite still carries, and it is
what reads the answer when the rewrite fails.

**The prompt is short on purpose** (`prompts/spoken_answer.md`, two sentences and a line). It
says where the output goes — straight into a text-to-speech system — and asks for everything the
answer says, every figure as it is, in the answer's language. Daniel: *"Id rather keep the prompt simple, leaving
some space for the model to interpret the text itself"*, and *"I think we can just tell opus that
its output is being directly fed into a tts system."* Nothing is left out for brevity, his call
too: *"lenght of the reply doesnt matter. What matters more is the "format". Tables, figures etc.
dont go well with tts."*

**The model is Opus** (Daniel: *"we will use opus"*), where he had first asked for Sonnet.
Measured on 2026-10-03 on his own answers from the daily room, with the prompt that ships, each
rewrite compared with its answer by a second model turn: of six answers with tables, Sonnet's
rewrite had a wrong or missing figure in two, and Opus's in none, nor in three more. That
comparison is a check, not proof: in an earlier round it missed a small slip.

**The voice (§3)** is picked as before and without a model: the same count of telling words,
taken over the text that is spoken.

**The lane (§4) stays ungated** (Daniel: *"Ungated is fine."* — said while the call was still
planned as Sonnet; he chose Opus after). §4's reason no longer holds, since each spoken answer
now spends one Opus turn. What holds instead: a speech job exists only behind an answer the gated
lane has already produced, so a paused gate lets through at most the rewrites of answers already
in the room; and the turn fails soft, the ground ADR-0055 gives for its own one-turn calls.

**When the rewrite fails (§5)** — the call errors, reaches its 300 s ceiling, or leaves nothing
to say — the answer is read as written by §2's rule, and one line under the voice message says
so: `🔈 Read as written: the listening version failed — <reason>`. It is a line of text and not
the voice message's caption, because the caption is the event's `body`, which a client's
voice-message player need not show. Fired on purpose before landing: with the CLI logged out, the
handler read the answer as written and recorded `Claude Code failed: Not logged in`.

**Nothing checks that a rewrite kept every fact.** The text in the room stays the record. The
job's result keeps what was spoken (`spoken`) and which text that was (`read`), so the two can be
held against each other afterwards.

**The files a run changed** are named in the footers of the room's text, which are never read.
The speech ends on their count in one sentence, in the language of its voice — "3 files
changed.", "3 Dateien geändert." — from the count the router passes with the job. Daniel: *"If a
"3 files changed" or something like that is possible easily for tts we take it."*

**Not part of this:** how the engine speaks the text it is given. Daniel: *"We only focus on the
input for tts, not its output quality."*

Considered and not taken: **Sonnet**, on the measurement above; **a prompt of rules** for tables,
numbers and sources, tried at 685 words and dropped at Daniel's word; **the gate** — reading the
answer as written while it is paused, or waiting behind it — offered, and he chose ungated.

## Amendment (2026-11-06): each room picks the model that reads each language ([[obsidianai-tts-model-commands]])

Every answer was read by Higgs on the card: minutes per answer, and a wait behind whisper whenever
the card is busy. Daniel asked for *"switchable voice models (higgs - kokoro) per room via command"*
and, on the plan shown to him, made five calls; the goal [[obsidianai-tts-models]] keeps them in his
words.

**The commands (§1).** *"!tts on / !tts off (untouched) !tts-eng model / !tts-ger model"*.
`!tts-eng <model>` and `!tts-ger <model>` choose the model that reads a room's English and its
German answers; alone they show it. They are scoped as §1 scopes `!tts` — in a main room the
default for workspaces opened after it (`spawn_tts_model_en:<vault>` and `spawn_tts_model_de:<vault>`
in `worker_state`), in a workspace that room in place (`conversations.tts_model_en` and
`tts_model_de`, migration 007), kept by `!new`, stamped by the same one helper — and they never
switch reading on or off. A room that never picked, every room from before included, reads on
higgs as it did.

**The models.** *"We keep only kokoro and higgs for now (to be explicit about the different models
- we dont add them now.)"* `app/obsidianai/src/tts_models.py` is the one list — model, language,
voice — read by the bot (what the commands accept) and by the worker (what it sends the portal).
*"This will allow us to plug in different models as well"*: another model is a line there once the
portal routes to it.

**The voice (§3).** The language is told by §3's count as before, and it now picks the room's model
for that language and then that model's voice: on higgs `pick_de_prose_04` and `boson_mabel` as
before, on kokoro `af_heart` for both (*"yes we keep af_heart as the kokoro voice."*). Kokoro has no
German voice [measured 2026-11-06: v0.9.2 lists US and UK English, Spanish, French, Hindi, Italian,
Japanese, Portuguese and Mandarin voices], so German on Kokoro comes out mangled: *"setting !tts-ger
kokoro results in mangled speach accepted"*. The listening version stays in the answer's language.

**The job (§2).** The router puts both of the room's models on the speech job when the answer is
posted, because the language is told only once the worker has the text it will speak; a job from
before carries none and reads on higgs. A model the list does not know fails the job by name, and
the room gets §5's line: the job is never rendered in another model's voice, the portal's own rule
(ADR-0085 §5).

**The lane (§4) is unchanged** (Daniel: *"a"*). A Kokoro render needs no card, yet it waits behind
any render ahead of it — in the speech lane, and in the portal's one worker (ADR-0043), a Higgs
render waiting for the card included. A lane of Kokoro's own in both places was offered and not
taken: it would split the portal's one lane, which the wall and the lane alarm stand on.

**Kokoro's role widens with this** — a person's standing choice for speed, where ADR-0085 §5 kept it
for manual reruns. That is recorded where Kokoro's role lives, ADR-0085 §8.

Considered and not taken: **one model per room** (`!tts kokoro`), the plan's first shape, replaced
by his per-language commands; **translating German for a room read by Kokoro**, the briefing's rule
(ADR-0085 §6) and the plan's recommendation — he took the mangled German instead; **a lane of
Kokoro's own**, above.

## Consequences

- **obsidianai is Higgs's second production client**, after the briefing. Its renders share the
  card's queue with whisper, so a spoken answer can arrive long after its text while a
  recording transcribes, and a recording can wait behind a long answer.
- **A worker restart mid-render renders the answer twice.** The startup sweep requeues the
  job and nothing remembers the first portal job. Restarts come with a converge or a press,
  and the cost is card time only, so this is noted rather than built for. Since 2026-10-03
  the requeued job also has the answer rewritten a second time, one more model turn, and that
  stays (Daniel, 2026-10-03: *"left as is is ok here."*). An answer in flight is different: a
  stop fails it and it is not run again, so that a restart never spends an agent's run twice
  (`app/obsidianai/README.md`, beside the units' tie).
- **A status poll that fails mid-wait ends the wait** (the portal restarting, a relay blip):
  the job fails with that error and the room says so.
- **The check reads words, not meaning.** An answer that mixes the two languages evenly can get
  the other voice, which costs pronunciation and never the text.
- **The audio sits in `/data/speech-replies/` only between the render and the post**; a crash
  in that window, or a post that fails, leaves the file behind — and since 2026-11-15 the
  container's daily clean removes it 30 days after it was written ([[audio-ages-out]]).
- **The command list** (`src/bot/help.py`) gains `!tts`; the gate refuses the command without it.

## Alternatives considered

- **The Claude lane**, ADR-0055's default. Rejected: the next answer waits for a render, and
  the usage gate pauses speech.
- **The transcription lane.** Rejected: a render would delay opening workspaces, which needs no
  card. (A voice message's transcription waits for a render at the card in any lane.)
- **The language set with the toggle** (`!tts de` / `!tts en`). Nothing is guessed, but a room
  whose language changes needs a re-toggle; Daniel chose detection.
- **The English voice always.** German answers would sound mangled, which is why the briefing
  translates its German items first (ADR-0085 §6).
- **Rendering inside the API process**, as a background task after the text post. No job row
  records a failure, a restart loses it silently, and the backend has never been a portal
  client; the worker already is.
