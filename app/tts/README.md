# app/tts — text-to-speech job portal (S2S)

A first-class **TTS portal** (ADR-0043): it owns a durable job queue + a source-agnostic
submission API + a target registry, of which Kestra is merely the *first* client (obsidianai voice
replies, audiobooks, D&D narration are later clients of the **same** API). Synthesis runs through a
**swappable engine container** that speaks the OpenAI `/v1/audio/speech` contract over pod-loopback
— **two since 2026-09-12**: Higgs TTS 3 on the card, the default, and Kokoro on the CPU as the explicit
`model: kokoro` lane, routed on the job's `model` field (ADR-0085).

**Class: S2S** (onboarding §0): sidecar + `tts-app` + `kokoro` + `tts-higgs`, **no nginx, no DNS record, no
TLS** — clients call the sidecar's mesh IP on `:8000` over the WireGuard-encrypted mesh; access is
the `srv_acc_tts → scar_tts:8000` policy. A human WebUI is the named later **H2S upgrade** (+nginx
+DNS +`acc_tts` +a Gatus probe). **Every image comes from the nix store** (ADR-0075, lane 2 per
ADR-0080 — migrated 2026-08-23): `image.nix` builds the portal from this repo with
`dockerTools.streamLayeredImage`, `kokoro-image.nix` and `engine-image.nix` declare the two vendor
engines as `pullImage` recipes (the Higgs engine's own file is bind-mounted, ADR-0085 §3), and the pod
unit `docker load`s each from the nix store. The press moves the portal and Kokoro; the Higgs image
moves only by hand (§`higgs` below). No registry, no CI lane, no deploy
token — the GitLab pipeline, the Dockerfile and the `DOCKER_CONFIG` line all went away with the
migration.

## How it works (a generic core + a thin TTS edge)

The portal core is **engine-agnostic and reusable** — swap the handler and the same queue/API
serves any "submit work → get an artifact" job:

- `app/db.py` — the SQLite (WAL) job queue: a race-safe claim (`UPDATE … WHERE status='pending'`),
  reap-stale-on-startup, numbered SQL migrations. Oriented on the obsidianai processor (ADR-0030),
  kept to the minimum a one-lane portal needs.
- `app/worker.py` — one in-process **serial** worker (`process_one` + a poll loop). CPU-heavy
  synthesis + one lane = the box is protected; quality-over-latency accepts the wait.
- `app/main.py` — the four endpoints (below).
- **TTS-specific surface (the only parts that know it's speech):** `app/handler.py` (POST the text
  to the engine, write the bytes) + `app/targets.py` (the target registry).

## API

| Endpoint | Purpose |
|---|---|
| `POST /jobs {text, target, voice?, format?, model?, filename?}` → `{job_id}` | enqueue a synthesis job |
| `GET /jobs/{id}` → `{status, artifact_ref?, error?, engine?, fault?}` | poll status (`pending`/`processing`/`done`/`failed`); `engine` is set at claim, so a `processing` row already says who is rendering it |
| `GET /jobs/{id}/audio` | fetch the produced audio (for `ephemeral`-target jobs) |
| `GET /health` → `{queue_depth, worker_alive}` | liveness + backlog |

Async submit→poll — the right shape for slow batch, and slower since the card: a render runs at
about **1× realtime** (0.3–0.4× since 2026-10-20, a kernel bug: `hosts/msa2/dgpu.md`) and can
wait its turn for the card behind a transcribe (hours, by decision — [[gpu-job-queue]]).
**wav** is requested by default; per-job `format` overrides
(see Formats below).

## Targets (the registry — `app/targets.py`)

The one place that maps a job's `target` to where the audio lands + how long it lives + the default
voice. v1 entries:

- **`ephemeral`** → `/var/lib/tts/audio` (NVMe), 30 d, fetched back via `GET /jobs/{id}/audio` — the
  Kestra "read me this text" case. `app/kestra-flows/tts-smoke.yaml` takes `model` and `format`
  inputs, which makes it the on-demand prover of either engine and of the transcode.
- **`audiobook`** → `/tank/media/audiobooks` (NAS bind), permanent — one new producer feeding the
  existing Jellyfin/Nextcloud media tree. The `2775`/gid-33 setgid dir gives produced files group 33.
- **`briefing`** → `/tank/media/briefings` (NAS bind), 30 d — the spoken morning report (ADR-0046):
  obsidianai's `briefing_assemble` submits the day's report with a date-stamped `filename` so
  Jellyfin/Nextcloud show names, not job UUIDs; the same artifact is also fetched back via
  `GET /jobs/{id}/audio` for the Matrix voice message.

Artifacts are named `<job_id>.<format>` unless the job carries a **`filename`** (a bare stem —
`[A-Za-z0-9._ -]`, no path separators, no leading dot; the extension comes from `format`). The same
filename **overwrites** — that's what makes a re-submitted daily briefing idempotent; pick unique
stems (dates, titles) when you don't want that.

**Retention is enforced by the box that holds each folder** (ADR-0043 as amended 2026-11-15,
[[audio-ages-out]]): systemd ages its files out by modification time at that box's daily clean, on
the folder's tmpfiles line — msa2 for `ephemeral` (`hosts/msa2/services.nix`), nas for `briefing`
(`hosts/nas/configuration.nix`). The number lives here, in the registry, and `tts-tests` refuses a
rule that disagrees with it, or a target with a retention and no rule (`app/test_retention.py`), so
a new transient target brings its rule in the same change. A job whose audio aged out answers
`410` on `GET /jobs/{id}/audio`. Jellyfin drops a briefing that went at its daily rescan (07:20).

## Using the portal (client onboarding)

Any peer that can reach `scar_tts:8000` is a client. Kestra was the first; obsidianai speaks its
morning briefing (ADR-0046) and, on request, its workspace answers (`!tts`, ADR-0087 — on the
model each room picked for the answer's language, Higgs unless `!tts-eng` / `!tts-ger` say
otherwise, in that model's voice for it); audiobook producers and D&D narration are the same
shape. To onboard a new one:

**1. Mesh access to `scar_tts:8000`** (`netbird/`, ADR-0013):
- a **new** peer → add `srv_acc_tts` to its setup-key `auto_groups` (seeds at enrollment);
- an **already-enrolled** peer (auto_groups are NOT retroactive) → append its peer to the `srv_acc_tts`
  group's declarative `peers` list in `netbird/groups.tf` — the Kestra / `srv_acc_matrix` precedent
  (ADR-0043/0029). One line, no re-key.

**2. Name resolution** (pods have no mesh DNS, ADR-0025):
- a **pod** client → `extra_hosts`-pin `tts` → the tts sidecar's stable mesh IP in its `compose.yaml`
  (the dnd-worker / obsidianai precedent), then call `http://tts:8000`;
- a **host-plane** caller (e.g. a Kestra worker) resolves the split-DNS zone and uses `http://tts:8000`.

**3. Call the contract** — submit → poll → fetch; never expect a synchronous audio response:

```
POST http://tts:8000/jobs   {"text": "...", "target": "ephemeral"}   -> {"job_id": "<id>"}
GET  http://tts:8000/jobs/<id>          # poll until {"status":"done"} (or "failed" + "error")
GET  http://tts:8000/jobs/<id>/audio    # the wav bytes (ephemeral target)
```

Retry a poll or a fetch whose connection drops, and never the submit: sent twice, it renders twice.
A pod's or a container's peer reaches the portal through a NetBird relay (ADR-0068), and a long
render means many polls, so one of them can find its connection closed — obsidianai lost three
voice messages that way before its client retried (`POLL_RETRY` in
`app/obsidianai/src/worker/tts_client.py`).

Pick the **target** by what should happen to the audio:
- **`ephemeral`** — fetch it back via `/jobs/<id>/audio` (kept 30 days): the "read me this text" case
  (a Kestra agenda read-back, an obsidianai voice reply attached to Matrix).
- **`audiobook`** — the portal writes the wav to `/tank/media/audiobooks` (permanent, on the NAS media
  tree); do **not** fetch it via the API — it's already visible to Jellyfin/Nextcloud.
- **`briefing`** — both at once (kept 30 days): the wav lands in `/tank/media/briefings`
  (Jellyfin/Nextcloud) *and* stays fetchable via `/jobs/<id>/audio` (the obsidianai morning report
  fetches it back for the Matrix voice message, ADR-0046). Pass a date-stamped `filename`.

Optional job fields (all default sanely): `model` (`higgs` on the card by default, or `kokoro`;
anything else is a 400), `voice` (a name the CHOSEN engine knows — `boson_mabel`/
`pick_de_prose_04` for higgs, `af_heart` or another that `GET /v1/audio/voices` lists for
kokoro; empty takes the engine's own default), `format` (`wav` default; `opus`/`mp3`/`flac` available on either engine — natively
on kokoro, by portal transcode on higgs).

**Design around these:**
- **One job on the card at a time, estate-wide, in arrival order** ([[gpu-job-queue]], ADR-0083 §4
  amended). The card is shared with whisper, so the Higgs engine takes a numbered ticket from
  `/var/lib/gpu-queue` the moment a request **arrives**, waits its turn — hours behind a transcribe
  is accepted (Daniel), and is **not** what the Kokoro fallback is for — and holds the card until its
  child has exited. The progress file says `waiting_for_card` with `card_queue_ahead` while it waits,
  so the lane alarm and the wall can tell waiting from wedged, and it **keeps writing** through the
  wait — at its start, when the depth changes and every 60 s — so `updated` never goes quiet the way a
  dead engine's does ([[gpu-work-on-the-wall]]). How LONG a job has waited is therefore
  `waiting_since`, never the file's age, and that is what the lane alarm's two-hour bound reads;
  `running_since` is written the moment the turn is ours and the model starts loading. The receipt
  carries `queue_waited_s` and `queue_ticket`. The bake-off rig took no turn, so its card grant is out of its compose since
  the teardown ([[tts-bakeoff-teardown]]); a future round puts it back only together with a turn
  (`tools/bakeoff/README.md`).
- **One serial lane, FIFO.** Jobs run one at a time; a long job (a whole audiobook) blocks shorter ones
  behind it. Submit short text from interactive clients; expect queueing for batch. A wedged job is
  caught by the `services_tts-lane` Gatus alarm (ADR-0043 wedged-lane compensator) — which since
  2026-09-12 reads the card engine's **progress file** rather than a wall clock, because at ~1×
  realtime a long audiobook and a wedged render look identical on a clock, and a job waiting its
  turn for the card looks like neither (`hosts/msa2/tts-lane-check/`, ADR-0085 §7). The same row
  goes red when the last finished Higgs job was slow: past 120 s to load its model, or below 0.6×
  realtime on 30 s of audio or more. It stays red through a pod restart, until the next job runs
  at a healthy speed.
- **Be best-effort.** A TTS failure must not break the client's primary job (obsidianai still sends its
  text reply if the synth fails).
- **Lift, don't reinvent.** whisper is the same S2S submit-poll shape — a `tts_client.py` is the mirror
  of the existing `whisperclient.py` (`app/obsidianai/src/…`, `app/dnd-worker/app/whisperclient.py`).

**Worked example:** `app/kestra-flows/tts-smoke.yaml` — the canonical client (submit → poll → done), the
first thing to copy.

## Engines — two of them, in one netns

The pod runs **two** OpenAI-`/v1/audio/speech` engines on loopback: `kokoro` on `:8880` and
`higgs` on `:8881`. Neither is a mesh surface — the ACL opens only the sidecar's `:8000`.

### How a job reaches one of them — `model`, and nothing else

The portal maps the job's **`model`** to an engine (`app/tts/app/engines.py`), which is
ADR-0043's own noted "multi-engine, routed on the job `model` field", built at last:

| `model` | engine | default voice | emits |
|---|---|---|---|
| *absent* → **`higgs`** | the card (`:8881`) | `boson_mabel` | **wav only** — the portal transcodes the rest |
| `kokoro` | the CPU (`:8880`) | `af_heart` | wav, mp3, opus natively |

- **An unknown `model` is a 400 at submit**, never a quiet redirect to the default: the two
  engines answer in *different voices*, so rendering a typo elsewhere would hide a client bug
  behind audio that merely sounds wrong.
- **The voice is per engine, and that is not a convenience.** Higgs clones from a named clip in
  `/tank/tts/voices` (it ships no voice at all); Kokoro selects one of ~60 baked into its
  image. Neither recognises the other's names. Resolution order: the job's `voice`, then the
  target's if it pins one (none does today), then the engine's own.
- **German text names its voice**: `"voice": "pick_de_prose_04"`. There is no language
  detection and that is deliberate (ADR-0085 §6) — the briefing translates its German items
  and is read in English, exactly as before.

> **There is no automatic fallback between the two, and that is a decision** (Daniel,
> 2026-09-12; ADR-0085 §5 amended back onto ADR-0083 §3's default). A card refusal **fails the
> job** with the reason in `error` and `fault: engine`, because Kokoro's answer is a *different
> voice* — degrading to it silently means a briefing that arrives sounding wrong. Kokoro is
> reached by an explicit `model: kokoro` on a resubmit: the lane for *"we are wedged and need
> to reprocess or unwedge right now but explicitly"*. Since 2026-11-06 it is also a standing
> choice made for speed — an obsidianai room's `!tts-eng kokoro` / `!tts-ger kokoro` (ADR-0085
> §8 amended; Daniel: *"in this case we adjust simply for speed. I think the old adr was too
> harsh."*). Either way a person chose it; the portal never does.
>
> **A failure is not silent, though.** `GET /jobs/{id}` carries `engine` and `fault`
> (`engine` | `caller` | `portal`), and the `services_tts-lane` Gatus row goes **red for 30
> minutes on an `engine` fault only** — a client's own bad request fails its job and pages
> nobody (`hosts/msa2/tts-lane-check`).

### Formats — the engine answers wav, the portal converts

The card engine's image carries no ffmpeg [measured 2026-09-12] and installing one would cost
the property it was chosen for, so it answers **WAV** with the stdlib and `app/tts/app/
transcode.py` converts with nixpkgs' **ffmpeg-headless** from this repo's own image — where it
autoupdates with the flake. `opus`, `mp3` and `flac` are declared; anything else is a 400
rather than a guess. The `.opus` name is load-bearing: libopus in an Ogg container is what a
Matrix voice message wants (MSC3245) and what Kokoro produced natively before, so nothing
downstream changed. Kokoro's own formats are passed straight through and never re-encoded.
`checks.tts-tests` transcodes a real WAV and asks `ffprobe` what came out, so a nixpkgs pin
that ever loses an encoder reds in the gate rather than at 07:00 on a briefing.

### `higgs` — Higgs TTS 3 on the R9700 (ADR-0085)

The community transformers port `multimodalart/higgs-audio-v3-tts-4b-transformers` with
`bosonai/higgs-audio-v2-tokenizer` as its codec, bf16 on the card. It has **no built-in voice at
all**: every render clones from the registry below.

**The image is AMD's vLLM build, verbatim, used as a python environment** — never as a server
(`engine-image.nix`). The estate installs **nothing** into it; `app/tts/engine/` is bind-mounted
in read-only, which is also why an engine edit costs a pod bounce instead of re-loading 89.4 GB
through `docker load`. Which vendor image was chosen by measurement, not taste: the ROCm
generation decides the speed (0.893× against 0.504× on identical work), and the full table is in
ADR-0085. What the image does *not* carry — ffmpeg, soundfile — is why the engine reads and
writes WAV with the stdlib and the portal will do the transcoding.

**Updates: the image moves by hand, never by the press** (Daniel, 2026-09-13: *"Updates that dont
break the setup or are needed for security."* — ADR-0085 §3). A new runtime can break the engine
with no gate noticing, since the model port leans on transformers internals, or change how it
sounds; and with text as its only input, a localhost-only door and no capabilities, security
rarely needs a move. So it moves when a security fix reaches that surface, or when Daniel picks a
newer runtime and has listened to it. The model and codec never moved by press either: they are
fixed snapshots in `/var/lib/tts/model-cache`, read offline. What a hand move costs — and the
converge load nobody has timed yet — is in `engine-image.nix`'s header.

**The model lives in a child process that exits** (ADR-0083 §2): spawned on the first render,
told to quit **at the end of that render** (`GPU_HOLD_MIN=0`, ADR-0083 §2 amended — nothing stays
loaded between jobs), and its exit is what closes the HIP handles so the card can sleep. An idle container with no child is healthy by design — that *is* the card asleep.
[measured 2026-09-12] the child's exit drops the card's `runtime_usage` within 5 s, 0 protection
faults, and a container exit leaves it `suspended` in 20 s when nothing else holds it.

**There is no CPU fallback here, and that is deliberate**: Higgs on msa2's CPU runs at 0.024×
realtime — an absent service, not a degraded one. So the engine *refuses loudly* instead: no
grant, no hold, no root port, no reachable card queue, no registry or no weights and it will not start; a card failure at
load or mid-render latches for the life of the process and every request answers **503** with the
reason (`X-TTS-Engine-Refused`), which the portal will turn into a **failed job** carrying that
line — never into a quiet Kokoro render (ADR-0085 §5 as amended).

**Every refusal is a status the caller can act on, and two of them were bare 500s** before they
were fired on purpose: a reason containing an em dash (headers are latin-1, so building the 503
raised inside the 503) and a card queue that had gone away at runtime (`Turn.take()` unwrapped).
Both now answer 503 with the reason, and both are pinned by `engine/test_main.py`. A **400** is
the other half of that contract and means the *caller* asked wrongly — a voice that is not in
the registry, a `response_format` other than `wav` — so it must never look like a card fault.

**Long text is split and guarded here, not in the portal** (ADR-0085 §4, [[tts-text-splitter]]):
pieces of ≤300 characters at sentence ends, joined with 0.35 s of silence; each piece gets a token
cap sized to its text, a spoken-seconds verdict and up to two re-seeded retries, and the trailing
silence is trimmed. The German ordinal-date rule is **narrower** than the bench's — a number
before a German month name, so "den 15. September" stays whole while "we leave by 10." splits
normally. The portal keeps ADR-0043's engine-agnostic whole-text contract, and Kokoro, which
copes, keeps needing no splitter.

**What it writes:** the answer (WAV, 24 kHz mono) and one small progress file,
`/var/lib/tts/state/engine.json` (`tts-engine/v1`), rewritten atomically as each piece finishes and
on the card queue's heartbeat while it waits — the evidence the lane alarm keys on, because below 1×
realtime a wall-clock ceiling calls every long audiobook wedged. **The wall reads it too**
([[gpu-work-on-the-wall]]): hoststats joins it to the portal's one `processing` row and draws each open
job as a lane — `queue → card → render` counted in pieces for Higgs, `queue → render` for Kokoro,
which writes no progress and therefore orbits with elapsed time. An obsidianai answer read aloud
and the morning briefing also fill their strips' `speak` stations from the same read, finding their
rows by the name the render goes by — `speak_reply-<job id>` and `<date>_morning-briefing`
([[hub-oai-speak-stage]], [[hub-briefing-speak-stage]]). The job's text never leaves the DB. `GET /health` carries the same facts plus the last render's receipt
(ADR-0083 §5: device, realtime factor, VRAM from `/proc` fdinfo, the AER delta, whether the render
woke the card).

**Measured on the briefing** (2026-09-12, this engine through its own door, whisper's child
resident beside it): 1 521 characters → 9 pieces → 121 s of audio in 119.8 s, **1.01× realtime**,
peak VRAM 9.4 GiB, AER delta 0, every piece accepted on its first attempt. A cold first render
pays ~8 s of model load and the port's first-chunk warmup on top.

### `kokoro` — Kokoro-82M on the CPU

`ghcr.io/remsky/kokoro-fastapi-cpu` (Apache-2.0), the vendor's image verbatim as a `pullImage`
recipe (`kokoro-image.nix`) whose tag names its version where the old `:latest@sha256:…` line hid
it. The model is **bundled** in the image (no HF download, no cache mount). CPU-only (msa2's iGPU
is video-only, ADR-0039) and fast — ~10× realtime. Default voice **`af_heart`**; the voices that
ship in the image are what `GET /v1/audio/voices` lists, and none of them is German [measured
2026-11-06, v0.9.2] — so an obsidianai room that has Kokoro read German hears `af_heart` mangle it,
which Daniel accepted.

**Why this stays a vendor image, when `python3Packages.kokoro` is right there in the pin:** that
package is the *library*; what runs here is remsky's FastAPI **server**, which upstream ships only
as an image. Building it ourselves was measured and would have worked (2.6× realtime, 3.25 GiB
closure, weights loadable straight from the store) — it was rejected because it meant authoring the
upstream's missing server and moving onto a library dormant since 2025-08-06. That is also what puts
the whole pod in lane 2: one netns is one runtime, so the least nix-native member decides
(ADR-0080). **The press moves both engine images** on every run by their version tags
([[press-recipe-versions]] part 2) — against versions you can read. Each recipe carries its exact
prefetch command, including the flags whose absence produces a hash mismatch.

Kokoro's original choice came out of a live A/B (ADR-0043 amendment): Chatterbox was underwhelming
and Orpheus-3B too "synthy". It keeps two jobs under ADR-0085: the explicit manual lane, and the fast
path for anything that wants speed over voice — since 2026-11-06 any obsidianai room that picks it
for a language (§8 amended). Its jobs still queue behind whatever is ahead of them in the portal's
one worker, a Higgs render waiting for the card included (Daniel's call: no lane of its own).

## Voices (the registry — `/tank/tts/voices/`)

A voice is **one clip plus its exact transcript** — `<name>.wav` + `<name>.txt` — because the card
engine clones rather than selects: it has no built-in voices at all. The registry lives on the NAS
(dataset `tank/tts`, declared in `hosts/nas/tank.nix`), is read-only to the engine, and is **never
in this repo** — above all the two clips that are Daniel's own voice. `voices/src/` keeps the full
recordings the 20-second cuts came from, each with its exact transcription beside it
(`<name>_source.txt` — the passage he read). `voices/pool/` keeps the bake-off's 62 reference voices,
a clip and a transcript each, kept at Daniel's word when the rig was torn down; their provenance is
[`tools/bakeoff/records/pool/`](tools/bakeoff/records/pool/README.md). Neither folder is a voice a
job can name: the engine reads only the top level.

| voice | what it is | licence / provenance |
|---|---|---|
| `pick_de_prose_04` | **every German text.** A voice Higgs invented with no reference, cut from a round-1 render of a public-domain Kafka passage (13.4 s) | nobody's recording — licence-free by construction |
| `boson_mabel` | **every English text.** The vendor's published prompt clip (11.0 s) | Boson AI, Apache-2.0 |
| `daniel_de`, `daniel_en` | Daniel's cloned voice, **only where he asks for it** — neither pipeline's default (his word: *"Overall I dislike my own voice for my briefings etc."*) | his own 2026-09-11 recordings; never leave the NAS and his own Nextcloud folder |

Both stock voices were chosen by ear over three blind sittings, and the audio evidence is
[`tools/bakeoff/records/`](tools/bakeoff/README.md) — the scores, not the clips.

**Adding one** is a copy, not a deploy: put `<name>.wav` and `<name>.txt` in `/tank/tts/voices/`
(the transcript must be *exactly* what the clip says, and the clip must never be a piece of the text
it will later read — a Higgs reference cut from a text parrots that text), then name it as the job's
`voice`. Record what it is and where it came from in the table above in the same change. A pool
voice is promoted the same way — its pair copied up from `pool/`, and its transcript checked against
what the clip really says first (a `pick_*` or `cast_*` transcript is the text Higgs was *asked* to say).

## Judging an engine — the bake-off rig (`tools/bakeoff/`)

The speech engine search of September 2026 ([[tts-engine-search]], epic [[tts-future]]) renders one
listening set with every candidate on msa2's card, screens the renders by numbers and puts them in
front of Daniel blind. Its rig and every round's records live in
[`tools/bakeoff/`](tools/bakeoff/README.md) — the transcription bake-off's mold; its scratch on
msa2, its images and its weights went when the epic closed ([[tts-bakeoff-teardown]]), so a new
round starts from nothing. It is a measurement receipt, not part of this pod: nothing here reads it,
and it sits under `tools/` so it cannot rehash the pod's source.

## Storage

- `/var/lib/tts/{db,audio}` — queue + ephemeral output (msa2 NVMe hot tier, ADR-0014). `tmpfiles`
  in `hosts/msa2/services.nix`, whose `audio` line also ages the output out (Targets, above).
  (Kokoro bundles its model in the image — no weight cache.)
- `/var/lib/tts/model-cache` — the Higgs engine's weights (the port and its codec, ~9.5 GB), seeded
  once by a local copy and mounted read-only as `/models`; reconstructible by re-download, so
  backup-exempt (ADR-0083 §6). Declared by a `tmpfiles` line AND mounted by the compose, so both
  sides can see it — the lesson of the Chatterbox cache that sat here undeclared and unmounted from
  the ADR-0043 A/B until it was deleted by hand on 2026-08-23. `/var/lib/tts/state` beside it holds
  the engine's progress file.
- `/tank/media/audiobooks` — permanent audio (NAS mirror, bind-mounted rw). **Pre-create it before
  the first run** (else the bind is an empty `root:root` dir the pod can't populate cleanly):
  `mkdir /tank/media/audiobooks && chown 33:33 /tank/media/audiobooks && chmod 2775 …` (or add a
  `datasets."media/audiobooks"` to `hosts/nas/tank.nix`, the `tank.media` precedent).
- `/tank/media/briefings` — the morning-report audio (NAS mirror, bind-mounted rw), aged out after
  30 days by nas itself (Targets, above). Same pre-create recipe as audiobooks (`33:33`, `2775`).

## Secrets

The only secret is the NetBird setup key. After the cycle-1 tofu identity applies, create it:

```
sudo manamesh-tofu output -raw setup_key_tts        # on the applier (forgebee)
sops app/tts/secrets.yaml                            # add:  tts_nb_setup_key: <the key>
```

`.sops.yaml` auto-covers `app/tts/secrets.yaml`; if the recipient set changes, re-key it the way
`docs/runbook-sops.md` says ("When a recipient changes"). The engine is fully local → **no API keys.** (`hosts/msa2/services.nix`
templates `NB_SETUP_KEY` into the sidecar.)

## Backup (ADR-0011 / onboarding §10) — one source: the voices

**The voice registry is backed up; nothing else here is** (changed 2026-09-12, ADR-0085 §2 — this
service was fully exempt until then). `modules/backup-jobs.nix` carries `tts = { nasPaths = [
"/tank/tts" ]; at = "03:44"; }`: a nas-resident snapshot, no msa2 source, the pod stopped for the
window like every other job's (a render in flight is requeued by reap-on-startup).

Everything else stays reconstructible, for the reasons it always was: the queue DB + `ephemeral`
audio are re-submittable jobs (the obsidianai/ytqueue precedent), the permanent `audiobook` audio on
`tank/media` is mirror-protected + re-synthesisable (the jellyfin/ytqueue stance), the model weights
re-download, and both images rebuild from the repo — the portal from its source, an engine from its
declared `pullImage` recipe.

**Why the voices are the exception**: Higgs ships no voice of its own, so a named voice *is* the
service's identity — and `pick_de_prose_04` is a voice the model invented on one passage in
September 2026, not a thing that re-derives. It is the estate's first artifact to earn ADR-0083 §6's
tank archive.

## First deploy / verify

1. `tofu` cycle 1 applies the mesh identity (`scar_tts`, `srv_acc_tts`, the policy, the key).
2. Create `secrets.yaml` (above); pre-create the NAS audiobooks dir.
3. Cycle 2 deploys the pod. From msa2 over the mesh: `POST /jobs` → poll `GET /jobs/{id}` →
   `GET /jobs/{id}/audio` yields a playable wav file (voice `af_heart`).
4. A wedged long job blocks the single lane → a **queue-depth / oldest-running-age ntfy alarm** is
   the follow-up (the ytqueue wedged-lane compensator); "alert me, I cancel" in v1.

<!-- graph:begin -->
## Estate graph

- Consumed by: [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
