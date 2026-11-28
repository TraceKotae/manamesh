# 83. How a service uses the GPU — one grant, one hold, one watch that cannot wake the card

- Status: Accepted — decided by Daniel 2026-09-06 across one design session, in two
  sittings (model residence in the morning, the rest in the afternoon). Nothing has run on
  this card as a service yet: this ADR is written *before* the first consumer so the first
  one does not become the pattern by accident, the way jellyfin became the transcoder by
  enumeration accident a day earlier.
- Date: 2026-09-06
- Deciders: Daniel
- Amended by: **§2 and §4 amended in place 2026-09-12** (Daniel: *"lets amend both in place"*) —
  [[gpu-job-queue]]: the card holds nothing between jobs and one queue makes it sequential and
  FIFO. The ⚠ blocks in those two sections are the change; everything else here stands.
  **§6 amended in place 2026-10-13** (Daniel, [[msa2-root-disk-at-the-press]]) — imagegen's weights
  live on the tank and its pod reads them there; the ⚠ block in §6 is the change, and whisper's and
  the speech engine's weights stay on NVMe.
  **§1 amended in place 2026-11-28** (Daniel's go, [[gpu-pods-kernel-name]]: *"lets go properly right
  away"*) — the lane-2 `target:` is the node's kernel name, resolved from the by-path link at each
  start, never a number written in compose; the ⚠ block in §1 is the change.
  [0088](0088-imagegen-comfyui-session-on-the-card.md) (2026-09-17 — the third consumer, ComfyUI, is a
  person at a tab: for it alone the unit that takes a turn is a SESSION that holds the card while he
  works, §2's zero hold is not its rule, and it is the consumer without a fallback that §4 named; a
  session is also what §5's hold alarm cannot judge, so it has a lane row of its own)
  [0084](0084-transcription-whisper-on-the-card.md) (2026-09-09 — the first consumer: whisper on the card; §2's hold is declared in `hosts/msa2/dgpu.nix`; §1's lane-2 grant names the node literally with an eval-time assertion, because the by-path gate reads compose text)
- Amends: [0082](0082-msa2-discrete-gpu-oculink.md) (its open decision 3 — "the first
  compute workload's shape" — is answered here for every workload; which workload comes
  first is not this ADR's question)
- Anchors: [0080](0080-two-lane-service-shapes.md) (the three lanes this grant has three
  dialects for; the GPU userspace lives inside the consumer),
  [0014](0014-storage-layout.md) (NVMe is the hot tier, the tank is bulk — the measurement
  below says which one model weights are), [0067](0067-hub-control-plane.md) (hoststats is
  the one place the card is read), [0033](0033-observability-gatus-ntfy.md) (the hold alarm's
  row), [0045](0045-on-demand-game-servers.md) / [0052](0052-foundry-on-demand.md) (the
  reaper mold, considered and rejected here)

## Context

msa2 has had a 32 GB Radeon AI PRO R9700 since 2026-09-05 (ADR-0082). It works, it sleeps
quietly, and **nothing on the estate may open it**: no container is granted it, the host
carries only `rocm-smi`, and jellyfin was deliberately pinned to the iGPU so a media server
could not wake a compute card. That denial bought a clean starting point — the card's idle
behaviour is now a property of the configuration rather than of what happens not to probe
it — and it expires the moment the first workload is granted the device.

Two service arcs are waiting on that grant (transcription, speech), and the image and video
generation the card was bought for is behind them. The first grant sets the pattern the rest
copy, so the pattern is decided here, once, rather than discovered three times.

What this ADR does **not** decide: which workload goes first, which engine or model it runs,
or what any of them costs. Those belong to each service's own arc.

## Decision

### 1 · The grant — one rule, three dialects

**A GPU consumer is granted exactly two device nodes — the card's by-path render node and
`/dev/kfd` — and nothing else.** The name is declared once in Nix and rendered into whichever
lane the consumer lives in; the device cgroup is the fence.

| lane (ADR-0080) | dialect |
|---|---|
| 0 · host unit | `DevicePolicy=closed` + `DeviceAllow=` both nodes |
| 1 · nspawn container | `allowedDevices` both nodes + the binds + the userspace inside (jellyfin's three halves) |
| 2 · docker pod | compose `devices:` **long syntax** (`source:` / `target:` / `permissions:`) + `/dev/kfd` |

Lane 0 is named deliberately: a plain host unit is a legitimate GPU consumer for anything
that needs no mesh identity, and the first one — a measurement rig — is likely to be exactly
that.

**The lane-2 spelling is long syntax, and that is forced, not chosen** (measured 2026-09-06,
correcting this ADR's first version, which carried the short `a:b` form the repo's briefings had
used since the day before — untested). Short syntax splits the entry on `:`, and a by-path source
is full of colons, so docker reads the BDF's own colons as the mapping's fields: `docker run
--device /dev/dri/by-path/pci-0000:01:00.0-render` answers **"bad mode specified: 00.0-render"**,
the remapped form answers **"bad format for path"**, and compose answers **"confusing device
mapping, please use long syntax"**. The long form carries the colons intact — proven on the iGPU:
a container given `source: /dev/dri/by-path/pci-0000:01:00.0-render` with `target:
/dev/dri/renderD129` saw exactly `226, 129` inside.

```yaml
devices:
  - source: /dev/dri/by-path/pci-0000:06:00.0-render   # the card, by address
    target: /dev/dri/renderD128
    permissions: rwm
  - /dev/kfd                                            # no mapping needed, stays short
```

Four refusals, each with a reason:

- **Never `/dev/dri` whole.** It passes the directory, so the consumer gets *both* GPUs and
  cannot pick one. With two cards in the box that is a real difference (`hosts/msa2/igpu.nix`).
- **Never `privileged`.** It dissolves the only fence this decision has.
- **Never `renderD<n>` or `card<n>`.** ADR-0082 decision 4; `flake.nix`'s `gpu-device-by-path`
  refuses it in any unit, and this ADR extends that check to compose (see Consequences).
- **Never compose short syntax for a `/dev/dri` node.** It cannot name a GPU by address, so
  whatever it says, it is naming a number. The same check refuses it.

> ⚠ **Amended 2026-11-28 (Daniel, [[gpu-pods-kernel-name]]): the `target:` is the node's kernel
> name, resolved at each start — never a number written in compose.** What opens a GPU inside a
> container looks its node up by the name sysfs gives it: ROCm opens `/dev/dri/renderD<the minor
> KFD reports>` (`renderD%d` in the tts engine's runtime, read on msa2 that day), and libdrm takes
> a node for a render node only under that name (ADR-0039's 2026-11-22 amendment). That name is
> probe order. The example above writes `renderD128`, right only while the boot finds the R9700
> before the iGPU — true on every boot so far, by luck, not by declaration; a boot that numbered it
> otherwise would have left whisper on the CPU and the speech engine and imagegen without the card,
> until a hand edited three compose files. So before each start the pod's unit follows the by-path
> link and hands compose the node's kernel name (`modules/service-pod.nix` `renderNodes`; a
> `gpu = true` pod gets `GPU_RENDER_NODE` for the declared card without naming it), and the entry
> reads:
>
> ```yaml
>   - source: /dev/dri/by-path/pci-0000:06:00.0-render   # the card, by address
>     target: ${GPU_RENDER_NODE:?…}                      # its kernel name this boot
>     permissions: rwm
> ```
>
> The third refusal above now covers the target as well: `gpu-device-by-path` refuses a
> `renderD<n>` or `card<n>` there, and the pod module refuses a `gpu = true` pod whose card is not
> mapped in under `GPU_RENDER_NODE`. The engines' own check — KFD's minor against the node present
> inside — stays, as the backstop that refuses the card by name should the two ever disagree. The
> same step carries Jellyfin's iGPU, which its own unit resolved this way from 2026-11-22.

**Why the cgroup and not permissions:** measured on msa2 2026-09-06 — `/dev/kfd` is
`crw-rw-rw- root:render` and *both* render nodes are `0666`. Group membership grants nothing
that the file mode has not already granted to everyone; the device allowlist is the entire
boundary. A consumer still joins `render`/`video` where its lane makes that natural, as
belt-and-braces — jellyfin's rule, "0666 luck is not a contract" — but nothing rests on it.

**Why the name is declared once rather than spelled per consumer:** a `DeviceAllow` naming a
path that does not exist is *silently skipped* — a debug line, no grant, no failed unit, and
the consumer quietly falls back to software (`hosts/msa2/dgpu.md` rule 2). A mistyped BDF
therefore fails invisibly. One value, rendered into every dialect, makes that class of
failure impossible; the cost, accepted, is that a compose file names its GPU through the
pod module's env rather than in its own text.

### 2 · The hold — residence is uniform, and expiry closes the handles

**Every model, every size: a rolling 30 minutes from the last job.** No size cutoff — a cold
start is mostly fixed cost (framework plus HIP init), which size does not predict, and sleep
is decided estate-wide by the last handle, so a per-service cutoff would pay both costs at
once.

**The 30 is one declared Nix value**, rendered into every consumer so they cannot drift.
Changing it is a deploy, not a runtime knob. ⚠ **Amended 2026-09-06 while building the
watch:** this originally said "and into the alarm threshold below". It no longer feeds the
alarm — see §5's amendment — and it has **no consumer at all until the first GPU service
ships**, so the value is not declared yet. Declaring a number nothing reads would be
scaffolding; the first consumer's build declares it.

**Expiry closes the handles, not just the model.** A live HIP context holds `/dev/kfd`:
freeing tensors leaves the card awake for ever, BACO silently lost and nothing red. The
honest mechanism is an engine child process that exits — a consumer that cannot prove its
handles closed has not implemented this.

> ⚠ **Amended 2026-09-12 (Daniel, [[gpu-job-queue]]): the hold is ZERO. A model unloads when
> its job ends.** `manamesh.gpu.dgpu.holdMinutes = 0`, and each engine quits its child at the
> end of its own job rather than waiting for a timer.
>
> **What changed is a measurement, not an opinion.** The 30 minutes above was chosen before
> any consumer existed, on the reasoning that a cold start is mostly fixed cost. It is — and
> the cost turned out to be 2.8 s (whisper) and 6.1–7.5 s (the speech engine). Against that,
> the hold was measured paying **67:1**: on 2026-09-12 a render with `elapsed_s 26.9` and
> `load_s 7.5` was followed by `hold expired (idle 1811s, 1 jobs)`, and no second job came.
> The card was awake **32.5 %** of that boot against ADR-0082's 3.1 % baseline. The briefing
> that render serves runs once a day, so its hold could never pay off at all.
>
> **The argument for a uniform hold survives; it just never covered VRAM.** "Sleep is decided
> estate-wide by the last handle" is about *sleep*, and it is still true. It says nothing about
> the 9.5 GiB a resident model holds while a third consumer cannot load — which is the question
> [[gpu-job-queue]] was opened to answer.
>
> **The hold loop stays, at zero, as the BACKSTOP.** The end-of-job unload is the mechanism; a
> child orphaned by a path that never reaches it is reaped within a tick instead of living until
> the pod restarts. A guarantee belongs where the code failing cannot skip it.

**Enforcement is the consumer's own, and nothing on this estate kills a GPU job.** The reaper
mold (ADR-0045/0052) was considered and rejected: it reaps what it cannot read, which is
benign for a game world and destroys a long render. Only the owner of the work may end it.

### 3 · The fallback — declared, and never silent

**Every GPU consumer declares, in its own file, what it does when the card cannot be opened**,
and the estate's default is to **refuse the job with a distinguishable error — never to
degrade silently**.

For the two consumers that exist today the declaration is already made (Daniel, 2026-09-06):
**both the CPU transcription and the CPU speech paths remain, as fallbacks.**

This rests on a measured failure mode: a wake attempted while the dock is unpowered ends in
`runtime_status=error` with no recovery short of a host reboot, and every driver-level
recovery is worse than the fault (`hosts/msa2/dgpu.md` rules 3–4). A consumer that retries
into that turns one fault into a loop; a consumer that silently drops to software turns a
300 W asset into a mystery. Both callers already have the semantics for a refusal —
dnd-worker retries a dropped connection five times and treats 4xx as permanent; obsidianai
raises on any non-2xx.

### 4 · Contention — no lock; a failed allocation is a normal outcome

**There is no estate-wide GPU lock, and no consumer waits on another.** A consumer that
cannot open the card or cannot allocate takes its declared fallback (3) and records that it
did (5).

A job lock was proposed and rejected on the reasoning that killed it: **residence, not the
job, holds VRAM**. With a 30-minute hold, two consumers keep their weights resident whether
or not their jobs overlap, so serialising jobs arbitrates the wrong resource. What remains —
two processes computing at once — is benign: the scheduler time-slices, both finish slower,
and the 300 W cap is unchanged. And the waiting would have to be built where it cannot be:
the current speech engine is a vendor image, so any wait would live in the estate portal in
front of it, holding a lock across a residence window it does not control.

**The trigger for building real admission control is named: the first consumer that has no
fallback** — image or video generation — and it will be designed then against measured
footprints rather than guessed ones. Until then the residence expiry is the only coordination
primitive on the card, and it is enough. Admission control, when it comes, gates *new* jobs;
it never kills running ones.

> ⚠ **Amended 2026-09-12 (Daniel, [[gpu-job-queue]]): there IS a queue now. One job runs on the
> card at a time, in the order the jobs arrived.** It shipped *before* the fallback-less consumer
> this section was waiting for, because the measurement in §2 moved the question: the contention
> was not something a third consumer would create, it was something the hold was creating already.
>
> **This section's core reasoning is upheld, not overturned.** "Residence, not the job, holds
> VRAM, so serialising jobs arbitrates the wrong resource" was and is correct — which is why the
> answer removes the residence (§2) rather than scheduling it. A two-slot VRAM design with
> per-consumer footprints, holds and release-on-request was worked out in the same session and
> **dropped by Daniel**: every part of it exists to let two models be resident at once, and
> nothing is resident any more. It returns only if one consumer's reloads are measured to hurt.
>
> **What died is the other premise: that the waiting could not be built.** This section was
> written when the speech side was a vendor image "nothing can teach to wait", so a lock would
> have had to live in the estate portal in front of it, holding a place across a residence window
> it did not control. Since 2026-09-12 that engine is the estate's own (ADR-0085), with its own
> child, its own single executor thread and its own hold loop. Both card consumers are now
> processes the estate writes.
>
> **The shape**: a directory (`manamesh.gpu.dgpu.queueDir`), bound into every granted pod and
> asserted at eval. `flock` on one file makes it **sequential, kernel-enforced** — a consumer that
> skips the queue still cannot run beside another. A numbered ticket, taken the moment a job
> ARRIVES, makes it **FIFO, cooperatively** — skipping that is unfair, never unsafe, and every
> consumer of this card is estate-written. No daemon: an flock is released by the kernel when its
> holder dies, so a dead waiter needs no reaper, no timeout and no sweeper. Nothing PID-based
> would work anyway — no pod here shares a PID namespace.
>
> **Two things this amendment keeps deliberately.** A turn is only ever taken, never revoked, so
> "gates new jobs; never kills running ones" holds by construction. And **a wait is not a
> fallback**: Daniel, 2026-09-12 — the CPU paths "are meant for when the card is not working at
> all", never a way to skip the line — so a job waits however long it waits, hours behind a
> transcribe included, explicitly accepted. A card job that falls back to the CPU for real
> (§3) gives its turn up first, because a CPU decode holds a card it never touches.
>
> **Strict FIFO is also the only starvation-free rule**, which is worth writing down because the
> optimisation that suggests itself is unsafe: letting a small job take the card while a big one
> waits ("backfill") lets a stream of small jobs starve the big one for ever.
>
> The receipt (§5) gains `queue_waited_s` and `queue_ticket`, so the wait is a number in the job
> row rather than a rumour.

### 5 · The watch — one reader, three states, and it cannot wake the card

**The card is read in exactly one place on the estate: `hoststats` on msa2**, which already
refreshes every ~5 s and publishes `/var/lib/hoststats/latest.json` read-only into the hub
pod. The wall's meter and the hold alarm both consume that file. The card is never polled
twice.

**The read is gated on `power/runtime_status`, and nothing else is read while the card
sleeps.** This is not a nicety: `gpu_busy_percent` and `mem_busy_percent` — the obvious "is
it working?" files — take a runtime-PM reference when read and **wake a suspended card**. A
five-second wall widget built the obvious way would hold the card awake permanently and spend
everything the BACO decision bought.

The gate is also the implementation, because `suspended` *means* no handle is open (BACO
enters about five seconds after the last close): asleep costs one small sysfs read and stops.

**Per-process VRAM comes from `/proc`, not from the driver.** Measured 2026-09-06: an open
DRM fd exposes `drm-memory-vram`, the `drm-total/resident/purgeable-vram` family,
`amd-requested-vram` and `amd-evicted-vram` in `/proc/<pid>/fdinfo/<fd>`. Reading it touches
the card not at all, and the PID maps through its cgroup to the container that holds the
memory — so the wall can say *what* is loaded, by name, without a single driver call.

**The wall shows three states, never two:** `asleep` (verified suspended), `loaded` (the bar,
and who holds it), and `unread` (the collector could not look). An empty bar that also means
"the collector died" is the failure this estate keeps re-learning.

> ⚠ **Amended 2026-09-13 ([[gpu-work-on-the-wall]]): the wake claim above is wrong on the kernel
> msa2 runs, and the one reader now takes the card's temperature and load — only while it is held.**
> Read in amdgpu's source for v6.18.49 and measured on msa2 with the card suspended:
> `gpu_busy_percent` and the hwmon temperatures go through `amdgpu_pm_get_access_if_active`, so a
> suspended card answers EBUSY and is **not** woken — `runtime_status`, `runtime_active_time` and
> the SMU resume count all unchanged — and `mem_info_vram_*` take no runtime-PM reference at all.
> What is true, from the same source, is the other half: a read that SUCCEEDS marks the device
> busy and re-arms its 5 s autosuspend, so polling an awake card that nobody holds would keep it
> awake. The regression this section guards against is real; it arrives through that door.
>
> Daniel asked for the card's temperature and load beside the VRAM bar (*"While the GPU memory bar
> is active I would like to see the GPU temperature and usage percentage next to the vram bar."*).
> So `hoststats` reads them **only while a DRM client holds the card**: the card is awake on the
> holder's own reference, a read cannot extend that past one tick after the release, and the
> awake-with-nobody-holding state the alarm below watches is never read at all. The gate on
> `runtime_status` stays first, the three states stay three, and a refused read is null — unread,
> never zero. The same collector now also relays the card queue (§4's amendment) from its ticket
> files, which are the consumers' and touch the card not at all.

**The hold alarm** keeps its own Gatus row (`hosts_msa2-gpu`) dispatching ntfy and email.
It is an alert, never a job-announce channel.

⚠ **Amended 2026-09-06, decided by Daniel while it was being built.** This section first
said the alarm was "fed by continuous awake time", on the reasoning that a false red is
cheap. Building it showed that is not a false red but a *nightly* one: a transcription runs
for hours and is legitimately awake the whole time, so a threshold on awake time alone pages
on every long job — and this estate has already paid for alarm fatigue once (216 ntfy
messages in one night). **The alarm therefore reds only on what it can prove:**

- **a wake FAILED** (`runtime_status=error`) — the dock-unpowered wedge, which recovers only
  by reboot;
- **the card awake with NO DRM client at all for over five minutes** — BACO enters ~5 s after
  the last handle closes, so this means something is holding the card that is not a consumer,
  *including a monitor polling amdgpu sysfs on a timer*, which is precisely the regression
  this arc must not ship;
- **the reading could not be taken** — a stale, absent or unparseable snapshot, each named
  distinctly, because a probe that could not look reports unread and never fine.

**What it cannot see, stated rather than papered over:** a consumer holding its HIP context
open after its work is done is indistinguishable from one still working. Telling them apart
needs `gpu_busy_percent`, and reading that takes a runtime-PM reference — poll it and the
watcher keeps the card awake itself, which is this arc's own trap arriving through a side
door. Enforcement of the hold therefore stays the consumer's own (§2), and the day a consumer
proves untrustworthy is the day this re-opens with that consumer's job file as the input. A watcher pod with a job-announce webhook was rejected — its countdown starts on
a "job ended" that a crashed consumer never sends, so it goes silent exactly when the card is
held. The trigger has to be the card, which cannot be lied to by silence.

**Receipts are per job, written by the consumer** beside its own state, never inferred by a
poller: the correctable AER delta at the root port, the wake count, awake seconds, and peak
VRAM. A receipt that could not read a field says so — `unread`, never a zero.

### 6 · The weights — NVMe is the live cache, the tank is the archive

**A service's live model cache lives on msa2's NVMe**, per service, reconstructible, and
backup-exempt — the shape `app/whisper` already has. **The tank holds an archive** of the
checkpoints that are genuinely irreplaceable, and no service reads it at runtime.

Both of ADR-0014's rules had a claim here ("bulk → tank", "hot and latency-sensitive →
NVMe"). The measurement broke the tie, on msa2, 2026-09-06: a single-stream direct read from
the tank runs at **92 MB/s** against the NVMe's **2.4 GB/s**. Today's 3.1 GB transcription
weights load in **1.3 s from NVMe and ~34 s from the tank**; a 20 GB model would be ~8 s
against **~3.6 minutes** — and residence means that cost is paid again after every idle gap,
not once. The link is the bigger objection: `/tank` is a **hard** NFS mount
(`hard,timeo=600,retrans=2`), so weights on the tank would make every GPU service a `/tank`
consumer — blocking in uninterruptible sleep when nas is away, and joining the set that must
be stopped before nas reboots. Whisper has no `/tank` dependency today.

**Archiving is a human judgement; restoring is machinery.** Deciding that a checkpoint is
irreplaceable — a version pulled from Hugging Face, a fine-tune of our own — is a call only a
person makes, so the NVMe→tank direction is manual and stays manual. The tank→NVMe direction
is not: a file a human copied onto the NVMe is state no rebuild reproduces and no gate can
see. It is a declarative one-shot — `ConditionPathExists=!<target>`, ordered after the `/tank`
automount, idempotent — before the service starts.

**Neither is built yet, deliberately.** There is no irreplaceable checkpoint on this estate:
every weight in play is a download that reconstructs itself. The dataset (`datasets.models` in
`hosts/nas/tank.nix`, `recordsize = "1M"`, created live then declared, like every `tank/<svc>`)
and the one-shot arrive with the first artifact that earns them. Space is not the pressure it
looks like — msa2's NVMe has 1.1 T free against a 2.9 G cache — and when it becomes pressure
the answer is pruning, because the weights are reconstructible.

> ⚠ **Amended 2026-10-13 (Daniel, [[msa2-root-disk-at-the-press]]): imagegen's weights live on the
> tank, and its pod reads them there. For this one consumer the tank is no longer only an archive.**
>
> **What changed is the disk, not the measurement.** Five weeks after the paragraph above, ComfyUI's
> weights were 561 GiB in 102 files and msa2's root disk stood at 89 % — one step under the 90 at
> which its Gatus row turns red; a press tipped it over twice on 2026-10-12, with its own landing
> and again with the Pi systems msa2 fetches to serve.
> "The answer is pruning" does not hold while the bake-off is open: its models stay until Daniel
> strikes them by eye. His call: *"Id like to move the imagegen weights onto the nas storage tank,
> and off the msa2. Thats also for live calls of images, accepting longer model load times off of
> the nas. Once we finish the bakeoff sessions and goal we will see how many weights remain and if
> they should remain on the nas or go onto msa2s nvme again."*
>
> **Both objections above were weighed again.** *The speed* is as it was — re-measured 2026-10-13:
> 92 MB/s unbuffered and 104 MB/s buffered from the tank against 2.4 GB/s from the NVMe, and two
> reads at once got 53 MB/s each, so the limit is the 1 GbE link the mesh rides, not the NAS's
> disks. That is the cost he accepted: at that rate a first load is about ten seconds per gigabyte
> — a minute for an SDXL checkpoint, some three for Krea 2, nine to thirteen for the largest video
> sets — and msa2's memory holds what it has read only for a while. Measured through the door the
> evening the weights moved: Krea 2's first picture 3 min 59 s, the Qwen edit's 6 min 53 s, and a
> 5 s MiniMax H3 clip 12 min 38 s and again 10 min 42 s — H3's files do not stay in memory, so it
> pays on every clip (the pod's README, *How long a model takes to load*). *The hard mount* this consumer had
> already paid: the imagegen pod has bound `/tank/imagegen/work` and `input` since its first day,
> so it was a `/tank` consumer, inside the set that stops before nas reboots, before a weight moved.
>
> **The shape.** `tank/models` — the dataset this section named — holds a folder per service;
> `imagegen/` is bound read-only into the pod as its `/models`, and the hand-run downloader writes
> there. The NVMe folder stays, bound beside it and searched FIRST, and it is empty — *"Ideally we
> keep the option of moving individual models to the nvme later."* A model goes back to the NVMe as
> a COPY into that folder. The tank keeps every file, so such a copy is a cache in the strict sense
> and this section's objection to a hand-copied file — "state no rebuild reproduces and no gate can
> see" — does not reach it: losing it loses seconds, never a model. That is also why the declared
> one-shot stays unbuilt. Which files go back, if any, is his call when the bake-off closes
> ([[imagegen-weights-home]]).
>
> **Unchanged.** Whisper's and the speech engine's weights stay on NVMe: 2.9 G and 9.4 G did not
> fill the disk, each job loads its model anew (§2), and whisper still has no `/tank` dependency.
> No weight is in a backup. And the archive this section wanted exists as a side effect: a
> Civitai-only checkpoint now sits on a checksummed mirror instead of one disk.

## Measurements

All on msa2 unless stated, 2026-09-06, with the R9700 verified `suspended` before and after
every probe that did not intend to wake it.

| Fact | Value | How |
|---|---|---|
| Device permissions | `/dev/kfd` `crw-rw-rw- root:render`; `renderD128` and `renderD129` both `0666` | `ls -l` |
| Enumeration, this boot | `card0` = R9700, `card1` = iGPU — the numbering that swapped between two boots on 09-05 | `/dev/dri/by-path/` |
| Per-process VRAM in `/proc` | `drm-memory-vram`, `drm-{total,resident,purgeable}-vram`, `amd-requested-vram`, `amd-evicted-vram` | opened the **iGPU** node and read `/proc/self/fdinfo/<fd>`; the R9700 stayed `suspended` |
| Tank read | **92 MB/s** (592 MB, `iflag=direct`, single stream, over the mesh) | `dd` from `/tank/media` |
| NVMe read | **2.4 GB/s** (3.1 GB, `iflag=direct`) | `dd` from the whisper model cache |
| `/tank` mount | `vers=4.2,hard,timeo=600,retrans=2,nconnect=8` | `findmnt` |
| Space | msa2 root 1.1 T free; whisper model cache 2.9 G; `/tank/media` 5.6 T free | `df`, `du` |
| Existing grants | **nothing** on the estate grants `/dev/kfd`; the only `/dev/dri` grant names the iGPU | repo grep |
| Backup exposure | backup sources are opt-in per service; `/tank/media` is deliberately excluded | `modules/backup-jobs.nix` |

Carried from ADR-0082 and `hosts/msa2/dgpu.md`, not re-measured here: the card is awake
**3.1 %** of the time (six wakes in one boot); reading `gpu_busy_percent` or
`mem_busy_percent` **wakes a suspended card**; BACO enters ~5 s after the last handle closes;
a wake costs milliseconds plus a ~1 s firmware re-init; 111 correctable AER events at the root
port in the busiest boot, none while idle; a resident PyTorch daemon is reported upstream to
hold this card at 80–100 W idle.

## Consequences

- **`gpu-device-by-path` must learn compose before the first lane-2 grant lands.** It reads
  only rendered systemd `DeviceAllow` today, so a compose `devices:` entry is invisible to it
  — the estate's only GPU-naming check would be blind to the estate's first GPU pod. The
  obligation belongs to the first consumer's build task, and the nix-reads-compose mold
  already exists twice (`modules/service-pod.nix`'s `declaredGraces`, the `declared-pin` gate).
- **`hoststats` gains a GPU block and bumps its schema** (v5 → v6); the hub renders the meter;
  the hold alarm's push reads that file rather than the card. One reader, two consumers.
- **Every GPU consumer now has two code paths**, and the sad one is the one that will run at
  three in the morning. It gets fired on purpose, once, in the build that ships it.
- **The first grant is the first waker.** The card's 3.1 %-awake baseline and its
  zero-AER-while-idle record both belong to the era in which nothing could open it; both
  become series to watch rather than facts to quote.
- **Two consumers may compute at once.** Expect slower jobs, never failures — and the receipt
  is where that becomes visible instead of a rumour.
- **A consumer's engine is now partly chosen for it by this decision**: it must be able to
  release the card at expiry (2), refuse rather than degrade (3), and report its own receipt
  (5). An engine that can only run as a resident daemon holding a HIP context does not fit
  without a child-process wrapper.
- ~~**Nothing here decides an engine, and one open question is now sharper for the transcription
  arc:** CTranslate2 4.7.2 in the pin builds with CPU backends and **CUDA/cuDNN only** — there
  is no ROCm option — so faster-whisper, the engine running today, cannot use this card at all.
  That makes "transcription on the GPU" an engine change rather than a device flag.~~ It is
  [[transcription-future]]'s decision, recorded here only because it was found while checking
  what this shape had to support.

  > ⚠ **Struck 2026-09-07 — the premise was wrong, and it was read off the wrong nixpkgs.**
  > The estate's `flake.lock` pins `nixpkgs-unstable` rev `e5ead30`, which carries
  > **`ctranslate2` 4.8.2 with `rocmSupport` → `WITH_HIP`**, and `gfx1201` is inside nixpkgs'
  > `gfx12` ROCm arch scope. CT2 gained HIP upstream in 4.7.0, *after* `nixos-26.05` branched —
  > so the 4.7.2 read above is true of the stable channel and false of what this estate
  > actually pins. **faster-whisper runs on this card** [measured] 2026-09-06 and again
  > 2026-09-07: byte-identical output to the CPU reference on the same audio, at 13-49x
  > realtime against CPU's 0.6-3.4x. Transcription on the GPU is therefore a device flag after
  > all, not an engine change — with one condition, which is the next bullet.

- **A GPU consumer that uses CTranslate2 must set `CT2_CUDA_ALLOCATOR=cub_caching`**
  (added 2026-09-07). CT2's newer stream-ordered allocator is buggy on gfx1201: unset it
  page-faults partway through decoding and, when it does not, returns *different text for the
  same audio* while the CPU is bit-identical — a silent wrong answer on a card whose RAS/ECC is
  disabled. [measured] 6 runs unset → 6 faults; 12 runs with `cub_caching` → 0 faults, every
  repeat identical. §1's grant is where this rides, so a consumer cannot be handed the card
  without it ([[gpu-grant-carries-allocator]]); a consumer **also** asserts it for itself at
  startup and refuses rather than transcribe, because the failure it prevents is silent. Full
  forensics and the condition for retiring the pin: `hosts/msa2/dgpu.md`.

## Alternatives considered

- **A GPU lease/lock in front of the card** (Daniel's own early idea, and this session's S4
  proposal) — rejected in §4: it arbitrates compute while residence holds the memory, and the
  waiting would have to live in an estate portal in front of a vendor image. Its shape is on
  file if the trigger fires: `flock` on one path around the job, released by the kernel when
  the holder dies, `-w <seconds>` for the timeout, and the timeout branch is §3's fallback.
- **Polling `gpu_busy_percent` for the meter** — rejected: measured to wake a suspended card.
  `/proc` fdinfo answers the same question without touching the driver.
- **Weights on the tank** — rejected in §6 on 92 MB/s versus 2.4 GB/s and the hard mount; the
  tank keeps the archive role, which is the part of the idea that survives. (Taken for imagegen
  alone on 2026-10-13, when its weights had filled msa2's disk — §6's amendment.)
- **Killing a GPU job when it overruns** (the reaper mold) — rejected in §2: it reaps what it
  cannot read.
- **A fan babysitter holding the card awake to spare the blower** — rejected 2026-09-06: the
  recognised wear mechanism is start/stop, and this fan never stops, so a hold would only add
  revolutions, heat and the 30 % noise BACO removed. It would spend the thing it was meant to
  protect.
- **A watcher pod with a job-announce webhook** — rejected in §5: silence is indistinguishable
  from a held card.
- **A per-machine escape from AMD's "ROCm may crash when an iGPU is enumerable" caveat** — not
  available: the iGPU is the transcoder and is never retired (ADR-0082's amendment). The escape
  is per-process (`HIP_VISIBLE_DEVICES` / `ROCR_VISIBLE_DEVICES`), or simply not granting the
  iGPU's node — which §1 does by construction.
