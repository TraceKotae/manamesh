# app/whisper — custom Whisper transcription server (S2S)

OpenAI-compatible `POST /v1/audio/transcriptions` around faster-whisper's
`WhisperModel.transcribe()` — deliberately NOT `BatchedInferencePipeline`, so the
temperature-fallback anti-hallucination mechanism keeps working (the entire reason this
server exists instead of an off-the-shelf one; the speaches predecessor lost it).

**Class: S2S** (onboarding §0): sidecar + app, **no nginx, no DNS record, no TLS** — workers
call the sidecar's mesh IP on `:8000` over the WireGuard-encrypted mesh; access is the
`srv_acc_whisper → scar_whisper:8000` policy. The first **store-built** image (ADR-0075,
since 2026-08-18; previously the first pipeline-built one, ADR-0017/0025): `image.nix` is a
`dockerTools.streamLayeredImage` derivation, the pod unit docker-loads it at start and
compose interpolates `${WHISPER_IMAGE}` — no registry, no digest pin, no deploy token. The
test suite gates in `nix flake check` (`whisper-tests`), against the same python env the
image ships.

## Tuning (quality over speed — deliberate)

- `WHISPER_COMPUTE_TYPE=float32`, `WHISPER_MODEL=large-v3` — the quality-maximal CPU
  config. int8/turbo remain env switches, never defaults.
- `cpuset 0-7` = 8 **physical** cores (msa2 SMT siblings are N/N+16), matched by
  `WHISPER_CPU_THREADS=8`. Expect well-below-realtime on long sessions; the 72h-class
  client timeouts + the queue make that fine.
- One job at a time, FIFO, **never declined** — extra requests hold their POST open and
  wait. `/health` reports `busy` + `queue_depth` (and stays live during jobs).
- A deploy (`compose down`) **aborts an in-flight job** — workers must treat a dropped
  connection as retryable.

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
track-hours — about 12.4 h of decoding at the ~1× realtime this CPU config gets.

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
  `queue_depth` are unchanged (the Gatus probe reads `status` only).
- The job file `/var/lib/whisper/state/job.json` on msa2 (`WHISPER_STATE_FILE`, schema
  `whisper-job/v1`: `{schema, updated, job, last}`), rewritten atomically per segment
  and throttled to one write per 2 s. This is what `hosts/msa2/recording-stats` reads —
  host-side over the bind mount, the obsidianai/tts direct-read mold, so the msa2 host
  needs no `srv_acc_whisper` grant. `updated` is the consumer's liveness clock: a file
  that stops moving for 10 min mid-job means this process died (the clearing `finally`
  never ran); startup republishes an idle state for exactly that case.

Consumer today: recording-stats folds `processed_s / duration_s` into the session's
transcribe act as `p`, and the wall fills `(tracks done + p) / tracks` — and draws the
transcription as its own lane, one station per track, the lit one filling `p`. A
single-track session — which never commits a checkpoint before it is done — moves for
the first time.

## Model cache

`/var/lib/whisper/model-cache` (msa2 NVMe, ADR-0014/0016 hot tier) → `/root/.cache/huggingface`.
First-ever start with an empty cache downloads ~3 GB from Hugging Face (healthcheck
`start-period` covers it); it was pre-seeded once from the bee1 backup.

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
