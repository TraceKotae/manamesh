# 85. Speech: Higgs TTS 3 on the card, one voice per language, Kokoro the loud fallback

- Status: Accepted — decided by Daniel across the speech epic's nine sessions (2026-09-06 to
  2026-09-12) and the shape session of 2026-09-12; the engine's own build follows in
  [[tts-card-lane]]. [amended 2026-09-13, Daniel's call: the engine's image moves by hand, never
  by the press — §3.] [amended 2026-10-24, Daniel's call: the briefing waits 1800 s for its
  audio — §7.] [amended 2026-11-06, Daniel's call: Kokoro is also a person's standing choice made
  for speed — an obsidianai room's `!tts-eng` / `!tts-ger` — §5, §8.]
- Date: 2026-09-12
- Deciders: Daniel
- Amends: [0043](0043-tts-portal.md) (the engine is no longer Kokoro alone — the portal routes
  on the job's `model` field; and tts stops being backup-exempt, §2),
  [0083](0083-gpu-consumer-shape.md) (§6's "there is no irreplaceable checkpoint on this estate"
  ends here — the voice registry is one, and it takes the tank),
  [0084](0084-transcription-whisper-on-the-card.md) (its "tts may copy the shape" is answered:
  tts copies the child-per-residence rule and **not** the nix-built image, §3),
  [0075](0075-store-built-images.md) (its "the single exception is minecraft" gains a second:
  this engine's image, moved by hand — §3, amended 2026-09-13)
- Anchors: [0075](0075-store-built-images.md) (the image is a nix store artifact — here the
  pure-`pullImage` body), [0080](0080-two-lane-service-shapes.md) (lane 2),
  [0082](0082-msa2-discrete-gpu-oculink.md), [0011](0011-backups-kopia.md) (the backup table),
  [0046](0046-mailmesh-gmail-automation.md) (the morning report — the one production client), [0014](0014-storage-layout.md)

## Context

The estate's speech portal (ADR-0043) runs Kokoro-82M on eight CPU cores with `af_heart`:
fast, clean, liked — and unable to speak German or imitate a voice, which is why the morning
briefing translates its German items to English before reading them. msa2 gained a 32 GB
R9700 (ADR-0082), ADR-0083 decided how any service uses it and ADR-0084 spent the first grant
on whisper.

The speech epic ([[tts-future]]) then ran nine sessions against the card: a docker rig, six
engines rendered on a fixed listening set in both languages, three blind sittings (112 clips),
a voice round (82 voices auditioned, then the kept ones on full texts), a German casting
audition (30 clips) and a blind head-to-head between the two survivors (28 rows). Daniel heard
every one of them. His verdict closed the engine question on 2026-09-12: *"higgs will go into
production."* · *"Lets keep it simple / german voice pick_de_prose_04 for everything german /
english voice boson_mable for everthing english"*.

What that sentence did not settle, and this ADR does: **where the engine lives** — the central
question, because Higgs is a torch-class engine and the whisper mold cannot be copied — the
named-voice registry, where the text is split, routing, the German rule, the two consumer
constants and what Kokoro remains for.

## Decision

### 1 · The engine is Higgs TTS 3, through the community transformers port

`multimodalart/higgs-audio-v3-tts-4b-transformers` (8.68 GiB) with
`bosonai/higgs-audio-v2-tokenizer` (0.75 GiB) as its codec, bf16 on the card,
`generate_speech(text, tokenizer, reference_audio=…, reference_text=…)`. Qwen3-TTS, the other
finalist, is out of the shipping path by the same verdict; the field's numbers and Daniel's
scores are in [[tts-engine-search]] and [[tts-finalist-round]].

**One quirk is recorded here so nobody re-diagnoses it:** every load prints `audio_head.weight
| MISSING | … newly initialized because missing from the checkpoint`. It is the port's own,
not a packaging defect — [measured 2026-09-12] the identical line sits in every round-3 run
that Daniel scored 5, in a different image with a different transformers.

### 2 · One voice per language for every pipeline — and a registry, because the model ships none

`pick_de_prose_04` for everything German, `boson_mabel` for everything English (Daniel's
words above); his own clone, `daniel_de` / `daniel_en`, only where he asks for it — his
standing word is *"Overall I dislike my own voice for my briefings etc."*

Higgs has **no built-in voice at all**, so a voice is *one clip plus its exact transcript*,
and the registry is not a cache but the service's identity:

```
/tank/tts/voices/<name>.wav + <name>.txt     the named voice the job asks for
/tank/tts/voices/src/<name>_source.wav       the recording a cut came from
/tank/tts/voices/src/<name>_source.txt       its exact transcription
/tank/tts/voices/pool/<id>.wav + <id>.txt    a reference voice the bake-off built — no job can name it
```

[amended 2026-09-12 at the bake-off's teardown, Daniel's calls: the last two lines. The rig's
62 reference voices live on in `pool/` rather than going with the scratch (*"we delete everything
but the higgs voice samples"*, the NAS pool folder his pick), their provenance in
`app/tts/tools/bakeoff/records/pool/`; the engine reads only the top level, so a pool voice becomes
a voice by being copied up. And his two clean recordings keep their transcriptions beside them
(*"lets save only those and their transcriptions"*) — the passage he read, byte-identical to
`app/tts/tools/bakeoff/texts/<lang>/reference.txt`.]

- **On the tank, and backed up** (`modules/backup-jobs.nix` `tts`, 03:44, `nasPaths`). This is
  the estate's first artifact that no rebuild reproduces: `pick_de_prose_04` is a voice the
  model invented on one Kafka passage, and the two clone clips are recordings of a person.
  ADR-0083 §6 reserved the tank for exactly this and said the mechanism arrives "with the first
  artifact that earns them" — it has. The 92 MB/s tank read that ADR rejected for model
  *weights* is irrelevant for a megabyte read once per residence, and the pod already binds
  `/tank/media` for its own outputs. Daniel, 2026-09-12: *"We can depend on the nas for
  tts/backups. its expected on at all times."*
- **Never in the repo**, above all his voice. Provenance and licence per voice live in
  `app/tts/README.md` as text; the bytes live only here and in his own Nextcloud folder.
- The clone keeps the two clips he named — the 2026-09-11 clean recordings, not the
  Discord-grade takes that preceded them.

### 3 · Where the engine lives — a second container in the tts pod, from a vendor image used as a python environment

**Lane 2, inside the tts pod, beside Kokoro** — one more container in the pod's single netns
(ADR-0003/0016), reached by the portal on loopback, granted the card in ADR-0083 §1's lane-2
dialect (the by-path render node and `/dev/kfd`, long syntax, nothing else) through
`manamesh.pods.tts.gpu = true`. Not its own pod: whisper's one-door reasoning holds — a second
mesh identity, a policy, a setup key and a second job file buy no boundary the shared netns does
not already give. Daniel, 2026-09-12: *"an additional pod in tts - yes that sounds ok."*

**The model runs in a child process that exits** — ADR-0083 §2's rule, whisper's mold
(`app/whisper/app/engine.py`): the container holds the door, the FIFO and `/health` for ever; the
child is spawned on the first job and quits 30 minutes after its last, and its exit is what closes
the HIP handles so the card can sleep. [measured 2026-09-12] the container's exit does exactly
that: `suspended` again 20 s later, every run, 0 faults. The 30 is the estate's one declared value
(`manamesh.gpu.dgpu.holdMinutes`), rendered in, never a second copy. [amended 2026-09-13, recording
a change already made the same day as this ADR: the value is **0** since [[gpu-job-queue]] (ADR-0083
§2 and §4, amended by Daniel), so the child exits when its render ends and the card is taken one
job at a time; the declaration is still the one copy.]

**The image is a vendor image, pulled, with nothing installed on top** — ADR-0075's `pullImage`
body. This is the part that was genuinely open, and the reasoning is negative-first: whisper's
nix-built image is not available to a torch-class engine (Alternatives), so the userspace comes
from a vendor and the only question is *which vendor image leaves nothing to add* — because
anything added by hand is a pin the press does not walk, and Daniel ruled that out. [measured
2026-09-12, inside the images] AMD's `rocm/pytorch` family carries torch and numpy but **no
transformers**; the vLLM ROCm images carry transformers, tokenizers, safetensors,
`huggingface_hub`, accelerate, numpy, fastapi and uvicorn — the whole dependency set, so the
estate's addition is its own engine file and nothing else. [corrected 2026-09-12, re-measured
inside the chosen image at the build: this sentence also listed `soundfile` and `ffmpeg`, which
`vllm-omni-rocm` carries and **`rocm/vllm` does not** — the runner-up's `pip list` had been read
for both. §5's portal-side transcode already assumed the correct fact; nothing else moves.]

**The image is `rocm/vllm:rocm10.0.0_ubuntu24.04_py3.14_pytorch_2.12.0_vllm_0.27.0`** — AMD's own
vLLM build, used as a python environment and never as a server. Two candidates carried the whole
dependency set and the choice between them was made by measurement, not by taste: they differ by
ROCm generation, and **that decides the speed**. On identical work — same weights, same text, same
voice, same chunking, same hour — ROCm 10.0 / torch 2.12 renders at **0.893×** realtime and ROCm
7.2.3 / torch 2.11 at **0.504×**, a factor of 1.77, with peak VRAM identical to the megabyte and
the vendor's own gfx1201 BLAS knob making no difference. **The older runtime is not merely slower:**
the two ROCm 10 images produce the *same* 124.9-second render and the same transcript score (0.0711),
while the ROCm 7.2.3 one produces a different 120.1-second render scoring 0.2332 — a different
numeric path, not just a slower one, and the estate has no reason to prefer it. Daniel accepted
0.76–1.05× when he said
*"Quality > Time"*; 0.504× is below what he was shown, and 0.893× is inside it. The image declares
`gfx1201` in its `PYTORCH_ROCM_ARCH`, so the card is a build target rather than a fallback.

What it costs, stated plainly: **89.4 GB unpacked, 27.2 GB pulled** (a 44-minute first pull on
msa2's 11.7 MB/s line, measured today) against the runner-up's 48.1 / 11.8 GB, paid again on msa2
and on nixci's gate volume each time the press moves it. And its tag is compound, so the walker's
shape carries several numeric runs and will **hold loudly** — never silently — the day AMD moves
`py3.14` or `ubuntu24.04`. Both are prices for 1.77× on every render the estate makes.

[amended 2026-09-13, Daniel's rule for this image: *"Updates that dont break the setup or are
needed for security."* **The press does not move this image; it moves by hand** — when a
security fix reaches its text path or its local server, or when Daniel picks a newer runtime and
has listened to it. An automatic move meets neither half of the rule. It can break the engine
with no gate noticing — the model port imports `Qwen3Model` from a transformers-internal path
and runs its own KV-cache loop, and its codec is transformers' built-in
`higgs_audio_v2_tokenizer` — or change how it sounds, which this section's ROCm 7.2.3
comparison already measured. And the engine's surface rarely needs one for security: its only
input is text, its door is localhost-only, it holds no capabilities. The recipe therefore
declares no `trackedTag` — minecraft's opt-out — and nothing watches AMD for it. **The "hold
loudly" sentence above was wrong both ways**, measured with the walker's own `pick_version_tag`
on the live tag list: a `py`/`ubuntu` move still matches the shape and moves, and a change of tag
scheme leaves this old tag as the shape's only match, so the walker reads `current` forever,
silently — AMD has used at least eight tag shapes since 2024. What a hand move costs, and the
converge load nobody has timed yet, are in `app/tts/engine-image.nix`; the measurements are in
[[press-large-image-budget]]'s Log.]

**What the estate adds is not a layer at all** — the image is the pure-`pullImage` body
(`app/tts/engine-image.nix`, the kokoro recipe beside it is the mold), and `app/tts/engine/` is
**bind-mounted into the container read-only from the pod's own source tree**. [amended
2026-09-12 at the build, Daniel's call; this paragraph first said one nix layer over the base,
`streamLayeredImage { fromImage = … }`.] Two measurements moved it. First, `docker load` of an
image docker ALREADY HAS is not the fast no-op the pod machinery assumed: docker reads the whole
stream to find out, at ~400 MB/s on msa2 — 15.3 s for kokoro's 6.6 GB, **~3.7 minutes for this
89.4 GB image**, against the pod unit's 300 s `TimeoutStartSec`, on every converge. With a derived
layer that load repeats on every *engine edit* too, since our code moves the content-derived tag;
with the bind it happens only when the pin moves. (The machinery now skips an image docker already
holds — `modules/service-pod.nix` — which is the class fix either way.) Second, a derived image
inherits only `Env` from its base, so the layered body would have to restate the vendor's
`Entrypoint`/`Cmd`/`WorkingDir` by hand — the trap that cost Nextcloud a quarantine. The pod's
`src` is a content-addressed store path with a `restartTrigger` on it, so the bind is no less
declarative than a layer; the press walks the recipe by its tag exactly as before. [amended
2026-09-13: it no longer does — the image moves by hand, see the amendment above.]

**The container runs as root, and every other lock whisper has stays on.** [added
2026-09-12 at the build, Daniel's call — measured, then decided.] The vendor image's
interpreter is a symlink into `/root/.local/share/uv/…` and `/root` is `0700`; the image's only
other python is 3.12 against extensions built for 3.14. So a non-root uid cannot execute it, and
giving it one would mean installing into the image — the property this whole section chose the
image for. ADR-0084's uid 1500 was Daniel's own conditional (*"if it can be containerized/
isolated it is"*), and ADR-0083's four refusals are about the grant, not the uid: *"the device
allowlist is the entire boundary"*. What ships is therefore `user: "0:0"` with `cap_drop: ALL`,
`no-new-privileges`, a read-only root filesystem, one 2 GB tmpfs, a pids ceiling and exactly the
two device nodes — strictly stronger than whisper's own shape before 2026-09-09, which was root
with docker's *default* capabilities and a *writable* root. The capability set is measured empty
including the BOUNDING set, so none can be regained, and the consequence is observable rather
than asserted: without `CAP_DAC_OVERRIDE` this root could not write a directory owned by another
uid, which is why the pod's tmpfiles are root's. The residual — no userns-remap, so a kernel
escape lands as uid 0 on the host — is shared with every other root container on msa2 (gitlab,
nextcloud, livekit entirely; tts-app and kokoro in this very pod) and its estate-wide answer is
[[msa2-docker-userns-remap]], not a per-pod exception.

### 4 · The text is split and guarded in the engine, never in the portal

Long text is split at sentence ends into pieces of ~300 characters and joined with 0.35 s of
silence; each piece passes the guard round 2 built — a token cap sized to the piece's text, a
spoken-seconds verdict, re-seeded retries, the trailing silence trimmed — which took the German
clone briefing from WER 0.676 to 0.071. Both ride **inside the engine**, because the ceiling
and the guard are Higgs's own: the portal keeps ADR-0043's engine-agnostic contract and sends
whole text, and Kokoro — which copes — keeps needing no splitter. The live splitter's date rule
narrows the bench's (a number before a German month name, not any sentence ending in a number);
[[tts-text-splitter]] is that build item, and it lands in the engine.

### 5 · Routing and the fallback: `model` chooses the engine, Kokoro catches it

The portal maps the job's `model` to an engine URL — `kokoro` → `127.0.0.1:8880` unchanged,
`higgs` → the new container on `127.0.0.1:8881` — which is ADR-0043's own noted "multi-engine,
routed on the job `model` field", built at last. Defaults move to `higgs` / `boson_mabel`, so
the one production client changes nothing and the next briefing arrives in the new voice.
[built 2026-09-12, `app/tts/app/engines.py`. Two things the build added, both forced by the
sentence above: the default VOICE became **per engine**, because one deploy-wide id cannot
serve two engines that share no voice names (§8), and an unknown `model` is a **400 at submit**
rather than a redirect to the default — a typo rendered in the other engine's voice is a client
bug hidden behind audio that merely sounds wrong. The job row gained `engine` (written at the
CLAIM, so a `processing` row already says where it went) and `fault`.]

**Format conversion moves to the portal.** The briefing asks for `opus` explicitly — Kokoro-native
today, and what a Matrix voice message wants (`app/obsidianai/src/worker/handlers/briefing.py`) —
but the model emits 24 kHz PCM and [measured 2026-09-12] the chosen image carries **no ffmpeg**.
Rather than install one into a vendor image and lose the property that chose it, the engine answers
WAV (stdlib `wave`, no dependency) and the portal transcodes: ffmpeg comes from nixpkgs into the
portal's own nix-built image, where it autoupdates with the flake, and artifact shaping — filename,
destination, retention — already lives there. Kokoro's own formats are untouched.

**A card refusal FAILS the job. Kokoro is a manual lane, not an automatic catcher.**
[amended 2026-09-12 at the routing session, Daniel's call; this paragraph first read "the
fallback is Kokoro, and it is loud… a card refusal re-runs the job on Kokoro", from his
*"yes kokoro as fallback"* at the shape session that morning.] His words on being asked
whether a 503 should re-run on Kokoro: *"Failing jobs are accepted. I dont think anything
but a manual rerun should use the backup/fallback lane. THese are for 'we are wedged and
need to reprocess or unwedge right now but explicitly'"*. [amended 2026-11-06: a person may also
choose it to stand, for speed — §8.]

This is not a departure from ADR-0083 §3 — it is the withdrawal of the exception §5 had
carved out of it. §3's own default is *"refuse the job with a distinguishable error — never
to degrade silently"*, and what the exception would have bought is the one thing it cannot:
Kokoro's answer is a **different voice**, so an automatic re-run means the briefing arrives
sounding wrong with the reason in a column nobody reads. So: the engine answers 503 with the
reason, the portal records it and **fails the job**, and a rerun with `model: kokoro` is a
person deciding they want the fast voice now. The 503 body stops advertising
`"fallback": "kokoro"` in the same change, because nothing honours it any more.

**The asymmetry with whisper is deliberate and it is one sentence** (Daniel, 2026-09-12:
*"whispers output is identical. so for whisper we can fallback to cpu"*). Whisper's CPU path
returns the **same transcript**, so degrading to it costs latency and nothing else; there is
no equivalent here, because *"Quality > Time"* was the whole point of putting speech on the
card. There is no CPU-Higgs fallback either — [measured 2026-09-12] Higgs on msa2's CPU runs
at **0.024× realtime**, which is not a degraded service but an absent one.

**"Failing jobs are accepted" must not mean "failing jobs are silent"**, so the failure gets a
signal in the same arc (Daniel chose its scope: red on engine-class failures only, never on a
caller's own mistake). It lands with the routing rather than with the alarm, where it can ask
the job row's `engine` column instead of pattern-matching the handler's prose:
`hosts/msa2/tts-lane-check/` carries the note and [[tts-card-lane]] the build item.

### 6 · The German rule: nothing changes

Daniel, 2026-09-12: *"lets keep the briefings text as is, english translated as is."* The
briefing keeps translating its German items (ADR-0046) and is read in English by `boson_mabel`.
The German voice serves texts that arrive as German — the audiobook and the ephemeral targets.
This is the cheapest possible answer to the epic's own question and it is his.

### 7 · The two consumer constants the speed breaks

Kokoro renders at ~10× realtime; Higgs renders at **under 1×**, and both constants downstream were
sized for the first.

- **obsidianai waits 300 s for the briefing audio** (`app/obsidianai/src/worker/tts_client.py`,
  `DEFAULT_WAIT_SECONDS`). A two-minute briefing takes 141 s at the fast image's rate and 238 s at
  the slow one's — the second is *inside* 300 s by 20 %, which is not a margin, it is a coincidence
  waiting for a longer briefing. **The wait becomes 900 s.** It is a ceiling, not a delay: the
  client polls and returns as soon as the job is done. [done 2026-09-12.]
  ⚠ **900 was sized for render time, and the queue arrived after this ADR did**: the card is taken
  one job at a time in arrival order ([[gpu-job-queue]], the same day), so a briefing can wait
  behind a transcribe before it starts. The ceiling expiring therefore costs the Matrix voice
  message and **never the file** — the portal keeps rendering and the artifact still lands in
  `/tank/media/briefings`. Left at 900 rather than inflated to cover an unbounded wait.
  **1800 s since 2026-10-24** (Daniel: *"If its just 1 number we need to adapt we can bump it to
  30min."*, then *"proceed as recommended, including the 30min timeout"*): from 2026-10-21 the
  morning's file landed in `/tank/media/briefings` 16.5–18 min after it was asked for — just past
  900 s, four mornings running, none of them with its voice message (the files' times against the
  worker's expiry, read 2026-10-24); why the render grew is not read here. Still a ceiling for the
  render, not for the queue; the briefing runs in obsidianai's claude lane, which waits with it.
- **The portal's own ceiling was not named here and is the same class**
  (`app/tts/app/config.py`, `engine_timeout = 3600.0`, found 2026-09-12 at the routing session).
  httpx applies a bare float to all four of its timeouts and the engine sends no bytes until the
  render is done, so queue wait + model load + render had to fit in one hour or the **job failed**.
  Daniel's call: `Timeout(connect=10, read=21600, write=60, pool=10)` — a hung engine still fails
  loudly, an hours-long wait or a long audiobook survives. [done 2026-09-12.]
- **And the portal buffered the whole answer in RAM** (`resp.content`) under a 1 GiB ceiling —
  nothing at briefing scale (~6 MB), ~520 MB for a three-hour audiobook WAV. It streams to a
  temp file now, which the transcode wanted anyway. [done 2026-09-12, found at the same session.]
- **The lane alarm calls a job wedged after 45 minutes** (`hosts/msa2/tts-lane-reporter.nix`,
  `THRESHOLD = 2700`). Below 1× realtime, *any* text over ~45 minutes of audio trips it while
  working perfectly — an audiobook is exactly that by construction, so raising the constant only
  moves the lie. **The alarm keys on progress instead**: the engine writes its chunk counter beside
  the job (whisper's `job.json` is the mold, and the wall's tts lane can draw the same file), and
  "no chunk finished in N minutes" is the wedge. [built 2026-09-12, and the 4 h interim this
  paragraph proposed was never needed — the re-key shipped first.] What shipped, in
  `hosts/msa2/tts-lane-check/` with a unittest suite because it is four branches and the inline
  version was one: `job` non-null in the progress file picks the progress rules (no piece in
  **10 min** = wedged; **waiting for the card** = healthy, bounded at **2 h** because accepted is
  not invisible), `job` null keeps the wall clock — still the honest rule for a Kokoro render and
  for a portal stuck either side of its POST — and a progress file that cannot be read while a job
  is in flight is **`state-unread`**, never a pass. The reporter now reads the checker's **exit
  status** as well as its output; the inline version could crash and push green.
  *(Amended 2026-11-01, [[card-job-slow-alarm]] — the row also goes red on a slow job, which pages,
  by Daniel's call: past 120 s to load, or below 0.6× realtime on 30 s of audio or more. A kernel bug
  took the load from 7 s to 500 s with every job finishing and this row green.)*

Both are [[tts-card-lane]]'s to build, and neither is a gate on the engine.

### 8 · What Kokoro remains for

The fast path for anything that wants speed over voice, and — since §5's amendment — the
**explicit** lane for a job that needs an answer now: `model: kokoro` on a resubmit, chosen by a
person, never reached for by the portal on its own. Its container, its image and `af_heart` are
untouched by this ADR. ADR-0083 §3's "both CPU paths remain" holds; what changed is that reaching
this one is a decision rather than a reflex.

[amended 2026-11-06, Daniel's call — ADR-0087's second amendment, [[obsidianai-tts-models]]: the
decision may also **stand**. An obsidianai room picks the model that reads each language,
`!tts-eng kokoro` / `!tts-ger kokoro`, and keeps it until it picks again — Kokoro chosen for speed,
where §5 kept it for a rerun. Asked whether that may stand beside §5's words, he answered: *"yes.
in this case we adjust simply for speed. I think the old adr was too harsh."* What it does not
change: the portal still never picks Kokoro by itself — a card refusal fails its job — and the voice
stays per engine: `af_heart` reads both languages there, German mangled, which he accepted.]

Because the two engines answer in **different voices**, the per-engine default voice is what makes
that resubmit one field: `kokoro` → `af_heart`, `higgs` → `boson_mabel`, so a rerun needs no
second thought about which voice name the other engine would even recognise. [added 2026-09-12 at
the routing session, Daniel's call — the portal's single deploy-wide `TTS_DEFAULT_VOICE` cannot
express it, and `boson_mabel` means nothing to Kokoro.]

## Measurements

All on msa2, 2026-09-12, through the bake-off rig so each row is the rig's own record; the German
briefing, `pick_de_prose_04` as the reference clip, `--max-chars 300`, 9 chunks, seed 1. Receipts:
[`app/tts/tools/bakeoff/records/shape/`](../../app/tts/tools/bakeoff/records/shape/README.md).

| Fact | Value | How |
|---|---|---|
| The port runs in a vendor image with **nothing installed** — the runner-up | ✔ — transformers 5.14.1, tokenizers, safetensors, `huggingface_hub`, accelerate, soundfile, numpy and `ffmpeg` | `pip list` inside `vllm-omni-rocm` |
| …and **the chosen image** | ✔ — transformers 5.16.1, torch 2.12.0+rocm10.0.0 on python 3.14.7, tokenizers, safetensors, `huggingface_hub`, accelerate, numpy, fastapi, uvicorn; **no ffmpeg, no soundfile** | `pip list` inside `rocm/vllm`, 2026-09-12 |
| AMD's `rocm/pytorch` family | torch + numpy, **no transformers** | same, two tags |
| Realtime, **the chosen image** (`rocm/vllm`, ROCm 10.0 / torch 2.12), whisper resident | **0.893×** (124.9 s audio in 139.9 s) | the rig's record |
| Realtime, the runner-up (`vllm-omni-rocm`, ROCm 7.2.3 / torch 2.11) | **0.504×** (120.1 s in 238.2 s) | the rig's record, same command |
| Realtime, the bench's own image (ROCm 10.0 / torch 2.13), card to itself | 0.884× (124.9 s in 141.3 s) | the control |
| …excluding first-chunk warmup | 0.986× against 0.541× | per-chunk lines |
| Transcript score of the same text and voice | **0.0711** in both ROCm 10 images — the same 124.9 s render — against **0.2332** in the ROCm 7.2.3 one, whose render is 120.1 s | the numbers screen through the whisper pod |
| whisper resident beside the render | 4.83 GiB held, 0.893× against 0.884× alone | the pod's `/health`, the two records |
| The chosen image's size | 89.4 GB unpacked, 27.2 GB pulled, 44 min to pull | `docker images`, the registry manifest, the clock |
| What the chosen image does NOT carry | `ffmpeg`, `soundfile` — hence §5's portal-side transcode | `pip list`, `command -v` |
| `ROCBLAS_USE_HIPBLASLT=0` (the vendor's gfx1201 knob) | no effect — 0.506× | a third run |
| Peak VRAM | 9535–9537 MiB — identical across all three images | `torch.cuda.max_memory_allocated` |
| Model load, 9.4 GB of weights from NVMe | 6.1–7.5 s | the rig's `load_s` |
| Higgs on the CPU | **0.024×** (6.58 s of audio in 272.6 s) | the same image, no card |
| The card after each container exit | `suspended` in 20 s, `runtime_usage=0`, 0 protection faults, AER 200 → 202 | host sysfs, `run.sh` |
| The port's `audio_head.weight … MISSING` note | in every image, including the ones Daniel scored 5 | run logs, round 3 and today |
| msa2's line | 11.7 MB/s | 100 MB from a CDN |
| nixci's gate volume | 341 G free | `df` |

## Consequences

- **The tts pod becomes a GPU consumer**: `manamesh.pods.tts.gpu = true`, and its compose names
  the by-path render node literally with `/dev/kfd` beside it — ADR-0084's amendment, enforced
  by `modules/service-pod.nix`'s eval-time assertion.
- **tts stops being backup-exempt** (ADR-0043 recorded "Backups: none"). The job is nas-only —
  the queue DB and rendered audio stay reconstructible — but the module's mold still stops the
  pod for the window. A render in flight is requeued by the portal's reap-on-startup; if
  audiobook-length renders become routine, that stop is what to revisit.
- **The weights leave the bake-off's cache**: the pod gets its own model cache on msa2's NVMe
  (the whisper shape, ADR-0083 §6), which is what finally lets [[tts-bakeoff-teardown]] delete
  `/var/lib/tts-bakeoff/` without taking the estate's engine with it.
- **Two consumers of the card** — ADR-0084 closed with that as its next question, and it is
  answered by measurement rather than by reasoning: the 0.893× row above ran with **whisper's child
  resident and holding 4.83 GiB**, against 0.884× with the card to itself. 9.3 + 4.8 GiB on a 31.9
  GiB card, no failure, no measurable penalty — ADR-0083 §4's "two processes computing at once is
  benign" holds for a resident neighbour too. Nothing here tests two *simultaneous* decodes.
- **The estate's biggest image by far** — 89.4 GB unpacked where gitlab-ee, the previous record, is
  ~3.8 GB pulled. msa2 has 845 G free and nixci's gate volume 341 G, so it fits; what it costs is
  ~27 GB of download on both boxes whenever the press moves the pin, and the gate blocks on it.
  [[gate-heavy-derivations]] is where that belongs if it becomes a problem. [amended 2026-09-13:
  the pin moves only by hand now (§3), so this is paid only by a deliberate move.]

## Alternatives considered

- **A nix-built image, torch from nixpkgs** (whisper's shape, ADR-0084 §3) — refused, and not
  on taste: `python3Packages.torchWithRocm` does not build at the estate's pin (a broken
  AOTriton `< 0.12` fallback against nixpkgs' aotriton 0.11.1b, `hosts/msa2/dgpu.md`), and the
  documented escape costs ~45 min and **44 GB RAM at `--cores 16`** — which the forge gate,
  whose every job runs under nixci's **5 GiB** docker memory cap, cannot host. The gate refuses
  this route, not the author.
- **A slim base plus pinned wheels** — a quarter of the size and robust, but **nothing in the
  press walks a wheel pin**, and Daniel's bound was explicit: *"Also 'not autoupdated' is not
  really something i want."*
- **nixpkgs' python packages on the vendor interpreter's path** — expressible in nix and
  autoupdating with the flake, but it mixes nix-built compiled extensions and their glibc into
  an Ubuntu interpreter: the silently-broken-image class. Never needed — the chosen image
  already carries them.
- **A second pod with its own mesh identity** — rejected on whisper's one-door precedent
  (ADR-0084's alternatives): a setup key, a policy, a second job file and two consumer changes,
  for no boundary the pod's own netns does not already give.
- **Qwen3-TTS** — the other finalist, out by Daniel's verdict; it won the German briefing on
  his ear by a nose and lost English cleanly (*"B is actually crazy good"*), and one generalist
  was his own bound.
