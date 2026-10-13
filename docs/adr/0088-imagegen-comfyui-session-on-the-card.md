# 88. Image generation: ComfyUI on the card as a session, behind a door for Daniel alone

- Status: Accepted — Daniel's calls in the design session of 2026-09-16/17 (the goal's Log carries
  them verbatim), and on 2026-09-17 the agent's nine build proposals, which he took in one line:
  *"all as recommended, you can begin. Note on 4: The timer should end when the session does so a
  session starting 11h later wont run into the previous sessions timeout."* The build is
  [[imagegen-pod]]; the runtime underneath it was measured first, in [[imagegen-runtime-rig]].
  [amended 2026-09-27, Daniel's calls: the idle clock is six hours and the tab grace five minutes —
  §2.] [amended 2026-10-13, Daniel's call: the weights live on the tank — §7, by ADR-0083 §6's
  amendment of that day.]
- Date: 2026-09-17
- Deciders: Daniel
- Amends: [0083](0083-gpu-consumer-shape.md) (§2's "the hold is zero" and §4's "one JOB at a time"
  — for this one consumer the unit that takes a turn is a SESSION; §3 — this is the consumer with
  no fallback that §4 named; §5 — a session is what the hold alarm cannot judge, so it gets a lane
  row of its own), [0075](0075-store-built-images.md) (a third image moved by hand, after minecraft
  and the Higgs engine), [0003](0003-per-service-pod.md) (one pod member outside the sidecar's
  network namespace — §4)
- Anchors: [0080](0080-two-lane-service-shapes.md) (lane 2), [0082](0082-msa2-discrete-gpu-oculink.md),
  [0085](0085-speech-higgs-on-the-card.md) (§3: a vendor image used verbatim, estate code bound in),
  [0086](0086-manyfold-model-library.md) (no login — the mesh group is the gate),
  [0013](0013-access-control-model.md), [0014](0014-storage-layout.md), [0011](0011-backups-kopia.md)

## Context

The R9700 was bought for image and video generation, and until today nothing on the estate made a
picture. Daniel wants ComfyUI, for himself alone, for three kinds of work: editing his photos,
realistic generation, and images a video model is meant to animate later. The card's two
consumers so far are JOBS — a ticket in the card queue, a child process, one piece of work, the
child exits, the card sleeps (ADR-0083 as amended 2026-09-12). ComfyUI is a person at a tab.

One measurement decides the shape. `[measured, the runtime rig's record]` ComfyUI opens the card
**when its process starts** — the child was spawned with the card `suspended` and woke it before any
prompt — and keeps it until the process exits; `/free` unloads models and the HIP context stays.
So the page cannot load without the card being held, and the opening sketch's "the first prompt
takes a card ticket" cannot be literal. The thing that takes a turn is the session.

## Decision

### 1 · The door
A lane-2 H2S pod at `imagegen.manamesh.org` — NetBird sidecar, nginx on the wildcard, and an engine
container — reached by `acc_imagegen`, Daniel's own four devices (*"Only me for the forseeable
future. Its not meant as a service but for me."* · *"all "me" devices + nixsurfer"*). ComfyUI has no
login, so the group is the whole gate — manyfold's posture. Rolled out in the H2S landings: mesh
identity, the pod, the name, and the Gatus rows one reconcile after the name.

### 2 · A session takes the card's turn, and three clocks end it
A session **starts on an explicit Start**, on a small page the pod serves while ComfyUI is not
running — never on a page load: a browser tab restored on any of four devices would otherwise hold
the card, across the 06:33 briefing for one. It takes a ticket in the card queue like every consumer
(`who = imagegen`), waits its turn however long that takes — the page names who holds the card and
since when, and the wall's queue line names the waiting `imagegen` — then runs ComfyUI as a child
inside the turn. The turn is given back only after the child has exited and the card was asked
whether it went back to sleep. Three clocks, Daniel's numbers:

- **idle — 30 minutes** (*"30min hold on the card is ok"*): restarted by every prompt, a cached one
  too, and again the moment ComfyUI's queue drains;
- **tab — 120 seconds** (*"Unless of course the tab closes"*): counted only while no websocket is
  open. A reload re-attaches within a second; the supervisor pings each socket, so a closed lid is
  noticed within a minute. A prompt from a client with no tab restarts the grace;
- **backstop — 12 hours** of holding the card (*"12h max at a time … The 12h are only a
  backstop"*): past it the session takes no new prompt — refused in ComfyUI's own error shape, so
  the tab shows the sentence — and ends with the running one. **It is the session's own clock** and
  ends with it (his note above).

**No clock fires while work is queued**: a batch queued before the lid closed finishes first
(ADR-0083 §2 — only the owner of the work may end it). Daniel's own Release is the owner ending it,
and asks once if a render is running. The three numbers are declared once
(`manamesh.gpu.dgpu.session`, `hosts/msa2/dgpu.nix`) and rendered into the pod and both lane checks.

[amended 2026-09-27, Daniel's calls, [[imagegen-session-clocks]]: **idle is six hours and the tab
grace five minutes**; the backstop stays at 12 hours. He first asked for the idle clock to go —
*"removing the 30min timeout and extending the timeout of "browser tab closed" to 5min from the 2"* —
and, told that it is the only clock that ends a session whose tab stays open on a machine that
stays awake (with no tab attached the tab clock always fires first), kept a long one: *"lets keep a
long one, 6h."* [measured, the pod's receipts, 2026-09-17 to 2026-09-27] Of 110 sessions, idle
ended 7, one of them followed by a new Start the same minute; the tab clock ended 37, and 8 of those
were followed by a new Start inside three minutes, which five minutes would have kept alive. The
cost is the one the Consequences below name, larger in practice: a tab left open on a desk holds
the card up to six hours past its last prompt while whisper and the speech engine wait. A way to end
a session from the wall is [[imagegen-wall-release]].]

[amended 2026-09-27, [[imagegen-wall-release]]: **the wall ends a session too.** While imagegen holds
or waits for the card, the wall's gpu area offers *end imagegen*; two taps end the session outright,
a running render included — the two taps are the one question, where the page asks once (Daniel:
*"button pressed - shutdown imagegen"*). It is the same `/_session/stop` with `force`, through a
daemon on msa2 whose socket only the hub container can see — ADR-0067's amendment of the same day.]

### 3 · The engine: AMD's image verbatim, three read-only binds, moved by hand
`rocm/pytorch:rocm7.2.4_ubuntu24.04_py3.12_pytorch_release_2.10.0` by digest, as a pure `pullImage`
recipe with no `trackedTag` (`app/imagegen/image.nix`). Chosen by measurement: 58 renders on it,
every repeat of a seed the same picture byte for byte, where ROCm 10 / torch 2.13 was 14 % faster
and gave black and differing pictures on this card. What the estate adds is never a layer
(ADR-0085 §3's reasoning — a derived image re-loads 40 GB whenever anything in it moves):

- the **supervisor**, estate code, from the pod's folder;
- **ComfyUI v0.36.0**, pinned by commit (`comfyui.nix`) — byte-identical to the tree the rig ran;
- **a tree of 66 wheels** (`pydeps.nix`), put ahead of the image's site-packages. The list is
  written by pip's own resolver *inside the image*, constrained to the rig's `pip freeze`
  (`tools/lock-pydeps.py`), and fetched by sha256; a `.pth` file, a collision or an sdist is refused
  at build.

All three **move by hand, together** — Daniel: *"comfirmed, yes"* for the base image, the wheelhouse
and the ComfyUI rev, under his rule *"Updates that dont break the setup or are needed for
security."* A new runtime can be wrong with no gate noticing; that is what ROCm 10 did. Sidecar,
nginx and the supervisor keep moving on their own. The container runs **non-root** (uid/gid 33 — the
image's interpreter is a world-readable venv, so ADR-0085's uid-0 exception is not needed), with no
capabilities, a read-only root and the two device nodes. Flags: ComfyUI's defaults are right on
gfx1201; `--reserve-vram 4` is needed (the 20B edit model fills the card), `--disable-smart-memory`
is the named fallback, and `--use-ck-attention` stays off until the models are chosen — it draws
another picture per seed, as repeatably.

### 4 · The engine has no network — a departure, named
The estate's convention (ADR-0003, the onboarding guide) puts every pod member in the sidecar's
network namespace, so members talk on loopback under one mesh identity. Here **the engine container
is `network_mode: none`**, and nginx reaches the supervisor through a unix socket in a directory both
mount. One mesh identity still holds — nginx is the only mesh surface. What the departure buys:
every render of the rig ran with no network, so the engine needs none; and the container that can
program the card, loads third-party checkpoints and carries ~100 wheels that age by design has no
way out and nothing to download. It is also what makes the hand-moved posture defensible: "needed
for security" rarely reaches a process with no network behind a policy naming four devices.
Consequence: a model never arrives through the UI — downloads are a separate, written-down step.
The socket itself has no login and no TLS — the mesh door stands in FRONT of nginx — so who can
reach its directory is who can skip that door (ADR-0068: a new interface is measured from the other
side): `0750`, owned by the supervisor's uid, its group the nginx image's worker; msa2 has neither
id of its own `[measured]`, which leaves root.

### 5 · One process every request passes, and it refuses loudly
The supervisor proxies everything, the websocket included, so its rules cannot be skipped: a write
or a websocket from another origin is refused (ComfyUI checks origins only on loopback hosts); with
no session a page request gets the landing page and an API call a named 503; a card or queue that
cannot be had **refuses the session by name**, and a child that dies ends it with the child's last
words — on the page, in the state file, in a receipt. There is no CPU lane: this is the consumer
without a fallback that ADR-0083 §4 named, and the answer to it is the queue that already exists.

### 6 · Watching a session
- **The state file** (`imagegen-session/v1`) is rewritten on every change and on a 30 s heartbeat,
  idle or not — it is the session's liveness clock. **Receipts** per session and per prompt carry
  the ticket and the wait, whether the card was woken, peak VRAM from the child's fdinfo (sampled
  four times a second), the correctable AER delta over the **whole** PCIe chain, the end reason and
  the error text; `unread`, never zero. A prompt a session ended under gets `lost`.
- **A lane row of its own** (`services_imagegen-lane`, `hosts/msa2/imagegen-lane-check`): the hold
  alarm counts any open DRM fd as a holder — right for a job, blind for an abandoned session — so
  this row reads what the session says about itself and asks the queue whether it agrees: a
  supervisor that stopped writing, a session past its backstop, a published clock that passed with
  nothing ended, a ticket without a session or the reverse, a session the engine ended (30 minutes,
  then it clears), and a self-test that differed — which never clears by the clock.
- **The tts lane alarm learns who holds the card.** Its two-hour bound rested on "the only other
  consumer is whisper". Past the bound it now asks hoststats' relay of the queue: behind a session
  inside its declared backstop (plus the same two hours) the wait is healthy; behind a job it reds
  as before; if the holder cannot be read it reds and says why.
- **The wrong-answer detector is machinery**: a self-test renders one seed twice across a restart of
  ComfyUI and compares pixels, against each other and against the rig's reference. On demand from
  the page, and owed at every hand move of the engine.

### 7 · Where things live
Weights on msa2's NVMe, read-only, seeded by hand, backup-exempt (ADR-0083 §6) — **until 2026-10-13;
since then on `tank/models/imagegen`, read-only, with the NVMe folder searched first and empty**
(ADR-0083 §6 as amended that day: 561 GiB of them had taken msa2's root disk to 89 %). ComfyUI's writable
world on NVMe — its user directory holds a SQLite file, and a database never goes on NFS. Pictures
on `tank/imagegen`, a dataset of their own (*"yes, seperate dataset"*): `work/` is ComfyUI's output,
`input/` its input, `library/` what Daniel keeps (the library task's). Backed up: the user directory,
`library/`, `input/`; `work/` is exempt — iterations, each reproducible from the workflow inside it.

## Measurements

msa2, 2026-09-17, on the pod's own engine on a hand-run bench; the rig's numbers are in
`app/imagegen/tools/rig/`.

| Fact | Value |
|---|---|
| ComfyUI opens the card at process start, before any prompt | `card_at_spawn: suspended`, `woke_card: true` (rig record) |
| The pod's engine against the rig's reference picture (Krea 2 Turbo, seed 20260917) | pixel sha256 `b0704cd4…bf6f3` — identical, first render through the door |
| Cold render through the door / in the rig | 18.3–18.5 s / 18.7 s |
| ComfyUI up as uid 33, read-only binds, no network | 6.5–7.5 s |
| Peak VRAM, same render, sampled at 1 Hz / 4 Hz / the rig | 18.8 / 24.9 / 25.1 GiB |
| The card after every session end (idle, tab, backstop, release, crash, self-test) | `suspended`, no ticket left |
| Tab grace at its production value | queue drained 15:39:11Z, session ended `tab-closed` 15:41:15Z |
| Self-test | two cold renders across a restart, identical and equal to the reference, 58 s |
| A child killed mid-render (`-9` at step 2 of 8) | `crashed`, the child's last log lines in the detail, the prompt's receipt `lost` |
| A container without the grant | `refused`: "/dev/kfd is not in this container — the card's grant is half present", no ticket taken |
| A wait behind another holder | the page names the holder; hub `/api/host` relays `[bench-holder, imagegen]`; the session starts by itself on release |
| The engine image: pulled / store tar / in docker | 10.4 GB / 29.5 GB / 59.2 GB |
| Its cold `docker load`, every layer new | **1 m 53 s** against the pod unit's 300 s start — the number ADR-0085 §3 said nobody had |
| pip's plan inside the image, constrained to the rig's freeze | 66 wheels, no sdist; the tree is 1.1 GB |
| nginx (the estate's image, the pod's config, the wildcard) to the supervisor's unix socket through a `0750 33:101` directory | 200 on `/_session/healthz` over TLS, the landing page, `GET /` asleep → 302 `/_session/`, :80 → 301 |

## Consequences

- **whisper and the speech engine wait a session out** — up to twelve hours, by decision; strict
  FIFO stands and nothing revokes a turn (ADR-0083 §4). Two obsidianai waits can expire behind a
  session: the 06:33 briefing's 900 s for its audio and a voice note's 3600 s transcription timeout.
  The cost is the Matrix voice message, never the file (ADR-0085 §7) — recorded, not changed.
- **The nightly backup stops the pod at 03:46 UTC** (the module's mold), which ends a session
  running at that hour with `shutdown`.
- **A hand move is a procedure** (`app/imagegen/README.md`): prefetch on msa2, regenerate the wheel
  lock inside the new image, the self-test, then the MR. The cold load fits the pod's start, so no
  pre-load is owed at this size.
- **The card queue's copies are gated**: `gpuqueue.py` and `card.py` now exist four and three times,
  and `checks.gpu-queue-copies-identical` reds a drifted one by name.

## Alternatives considered

- **Start on page load, or on the first prompt** — the first holds the card on a restored tab; the
  second is impossible, measured above.
- **A CPU-only ComfyUI serving the page and a card child for prompts** — two engines, two node lists
  and the websocket's progress events on the wrong one.
- **A turn per prompt** — ComfyUI must exit to release the card, so every prompt would pay an
  18–32 s cold start; Daniel's 30 minutes say otherwise.
- **The wheels as a derived image layer** — every wheel or ComfyUI move re-loads 40 GB; ADR-0085 §3.
- **nixpkgs' `comfyui` module** — behind the torch wall (`hosts/msa2/dgpu.md`); and nixpkgs' python
  packages on a vendor interpreter mix two libcs.
- **nginx straight to ComfyUI with a watcher beside it** — a watcher cannot count tabs, refuse a
  prompt past the backstop, or show the wait where he sits.
- **The engine in the sidecar's namespace** — the boring shape; it gives a container with the card
  an internet route it was measured never to need.
