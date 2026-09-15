# 87. obsidianai reads its answers aloud on request

- Status: Accepted — requested by Daniel on 2026-09-15; §3 (the voice) and §4 (the lane) are
  his choices from that session, §4 with his amendment that all work on the card is sequential,
  and the rest is the design shown to him before the build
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

## Consequences

- **obsidianai is Higgs's second production client**, after the briefing. Its renders share the
  card's queue with whisper, so a spoken answer can arrive long after its text while a
  recording transcribes, and a recording can wait behind a long answer.
- **A worker restart mid-render renders the answer twice.** The startup sweep requeues the
  job and nothing remembers the first portal job. Restarts come with a converge or a press,
  and the cost is card time only, so this is noted rather than built for.
- **A status poll that fails mid-wait ends the wait** (the portal restarting, a relay blip):
  the job fails with that error and the room says so.
- **The check reads words, not meaning.** An answer that mixes the two languages evenly can get
  the other voice, which costs pronunciation and never the text.
- **The audio sits in `/data/speech-replies/` only between the render and the post**; a crash
  in that window leaves the file behind.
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
