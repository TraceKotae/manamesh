# app/tts — text-to-speech job portal (S2S)

A first-class **TTS portal** (ADR-0043): it owns a durable job queue + a source-agnostic
submission API + a target registry, of which Kestra is merely the *first* client (obsidianai voice
replies, audiobooks, D&D narration are later clients of the **same** API). Synthesis runs through a
**swappable engine container** that speaks the OpenAI `/v1/audio/speech` contract over pod-loopback
— Chatterbox today, Kokoro a one-container swap away.

**Class: S2S** (onboarding §0): sidecar + `tts-app` + `tts-engine`, **no nginx, no DNS record, no
TLS** — clients call the sidecar's mesh IP on `:8000` over the WireGuard-encrypted mesh; access is
the `srv_acc_tts → scar_tts:8000` policy. A human WebUI is the named later **H2S upgrade** (+nginx
+DNS +`acc_tts` +a Gatus probe). Both images are **pipeline-built** (ADR-0017/0025): GitLab CI
(pytest gate → rootless BuildKit) pushes `registry.manamesh.org/manamesh/manamesh/{tts-app,
tts-engine}:<short-sha>`, digest-pinned in `compose.yaml`; msa2 pulls with the deploy token
(`DOCKER_CONFIG` on the pod unit).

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
| `POST /jobs {text, target, voice?, format?, model?}` → `{job_id}` | enqueue a synthesis job |
| `GET /jobs/{id}` → `{status, artifact_ref?, error?}` | poll status (`pending`/`processing`/`done`/`failed`) |
| `GET /jobs/{id}/audio` | fetch the produced audio (for `ephemeral`-target jobs) |
| `GET /health` → `{queue_depth, worker_alive}` | liveness + backlog |

Async submit→poll — the right shape for slow CPU batch. opus is requested by default (a **native**
`/v1/audio/speech` output → no transcode).

## Targets (the registry — `app/targets.py`)

The one place that maps a job's `target` to where the audio lands + how long it lives + the default
voice. v1 entries:

- **`ephemeral`** → `/var/lib/tts/audio` (NVMe), ~7 d, fetched back via `GET /jobs/{id}/audio` — the
  Kestra "read me this text" case.
- **`audiobook`** → `/tank/media/audiobooks` (NAS bind), permanent — one new producer feeding the
  existing Jellyfin/Nextcloud media tree. The `2775`/gid-33 setgid dir gives produced files group 33.

Retention is declared but **not yet enforced**; an age-prune (the ytqueue hardcoded-path defensive
`find`, ADR-0042) is a later additive change scoped to a named transient target.

## Engine (swappable; built first-party)

`tts-engine` is **devnen/Chatterbox-TTS-Server** built first-party from its `Dockerfile.cpu`
(`engine/Dockerfile`, pinned `CHATTERBOX_REF`) — upstream publishes no official image, so it goes
through our CI + pin-bot like `tts-app`. CPU-only (msa2's iGPU is video-only, ADR-0039); weights
download once into the NVMe HF cache. **Speed ladder if too slow:** Chatterbox **Turbo** (an
in-container model swap) → **Kokoro** (`ghcr.io/remsky/kokoro-fastapi-cpu`, Renovate-pinnable — point
`TTS_ENGINE_URL` at it, clients unchanged). Only voice *identity* is non-portable across a swap.

**Engine config is NOT declarative** (the jellyfin-libraries / ytqueue-presets precedent — set once,
recorded here): the engine reads its bundled `config.yaml` for the port, the predefined voices, and
the listen host. At deploy, settle two things and record them below:
- pick a real predefined voice and set `TTS_DEFAULT_VOICE` (compose env) to it;
- optionally harden the engine to bind `127.0.0.1` (defence-in-depth — the mesh ACL already opens
  only `:8000`, never `:8004`).

## Storage

- `/var/lib/tts/{db,audio,model-cache}` — queue, ephemeral output, weights (msa2 NVMe hot tier,
  ADR-0014). `tmpfiles` in `hosts/msa2/services.nix`.
- `/tank/media/audiobooks` — permanent audio (NAS mirror, bind-mounted rw). **Pre-create it before
  the first run** (else the bind is an empty `root:root` dir the pod can't populate cleanly):
  `mkdir /tank/media/audiobooks && chown 33:33 /tank/media/audiobooks && chmod 2775 …` (or add a
  `datasets."media/audiobooks"` to `hosts/nas/tank.nix`, the `tank.media` precedent).

## Secrets

The only secret is the NetBird setup key. After the cycle-1 tofu identity applies, create it:

```
sudo manamesh-tofu output -raw setup_key_tts        # on the rpi5 applier
sops app/tts/secrets.yaml                            # add:  tts_nb_setup_key: <the key>
```

`.sops.yaml` auto-covers `app/tts/secrets.yaml`; run `sops updatekeys app/tts/secrets.yaml` if the
recipient set changes. The engine is fully local → **no API keys.** (`hosts/msa2/services.nix`
templates `NB_SETUP_KEY` into the sidecar.)

## Backup (ADR-0011 / onboarding §10) — EXEMPT, deliberately

**No Kopia source.** Everything is reconstructible: the queue DB + `ephemeral` audio are
re-submittable/re-synthesisable jobs (the obsidianai/ytqueue precedent), the model cache
re-downloads from Hugging Face, and the permanent `audiobook` audio on `tank/media` is mirror-
protected + re-synthesisable (the jellyfin/ytqueue `tank/media` stance). The images rebuild from git.

## First deploy / verify

1. `tofu` cycle 1 applies the mesh identity (`scar_tts`, `srv_acc_tts`, the policy, the key).
2. Create `secrets.yaml` (above); pre-create the NAS audiobooks dir.
3. Cycle 2 deploys the pod. From msa2 over the mesh: `POST /jobs` → poll `GET /jobs/{id}` →
   `GET /jobs/{id}/audio` yields a playable opus file.
4. **Measure Chatterbox wall-clock** on a real note + an article paragraph — *the one unmeasured
   number*. If painful, climb the speed ladder (Turbo, then Kokoro).
5. A wedged long job blocks the single lane → a **queue-depth / oldest-running-age ntfy alarm** is
   the follow-up (the ytqueue wedged-lane compensator); "alert me, I cancel" in v1.
