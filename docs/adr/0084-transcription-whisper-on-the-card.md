# 84. Transcription: whisper large-v3 on the card, the CPU as its loud fallback

- Status: Accepted — decided by Daniel across the engine search's six sessions (2026-09-06
  to 2026-09-09) and the shape session of 2026-09-09; built in the same session
  ([[whisper-card-lane]]). [amended 2026-10-07, Daniel's call: the HIP library is
  unstable's recipe built in the release's package set, no longer unstable's own build —
  §3's first bullet.]
- Date: 2026-09-09
- Deciders: Daniel
- Amends: [0027](0027-recording-pipeline.md) (the pipeline's whisper call no longer forces
  `language=de`; the whisper pod's engine and lane), [0083](0083-gpu-consumer-shape.md)
  (its "nothing has run on this card as a service yet" ends here; §2's hold is now a
  declared value; §1's lane-2 dialect names the node literally, see Consequences)
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2, an equal destination),
  [0082](0082-msa2-discrete-gpu-oculink.md), [0075](0075-store-built-images.md),
  [0019](0019-netbird-from-unstable-overlay.md) (the by-name unstable overlay),
  [0068](0068-policy-is-reachability.md), [0062](0062-wall-display.md) (the wall's lane)

## Context

Every recorded session and every voice message becomes text through one service: the
whisper pod on msa2, faster-whisper large-v3 in float32 on eight pinned cores, deliberately
tuned for quality over speed, taking about as long as the audio (0.6–3.4× realtime). The
sessions are German tables full of English game terms with at least one English-speaking
player; the goal is the best text for that mixture. msa2 gained a 32 GB Radeon AI PRO R9700
(ADR-0082), and ADR-0083 decided how any service uses it — before any service did.

The question underneath was bigger than speed: which engine and model give the best
transcript of this mixture, with what settings, on which lane, with what fallback. It
could not be chosen from documents. Daniel recorded a **golden record** — four scripted
passages read through Craig, later two more at the table's own switch density, six tracks
with a known-good text — and the engine search ran twenty-odd candidates on the card in a
docker bench against it, then took the finalist where the scripts are blind: a real
two-hour session, room tone, silence, stamps. The record of that search is
[[transcription-engine-search]], [[transcription-engine-newcomers]] and
[[transcription-engine-finalist]]; the decision session's own weighing is
[[decide-transcription-future]].

## Decision

### 1 · The engine is whisper large-v3, through faster-whisper on CTranslate2

Daniel: *"whisper it will be in the future. faster. better. less vram."* On the golden
record no engine beat whisper on both long-speaker tracks; every candidate that came close
committed to one language and translated the other, which is the one failure this mixture
cannot afford. VibeVoice-ASR tied whisper on words under the German-first rule and lost
where the scripts cannot see: two of five tracks of a real session to runaway generation,
a 43-minute piece returned empty, text written into digital silence, twenty gigabytes,
and the bench's first page fault on the card — the dated no in the finalist's Log.
`large-v3-turbo` loses the long-English half of the rule and translates asides that
large-v3 keeps literal. Whisper on the card is deterministic and, with the same prompt,
returns the CPU's text: identical on 14 of 18 golden runs and one word apart on the rest,
the real DM track twice byte-identical.

### 2 · The settings

- **`language` is not sent.** The token is whisper's OUTPUT language: forced `de` made
  English speech come back translated (0.614 against 0.092 on the English DM track), and
  cost nothing on German-dominant speech (word for word identical on every German track,
  CPU and card). Detection is once per file from the first 30 s of VAD-filtered speech.
  `multilingual=True` is not the fix (0.450). Shipped as [[whisper-language-auto]].
- **The production prompt stays**; without it, forced German got worse, not better.
- **No hotwords.** Measured 2026-09-09: a gain on the golden six (37 → 44 of 46 game
  terms) and, on a real two-hour track, three whole windows replaced by the prompt text —
  the prompt-echo class, structural, not adopted.
- **VAD on, beam 5, temperatures 0–1, `condition_on_previous_text=false`**, the
  thresholds as they were: Daniel's "stop tuning whisper config" stands, and the
  measured facts about these knobs live in `app/whisper/README.md`.
- **fp16 on the card, float32 on the CPU.** fp16 with `CT2_CUDA_ALLOCATOR=cub_caching` is
  the measured card configuration (26–193× realtime on seven real tracks); float32 stays
  the CPU's quality-maximal, deterministic reference.

### 3 · The lane and the shape: lane 2, the pod as it is, an engine child per residence

Three shapes were weighed ([[decide-transcription-future]], 2026-09-09). Lane 2 with a
store-built image — the whisper pod's shape since ADR-0075 — is the decision, for one fact
above the rest: **every card-side whisper measurement in the record ran on a nix-built
CTranslate2 with HIP**, never in the docker bench, because CTranslate2's PyPI wheels are
CUDA-only and no maintained image carries this engine for this chip. So the userspace
comes from nix whatever the runtime, and the runtime that keeps everything else unchanged
— the peer, its address, the CI street alias, both callers, one variable in the landing —
is the one the pod already has. Lane 1 stays available as a later pure shape migration,
after the street move ([[ci-street-runner-only]]); a vendor image is the right lane for a
torch-class engine, which this is not.

- **CTranslate2 with HIP, unstable's recipe built in the release's package set** (`flake.nix`
  `fromUnstable`, ADR-0019's rule and its 2026-10-07 amendment): 26.05's 4.7.2 has no ROCm
  option; unstable's 4.8.2 does, gfx1201 only, CUDA off. Stable's python binding follows the
  one attribute. The override is the one the bench's rig built. [amended 2026-10-07, Daniel's
  call ([[whisper-decoder-release-set]]): until then the library was taken BUILT from
  unstable and linked into the release's python — the derivation that was measured, for as
  long as unstable's toolchain stood still. Unstable went to glibc 2.44 with the release on
  2.42, and the binding could no longer load it. The library is now compiled by the
  release's gcc against the release's glibc and ROCm — 7.2.3 in both sets that day.]
- **The model lives in a child process** (ADR-0083 §2): spawned on the first job, quit
  **30 minutes** after its last — the value declared once in `hosts/msa2/dgpu.nix`
  (`manamesh.gpu.dgpu.holdMinutes`) and rendered into the pod — and exiting on its
  parent's closed pipe. [amended 2026-09-13, recording a change already made: the value is
  **0** since [[gpu-job-queue]] (ADR-0083 §2 and §4, amended by Daniel 2026-09-12), so the
  child exits when its job ends and jobs take turns on the card; the declaration and the
  rendering are unchanged.] The front keeps the door, the FIFO queue, `/health` and the job
  file; the child streams every decoded segment back, so **the wall's lane draws the same
  `whisper-job/v1` file on either device** (Daniel: it "should work the same regardless
  of transcription on GPU or CPU"). `status: ok` now means the door is open; an idle pod
  with no child is healthy by design.
- **Locked down** (Daniel: "if it can be containerized/isolated it is"): a pinned non-root
  user (uid 1500), `cap_drop ALL`, `no-new-privileges`, a pids ceiling, a read-only root
  with a tmpfs upload spool, exactly the two device nodes, `render` as belt-and-braces.
  Measured before the change, the container ran as root with docker's default
  capabilities and a writable root; the lane-1 mold's PID 1 holds nspawn's 27
  capabilities and sees the host's whole store. Both lanes are namespaces and cgroups on
  one kernel, and the device cgroup is the fence in both.

### 4 · Routing and the fallback: GPU > CPU, loud, latched

One explicit function (`app/whisper/app/engine.py` `route`): the card, unless the
operator's **`refuse-card` sentinel** sits in the state dir, or the card **refused
earlier in this process's life**, or the pod is configured `cpu`. A refusal is any error
or death of a card child — the render node missing under the name ROCr opens, HIP failing
to initialise, the page-fault class of 2026-09-07 mid-job — and it **latches**: the job
re-runs once on a CPU child and the pod stays on the CPU until its next start, so it never
retries into a wedged card (dgpu.md rule 3). Never silent: the reason is in the job file,
in the receipt, on `/health`, and hoststats turns it into a degraded note on the wall.
A job failing for its own reasons (bad audio) is the caller's 500 and blames nothing.
The startup refuses to serve in card mode without `CT2_CUDA_ALLOCATOR=cub_caching`
(Daniel, 2026-09-07 — the failure it prevents is silent). The richer routing mechanic
Daniel named ("where do we route") is a later session; the seam is this function.

### 5 · The receipt (ADR-0083 §5)

Per job, in the job file's `last`: device, compute type, allocator, realtime factor, the
child's VRAM from its own `/proc` fdinfo, the root port's correctable AER delta from sysfs,
whether the card was woken for this residence — each `unread` when it could not be read.

### 6 · The quality goal, measurable, and where the sample lives

The measure is the golden record: names-excluded word error rate per track, the game-term
hits beside it, and the no-gold diagnostics on real audio (words in VAD-empty stretches,
omissions, impossible stamps, loops). Its home: the audio and the read scripts are in
`campaigns/meeting-minutes` (LFS on `/tank/gitlab`, snapshotted nightly) and the scripts
verbatim in [[transcription-engine-search]]; the scorer, the runners, the docker bench, the
gold texts and manifest and every golden-record run record live in this repo at
[`app/whisper/tools/bakeoff/`](../../app/whisper/tools/bakeoff/README.md) — *amended 2026-09-09*: the
bake-off's durable and teardown tasks moved them there and cleared msa2 scratch of the rest
([[whisper-bakeoff-durable]], [[whisper-bakeoff-teardown]]); the pre-decoded arrays are
rebuilt from the campaigns audio, the manifest's checksums the proof.

### 7 · What the CPU path remains for

The fallback (ADR-0083 §3, Daniel: both CPU paths remain), the deterministic reference
the card's text is checked against, and the lane the sentinel forces while a card is
suspect. It is the same image, the same door and the same job file.

## Measurements

| Fact | Value | How |
|---|---|---|
| CPU lane | large-v3 float32, 8 cores, 0.6–3.4× realtime | the search's Log |
| Card lane | large-v3 fp16 + `cub_caching`, 26–193× on seven real tracks; 13–17× on the golden takes | the finalist's Log |
| Card vs CPU text, same prompt | identical on 14 of 18 golden runs, one word apart on 4; the DM track twice byte-identical | session 6, the finalist |
| `language=de` on English speech | 0.614 vs 0.092 WER; German tracks identical | the golden record |
| Hotwords | 37 → 44 of 46 terms on the golden six; three echoed windows on a real track | 2026-09-09 |
| The HIP library | nixpkgs-unstable `e5ead30`, `ctranslate2` 4.8.2, `WITH_HIP`, gfx1201; 6 derivations built, 232 substituted, under six minutes on msa2; closure 4.4 GiB | the rig's `fw-rocm.nix`, `nix path-info` |
| Isolation before | root, 14 default capabilities, builtin seccomp, no userns, writable root | `docker inspect`, `/proc/<pid>/status` |
| The gate | nixci N100, cache.nixos.org only, `flake-check` 45 m → 120 m | nixci `gate-image.nix`, `forge-runners.nix` |

## Consequences

- **The forge gate compiles the HIP library** on every MR and press that moves it; the
  maiden number and the long-term home are [[gate-heavy-derivations]]'s.
- **The whisper image is ~4.4 GiB heavier** and docker holds a copy; msa2 has the room.
- **The first waker.** ADR-0082's "never woken since it was denied" baseline ends; the
  card's wake count and AER series become numbers to read per receipt.
- **A compose grant names the node literally, with an assertion** (amending ADR-0083 §1's
  "through the pod module's env"): the by-path gate reads compose text and would go blind
  to a `${VAR}` source, and a wrong compose path fails loudly, unlike a skipped
  DeviceAllow. The declared node and the compose line are one fact by `modules/service-pod.nix`.
- **The render target is boot-dependent** (renderD128 on every boot so far); the engine's
  minor check turns a drift into a named CPU fallback rather than a silent absence. Since
  2026-11-28 the pod's unit resolves the target from the by-path link at each start, and the
  check is the backstop (ADR-0083 §1 as amended that day, [[gpu-pods-kernel-name]]).
- **The CI street alias is unchanged**; whisper's move to the runner's forwarder stays
  [[ci-street-runner-only]]'s.
- **tts may copy the shape**: the same grant option, the same child-per-residence rule.
- **Two consumers of the card is the next question**; ADR-0083 §4 already says there is no lock.

## Alternatives considered

- **Lane 1 (nspawn, nix-native)** — the CI street move first, a re-seeded mesh identity,
  a `/dev/kfd` door under nspawn never opened on this estate, a two-variable landing; no
  stronger boundary as measured. Available later as a pure shape migration.
- **Lane 2 with a vendor image** — no image carries this engine for this chip; adopting a
  community one drops the wrapper, the queue, the job file and the byte-identity evidence.
- **A second `whisper-gpu` pod with caller-side routing** — a setup key, a policy, two
  consumer changes, a second job file; rejected for the one-door shape.
- **Hotwords, `large-v3-turbo`, VibeVoice-ASR, Qwen3-ASR, parakeet and the rest of the
  field** — measured out; the search tasks carry each number and each reason.
- **Refusing the job instead of falling back** — ADR-0083 §3's default; Daniel declared
  the CPU path as whisper's fallback, and the fallback is loud.
