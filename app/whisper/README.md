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
