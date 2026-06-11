# app/dnd-worker — D&D drop-folder transcription worker

The estate's first Python worker (Phase 7): turns Craig session folders into
speaker-labeled German transcripts by consuming the whisper server over the
mesh (`srv_acc_whisper → scar_whisper:8000`). A pure mesh **client** — no
listening port, no DNS record, no TLS, no inbound policy; its sidecar exists
only to give the pod a mesh identity. Image is pipeline-built (pytest gate →
rootless BuildKit → `registry.manamesh.org/manamesh/manamesh/dnd-worker:<short-sha>`),
digest-pinned in `compose.yaml`.

## The folder contract (the session folder IS the job)

`DATA_DIR` (`/data` in the pod ← `/var/lib/dnd-worker` on msa2):

    Inbox/        a Craig-cooked session folder appearing here is the job
    Processed/    finished folders — transcript.txt lives WITH the recordings
    Failed/       gave-up folders + error.log; `mv` back to Inbox/ to retry

A session folder is Craig's cooked output, e.g.:

    Inbox/2026-03-27_29oZgqzRC1QL/
        info.txt            Craig metadata (guild, channel, requester, tracks)
        raw.dat
        1-player1_0.flac    one whisper POST per speaker track
        2-player2_0.flac

- **No job files, no n8n, no WebDAV** (deliberate cuts vs the old
  processing-service): folder name carries date+id, filenames carry speakers,
  info.txt carries channel/guild. State = directory location, human-readable.
- **Drop atomically** (`mv` into Inbox/); non-atomic copies are tolerated —
  pickup waits for two identical poll snapshots (quiescence).
- **transcript.txt is written INTO the session folder** (write→fsync→rename)
  *before* the folder moves to Processed/ — recordings + transcript stay
  together as one artifact. In Phase 8 this tree lives on the NAS share
  surfaced in Nextcloud, which is the human view of the whole pipeline.
- **Resume is checkpoint-per-stage**: an Inbox folder that already has a
  non-empty transcript.txt skips transcription (a crash never re-burns hours
  of whisper time). Phase-8 stages (LLM notes, repo commit) follow the same
  pattern: check artifact, skip if present.
- **Retries**: a dropped whisper connection (a deploy aborts in-flight jobs)
  re-POSTs the track `WHISPER_RETRIES`× with `WHISPER_RETRY_BACKOFF`s pauses;
  4xx or exhausted retries → Failed/ with error.log. One session at a time,
  oldest first (whisper serializes FIFO anyway).

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `WHISPER_URL` | `http://localhost:8000/v1/audio/transcriptions` | the whisper sidecar's **mesh IP** (no DNS by design); set in compose |
| `WHISPER_MODEL` | `large-v3` | passed through to the server |
| `WHISPER_TIMEOUT` | `259200` (72 h) | one POST per track, held for the whole job — never size like a voice-note path |
| `WHISPER_RETRIES` / `WHISPER_RETRY_BACKOFF` | `5` / `120` | transient-failure budget (covers a warm whisper restart) |
| `WHISPER_HOTWORDS` | *(empty = unsent)* | `auto` = bias decoding toward corrections.json canonical values; any other string passes through |
| `WHISPER_VAD_PARAMETERS` | *(empty = unsent)* | Silero tuning JSON, e.g. `{"min_silence_duration_ms": 500}` |
| `DATA_DIR` / `POLL_INTERVAL` | `/data` / `30` | folder root / poll cadence |

The whisper parameter set itself (`language=de`, German D&D prompt,
temperature ladder, anti-hallucination thresholds) is the old worker's exact
contract — `DND_WHISPER_PARAMS` in `app/transcribe.py`, oracle-tested.

## Code shape

- `app/whisperclient.py` — **generic** whisper client (zero D&D imports):
  POST + verbose_json parse + retry semantics. The next consumer (obsidianai,
  meeting pipelines) lifts this file as-is; no failover/picker — the server's
  FIFO queue holds busy POSTs open instead of declining.
- `app/transcribe.py` — the D&D layer: parameter contract, corrections,
  5-pass repetition collapse, chronological per-speaker merge. Pure functions
  ported **verbatim** from the old worker; `test_transcribe.py` is the old
  suite, acting as the compatibility oracle.
- `app/main.py` — the drop-folder watcher (poll + quiescence, deliberately
  not inotify: the Phase-8 inbox is an NFS mount, which emits no events).

## Phase-8 promotion (recorded intent)

1. `DATA_DIR` swaps to the NAS share Craig cooks into (Nextcloud external
   storage = the human view). Polling + uid-1000 + atomic-rename were chosen
   *for* NFS from day one.
2. The **LLM notes stage** — the pipeline's single biggest value step — slots
   between transcript and Processed/: Claude turns the transcript into session
   notes/entities, then a commit stage pushes to the campaign repo and its CI
   publishes Quartz. Auth via the 1-year long-lived token (sops → env), not
   the expiring OAuth credential file.
3. Backup reclassification: this tree becomes a declared Kopia source the
   moment real sessions land on the NAS (see below).

## Backup (ADR-0011 / onboarding §10) — exempt NOW, declared LATER

The Phase-7 stand-in `/var/lib/dnd-worker` holds transient gate-test data —
**exempt** for now. Unlike whisper this worker DOES produce user data
(recordings + transcripts are the artifact, hours of compute to re-derive);
the Kopia source declaration lands with the Phase-8 move to the NAS share,
where the tree becomes the durable pipeline archive.
