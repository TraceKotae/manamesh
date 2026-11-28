# app/whisper — custom Whisper transcription server (S2S)

OpenAI-compatible `POST /v1/audio/transcriptions` around faster-whisper's
`WhisperModel.transcribe()` — deliberately NOT `BatchedInferencePipeline`, so the
temperature-fallback anti-hallucination mechanism keeps working (the entire reason this
server exists instead of an off-the-shelf one; the speaches predecessor lost it).

**Class: S2S** (onboarding §0): sidecar + app, **no nginx, no DNS record, no TLS** — workers
call the sidecar's mesh IP on `:8000` over the WireGuard-encrypted mesh; access is the
`srv_acc_whisper → scar_whisper:8000` policy. **The estate's first GPU consumer** since
2026-09-09 (ADR-0084, the engine section below). The first **store-built** image (ADR-0075,
since 2026-08-18; previously the first pipeline-built one, ADR-0017/0025): `image.nix` is a
`dockerTools.streamLayeredImage` derivation, the pod unit docker-loads it at start and
compose interpolates `${WHISPER_IMAGE}` — no registry, no digest pin, no deploy token. The
test suite gates in `nix flake check` (`whisper-tests`), against the same python env the
image ships.

## The engine: the card first, the CPU as the loud fallback ([[whisper-card-lane]], ADR-0084)

Since 2026-09-09 the model no longer lives in the server process. `app/engine.py` spawns
a **child process per residence** — large-v3 **fp16 on the R9700** with
`CT2_CUDA_ALLOCATOR=cub_caching`, or **float32 on the CPU** — on the first job, and tells
it to quit **at the end of that job** (`GPU_HOLD_MIN=0`, declared once in
`hosts/msa2/dgpu.nix`, ADR-0083 §2 amended). The child's exit closes every handle and the card
sleeps ~5 s later; a child whose parent dies exits on the closed pipe. The front keeps the
door, the FIFO queue, `/health` and the job file, and the child streams every decoded
segment back — so the wall's progress lane reads the same file on either device.

- **Routing (GPU > CPU)** is one function, `engine.route`: the card, unless the operator's
  sentinel `refuse-card` exists in the state dir (`touch /var/lib/whisper/state/refuse-card`
  on msa2 — the kill switch for a suspect card; remove it and the next job is back on the
  card), or the card **refused earlier in this process's life**, or `WHISPER_DEVICE=cpu`.
- **A refusal** is any error or death of a card child — the render node missing under the
  name ROCr opens (the compose target is the kernel name the unit resolves before each start,
  `GPU_RENDER_NODE`, so a restart of the pod resolves it again; the engine checks KFD's minor for the
  card's address first), HIP failing to load, a page fault mid-job. The job re-runs **once**
  on a CPU child and the refusal **latches until the pod's next start** (never a retry into
  a wedged card, dgpu.md rule 3). Never silent: `job.device`/`job.fallback`, `last.*`,
  `/health.engine.card_refused`, and hoststats turns it into a degraded note on the wall.
  A job failing for its own reasons (bad audio) is the caller's 500 and blames nothing.
- **One job on the card at a time, in arrival order** ([[gpu-job-queue]], ADR-0083 §4
  amended). The card is shared with the speech engine, so a card job takes a numbered ticket
  from `/var/lib/gpu-queue` the moment it **arrives**, waits its turn, and holds the card until
  its child has exited — nothing is loaded between jobs. A wait can be long and that is
  accepted (Daniel): a transcribe ahead of you is not a reason to fall back, and the job file
  says `waiting_for_card` with `card_queue_ahead` so a wall can tell waiting from wedged. A
  wait **keeps writing** the file — when it begins, when the depth changes and every 60 s
  while it lasts — because a file that stops moving for 10 min reads as a whisper that died
  ([[gpu-work-on-the-wall]]); `waiting_since` is the wait's own start and `running_since` the
  decode's, the clocks a reader uses for "how long". The
  receipt carries `queue_waited_s` and `queue_ticket`. `flock` makes it sequential — the
  kernel's half — and the ticket order makes it FIFO, cooperatively.
  - **A CPU job takes no turn**, and a fallback mid-job gives the turn back before it starts
    decoding: a CPU decode can run for hours and must not hold a card it never touches.
  - **A queue this pod cannot reach is a card it cannot have**, so it latches the refusal and
    takes the CPU — for the rest of the container's life, which is exactly the fault's own
    lifetime: the queue is a bind mount, and a bind resolves its source once. `gpuqueue.check()`
    refuses at startup; this is the runtime half, and unwrapped it answered a bare 500. The
    speech engine answers **503** to the same fault instead, and the asymmetry is one sentence
    of Daniel's (2026-09-12): *"whispers output is identical"* — the CPU returns the same
    transcript, where Kokoro would return a different voice.
  - **The bake-off rigs take no turn, so their card grants are out** of both
    `tools/bakeoff/bench/compose.yaml` files since [[tts-bakeoff-teardown]]; a future round puts a
    grant back only together with a turn. ⚠ This rig's host-run scripts (through the nix
    environments its teardown dropped) need no grant at all and owe the same turn
    (`tools/bakeoff/README.md`, step 6).
- **Startup refuses** card mode without `CT2_CUDA_ALLOCATOR=cub_caching`, `GPU_BDF`,
  `GPU_ROOT_PORT`, a reachable `GPU_QUEUE_DIR` or `GPU_HOLD_MIN` — the pod unit renders them from the grant
  (`modules/service-pod.nix` `gpu`); a missing allocator would mean silently wrong text.
- **The receipt** (ADR-0083 §5) rides on `last`: `device`, `compute_type`, `allocator`,
  `rtf`, `vram_kb` (the child's own fdinfo), `aer_delta` (the root port's correctable
  counters over the job), `woke_card` — each `unread` when it could not be read.
- **`status: ok` on `/health` means the door is open.** An idle pod with no child is
  healthy by design (the card asleep); `engine.child` says what is loaded.
- **Locked down** (Daniel, 2026-09-09): uid 1500, `cap_drop ALL`, `no-new-privileges`,
  a pids ceiling, a read-only root with a 4 GB tmpfs upload spool, exactly the two device
  nodes. `hosts/msa2/services.nix`'s tmpfiles hand the cache and state dirs to that uid.

## Tuning (quality over speed — deliberate)

- **On the card:** `WHISPER_CARD_COMPUTE_TYPE=float16` + the cub allocator — measured the
  CPU's text (identical on 14 of 18 golden runs, one word apart on the rest, the real DM
  track twice byte-identical) at 26–193× realtime on real tracks. A whole session is close
  but not byte-reproducible: the 2026-11-13 recording, transcribed again on 2026-11-15 from
  the same audio, came back byte-identical on six of its seven tracks, and the DM's
  2 h 49 min track matched for its first 50 minutes, then differed on 1.8% of its words —
  so a re-run's proof compares words, never bytes ([[dnd-pipeline-dress-rehearsal]]).
- **On the CPU:** `WHISPER_CPU_COMPUTE_TYPE=float32`, `WHISPER_MODEL=large-v3` — the
  quality-maximal, deterministic reference. int8/turbo remain env switches, never defaults.
- `cpuset 0-7` = 8 **physical** cores (msa2 SMT siblings are N/N+16), matched by
  `WHISPER_CPU_THREADS=8`. The card's child needs few; the CPU fallback all eight, at
  well-below-realtime on long sessions — the 72h-class client timeouts + the queue make
  that fine.
- One job at a time, FIFO, **never declined** — extra requests hold their POST open and
  wait. `/health` reports `busy` + `queue_depth` (and stays live during jobs).
- A deploy (`compose down`) **aborts an in-flight job** — workers must treat a dropped
  connection as retryable.
- **`language` is not sent by the pipeline** since 2026-09-09 ([[whisper-language-auto]]):
  the token is the OUTPUT language and made English speech come back translated.

### What the decoding knobs actually do — measured, not assumed

Callers send the decoding parameters; this server only holds the model. Ten configurations
were run over one 332.68 s German session track and scored against the transcript the
pipeline committed in April. The production set reproduces that transcript byte for byte
and is deterministic at `beam_size=5`, so every difference below is caused by its own
config alone.

- **A biasing word list is harmful.** `hotwords` leaked the list into the transcript and
  cost 48 % of it. Published German results agree — a biasing list is the weakest context
  type measured, while dialogue history is the strongest — so this is not a local quirk.
- **Three quality levers are inert as shipped.** `hallucination_silence_threshold` is
  nested inside `if options.word_timestamps:` and does nothing without it; `initial_prompt`
  reaches only the first 30 s window, because `condition_on_previous_text=false` resets
  `prompt_reset_since` after every window; the temperature ladder never fires — every
  segment decoded at 0.0.
- **`condition_on_previous_text` + `word_timestamps` + the prompt** together produced a
  52-times `äh` repetition cascade that lost real content. Either pair without the third is
  clean. `hallucination_silence_threshold=2.0` was live in that run and did not stop it.
- **Invention lands in VAD-removed silence, and carries impossible timestamps.** A run
  without the prompt emitted `Untertitelung des ZDF, 2020` stamped `[330.06 → 360.04]` on a
  332.68 s file. With `word_timestamps=False`, `restore_speech_timestamps` resolves a
  segment's start and end through two independent chunk lookups, which yields nonsense only
  for a segment sitting inside a cut region. The D&D merge interleaves speakers by exactly
  these stamps, so a stamp past the end of the audio is a segment that came from nowhere.

### Sizing

One Craig speaker track is ~8255 s (2 h 18 m), so a five-speaker session is ~11.5
track-hours — about 12.4 h of decoding at the ~1× realtime the CPU config gets, and
minutes on the card (13.7 min for seven real tracks in the finalist's run).

## Progress ([[whisper-progress-marker]])

faster-whisper decodes segment by segment with audio timestamps, and `info.duration` is
known before the first segment — so the running job's own pointer is free. It is
published in two places, same block:

- `GET /health` → `job` (null when idle) and `last` (the most recent finished job):

      job:  {file, size_b, started, queued_s, duration_s, processed_s, segments, language}
      last: {…the same, finished, elapsed_s, ok}

  `processed_s / duration_s` is the honest fraction (`duration_s` is null for the
  moment before `info` arrives). `segments` is a COUNT — there is no segment total, so
  it is never a fraction. `file` is the caller's own filename: whisper knows nothing
  about sessions or tracks; attribution is the consumer's job. `status`, `busy` and
  `queue_depth` are unchanged (the Gatus probe reads `status` only). Since 2026-09-09
  the job also carries `device`, `compute_type` and `fallback`, `last` the receipt, and
  the block a top-level `engine` — additive; the readers copy what they know. A card
  child that dies mid-job restarts the counters at zero on the CPU child, honestly.
  ⚠ `engine.child.idle_s` (and `since`) are as of the file's LAST WRITE — a job event or
  the hold's expiry — not a live clock. Since the hold went to zero ([[gpu-job-queue]]) the
  child exits when its job ends, so between jobs the file says `child: null`. The live
  witness of what the card holds is the card itself (`gpu.state` on the hub,
  `runtime_status` on the box).
- The job file `/var/lib/whisper/state/job.json` on msa2 (`WHISPER_STATE_FILE`, schema
  `whisper-job/v1`: `{schema, updated, job, last}`), rewritten atomically per segment
  and throttled to one write per 2 s. This is what `hosts/msa2/recording-stats` reads —
  host-side over the bind mount, the obsidianai/tts direct-read mold, so the msa2 host
  needs no `srv_acc_whisper` grant. `updated` is the consumer's liveness clock: a file
  that stops moving for 10 min mid-job means this process died (the clearing `finally`
  never ran); startup republishes an idle state for exactly that case — and a wait for the
  card rewrites the file on the queue's heartbeat, so a long wait is never that case.

Consumer today: recording-stats folds `processed_s / duration_s` into the session's
transcribe act as `p`, and the wall fills `(tracks done + p) / tracks` — and draws the
transcription as its own lane, one station per track, the lit one filling `p`. A
single-track session — which never commits a checkpoint before it is done — moves for
the first time.

## Model cache

`/var/lib/whisper/model-cache` (msa2 NVMe, ADR-0014/0016 hot tier, ADR-0083 §6) → `/models`
(`HF_HOME`; the same hub layout the root-run era wrote, now owned by uid 1500).
First-ever start with an empty cache downloads ~3 GB from Hugging Face (healthcheck
`start-period` covers it); it was pre-seeded once from the bee1 backup.

## Judging an engine — the bake-off harness (`tools/bakeoff/`)

The transcription engine search of 2026-09 (ADR-0084; the story in
`transcription-engine-search`) left a
harness that can put a number on any candidate engine in an afternoon: the golden record
(six read takes with known text, in `campaigns/meeting-minutes` under LFS), a scorer that
reports five things WER hides, a runner for transformers-native engines, a docker bench that
grants the card exactly as ADR-0083 says, and the run records of the seventeen engines
already judged. It lives in [`tools/bakeoff/`](tools/bakeoff/README.md), laid out as the rig
it was — copy the folder to `/var/lib/whisper-bakeoff/` on msa2 and every path holds. It is
a measurement receipt, not a service: nothing on the estate runs it, the press does not move
its base image, and the card rules in `hosts/msa2/dgpu.md` apply to every run. Under `tools/`
because the pod module keeps that directory out of the pod's source (`modules/service-pod.nix`):
landed as `bakeoff/` it bounced this pod once at converge (2026-09-09, one red tick).

## Backup (ADR-0011 / onboarding §10) — EXEMPT, deliberately

**No Kopia source.** The service is stateless: the image is a nix derivation rebuilt from
git, and the model cache is reconstructible from Hugging Face (or any backup of it).
Nothing under `app/whisper/` holds user data; recordings/transcripts live with the WORKERS
that own them (their sessions declare their own sources). This note is the explicit
exclusion the onboarding requires — whisper is the estate's canonical stateless example.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (local), [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
