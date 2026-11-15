# 43. tts: a self-hosted text-to-speech job portal on the mesh

- Status: Accepted
- Date: 2026-06-30
- Deciders: Daniel
- Amended: 2026-07-02 — the engine is **Kokoro** (upstream, Renovate-pinned), not the first-party Chatterbox build; default voice `af_heart`; output is **wav**. See the Amendment.
- Amended: 2026-11-15 — **retention is enforced**, by the box that holds each target's folder, and the registry keeps the number. See the Amendment (2026-11-15).
- Plan: `docs/plan-tts-portal.md` (the implementation roadmap + build starting-position this ADR records)
- Anchors: 0030/0038 (the obsidianai job-queue **processor** — the pattern lifted here), 0042 (ytqueue — the "one portal, many clients hit the same source-agnostic API" *exposure* precedent), 0027 (whisper — the speech-engine pod shape; TTS is its mirror)

## Context

The estate wants self-hosted **text-to-speech**. The shaping decision (with Daniel, 2026-06-30) is
**not** "give Kestra a voice" but a first-class **TTS portal**: a service that owns an engine **+ its
own durable job queue + a source-agnostic submission API**, of which Kestra (ADR-0041) is merely the
*first* client. obsidianai voice replies (the `messages.tts_audio_path` / `jobs.type='tts'` hooks
already stubbed into ADR-0030's schema but never built), an "audiobook" surface feeding Jellyfin /
Nextcloud (ADR-0040), and D&D narration are all later clients of the *same* API — "it will be used in
many more ways," so the queue must live in the **portal**, not in each consumer.

Two estate facts make this cheap rather than greenfield:

1. **The estate already has a mature job-queue processor: obsidianai** (ADR-0030, generalised into
   "the estate's repo-jobs portal" by ADR-0038). `app/obsidianai/src/` is a proven **SQLite job
   queue** (`jobs`: pending→processing→done/failed; `claim_job` via a guarded
   `UPDATE … WHERE status='pending'`; FIFO `ORDER BY created_at ASC`; `retry_count`;
   `reap_stale_processing_jobs` on startup) driven by a **serial polling worker**, behind a
   `POST /jobs` API + a handler registry. The TTS portal **lifts that processor** and swaps the
   handler from "agentic Claude Code over a vault" to "synthesise text via a TTS engine." (The
   *network* shape is NOT obsidianai's — obsidianai is an outbound, no-inbound bot; the TTS portal is
   reached *inbound*, so its exposure follows whisper/ytqueue, below. obsidianai is the **processor**
   anchor, not the exposure anchor.)

2. **The engine question is bounded and CPU-only.** No audio ever leaves the box (the ADR-0035
   no-third-party-custody posture; the audio of personal notes and campaigns stays in-house exactly as
   whisper keeps STT in-house), so the engine is open-weight + local. msa2's iGPU is VAAPI-**video**-only
   (ADR-0039), so — like whisper — TTS is **CPU-bound** on the Ryzen. Among open models that run on CPU
   (mid-2026): the absolute naturalness leaders (Fish S2 Pro, Orpheus-3B) are GPU-class and out; the
   CPU-runnable naturalness ceiling is **Chatterbox** (Resemble AI, MIT, 0.5B, voice-cloning, beat
   ElevenLabs in blind tests) and **XTTS-v2** (the proven cloner, CPU RTF ≈ 1.4, non-commercial licence
   — fine for a personal estate); the speed floor with near-top naturalness-for-narration is
   **Kokoro-82M** (Apache-2.0, ~2× real-time on CPU, no cloning). Daniel's spec: **quality over
   latency, maximum naturalness, cloning a bonus.**

## Decision

Add **`tts`** as a per-service pod on msa2 (ADR-0003) — a **TTS job portal** built on the obsidianai
processor pattern, with a swappable speech **engine** behind it.

- **The portal = the obsidianai processor, lifted.** A thin custom app (`app/tts/`, pipeline-built per
  ADR-0017/0025 + pin-bot ADR-0031) carrying obsidianai's **SQLite queue + serial FIFO worker +
  claim/reap/retry** (`app/obsidianai/src/db/database.py` + the `main.py` polling loop) — minus
  Matrix / Claude / FTS, plus a `tts` handler. **One lane** (the obsidianai serial worker = ytqueue
  `MAX_WORKERS=1`): TTS is CPU-heavy, one lane protects the box and is simplest, and quality-over-speed
  accepts the latency.
- **Source-agnostic submission API** (the contract every client codes against, forever):
  `POST /jobs {text|ssml, voice, target, format?, model?}` → `{job_id}`; `GET /jobs/{id}` → status +
  artifact ref; `GET /jobs/{id}/audio` → the blob. Async (submit→poll), the obsidianai job shape —
  the right fit for batch.
- **The engine is a swappable, co-located container speaking OpenAI `/v1/audio/speech` over loopback.**
  The portal worker POSTs to `http://127.0.0.1:<engine>/v1/audio/speech`; the engine is a separate
  container in the same netns (ADR-0003), running **`devnen/Chatterbox-TTS-Server`** (OpenAI-compatible
  API + voice-cloning + audiobook chunking + a first-class CPU path). It publishes **no official image**
  (the CPU path ships as a local `build:`), so — *unlike* the jellyfin/vaultwarden upstream-pin pattern —
  the engine is a **first-party pipeline-built image** (ADR-0017/0025), digest-pinned by the pin-bot
  (ADR-0031) exactly like the `tts-app` image. **Swapping engines = swap that one container** (Kokoro via
  `Kokoro-FastAPI`, also OpenAI-compatible, which *does* ship an official image → Renovate-pinnable) + the
  `voice`/`model` defaults; the loopback contract and every client are untouched. **Default engine:
  Chatterbox** (naturalness + MIT + cloning); the intermediate speed rung is Chatterbox **Turbo** (an
  in-container model swap), then **fallback: Kokoro** if CPU speed disappoints — a backend swap, not a
  redesign.
- **`model`/`voice` is a per-job field** mapped — together with the output destination — by a
  declarative **target registry** (the one source of truth that submission *and* retention/prune both
  derive from): per-job `target` → (output location, retention, default voice/engine). First targets:
  `ephemeral` (portal NVMe, fetched via the API, short retention — the Kestra agenda-read case) and
  `audiobook` (a `tank/media/audiobooks/` subtree on the NAS, permanent or age-pruned — consumed by
  the existing Jellyfin `:ro` mount + Nextcloud; "one new producer feeding existing consumers").
- **Exposure: S2S first** (the whisper shape — sidecar + app + engine, **no nginx, no DNS, no TLS**).
  The first client (Kestra) is a machine; clients reach the portal on the sidecar's mesh IP. The pod's
  identity `scar_tts` is **key-seeded** (the new tts setup key's `auto_groups` — the whisper precedent
  for a *new* peer, ADR-0027); the one-way policy is `srv_acc_tts → scar_tts:<port>`. Kestra's worker
  calls it with `io.kestra.plugin.core.http.Request` from the *worker* netns (the `matrix-notify.yaml`
  precedent). Because **Kestra is already enrolled** — and `auto_groups` seed only at registration, never
  retroactively — its membership in `srv_acc_tts` is declared as a **`peers` list on the group** (the
  `srv_acc_matrix` precedent, ADR-0013/0041), *not* by editing the kestra setup key. **A human WebUI is
  the named H2S upgrade** (add nginx +
  `acc_tts` + DNS + a Gatus probe — the jellyfin/ytqueue launch-then-expand posture, ADR-0040/0042),
  deferred until a submit/status surface is actually wanted; the engine image's own WebUI stays
  internal/off until then.
- **CPU-pinned, fully local, secret-less.** `cpuset`/`mem_limit` clear of whisper's `0-7` (ADR-0014);
  the engine downloads weights once into a NVMe model cache (`/var/lib/tts/...`, the whisper HF-cache
  precedent). No API keys — the only secret is the sidecar setup key (`app/tts/secrets.yaml`, ADR-0009).
- **Backups: none (ADR-0011 exemption).** Queue DB + ephemeral audio on msa2 NVMe are
  **reconstructible** (jobs are re-submittable — the obsidianai + ytqueue precedent); the model cache
  re-downloads; permanent audio on `tank/media` is mirror-protected + re-synthesisable (the
  jellyfin/ytqueue stance). Recorded in `app/tts/README.md` (onboarding §10).
- **Rollout** via the reusable cycle: **tofu identity → nix pod** (no DNS cycle while S2S, the whisper
  shape); the DNS cycle is added with the H2S WebUI upgrade.

## Consequences

- The estate gains a reusable TTS primitive: one portal, one API, many future clients (Kestra now;
  obsidianai voice replies, audiobooks, D&D narration later) — no new queue per consumer. The
  whisper↔tts speech pair is symmetric (STT engine / TTS portal).
- The engine is genuinely swappable: Chatterbox→Kokoro→XTTS is a pinned-container change behind a
  stable loopback contract; **only voice *identity* is non-portable** (Kokoro cannot reproduce a
  Chatterbox clone) — so pin the engine for any content where the voice itself is load-bearing.
- Chatterbox's **real CPU throughput on msa2 is the one unmeasured number** — async batch + the cheap
  swap make "ship and measure live" safe (no benchmark gate required), but a wedged long job blocks the
  single lane → a **queue-depth / oldest-running-age ntfy alarm** (the ytqueue wedged-lane compensator)
  is the follow-up; "alert me, I cancel" in v1.
- One always-on pod, one mesh peer (`tts`), one `srv_acc_tts` grant; no DNS record, no Gatus probe, no
  secret beyond the setup key, no backup source — until the H2S upgrade adds the human-facing trio.
- In-app/engine config (voice packs, cloned-voice samples, chunking/format presets) is **not
  declarative** (the jellyfin/ytqueue precedent) — set once and recorded in `app/tts/README.md`.

## Alternatives considered

- **A dumb stateless engine + the queue in each consumer** (the first sketch) — rejected by Daniel: a
  first-class portal with its *own* queue is reused by many clients without rebuilding the queue each
  time. The durable queue belongs in the portal.
- **A Kestra-native flow shelling out to a TTS CLI** ("Kestra voice") — rejected: Kestra's script
  tasks run `--network none` (ADR-0041) and could not serve other clients; it is a point solution, not
  the reusable portal the estate wants. Kestra is a *client*, not the owner.
- **Anchor on ytqueue rather than obsidianai** — ytqueue is the right *exposure* precedent (a portal
  many clients hit on one API), but its processor is thin; obsidianai is the more mature **processor**
  (handler registry, claim/reap/retry) and is the code actually lifted.
- **Engine in-process (the whisper pattern: import the model)** — rejected: it couples the portal image
  to one engine's Python deps and makes swapping a portal rebuild; a separate OpenAI-compatible engine
  container keeps the portal engine-agnostic and reuses upstream engine servers as-is.
- **Cloud TTS (ElevenLabs / OpenAI / Fish API)** — rejected: it reverses the estate's
  no-third-party-custody posture (ADR-0035); the audio of personal notes and campaigns stays on-box,
  exactly as whisper keeps STT in-house.
- **Orpheus-3B / Fish S2 Pro as the engine** — the genuine open-naturalness ceiling, but GPU-class;
  parked behind the same "revisit if msa2 gets a discrete GPU" trigger ADR-0039 already names for AV1
  encode.
- **The iGPU for inference** — N/A: the Radeon 610M is a VAAPI *video* engine, not an ML compute path
  (ADR-0039); TTS stays CPU like whisper.

## Amendment (2026-07-02): the engine is Kokoro, not Chatterbox

The Decision picked **Chatterbox** (first-party built) as the default engine, with Kokoro named only
as the speed fallback. A live evaluation on real content — a D&D session note + article paragraphs,
synthesised through the running pod — reversed that:

- **The use case sharpened** (Daniel): the portal is for **generating audio to listen to** (audiobooks,
  note/article narration), **not** conversational ("I don't want to talk to my AI, just generate audio
  to listen to"). So latency is irrelevant and pure naturalness is the only axis — heavy CPU models
  were fair game.
- **Chatterbox** (turbo ~1.3× RT; base ~2.6×): "happy but unimpressed" — base sounded *more* synthetic
  than turbo. Its `chatterbox-multilingual` is bug-blocked on CPU (an upstream `mtl_tts.py` `torch.load`
  missing `map_location='cpu'`; a 2-line patch fixes it), and its non-English needs a native reference
  voice anyway — so multilingual is parked.
- **Orpheus-3B** (the LLM-based naturalness frontier, run on CPU via `orpheus-cpp` = llama.cpp + SNAC,
  ~7× RT): the best inflection/flow, but a distinctly "synthy" timbre even at Q8 across every voice —
  rejected. (Watch-out found in passing: `orpheus-cpp 0.0.3` defaults `lang="es"`, silently pulling the
  Spanish model.)
- **Kokoro-82M** (`ghcr.io/remsky/kokoro-fastapi-cpu`, Apache-2.0, OpenAI-compatible, ~10× *faster* than
  RT): the **cleanest voice on CPU** to Daniel's ear — flatter prosody than Orpheus, but cleanliness was
  the deciding axis. **Chosen**, voice **`af_heart`**.

**What changed in the repo:** the first-party `tts-engine` (Chatterbox) container becomes the upstream
**`kokoro`** container (ghcr.io, Renovate-pinned tag+digest — ADR-0010, *no* CI build); `app/tts/engine/`
+ its two GitLab-CI jobs + its pin-bot `PIN_MAP` entry are removed. `tts-app` stays the one first-party
image. Portal defaults move to Kokoro: `TTS_ENGINE_URL` → `:8880`, `default_model` → `kokoro`,
`default_voice` → `af_heart`, and **output is now `wav`** (was opus) — lossless + universal for listen-to
audio, per-job `format` still overrides. Kokoro bundles its model in the image, so the
`/var/lib/tts/model-cache` tmpfiles dir is dropped.

This **vindicates** the swappable-co-located-engine-behind-the-loopback-OpenAI-contract decision: the
whole reversal was a one-container swap, with every client and the entire portal core untouched. A
future higher-quality CPU engine (or a GPU one, if msa2 ever gets a dGPU — ADR-0039) is the same swap;
and a multi-engine "fast Kokoro + a quality engine, routed on the job `model` field" is a noted later
option (Chatterbox and Orpheus were both A/B'd this way with zero portal changes).

## Amendment (2026-11-15): retention is enforced, by the box that holds each folder ([[audio-ages-out]])

The registry declared each target's retention and nothing enforced it: on 2026-11-15 the
`ephemeral` folder held renders back to the portal's first week, and the briefings went back to
July ([[audio-retention-gc]]).

- **The box that holds a target's folder ages its files out**, with systemd's tmpfiles age at that
  box's daily clean, by modification time alone: `ephemeral` on msa2 (`/var/lib/tts/audio`,
  `hosts/msa2/services.nix`), `briefing` on nas (`/tank/media/briefings`,
  `hosts/nas/configuration.nix`), where the dataset is local and no root walk crosses NFS.
  `audiobook` stays permanent.
- **The number stays in the registry** (`app/tts/app/targets.py`), and that is how "derive" in the
  Decision reads now: `tts-tests` holds every target to a rule of its age on the folder flake.nix
  names for it, a permanent target to none, and reds a target with a retention and nothing to
  enforce it (`app/test_retention.py`). A retention changes in the registry and on its rule, in one
  change.
- **30 days for both** — Daniel: *"30d can be the default for gc. Dont see many benefits of going
  shorter."* `ephemeral` was declared at 7.
- A job whose audio aged out answers `410` on `GET /jobs/{id}/audio`, as it already did for a
  missing artifact. Jellyfin drops a briefing that went at its daily rescan (ADR-0064's backstop).

Considered and not taken: **the portal pruning its own folders in-process** — the Decision's literal
shape, but new code with no alarm of its own, where a cleaner that fails on either box is already a
failed unit in that box's health push; **ytqueue's prune** for the briefings — a host-root walk over
NFS, under a unit named for another service.
