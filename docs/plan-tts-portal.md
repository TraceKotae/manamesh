# Plan / starting position: the `tts` text-to-speech portal (ADR-0043)

**Purpose.** The build roadmap + resumable context for ADR-0043. After a context compaction,
**this file + `docs/adr/0043-tts-portal.md` + the referenced code are sufficient to enter plan mode
and build** — nothing else from the design conversation is needed. Read ADR-0043 first for the *why*;
this file is the *how* and the *what's-still-open*.

## 0. Decided vs. open (at a glance)

**Decided (ADR-0043 — do not re-litigate):**
- Build a first-class **TTS portal** (its own queue + a source-agnostic API + a target registry), NOT
  a Kestra feature. **Kestra is the first client**; obsidianai voice replies / audiobooks / D&D
  narration are later clients of the same API.
- **Anchor = the obsidianai processor** (`app/obsidianai/src/`), not ytqueue. Lift its SQLite queue +
  serial worker + claim/reap/retry; drop Matrix / Claude / FTS. (ytqueue is only the *exposure*
  precedent — "one portal, many clients, one API".)
- **Engine = Chatterbox** (default) behind a **swappable OpenAI `/v1/audio/speech` loopback contract**;
  **Kokoro** is the fast-lane swap target if CPU is too slow. Engine swap = swap one pinned container,
  zero client changes. Voice *identity* is the only thing that does not survive a swap.
- **CPU-only** (the iGPU is video-only, ADR-0039). **Quality over latency.** Cloning is a bonus.
- **S2S first** (whisper shape: no nginx / DNS / TLS). **A human WebUI is a named later H2S upgrade.**
- **No secrets** but the sidecar setup key; **no backups** (all state reconstructible).
- **One lane** (serial worker). msa2 only.

**Open (resolve in plan mode — recommendations in §9):**
1. Engine image: pin upstream `devnen/Chatterbox-TTS-Server` vs. build our own Dockerfile.
2. Target registry: concrete first targets + retention + output audio codec.
3. API ergonomics: pure async (submit→poll) vs. an optional synchronous mode for short text.
4. `cpuset` / `mem_limit` sizing (after a live measure).
5. The first Kestra proof flow.
6. Engine concurrency vs. the portal's serial lane.

## 1. What we're building

```
Kestra worker ──POST http://<tts mesh ip>:<port>/jobs {text, voice, target}──▶ tts-app (portal)
                                                                                  │ enqueue (SQLite)
                                                                                  ▼
                                                          serial worker claims one job (FIFO)
                                                                                  │
                          POST http://127.0.0.1:<engine>/v1/audio/speech {input,voice,model} ─▶ tts-engine
                                                                                  │  (Chatterbox; CPU)
                                                                                  ▼  audio bytes
                                              route to target ── ephemeral → /var/lib/tts/audio (NVMe)
                                                              └─ audiobook  → /tank/media/audiobooks (NAS)
                                                                                  │ mark job done + artifact ref
Kestra worker ◀──GET /jobs/{id} (poll) ── + GET /jobs/{id}/audio ──────────────────┘
```

Pod `app/tts` (S2S, ADR-0003): `sidecar` + `tts-app` (our portal) + `tts-engine` (upstream Chatterbox)
[+ `nginx` only at the H2S upgrade].

## 2. The anchor — what to lift, what to drop

**From `app/obsidianai/src/` (the PROCESSOR):**
- `db/database.py` → the queue verbatim in shape: `create_job` / `get_pending_job` (FIFO
  `ORDER BY created_at ASC LIMIT 1`) / `claim_job` (guarded `UPDATE … WHERE id=? AND status='pending'`,
  returns `rowcount==1`) / `complete_job` / `fail_job` / `reap_stale_processing_jobs` (startup
  recovery: `retry_count < JOB_MAX_AUTO_RETRIES` → requeue, else fail). Keep the `jobs` table; drop
  `conversations` / `messages` / `vault_index`. Add a small `targets` notion (or a config map) +
  per-job `artifact_path`.
- `main.py` → the lifespan: the startup `reap_stale_processing_jobs` sweep, the **serial polling
  loop** that claims + runs one job at a time, the heartbeat / `worker_state`.
- `db/migrations/00x.sql` + the migration runner in `database.py` (numbered SQL, `_migrations` table).
- `api/router.py` → the `POST /jobs` enqueue + a status `GET`. (obsidianai's `POST /jobs/recording`
  dedup/escalation path is the model for idempotent enqueue if a client double-submits.)
- DROP: the Matrix bot, the Claude Code subprocess, `git_ops`, FTS5, the account-wide usage gate
  (local TTS has no token budget — a queue-depth alarm replaces it, ADR-0033 follow-up).

**From `app/whisper/` (the POD / EXPOSURE shape — TTS is whisper's mirror):**
- `compose.yaml` → the sidecar (`NET_ADMIN` + `/dev/net/tun`, kernel WG, `nb-state` volume, the pinned
  `netbirdio/netbird` image), `network_mode: "service:sidecar"`, the NVMe model-cache volume, `cpuset`,
  `mem_limit`, **no `ports:`**, and the `manamesh-ci` external-network join only if a CI consumer ever
  needs it (probably not — Kestra reaches it over the mesh).
- `.gitlab-ci.yml` → the pipeline build (pytest gate → rootless BuildKit → `registry.manamesh.org`,
  tag = short SHA) for the `tts-app` image; the pin-bot opens the digest PR (ADR-0031, add to
  `PIN_MAP`).
- `README.md` → copy the S2S-class header + the **backup-EXEMPT** note shape verbatim.
- `app/main.py` → if we ever synthesise in-portal instead of via the engine container, its single-flight
  pattern (`asyncio.Lock` + single-thread executor + `--workers 1` + `/health {busy, queue_depth}`) is
  the template. With a separate engine container the portal's serial worker already serialises.

## 3. The engine

- **Default: Chatterbox** via **`devnen/Chatterbox-TTS-Server`** (GitHub): OpenAI-compatible
  `/v1/audio/speech`, a WebUI, predefined voices + voice cloning, audiobook-scale chunking; "Runs
  accelerated on NVIDIA (CUDA), AMD (ROCm), and CPU." Model: Resemble AI Chatterbox, MIT, 0.5B (Turbo
  350M).
- **Contract: OpenAI `/v1/audio/speech`** — `POST {model, input, voice, response_format}` → audio
  bytes. The portal is just an HTTP client to this on `127.0.0.1`.
- **Swap target: Kokoro** via **`Kokoro-FastAPI`** (also OpenAI-compatible `/v1/audio/speech`),
  Apache-2.0, ~2× real-time on CPU, fixed voicepacks, no cloning.
- **Confirm/measure in plan mode:**
  - (a) RESOLVED — no published image; vendor devnen's `Dockerfile.cpu` and pipeline-build it
    first-party (whisper pattern, pin-bot-managed).
  - (b) **CPU RTF on msa2 — MEASURE.** Run a real session note + an article paragraph; record
    wall-clock. If painfully slow, climb the ladder: Chatterbox **Turbo** (in-container model swap), then
    **Kokoro** (the escape hatch is cheap by design).
  - (c) Weight-download path + the NVMe cache mount (the whisper HF-cache precedent).
  - (d) RESOLVED — request `response_format: opus` (native on `/v1/audio/speech`); no transcode.

## 4. Pod composition (sketch — finalise in plan mode)

- `sidecar` — pinned netbird image, `hostname: tts`, `NB_SETUP_KEY` via sops template, `NET_ADMIN` +
  `/dev/net/tun`, `nb-state` volume. The pod's sole mesh peer (`scar_tts`).
- `tts-app` — our portal image, `network_mode: "service:sidecar"`, listens on `:<port>` (the mesh
  port, like whisper's `:8000`). Volumes: `/var/lib/tts/db` (queue SQLite) + `/var/lib/tts/audio`
  (ephemeral output) on NVMe; `/tank/media/audiobooks` (NAS, host-mounted bind) for the permanent
  target. Env: engine URL `http://127.0.0.1:<engine>`, the target registry.
- `tts-engine` — upstream Chatterbox server, `network_mode: "service:sidecar"`, listens on
  `127.0.0.1:<engine>` only. Volume: `/var/lib/tts/model-cache` (NVMe). `cpuset` clear of whisper's
  `0-7` (e.g. `8-15`); `mem_limit` covering the model. Its WebUI bound to loopback / disabled until the
  H2S upgrade.
- `[nginx]` — only at the H2S upgrade: wildcard TLS on `:443` → the portal, `acc_tts` + DNS.

## 5. API + job model + target registry (sketch)

- `POST /jobs` → `{text|ssml, voice?, target, format?, model?}` → `{job_id}`. Enqueue; the worker runs
  it. Idempotency key optional (the obsidianai recording-dedup pattern).
- `GET /jobs/{id}` → `{status, artifact_ref?, error?}`.
- `GET /jobs/{id}/audio` → the audio blob (for `ephemeral`-target jobs).
- `GET /health` → `{busy, queue_depth}` (the whisper shape).
- **Target registry** (declarative, the one source of truth — the ytqueue idea): `name → {dir,
  retention_days, default_voice, default_engine}`. First entries: `ephemeral`
  (`/var/lib/tts/audio`, ~7 d, fetched via the API); `audiobook` (`/tank/media/audiobooks`, permanent
  or age-pruned, the jellyfin/ytqueue tank/media stance). The age-prune, if any, is the ytqueue
  hardcoded-path defensive `find` (ADR-0042) — scoped to the named transient target only.

## 6. Storage / secrets / backup (all decided)

- NVMe `/var/lib/tts/{db,audio,model-cache}` — queue, ephemeral output, weights (ADR-0014 hot tier).
- NAS `tank/media/audiobooks/` — permanent audio, host-bind-mounted into the pod (the jellyfin/ytqueue
  consumer-reuse; mirror-protected, NOT Kopia'd).
- Secret: only `app/tts/secrets.yaml` (the sidecar setup key, ADR-0009). The engine is fully local → no
  API keys.
- Backup: **EXEMPT** (ADR-0011) — queue + audio + cache all reconstructible/re-synthesisable. Note it in
  `app/tts/README.md` (onboarding §10), the whisper precedent.

## 7. Mesh + the first Kestra flow

- New tofu (`netbird/`): identity `scar_tts` — **key-seeded** by the new tts setup key's `auto_groups`
  (the whisper precedent for a *new* peer); policy `srv_acc_tts → scar_tts:<port>` (tcp, one-way). The
  capability `srv_acc_tts` is **peers-managed**: declare `peers = [data.netbird_peer.kestra.id]` on the
  group (the `srv_acc_matrix` precedent), because Kestra is **already enrolled** and `auto_groups` seed
  only at registration. **Do NOT touch the kestra setup key.**
- First flow `app/kestra-flows/tts-*.yaml`: an `io.kestra.plugin.core.http.Request` POST to the tts
  mesh IP from the *worker* netns (the `matrix-notify.yaml` precedent — NOT the `--network none`
  sandbox), then poll `GET /jobs/{id}`, then fetch/route the artifact. This is the proof client.

## 8. Rollout + verify

- **Cycle 1 (tofu identity):** `scar_tts` / `srv_acc_tts` / policy / setup key + the kestra-key grant.
- **Cycle 2 (nix pod):** `app/tts/` (compose + the `tts-app` image + README), `manamesh.pods.tts.enable`
  on msa2, `DOCKER_CONFIG` on the pod unit (the registry pull token), the NVMe tmpfiles + the
  `tank/media/audiobooks` host mount.
- **[Cycle 3 (tofu DNS): only at the H2S WebUI upgrade]** — `tts.manamesh.org`, `acc_tts`, nginx, a
  Gatus probe + `srv_acc_monitor` destination.
- **Verify:** a Kestra job → an audio artifact end-to-end; **measure Chatterbox wall-clock** on real
  text; prove the engine swap by pointing `tts-engine` at Kokoro and re-running (clients unchanged).

## 9. Open decisions (with recommendations)

1. **Engine image** — DECIDED: **first-party pipeline-built**. devnen/Chatterbox-TTS-Server publishes no
   official image (CPU path is a local `build:`), so we vendor its `Dockerfile.cpu` pinned to a release
   and build it like `tts-app` (whisper pattern, pin-bot-managed). The jellyfin/vaultwarden upstream-pin
   path does not apply.
2. **Targets / format** — two targets to start (`ephemeral` + `audiobook`); emit **opus** — it is a
   *native* `/v1/audio/speech` output (`response_format: opus`), so **no ffmpeg transcode** is needed.
3. **API mode** — REC: async (submit→poll) as the contract; add a convenience synchronous `POST /speak`
   for short text later if a client wants it.
4. **cpuset / mem** — REC: a core set distinct from whisper's `0-7` (e.g. `8-15`) + a `mem_limit`
   covering the model; tune after the live measure.
5. **First Kestra flow** — REC: a "read me this text" smoke flow first; a scheduled "morning agenda"
   once a text source (obsidianai/notes) exists.
6. **Engine concurrency** — REC: the portal worker is serial (one lane); leave the engine container's own
   concurrency at default — the single lane means one synthesis at a time regardless.

## 10. References

- **Decision:** `docs/adr/0043-tts-portal.md`. Anchors: ADR-0030/0038 (obsidianai processor), 0042
  (ytqueue exposure), 0027 (whisper engine shape), 0041 (Kestra client).
- **Code to lift:** `app/obsidianai/src/db/database.py`, `app/obsidianai/src/main.py`,
  `app/obsidianai/src/db/migrations/`, `app/obsidianai/src/api/router.py`;
  `app/whisper/{compose.yaml,.gitlab-ci.yml,README.md,app/main.py}`.
- **Cross-cutting ADRs:** mesh ACL 0013; storage 0014; image build/pin 0017 + 0025 + 0031; backup 0011;
  observability 0033; pinning 0010; secrets 0009; pod/runtime 0003 + 0007 + 0016.
- **Onboarding:** `new-service-onboarding.md` (S2S §0; backup §10).
- **Engine upstreams:** `devnen/Chatterbox-TTS-Server` (default), `Kokoro-FastAPI` (swap target) — both
  OpenAI-compatible `/v1/audio/speech`.
