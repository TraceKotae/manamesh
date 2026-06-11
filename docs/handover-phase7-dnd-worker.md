# Handover: Phase 7 second half — the D&D worker (consumes Whisper)

> **CLOSED 2026-06-11 — gate PASSED.** The worker is live (`app/dnd-worker/`, #53/#56/#59);
> evidence in `implementation-checklist.md` Phase 7. This document stays as the design
> record; the Phase-8 directions ratified at close live in the checklist's pipeline item.

*Written at the close of the whisper-server session (2026-06-10). Audience: the session that
builds the first Python worker (the D&D transcription pipeline). obsidianai is the LATER
consumer — it depends on Matrix-Synapse (Phase 8), not yet live.*

## What exists now (the server half of Phase 7)

`app/whisper/` is live on the mesh: sidecar peer **`whisper`** (group `scar_whisper`),
API on **`:8000`**, **no DNS record / no TLS** (S2S class — WireGuard is the encryption,
the policy is the boundary). The image is the estate's first **pipeline-built** artifact:
GitLab CI (pytest gate → rootless BuildKit) on the monorepo mirror, digest-pinned in
`app/whisper/compose.yaml` (ADR-0025; bumping the image = source PR → pipeline builds →
digest-pin PR).

The API surface is **byte-compatible** with what the old worker sent and parsed
(`processing-service/transcribe.py`: multipart POST → `verbose_json` with
`segments[].{start,end,text}` + `text`/`language`/`duration`). The old test suite runs
verbatim in CI as the compatibility oracle.

## How the worker reaches Whisper

- **Mesh access**: the worker pod's sidecar joins **`srv_acc_whisper`** via its setup key's
  `auto_groups` (`netbird/setup-keys.tf` — copy the whisper key block, add
  `netbird_group.srv_acc_whisper.id`). The policy `srv_acc_whisper_tcp` → `scar_whisper:8000`
  already exists. nixmain sits in `srv_acc_whisper` as the gate tester (`netbird/groups.tf`);
  remove it or keep it as the debug path — your call.
- **`WHISPER_URL`**: there is deliberately no DNS record. Use the sidecar's mesh IP
  (stable across pod restarts via the `nb-state` volume; visible in the NetBird dashboard /
  `netbird status -d`, or declaratively via a `data.netbird_peer` whisper lookup if you
  want it in tf outputs). Shape: `http://<whisper-mesh-ip>:8000/v1/audio/transcriptions`.
  At handover time the peer is **`100.94.144.18`** — but resolve it yourself (a sidecar
  re-enrollment would change it; the nb-state volume makes that rare, not impossible).

## Departures from the bee1-era server the worker knew

1. **Busy now means QUEUE, not "appears dead".** The old `async def` bug consumed the
   sync generator on the event loop, freezing `/health` for the whole job — obsidianai's
   `_pick_whisper` only worked *because* of that (a busy primary failed its 3s health
   check and the picker fell back). The bug is fixed: `/health` always answers; a busy
   server returns 200 with `{"busy": true, "queue_depth": N}` and a new POST **waits in a
   FIFO queue** (one transcription at a time — the OOM-protecting serialization is now
   explicit instead of accidental). If you ever re-introduce a multi-endpoint picker,
   route on the `busy` field, not on health-check timeouts.
2. **Long-held POSTs are still the contract** — the old worker's 72h timeout and
   one-request-per-speaker-track flow work unchanged. Concurrent track submissions are
   now SAFE (they queue FIFO) — the old worker serialized client-side; you may keep doing
   so, but it's no longer load-bearing.
3. **A whisper deploy aborts an in-flight job** (`compose down` → SIGKILL after grace).
   Same as bee1 in practice, but now explicit: treat a dropped connection as *retryable*,
   idempotently (re-POST the track). Deploys are rare (digest bumps) but can land mid-job.
4. **New optional knobs** (all backwards-compatible, unsent = old behavior):
   - `hotwords` (string) — decoder-level vocabulary biasing. The old worker faked this by
     stuffing spell/character names into `prompt`; `hotwords` is the proper lever and they
     compose (prompt = context, hotwords = vocabulary). Consider feeding it
     campaign-specific names (the corrections.json keys are a ready-made source).
   - `vad_parameters` (JSON object string, e.g. `{"min_silence_duration_ms": 500}`) —
     Silero VAD tuning. Craig per-speaker tracks are mostly silence; worth experimenting
     alongside the existing `vad_filter=true` + `hallucination_silence_threshold=2.0`.
   - `/health` fields `busy` + `queue_depth` for observability/probes (Phase 9 material).
5. **Server tuning is quality-first by directive**: `float32` `large-v3`, 8 pinned
   physical cores (`cpuset 0-7`, `WHISPER_CPU_THREADS=8`). Gate observation: an ~8 s
   clean speech clip transcribed in ~6.5 s wall (≈ realtime) — but long-form multi-hour
   tracks behave differently (beam search over long contexts, silence stretches); size
   your timeouts like the old worker did (**72h**), not like the voice-note path, and
   measure on a real Craig track before drawing conclusions. int8/turbo exist as env
   switches on the server if a speed/quality trade is ever wanted (one-line compose PR).
6. **Cold vs warm starts**: first-ever start (empty NVMe cache) needs ~5–6 min
   (≈3 GB Hugging Face download + float32 load — the healthcheck `start-period` covers
   it); warm restarts just reload from NVMe (~1 min). Do NOT pre-seed the cache by rsync
   (a partial `model.bin` crash-loops the server — it happened; in-situ download is
   faster and safe).

## Worker source of truth

- **Canonical repo**: `Backups/ManahelmEnd/gitlab-backup/Daniel/dnddiscordtranscriptionpipeline.git`
  (bare; NEWER than the `Temporary/` checkout — `main` through 2026-05-17 incl. the
  dnd-processor thin image + Kaniko CI, branches `fix/craig-flock-nfs-rdwr` (2026-05-30,
  craig cook.sh NFS flock fixes) + `feat/craig-onboarding`).
- `processing-service/` = the worker (transcribe.py client + corrections.json + 5-pass
  repetition collapse + per-speaker merge). `craig/`, `n8n/` = Phase 8.
- Its `.gitlab-ci.yml` is **Kaniko-era** — rewrite to the rootless-BuildKit pattern;
  `app/whisper/.gitlab-ci.yml` is the worked in-repo example (onboarding §7), including
  the root `.gitlab-ci.yml` include + `rules:changes` scoping.

## Deliberately descoped (decide in YOUR session)

- **Artifacts**: the pipeline produces an Obsidian/Quartz vault and a rendered static
  site. That needs real infrastructure decisions (where the vault git repo lives —
  in-house GitLab project vs the monorepo; what serves the rendered site — an nginx pod
  per onboarding H2S class; backup classification of the vault). None of it is prejudged
  by the server.
- **Drop-folder vs n8n trigger** for the Phase-7 gate slice (memory suggests a thin
  drop-folder watcher first; Craig/n8n is Phase 8).
- Whisper-side: nothing pending. The server half of the Phase-7 checklist is done; the
  gate line ("a Python worker calls Whisper over the mesh; both images pipeline-built")
  closes in your session.
