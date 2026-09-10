# app/tts — text-to-speech job portal (S2S)

A first-class **TTS portal** (ADR-0043): it owns a durable job queue + a source-agnostic
submission API + a target registry, of which Kestra is merely the *first* client (obsidianai voice
replies, audiobooks, D&D narration are later clients of the **same** API). Synthesis runs through a
**swappable engine container** that speaks the OpenAI `/v1/audio/speech` contract over pod-loopback
— **Kokoro** today (any OpenAI-compatible engine is a one-container swap; ADR-0043 amendment).

**Class: S2S** (onboarding §0): sidecar + `tts-app` + `kokoro`, **no nginx, no DNS record, no
TLS** — clients call the sidecar's mesh IP on `:8000` over the WireGuard-encrypted mesh; access is
the `srv_acc_tts → scar_tts:8000` policy. A human WebUI is the named later **H2S upgrade** (+nginx
+DNS +`acc_tts` +a Gatus probe). **Both images are store-built** (ADR-0075, lane 2 per ADR-0080 —
migrated 2026-08-23): `image.nix` builds the portal from this repo with
`dockerTools.streamLayeredImage`, `kokoro-image.nix` declares the vendor engine as a `pullImage`
recipe, and the pod unit `docker load`s each from the nix store. No registry, no CI lane, no deploy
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
| `GET /jobs/{id}` → `{status, artifact_ref?, error?}` | poll status (`pending`/`processing`/`done`/`failed`) |
| `GET /jobs/{id}/audio` | fetch the produced audio (for `ephemeral`-target jobs) |
| `GET /health` → `{queue_depth, worker_alive}` | liveness + backlog |

Async submit→poll — the right shape for slow CPU batch. **wav** is requested by default (lossless +
universal for listen-to audio, a native `/v1/audio/speech` output → no transcode); per-job `format`
overrides (opus/mp3 also native on Kokoro).

## Targets (the registry — `app/targets.py`)

The one place that maps a job's `target` to where the audio lands + how long it lives + the default
voice. v1 entries:

- **`ephemeral`** → `/var/lib/tts/audio` (NVMe), ~7 d, fetched back via `GET /jobs/{id}/audio` — the
  Kestra "read me this text" case.
- **`audiobook`** → `/tank/media/audiobooks` (NAS bind), permanent — one new producer feeding the
  existing Jellyfin/Nextcloud media tree. The `2775`/gid-33 setgid dir gives produced files group 33.
- **`briefing`** → `/tank/media/briefings` (NAS bind), ~30 d — the spoken morning report (ADR-0046):
  obsidianai's `briefing_assemble` submits the day's report with a date-stamped `filename` so
  Jellyfin/Nextcloud show names, not job UUIDs; the same artifact is also fetched back via
  `GET /jobs/{id}/audio` for the Matrix voice message.

Artifacts are named `<job_id>.<format>` unless the job carries a **`filename`** (a bare stem —
`[A-Za-z0-9._ -]`, no path separators, no leading dot; the extension comes from `format`). The same
filename **overwrites** — that's what makes a re-submitted daily briefing idempotent; pick unique
stems (dates, titles) when you don't want that.

Retention is declared but **not yet enforced**; an age-prune (the ytqueue hardcoded-path defensive
`find`, ADR-0042) is a later additive change scoped to a named transient target.

## Using the portal (client onboarding)

Any peer that can reach `scar_tts:8000` is a client. Kestra is the first; obsidianai voice replies,
audiobook producers and D&D narration are the same shape. To onboard a new one:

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

Pick the **target** by what should happen to the audio:
- **`ephemeral`** — fetch it back via `/jobs/<id>/audio` (7-day retention): the "read me this text" case
  (a Kestra agenda read-back, an obsidianai voice reply attached to Matrix).
- **`audiobook`** — the portal writes the wav to `/tank/media/audiobooks` (permanent, on the NAS media
  tree); do **not** fetch it via the API — it's already visible to Jellyfin/Nextcloud.
- **`briefing`** — both at once (~30-day retention): the wav lands in `/tank/media/briefings`
  (Jellyfin/Nextcloud) *and* stays fetchable via `/jobs/<id>/audio` (the obsidianai morning report
  fetches it back for the Matrix voice message, ADR-0046). Pass a date-stamped `filename`.

Optional job fields (all default sanely): `voice` (a Kokoro voice id; default `af_heart`, ~60 available),
`format` (`wav` default; `opus`/`mp3` native), `model` (`kokoro`).

**Design around these:**
- **One serial lane, FIFO.** Jobs run one at a time; a long job (a whole audiobook) blocks shorter ones
  behind it. Submit short text from interactive clients; expect queueing for batch. A wedged job is
  caught by the `services_tts-lane` Gatus alarm (ADR-0043 wedged-lane compensator).
- **Be best-effort.** A TTS failure must not break the client's primary job (obsidianai still sends its
  text reply if the synth fails).
- **Lift, don't reinvent.** whisper is the same S2S submit-poll shape — a `tts_client.py` is the mirror
  of the existing `whisperclient.py` (`app/obsidianai/src/…`, `app/dnd-worker/app/whisperclient.py`).

**Worked example:** `app/kestra-flows/tts-smoke.yaml` — the canonical client (submit → poll → done), the
first thing to copy.

## Engine (swappable; upstream Kokoro)

The engine is **Kokoro** — `ghcr.io/remsky/kokoro-fastapi-cpu` (Kokoro-82M, Apache-2.0), an
OpenAI-`/v1/audio/speech` server on `:8880` in the pod netns. It is the vendor's image verbatim,
declared as a **`pullImage` recipe** (`kokoro-image.nix`) whose tag names its version —
`v0.8.0-d32322c61254` — where the old `:latest@sha256:…` line hid it entirely. The model is
**bundled** in the image (no HF download, no cache mount).

**Why this stays a vendor image, when `python3Packages.kokoro` is right there in the pin:** that
package is the *library*; what runs here is remsky's FastAPI **server**, which upstream ships only
as an image. Building it ourselves was measured and would have worked (2.6× realtime, 3.25 GiB
closure, weights loadable straight from the store) — it was rejected because it meant authoring the
upstream's missing server and moving onto a library dormant since 2025-08-06. That is also what puts
the whole pod in lane 2: one netns is one runtime, so the least nix-native member decides
(ADR-0080). **The press moves it** on every run by its version tags ([[press-recipe-versions]]
part 2, 2026-09-03) — against a version you can read. `kokoro-image.nix` carries the exact prefetch command,
including the two flags whose absence produces a hash mismatch. CPU-only (msa2's iGPU is video-only, ADR-0039) and fast (~10× real-time).
Default voice **`af_heart`** (set via `TTS_DEFAULT_VOICE`); ~60 voices ship in the image
(`GET /v1/audio/voices`).

The engine choice came out of a live A/B (ADR-0043 amendment): Chatterbox was underwhelming and
Orpheus-3B (the LLM frontier) too "synthy" — Kokoro was the cleanest CPU voice for listen-to audio.
**Swapping engines is a one-container change** (`compose.yaml` image + the `TTS_*` defaults), clients
untouched; a multi-engine "fast + quality, routed on the job `model` field" is a noted later option.

## Judging an engine — the bake-off rig (`tools/bakeoff/`)

The speech engine search of September 2026 ([[tts-engine-search]], epic [[tts-future]]) renders one
listening set with every candidate on msa2's card, screens the renders by numbers and puts them in
front of Daniel blind. Its rig lives in [`tools/bakeoff/`](tools/bakeoff/README.md) — the
transcription bake-off's mold with its own scratch (`/var/lib/tts-bakeoff/` on msa2). It is a
measurement receipt, not part of this pod: nothing here reads it, and it sits under `tools/` so it
cannot rehash the pod's source.

## Storage

- `/var/lib/tts/{db,audio}` — queue + ephemeral output (msa2 NVMe hot tier, ADR-0014). `tmpfiles`
  in `hosts/msa2/services.nix`. (Kokoro bundles its model in the image — no weight cache.)
  **There is deliberately no `model-cache` here.** One existed until 2026-08-23, holding 9.8 GB of
  ResembleAI Chatterbox weights left by the ADR-0043 engine A/B: nothing mounted it, nothing
  declared it, and it survived the switch to Kokoro unnoticed for seven weeks precisely because the
  engine that replaced Chatterbox needs no cache. It was deleted by hand at the lane-2 migration
  (nothing declarative can remove an undeclared path). If a future engine needs a weight cache, give
  it a `tmpfiles` line and a compose mount so it is visible to both.
- `/tank/media/audiobooks` — permanent audio (NAS mirror, bind-mounted rw). **Pre-create it before
  the first run** (else the bind is an empty `root:root` dir the pod can't populate cleanly):
  `mkdir /tank/media/audiobooks && chown 33:33 /tank/media/audiobooks && chmod 2775 …` (or add a
  `datasets."media/audiobooks"` to `hosts/nas/tank.nix`, the `tank.media` precedent).
- `/tank/media/briefings` — the morning-report audio (NAS mirror, bind-mounted rw, ~30 d declared
  retention). Same pre-create recipe as audiobooks (`33:33`, `2775`).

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
re-submittable/re-synthesisable jobs (the obsidianai/ytqueue precedent), and the permanent
`audiobook` audio on `tank/media` is mirror-protected + re-synthesisable (the jellyfin/ytqueue
`tank/media` stance). Both images rebuild from the repo — the portal from its source, the engine
from its declared `pullImage` recipe — so neither is a thing to back up.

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
