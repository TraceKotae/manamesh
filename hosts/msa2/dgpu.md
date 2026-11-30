# msa2's discrete GPU and its dock — what is there, how it behaves, what never to do

The front door for the Radeon AI PRO R9700 in the OCuLink dock. The *decisions* are ADR-0082;
the machinery is `dgpu.nix` beside this file; this page holds the operating knowledge: the
hardware chain, the card's behaviour asleep and under load, the rules that came out of one
day of measurements (2026-09-05), and the tests that produced them. Everything below was
measured on msa2 unless marked *inferred*.

## What is there

| Part | Fact |
|---|---|
| Card | ASUS Turbo Radeon AI PRO R9700 32 GB, RDNA4 / gfx1201, PCI `1002:7551` (ASUS `1043:0626`), VBIOS 115-G287BP00-100, blower cooler |
| Dock | Minisforum DEG1 in **forced** power mode, NZXT C750 supply; a generic OCuLink cable (no official one exists to buy) |
| Host side | Minisforum EOP4A PCIe-to-OCuLink adapter (redriver) in msa2's x16 slot; BIOS: PCIe/GFX lanes x8, Above 4G on, Re-Size BAR on, primary video = the iGPU so the console stays on the box's HDMI |
| Topology | root port `0000:00:01.1` → the card's own PCIe switch `04:00.0` / `05:00.0` → GPU `06:00.0` (+ HDMI audio `06:00.1`) |
| Link | **Gen3 x4 by choice since 2026-09-18** (`amdgpu.pcie_gen_cap=0x00070007`, dgpu.nix): the cable ran Gen4 x4 with correctable errors under every load, at Gen3 a full boot of diffusion logged none and no render got slower ([[gpu-link-correctable-errors]]); **drops to Gen1 x4 while the card sleeps** (BACO) |
| VRAM / BAR | 32624 MiB; a 32 GiB BAR (Re-Size BAR effective) |
| Render nodes | R9700 = `/dev/dri/by-path/pci-0000:06:00.0-render` (`renderD128` on every boot so far), iGPU = `pci-0000:01:00.0-render` (`renderD129`); `cardN` numbering changes between boots — **bind by the by-path name** (rule 2), and inside a pod the node goes under the kernel name its unit resolves at each start |
| Who may open it | **The whisper pod since 2026-09-09** (ADR-0084, [[whisper-card-lane]]), **the tts pod's Higgs engine since 2026-09-12** (ADR-0085, [[tts-card-lane]]) and **the imagegen pod's ComfyUI since 2026-09-17** (ADR-0088, [[imagegen-pod]]) — each granted the by-path render node + `/dev/kfd` and nothing else in ADR-0083's lane-2 dialect, from the declaration in `dgpu.nix` (`manamesh.gpu.dgpu`). jellyfin transcodes on the iGPU ([[jellyfin-gpu-device-pin]]) and the host holds only `rocm-smi` |
| How they share it | **One job at a time, in the order the jobs arrived, and nothing loaded in between** (2026-09-12, ADR-0083 §2/§4 amended, [[gpu-job-queue]]). A job takes a numbered ticket from `/var/lib/gpu-queue`, waits its turn however long that takes, and its model unloads when its job ends. `flock` on `turn.lock` is the kernel's half; the ticket order is the cooperative half. The bake-off rigs' own grants are commented out since the teardown ([[tts-bakeoff-teardown]]); a rig that gets one back owes a turn first. A wait keeps saying so in its consumer's state file on a 60 s heartbeat, and the wall names the jobs waiting ([[gpu-work-on-the-wall]]). **The third consumer takes its turn as a SESSION** (2026-09-17, ADR-0088): ComfyUI opens the card when its process starts, so imagegen holds the turn from Daniel's Start to 30 minutes after his last prompt — 2 minutes after the last tab closed, 12 hours at most — and the two jobs wait it out; the numbers are `session` in `dgpu.nix` |
| Compute | ROCm 7.2.3 sees gfx1201 with 64 CUs; PyTorch 2.11 (HIP 7.2) from the estate pin: fp16 ≈ 116 TFLOPS sustained on 8192³, 126 TFLOPS on 4096³; 24 GiB allocations fine |
| Video | VAAPI H264, HEVC and AV1 decode + encode on the card (the iGPU has no AV1 encode) |

The root port is hidden by the BIOS when the slot is empty at POST, so **the dock must be
powered whenever msa2 boots** — a boot with the dock off has no GPU until the next boot.

## How it behaves

**Asleep (the normal state).** `amdgpu.runpm=1` (`dgpu.nix`) forces the card's own BACO
sleep — "bus active, chip off": the power-management firmware powers the die down itself
about five seconds after the last user closes the device. In that state the blower **keeps
spinning, well under its 30 % floor and very quiet** — at a speed nobody can read, because every
hwmon value (fan, power, temperature) returns "Device or resource busy" while the card sleeps;
that is the sleeping card, not a fault. The link idles at Gen1 and `power/runtime_status` says
`suspended`. This is the quiet the card was missing: awake, its OverDrive floor is 30 % duty
(~2000 rpm), and the vBIOS does not authorise zero-RPM through OverDrive, so no fan curve could
have done this.

> ⚠ **Two claims corrected by Daniel, both about what "asleep" is not.**
> **The card never powers off** (2026-09-05): "chip off" is the vendor's name for a low-power
> mode, not an off card.
> **The blower never stops** (2026-09-06): the fan is audibly spinning while the card sleeps —
> quiet, under 30 %, speed unknown. The "0 rpm" that stood here was `fan1_input` read on the
> NEXT WAKE, across a firmware re-init; a tachometer read after the fact describes nothing about
> the state before it, and there is no way to read the sleeping card's fan at all.
> Read the paragraph above for the mechanism, not for a claim that the card switches itself off
> or that the fan stops.

Why the default was not enough: amdgpu logs "Using BOCO" because the BIOS declares `_PR3` on
the card's switch, but this BIOS ships AMD's D3cold template *switched off* (the
power-resource lists are named `XPR0/XPR3/XS0W` instead of `_PR0/_PR3/_S0W`, and the slot
method `M241` they would call is not defined anywhere in the tables). BOCO therefore
degrades to a plain D3hot with the firmware still running and the fan held at 30 % — asleep
sounded exactly like awake. The platform cannot pulse the slot's reset line either; nothing in
software reaches D3cold on this box.

**Waking.** Any open of the card's render node or `/dev/kfd` wakes it: `runtime_status` flips
to `active` within milliseconds and the firmware re-initialises (PSP and SMU "resumed
successfully", about a second). Every wake of the day worked, including from BACO, and the
link retrains Gen1 → Gen4 without a single correctable PCIe error. A daemon that merely probes
the device wakes it and lets it sleep again — jellyfin did exactly that on every restart
(measured 2026-09-05: `Started Jellyfin Media Server` 21:09:49Z, the card's SMU resumed
21:09:56Z) until it was pinned to the iGPU. **Since then one thing on the estate can open this
card**: the whisper pod, deliberately (2026-09-09); every other container is denied it, the
cgroup deny was measured, and the host carries only `rocm-smi`.

**Under load.** At the 300 W power cap the fan ramps from rest to a plateau of exactly
3500 rpm (60 % duty, the OverDrive `acoustic_target`) in about 70 s while the junction is let
climb toward the 100 °C `fan_target_temperature`; 96 °C after 101 s of fp16 matmuls, edge
69 °C, memory 74 °C. That is the card's design point, not a fault. Reproduced twice, from a
D3hot wake and from a BACO wake, with identical curves; zero PCIe errors under load both
times. Knobs that shape this if it is ever wanted: `power1_cap` (300 W, range 210–330) and
the OverDrive `acoustic_target` / `fan_target_temperature`; they do nothing for idle.

**Holding the card open.** BACO is entered about five seconds after the **last** user closes the
device, so anything that keeps a handle open keeps the card awake and its blower at the 30 %
floor — the whole fan posture is a property of nobody holding it. Jellyfin demonstrated the cheap
version before it was pinned away: a daemon that merely probed the node woke the card on every
restart. *Read, not measured here:* upstream reports a resident PyTorch daemon holding this exact
card at 80–100 W idle (ROCm/ROCm #6298). ~~**Decided 2026-09-06 (ADR-0083 §2): a consumer HOLDS
it — a rolling 30 minutes from its last job, uniform across models and sizes**~~ — **reversed
2026-09-12 (Daniel, [[gpu-job-queue]]): the hold is ZERO and a model unloads when its job ends.**
[measured 2026-09-12] the 30 minutes was paying 67:1 — a 26.9 s render whose model loaded in 7.5 s
held the card for 1811 s afterwards and no second job came, with the card awake 32.5 % of that
boot against the 3.1 % baseline below. What survives untouched is **the expiry
closes the handles rather than just freeing the model**, because a live HIP context holds
`/dev/kfd` and would keep the card awake for ever with nothing red. This paragraph is what
that hold costs.

**What a hold draws** [measured 2026-09-17, the imagegen rig]. ComfyUI idle with Krea 2 resident — 18.9 GB of VRAM held,
`runtime_status` `active`, three minutes — drew **18 W**, the fan at its 30 % floor (1957 rpm), edge 47 °C. The 80–100 W above
is upstream's number for another daemon and was never this card's. Under a render the card sits at its 300 W cap, junction
97–100 °C, fan up to 3400 rpm: the design point described under load.

> ⛔ **A "compute numerics" section stood here until 2026-09-06 and was struck by Daniel** — it
> came from a 15-minute research pass and a dirty spike, and nothing it claimed about engines,
> models, speeds or numeric precision is part of this estate's record. **No inference workload has
> been properly measured on this card.** The bring-up's own numbers (the tables above and
> ADR-0082 §Measurements) stand; anything about a *model* does not.

**PCIe errors.** On 2026-09-05 correctable AER events appeared only in the fraction of a second
around a D3hot wake's link retrain (15 in the first afternoon), never under the matmul load,
and none under BACO. **Corrected 2026-09-06, the first real compute traffic:** the root port
`00:01.1` logged **104 correctable errors in one boot — 80 BadTLP, 14 Replay Timer Timeout,
10 BadDLLP, all Data Link Layer, Receiver ID = the host side** — clustered in the minutes the
GPU was decoding (Whisper's bursty host↔card traffic, 10:21–10:27Z, and a 3B TTS model at
10:37Z), **not at the three wakes** (10:17, 10:17, 10:24 — zero errors there). That is the
signature of a marginal Gen4 link (the generic OCuLink cable and the redriver are the
suspects the vault's research named), correctable and retried, so the transcripts were right —
but it is the "errors under load" condition this paragraph said would be the trigger. Count
them per job from now on (`journalctl -b -k | grep -c 'Correctable error'` before and after);
the levers are a shorter or better cable, `amdgpu.pcie_gen_cap` to hold Gen3 (half
the bandwidth, more margin), and `pcie_aspm=off`. **Gen3 it is, since 2026-09-18** (Daniel's "class
fix"): [measured] the same 40-step Qwen edit that logged 9–23 correctable errors per run on the
card's port at Gen4 logged **zero** over a full boot at Gen3 — six edits, a Krea render, the
self-test, two wakes — with no render slower (217 s either way) and the same pixels; the card's
sleep and wake unchanged. Numbers in [[gpu-link-correctable-errors]]. Retire the cap only when a
cable proves clean at Gen4 the same way. An uncorrectable error or a failed wake
is the stop sign; a correctable count is a number to watch, per session, in the workload's
own receipts — **decided 2026-09-06 (ADR-0083 §5): the consumer writes the correctable AER
delta, the wake count, awake seconds and peak VRAM beside its own state, per job, and a field
it could not read says `unread` rather than zero**.

> ⚠ **The counts in the paragraph above are the first read of that boot and are superseded** —
> a re-read on 2026-09-06 at 12:15Z found **111** correctable errors across **six** wakes (100
> while the card was working, 11 in the minute after each of the last three wakes; the first
> three were clean; ~8 h of idle BACO added none). [[msa2-gpu]]'s Briefing carries the corrected
> figures. They are deliberately **not** being chased here: Daniel's call (2026-09-06) is to
> sample this once there are faithful numbers under models the estate actually runs, so a future
> session finding the two pages disagreeing has the reason rather than a puzzle.

> ⚠ **The count has two ends, and the journal is the lossy witness (2026-09-17).** Everything above counts the root port
> `00:01.1`. The card's own switch `04:00.0` keeps a second counter for the same link — on one boot 20 Replay Timer Timeouts
> beside the root port's 34 BadTLP/BadDLLP — and a per-job receipt that reads the root port alone says 0 for a job during
> which `04:00.0` moved ([[gpu-receipts-card-side-aer]]). Read `aer_dev_correctable` on every device of the chain
> (`readlink -f /sys/bus/pci/devices/0000:06:00.0` names them): kernel-kept statistics, and the card stays asleep through
> the read. `journalctl -b -k | grep -c 'Correctable error'` undercounts — 39 lines against 54 counted, the kernel
> rate-limits — and its count can FALL as the journal rotates (42 → 36 within one hour). Under diffusion load the chain
> logged about two correctable errors a minute (117 in 63 minutes of renders), none uncorrectable.

## Wrong answers, 2026-09-07 — it was the allocator, and the AER trail was a red herring

For one evening this card looked broken. It crashed partway through transcribing, and the
runs that did not crash returned **different text for the same audio** while the processor
returned the same text every time. The cause turned out to be in software, not in the card
or the cable: CTranslate2 offers two ways of managing GPU memory, and its newer one is
buggy on this chip. One environment variable avoids it completely.

**Set `CT2_CUDA_ALLOCATOR=cub_caching` for anything that runs CTranslate2 against this
card.** [measured] 2026-09-07, same audio, same decoding config, one variable: unset → 6
runs, 6 memory-access faults; `cuda_malloc_async` → 1 run, 1 fault; `cub_caching` → **12
runs, 0 faults**, every repeat byte-identical and matching the CPU reference. No crossover
in either direction. The faults read `Memory access fault by GPU node-1 … Page not present`
with `[gfxhub] page fault … MAPPING_ERROR: 0x1` in the journal — a page-table walk finding
no mapping for an address a running shader is reading.

**Why the silent half is the dangerous half.** A crash announces itself. The other mode —
same input, different output, no error — does not, and this card runs with **RAS/ECC
disabled** (`ras/features` reads `feature mask: 0x0`, and the journal says `GECC is
disabled`), so nothing in hardware catches a bad read either.

**⚠ This is not carried by the environment you happen to be in.** A declared consumer gets
the setting with its device grant ([[gpu-grant-carries-allocator]]). **A python venv you
made over ssh gets nothing** — which is exactly how this bug was produced, twice, on two
different evenings. Anyone benchmarking or probing this card from a scratch environment
sets the variable in the script itself rather than trusting the shell. The same caution
applies to any *other* library's known-bad path on gfx1201: this is a recent chip, and the
estate has now been bitten once by a default that is fine on NVIDIA.

**To retire this pin**, which is the only reason it is written down: re-run a decode of
≥30 VAD segments twice with the variable unset and compare the two outputs. Identical, with
no fault, means the upstream bug is gone and the pin can go. Do this when CTranslate2 or
ROCm moves — not on a schedule.

**The same fault from a second library, 2026-09-18 — ComfyUI's pinned host memory.** The
image pod's ComfyUI died three times with the same `Memory access fault … Page not present`,
`[gfxhub] page fault`, `MAPPING_ERROR: 0x1` — this time from `SDMA0`, the copy engine, at a
model swap on a full card. Not the allocator: ComfyUI registers model weights in RAM with the
card (`cudaHostRegister`) so the copy engine can DMA them, and when its pin budget runs short
it unregisters or steals those pages while a queued copy can still be reading them. The pod
runs with **`--disable-pinned-memory`** (`app/imagegen/compose.yaml`): [measured] a loop of
swapping 40-step edits faulted at the eleventh with the default and ran 22 without it, same
picture per seed, +10 s on a cold model load and nothing on the swaps
([[imagegen-gpu-fault-at-model-swap]]). The supervisor refuses to start without the flag
(`app/imagegen/supervisor/config.py`), so it goes only by a change there. Retire it the same
way: the loop with the flag removed, when ComfyUI or ROCm moves. The lesson is the one above, twice now: on gfx1201 a
memory path that is fine on NVIDIA is a default to distrust, and the fault it makes is
indistinguishable in the journal from a bad card.

> **Correction to the PCIe paragraph above.** It reads the correctable AER counts as "the
> signature of a marginal Gen4 link … correctable and retried, **so the transcripts were
> right**". Both halves are now known to be wrong for this fault. The transcripts were *not*
> right, and the link is *not* implicated: on a fresh boot on 2026-09-07 **every AER counter
> read 0** and the journal held **zero** correctable errors, while the card still page-faulted
> three times out of three. A fault that reproduces at zero PCIe errors is not a link fault,
> and a host reboot does not fix it. The AER escalation across boots is real and still
> unexplained — 15 at install, 104/111 on 09-05/06, 273 by the end of a 30 h boot — and it
> remains a number to watch per ADR-0083 §5. It is simply a different question from this one,
> and reading it as the cause cost a session. Forensics: [[gpu-wrong-answers]].

## Slow speech renders, 2026-10-20 to 11-01 — a kernel fix that arrived half

From 6.18.57 (2026-10-20 18:08Z) every Higgs job spent about 500 s loading its model, where it used
to take 6–7.5 s, and then rendered at 0.1–0.4× realtime instead of about 0.9×. A briefing took about
17 minutes instead of 3. Every job still finished and no row went red. The card and the disk were
fine: a kernel bug burned CPU while weights were copied to the card. msa2 left it behind by moving to
nixpkgs' newest line (ADR-0097). On any kernel without `342981fff328` it comes back, and
`services_tts-lane` now pages on it (`card-load-slow-…`, `card-render-slow-…`).

| Kernel, 2026-11-01 unless noted | Text | `load_s` | `rtf` |
|---|---|---|---|
| 6.18.57, the briefing of 10-31 | 2047 chars | 507.1 | 0.299 |
| 6.18.59 | 679 chars | 514.3 | 0.106 |
| 7.3.0, page cache cold after the reboot | the same 679 | 16.2 | 0.728 |
| 7.3.0, page cache warm | the same words, three times over: 2039 | 8.4 | 0.953 |

**What it looks like.** [measured 2026-10-23] The weights come from the page cache (13.7 MB read
from disk in a whole load), there is no memory pressure, the driver's counters show no evictions
and no copy-engine time, and the loading thread sits at 99 % kernel time in `kfd_ioctl` (SVM) →
`svm_range_set_attr` → `svm_range_validate_and_map` → `amdgpu_hmm_range_get_pages` →
`hmm_range_fault`.

**Why.** [read 2026-10-30] 6.18.57 took *drm/amdgpu: fix amdgpu_hmm_range_get_pages* (upstream
`962d684b5dc0`, cherry-picked from `c08972f55594`). It reads the memory notifier's sequence number
once instead of on each retry but keeps the retry loop, so a stale number spins out the full 1 s
timeout. The follow-up, `342981fff328` (*drop retry loop in amdgpu_hmm_range_get_pages*), carries
no stable tag. It is in 7.2, 7.3, 7.0.13 and 7.1.1. [read 2026-11-01] 6.12.114 and 6.6.160 took the
first half too; 6.18.60, 6.12.115 and 6.6.161 still have the loop, and the stable queue of 10-31 does
not hold the follow-up. Against 6.18.60 only its first hunk's context differs; 6.6.161 refuses both
hunks. [ROCm/TheRock#9257](https://github.com/ROCm/TheRock/issues/9257) reports the same on other
Radeon cards: safetensors' default mapping is writable, the case that spins. [read 2026-11-11] Asked
of stable on 2026-11-05, the follow-up shipped in 6.18.63 and 6.12.117 (2026-11-10); 6.6 would need a
backport of its own, which no box here can test ([[msa2-kernel-upstream-reports]]). [read 2026-11-30]
6.18.64 to 6.18.66 keep it, and the estate's 6.18 is 6.18.65 since the press of 2026-11-29, so 6.18
is a way back without this fault.

**Who else.** whisper was not affected ([measured 2026-10-23] large-v3 loads in 6.0 s; 6.1 s on
7.3.0). imagegen probably was [inferred 2026-11-01 from its `receipts.jsonl`, which names no model]:
four of the 16 prompts on 6.18.57 ran 1,767 to 5,423 s, past the longest of the 2,055 before it,
1,754 s. The 64 prompts on 7.3.0 took a median 14.9 s and at most 719 s; the 93 of 10-20, hours before
6.18.57 landed, a median 12.1 s and at most 649 s.

**What has been re-read on 7.3.0** [measured 2026-11-01]: BACO is forced and the card is back asleep
within seconds of a job; the link runs 2.5 GT/s asleep and 8 GT/s awake; the fan climbs to about
3500 rpm in about 75 s of work, at edge 59 °C and junction 93 °C after two minutes; no correctable
errors across three jobs and a boot of 27 minutes; whisper's transcript of a Higgs render came back
word for word. imagegen's self-test gives the reference picture twice: 22.6 s and 22.3 s with its files
in msa2's memory, against 70.0 s and 20.7 s on 10-13. Its first run after a 64-prompt session took
515.7 s and 75.6 s, also the right picture; an unbuffered read of a model from the NAS gave 91.9 MB/s
against 10-13's 92, so the link is not it, and what took the rest is the next section [inferred
2026-11-02]. No correctable errors across that session and both self-tests, by each session's receipt.

**On 7.3.1** [measured 2026-11-02, its first boot]: Higgs 16.0 s and 0.716× with msa2's memory cold, and
8.4 s and 0.952× warm at 1,979 characters; whisper's transcript of that render came back word for word,
but for *2nd* where the text said *second*; no correctable errors across both jobs, the transcript and
the self-test, and the card back asleep after them. The self-test gave the reference picture twice:
888.2 s, then 21.3 s (the next section). Everything else on this page was measured on 6.18.

## First loads on 7.2 and later — read-ahead that stops (2026-11-02, traced 2026-11-03)

From 7.2 on, once a program has touched a mapped file in more than a hundred scattered places, the kernel
stops reading ahead on that open file, and every later page costs a round trip of its own: about 7 MB/s on
the NAS link, which carries 90. imagegen's engine does exactly that to every model file it loads, so a
large part of every first load from the NAS arrives a page at a time. 6.18 does not do this, and msa2 is
the only box on a line that does. Since 2026-11-03 imagegen's supervisor reads each prompt's model files
beside ComfyUI, which brings a first load back to the link's speed (ADR-0098; *What helps*, below).

**What it costs** without the reader. [measured 2026-11-03, msa2's memory cold, the NAS idle] Krea 2's
first picture took 700 s on 7.3.1, where 6.18 took 239 s (10-13); 512 s of it went to the page-at-a-time
reads. MiniMax H3's first 5 s clip took 54 min 17 s, where 6.18 took 12 min 38 s; about 44 minutes went
to them. In both, the same bytes at the link's speed would have cost what 6.18 did. (11-02's self-test,
888 s of its 900, was the same fault; [measured] Daniel's Krea 2 load of 11-01 on 7.3.0 took 248 s,
because when the slow part ends varies — below.)

**What trips it.** [measured 2026-11-03, bpftrace reading `file->f_ra.mmap_miss` at every fault, py-spy for
the engine's frames] ComfyUI loads a `.safetensors` file through safetensors, which maps the whole file
(`torch.UntypedStorage.from_file`, a private writable mapping) and builds one tensor view per entry
(`load_torch_file`'s `get_tensor` loop). Building each view takes one read fault on that tensor, mostly on
its last page. A model file holds hundreds of tensors spread across it, so the miss count passes 100
within 0.4–4.5 s of the mapping, before a single weight is copied. The card's driver then pulls the weights
through the same mapping (`kfd_ioctl` → `svm_range_set_attr` → `svm_range_validate_and_map` →
`amdgpu_hmm_range_get_pages`, 32 MiB at a time → `hmm_range_fault` → `filemap_fault` → `nfs_read_folio`),
each page a separate 4 KiB read, about 1,800 a second. The same reads by several CPU threads at once (H3's
video VAE) still reached 67 MB/s; one thread or the card's driver cannot.

**When it ends.** [measured] The first hundred touches did get the usual read-around, a 256 KiB window at the
end of their tensors. In both turns checked (Krea 2's two files), the card's walk had just entered one of
those windows and carried on into the next tensor; read-ahead started again there (172 async read-aheads
in that second, none before), stayed ahead, and about 900 hits later the count was back under 100, after
which the file arrived at link speed. [inferred] So how long a load crawls depends on the order the engine
loads tensors in, not on the file's size: Krea 2's text encoder crawled 249 s, its DiT 263 s, H3's text
encoder 25 minutes and its DiT 19.

**Why it is the kernel.** [read] `0b9c0aeba938` and `9b0fcac3cfe7` (`mm/filemap.c`, in 7.2, 7.3, 7.4-rc1 and
master, not in 7.1 or at 6.18.y's tip) count only the faulting page as a hit and no longer the
read-around's own retry, so above 100 misses `do_sync_mmap_readahead` returns before reading ahead. Their
author meant sparse access to switch read-around off (the RFC: 223 GiB read for 1 % random access of a
20 GiB file) and tested random, stride and sequential access each on a fresh cache, never sparse access
followed by sequential on one open file. [measured] A 115-line C program with no card, no PyTorch and no
NFS: 16,384 major faults for a 64 MiB read after 2,000 sparse touches on msa2 (7.3.1) and NixMain
(7.2.14-zen), one on nixci (6.18.60). Not done: one machine on both lines, and a revert of the two commits.
Reported upstream on 2026-11-05, after no earlier report turned up on linux-mm or regressions (subjects
read over NNTP): [lore](https://lore.kernel.org/all/20261105192517.228523-1-tracekotae@gmail.com/), tracked
by regzbot.

**What helps.** [measured on msa2 over NFS, the program after a sparse pass] `madvise(MADV_SEQUENTIAL)` on the
mapping 52 MiB/s, a new open of the file 96, and `MADV_WILLNEED` or `POSIX_FADV_WILLNEED` nothing (each
brings in only 1 MiB). [measured] Reading the files sequentially first, then the prompt: Krea 2's three
files in 175 s at 107 MB/s, then the picture in 38 s, with no counter past 100 — 213 s in all. A copy on
msa2's own disk runs at 278 MiB/s in the tripped state (temp file, 11-02; `app/imagegen/README.md`,
*Making one model fast again*). The tools these numbers came from are in `app/imagegen/tools/readahead/`.
**What runs now** (ADR-0098): the supervisor reads a prompt's files sequentially *beside* the prompt,
which goes to ComfyUI at once. [measured 2026-11-03, Krea 2 cold, on the bench and again through the
door] 190 s to the picture: the read took 18.6 GB in 177 s (~105 MB/s, the VAE, the text encoder and the
model in that order), and ComfyUI's text encoding ended 2 s after its file was in, its sampler 12 s after
the model's. The self-test's first render took 185 s cold. MiniMax H3 through the door: its first clip
cold 13 min 26 s, the next 12 min 58 s (6.18: 12 min 38 s and 10 min 42 s), each read of its 55.9 GB
taking 591 and 477 s — H3 gets most of its time back, not all (*Open*, below).

**Open.** [measured 2026-11-03] While those files were read with 42 GiB free and no limit on the reading
cgroup, msa2 reclaimed the first-read file's pages as it went (5.24 → 3.0 GB), and a re-read left 3.77 GB.
Unread why; it bears on how long a model stays warm on this box. [measured 2026-11-03, H3 through the
door, every 10 s] The same happens to H3's files, and there the reason is plain: H3's working memory
peaked at 58 GB beside its 56 GB of files, which with the rest of the box is more than msa2's 91 GB. The
engine's own 72 GB was never reached (`memory.events` `high` and `max` 0) while the model's file fell
from 20.7 GB in memory to 13 within half a minute of being read. So it is the box's memory, not the
pod's limit, that sends a large model back to the NAS. [inferred] Pages the reader read once are the
coldest kind under msa2's MGLRU (`lru_gen` on) and go first, before pages ComfyUI's mapping touched.

## PyTorch on this card: use a vendor image, not nixpkgs (2026-09-07)

**`python3Packages.torchWithRocm` does not build at the estate's pin, and a nixpkgs bump does
not fix it.** PyTorch 2.13.0's `aten/src/ATen/native/transformers/hip/aotriton_adapter.h:143`
has a broken "AOTriton < 0.12" fallback — it reads a bare `cookie` where the enclosing
function's parameter is `self` — plus three further v3-flash API mismatches (`deterministic`,
`StridedVarlen`, `seq_strides_q`/`seq_strides_k`). nixpkgs pins aotriton **0.11.1b on both
`e5ead30` and `nixpkgs-unstable`**, so the broken branch is the live one. That is also why
`torchWithRocm` is absent from cache.nixos.org: Hydra fails it too. Measured 2026-09-07 — the
build dies at ninja target ~2968/3312.

**The escape, if a nix build is ever actually wanted:** `USE_FLASH_ATTENTION=0` and
`USE_MEM_EFF_ATTENTION=0` in the derivation's `env`. `CMakeLists.txt:988`
(`if(USE_FLASH_ATTENTION OR USE_MEM_EFF_ATTENTION)`) is the one gate that pulls aotriton in, and
the derivation already uses the same lever for `USE_FBGEMM_GENAI`. Verified to clear the failing
target. It costs ROCm flash attention (SDPA falls back to the math backend) and ~45 min, and
`gpuTargets = [ "gfx1201" ]` is required or the build multiplies by the whole arch list.
Budget it at **44 GB RAM peak at `--cores 16`** — at the box's full 32 cores that contends with
the pods on 91 GB.

**Prefer a vendor ROCm PyTorch image.** AMD publishes containers validated for gfx1201, docker
is already the estate's lane-2 runtime (ADR-0080), and the ecosystem tests that path rather than
this one. Grant the card the usual way — `/dev/dri/by-path/pci-0000:06:00.0-render` plus
`/dev/kfd`, never a `renderD<n>` number (rule 2).

**Which ROCm generation: measure it, and for diffusion 7.2.4 is the clean one (2026-09-17).** The imagegen rig rendered
Krea 2 Turbo and Qwen-Image-Edit-2511 in ComfyUI v0.36.0 on both of AMD's images, one seed over and over.
`rocm7.2.4_…_pytorch_release_2.10.0`: 58 renders, every repeat byte-identical — in one process, across restarts, six cold
starts in a row — and no black image. `rocm10.0_…_pytorch_release_2.13.0`: about 14 % faster, and 2 black (NaN) images in 39
renders, Qwen edits of one seed that differ within one process, one Krea 2 cold start that drew a different picture. Same
card, same weights, same flags: the generation is the variable. RAS/ECC is off here, so the repeat is the only detector
there is — **a new torch-class consumer renders one seed twice, across a restart, before it is trusted.** The speech
engine rides ROCm 10 (ADR-0085) and has never been put through that ([[tts-rocm10-repeatability]]). Records:
`app/imagegen/tools/rig/records/`. To retire: the rig's soak on a newer ROCm 10 image — six cold starts, one picture.

**To retire this note:** re-try `python3Packages.torchWithRocm` once nixpkgs carries aotriton
>= 0.12, or once torch's `< 0.12` fallback is fixed upstream. Not on a schedule.


## Rules

1. **The dock stays powered.** At every boot (see above) and while the card sleeps (see 3).
   BACO makes the dock's power irrelevant to noise; nothing needs it off.
2. **Bind by the by-path name**, never `renderD<n>` or `card<n>`. `systemd` `stat()`s a
   `DeviceAllow` path, so it *follows* the symlink and keeps the target's major:minor —
   measured 2026-09-05 with its negative control (a grant naming the other node denied the
   open) and through the real unit-file parser, so no udev rule or pre-start resolver is
   needed. The names are stable because the BDFs are: `0000:01:00.0` is the iGPU with the
   dock present *and* absent (the pre-card boots show it alone). `gpu-device-by-path` in
   `flake.nix` refuses a number in any unit, inside a container or out
   ([[jellyfin-gpu-device-pin]]).
   ⚠ The failure is silent: a `DeviceAllow` whose path does not exist is skipped with a debug
   line — no grant, no failed unit, and the consumer quietly falls back to software. udev
   writes the node and its `by-path` symlink in one rule run (`60-drm.rules`), so the symlink
   is never the later of the two.
   **A pod needs the kernel name as well**, inside: ROCm opens `renderD<the minor KFD
   reports>` (`renderD%d` in the tts engine's runtime, read 2026-11-28) and libdrm takes a node
   for a render node only under its sysfs name (ADR-0039's 2026-11-22 amendment). That name is
   probe order, so the pod module resolves it from the by-path link before each start
   (`modules/service-pod.nix` `renderNodes`; `GPU_RENDER_NODE` for every `gpu = true` pod) and
   compose maps the node in under it. `gpu-device-by-path` refuses a number as a `target:` too
   ([[gpu-pods-kernel-name]], ADR-0083 §1 as amended).
3. **Never wake the card while the dock is unpowered.** The wake fails cleanly in five seconds
   (runtime error, nothing else affected) — but there is no recovery short of a host reboot,
   and the obvious recoveries make it worse (rule 4).
4. **Never unbind/rebind, remove or rescan the card to fix it.** A rebind after a failed wake
   found the card's configuration space blank, read all-ones from every register, took the
   card for a virtual function and spun forever in the firmware mailbox loop of
   `xgpu_nv_mailbox_trans_msg` with the shell in uninterruptible sleep. The reboot after that
   hung in `device_shutdown` behind the wedged device, **past the hardware watchdog**: the
   SP5100 TCO driver stops the watchdog on the reboot notifier, one step before the hang. Only
   a hard power cycle ended it — a 17-minute outage of the whole estate. A `remove` followed by
   a dock power cycle is the same dead end from the other side: the card never trains again
   without a host POST (the root port has no hot-plug or PERST# control).
5. **A stopped card ramps its fan to 100 %.** If amdgpu is ever unbound on purpose, the
   firmware's failsafe takes the blower to full speed within a minute; power the dock off right
   after, or do not unbind.

## The tests of 2026-09-05 — the "power off the dock" route, measured and retired

The idle noise was first attacked as an on-demand GPU: cut the dock's mains while idle, bring
it back for work. Every step was measured with Daniel at the rack; BACO made the whole route
unnecessary, and the results stay here so nobody repeats them.

| Test | Result |
|---|---|
| Sysfs `remove` of the card's switch, card kept powered, `rescan` | works: the card re-enumerates in 1 s with its 32 GiB BAR, driver binds, compute proof passes |
| `remove`, dock power-cycled, `rescan` | **fails**: the link never trains again (port in Detect, `DLLactive=0`); retrain bit, link-disable toggle, secondary-bus reset, PM reset, Gen1 target speed — nothing; only a host reboot brought the card back |
| Card asleep (D3hot), dock power-cycled, then woken | **works**: the kernel notices nothing, the link retrains by itself when power returns, the wake re-posts the card like any other wake; compute proof passes |
| Card asleep, dock unpowered, wake attempted | fails cleanly in 5 s: "Unable to change power state from D3hot to D0, device inaccessible", `runtime_status=error`; nothing else affected |
| Recovery from the above with the dock back on | resume retry: no; **unbind/bind: wedged the driver** (rule 4); reboot hung past the watchdog; hard power cycle |
| Load test from a BACO wake vs from a D3hot wake | identical fan and temperature curves (table above) |
| Card asleep in BACO, dock power-cycled | **not tested** — not needed now |

What the freshly powered, never-driven card taught: its fan controller's hardware default is
quiet. Every state in which the power-management firmware runs has the 30 % floor; a driver
unload triggers the 100 % failsafe. BACO is the software state closest to "firmware off",
which is why it works.

## After a power cut (2026-10-16)

The dock and msa2 share one plug (`plug-estate`, `control/lan/README.md`). When its power
returns, msa2 does not start by itself — its power button starts it (Daniel; nas, on the same
plug, does start alone) — so the dock is powered before msa2's POST, and the race ADR-0082
left open does not arise. Measured once: msa2 shut down by `manamesh-safe-stop poweroff`,
the plug off for twenty minutes, msa2's button about two minutes after the power came back,
and amdgpu had the card with its 32 GiB five seconds into the boot. `[I]` A BIOS setting
that powers msa2 on when mains returns would bring the race back.

## The first consumer: whisper (2026-09-09, ADR-0084)

What the operator needs, in one place; the mechanism is `app/whisper/README.md`.

- **The kill switch.** `touch /var/lib/whisper/state/refuse-card` on msa2 forces every
  following transcription onto the CPU (the sentinel is read per job; a card child that is
  idle is quit and replaced); `rm` it and the next job is back on the card. Use it while the
  card is suspect — a failed wake, faults in the journal — instead of a bare reboot.
- **A refusal latches.** Any error or death of the card's engine child puts the pod on the
  CPU **until its next start**, and says so: `/health.engine.card_refused`, the job file,
  and a degraded note on the wall (hoststats). Clearing it is a pod restart — after reading
  why, never before.
- **The render target is resolved at each start.** ROCr opens `renderD<KFD's minor>`, which
  has been 128 on every boot so far, so the grant maps the by-path source in under the kernel
  name the pod's unit reads from that link before each start (`GPU_RENDER_NODE`, since
  2026-11-28 — `renderD128` written in compose until then, [[gpu-pods-kernel-name]]); the
  unit's journal names it at every start. Should the container ever map another name than KFD
  reports, the engine refuses the card **by name** ("KFD says the card is renderD129 this
  boot") into the CPU fallback — restart the pod, which resolves the name again.
- **Receipts per job** ride the job file's `last` (ADR-0083 §5): device, compute type,
  allocator, rtf, VRAM from the child's fdinfo, the root port's correctable AER delta, and
  whether the card was woken; `unread` where a read failed. `journalctl -b -k | grep -c
  'Correctable error'` is the host-side cross-check.
- **The allocator pin travels with the grant** (`dgpu.nix` `env.CT2_CUDA_ALLOCATOR`,
  rendered into the pod), and the engine refuses to start without it — the removal
  condition is in "Wrong answers, 2026-09-07" above.

## The third consumer: imagegen's sessions (2026-09-17, ADR-0088)

What the operator needs, in one place; the mechanism is `app/imagegen/README.md`.

- **A long hold is normal here.** The card `active` for hours with `imagegen-engine` as its holder
  is Daniel working, not a leak. The hold alarm (`hosts_msa2-gpu`) stays green for it by
  construction — any open DRM fd is a holder — and cannot tell an abandoned session from a working
  one; **`services_imagegen-lane` is the row that can** (`hosts/msa2/imagegen-lane-check`).
- **What the session says about itself**: `/var/lib/imagegen/state/session.json` on msa2 (state,
  since when, tabs, busy, the three deadlines, the last end and its reason, the last self-test),
  rewritten every 30 s; `receipts.jsonl` beside it, one line per session and per prompt; ComfyUI's
  own log per session under `logs/`.
- **Ending a session from the host**, when Daniel is not at a tab to press Release — through the
  door's own socket, so the child is reaped and the turn released in order:
  `curl --unix-socket /var/lib/imagegen/run/supervisor.sock -X POST -d '{"force":true}' http://x/_session/stop`.
  The wall's **end imagegen** is the same call, forced, through `imagegen-control`
  (`hosts/msa2/imagegen-control.nix`, [[imagegen-wall-release]]) — `journalctl -u imagegen-control`
  has a line per tap. Restarting the pod does the same (`end_reason: shutdown`). Never `kill` ComfyUI to free the card:
  it works, and it reads as `crashed` and reds the lane row.
- **A refusal is by name and takes no ticket**: a missing `/dev/kfd`, a render node under another
  minor this boot ("KFD says the card is renderD129 this boot" — a restart of the pod resolves the
  name again), an unbound queue. The page shows the sentence; the lane row carries it for 30 minutes.
- **The wrong-answer check** is a button on the page (`/_session/`) and owed at every hand move of
  the engine: one seed, two cold renders across a restart of ComfyUI, compared by the pixel and
  against the rig's reference. `DIFFERENT` reds the lane row until a later self-test passes.
- **A speech or transcription job behind a session waits it out** — by decision, up to twelve
  hours. `services_tts-lane` knows: past its two-hour bound it asks who holds the card, and only a
  session inside its own backstop is a healthy wait.

## Reading the card without waking it

```sh
d=/sys/bus/pci/devices/0000:06:00.0
cat $d/power/runtime_status                      # suspended = asleep (good), active, or error
cat /sys/bus/pci/devices/0000:00:01.1/current_link_speed   # 2.5 GT/s asleep, 8 GT/s awake (Gen3 by choice)
journalctl -b -k | grep -c 'Correctable error message received'   # AER count this boot
journalctl -b -k | grep 'for runtime pm'          # must say "Forcing BACO for runtime pm"
journalctl -b -k | grep -c 'SMU is resumed successfully'  # WAKES this boot — one line per wake
cat $d/power/runtime_suspended_time $d/power/runtime_active_time   # ms asleep / awake, cumulative
ls -l /dev/dri/by-path/                           # which renderD<n> is which GPU this boot
```

```sh
# WHO holds VRAM, without touching the card at all (measured 2026-09-06, ADR-0083 §5):
# any open DRM fd publishes its own accounting in /proc, so walk the fds, not the driver.
card=$(readlink -e /dev/dri/by-path/pci-0000:06:00.0-render) \
  || echo "UNREAD: the R9700's by-path link resolves to nothing this boot"   # its node this boot
for f in /proc/[0-9]*/fd/*; do
  [ "$(readlink -f "$f" 2>/dev/null)" = "$card" ] || continue
  p=${f%/fd/*}; p=${p#/proc/}
  echo "pid $p: $(grep -E '^(drm-memory-vram|amd-requested-vram)' "/proc/$p/fdinfo/${f##*/}" | tr '\n' ' ')"
done
```

**You should not usually need any of this.** Since 2026-09-06 the wall carries a **GPU VRAM**
area (asleep = absent, loaded = a bar naming who holds it, unread = a line saying so) and the
Gatus row **`hosts_msa2-gpu`** reds on a failed wake or on the card being awake with no DRM
client at all for five minutes — counted from the last holder leaving, not from the wake, so a
residence's normal release never reds it (`hosts/msa2/gpu-hold-reporter.nix`). Both read one collector — `hoststats`, which gates every driver access on
`runtime_status` (ADR-0083 §5). The commands here are for when you are asking something the
wall does not answer.

hwmon reads (`fan1_input`, `temp2_input`, `power1_average`) return EBUSY while the card
sleeps and do not wake it; `rocm-smi` and `vainfo` do wake it.
⚠ **Corrected 2026-09-13 — `gpu_busy_percent` does NOT wake a suspended card on this kernel, and this paragraph said it did.**
[read, v6.18.49 `amdgpu_pm.c`] it and the hwmon temperatures share `amdgpu_pm_get_access_if_active`; [measured on msa2,
08:14:11Z, card suspended] busy, edge and junction all answered EBUSY, and `runtime_status`, `runtime_active_time` and the
SMU resume count stayed where they were. `mem_info_vram_*` take no runtime-PM reference at all (`amdgpu_vram_mgr.c`). The
trap is the other half of the same accessor: **a read that succeeds re-arms the card's 5 s autosuspend**, so a monitor that
polls an awake card nobody holds keeps it awake. The wall's collector therefore reads load and temperature only while a
DRM client holds the card ([[gpu-work-on-the-wall]], ADR-0083 §5 as amended); by hand, read them while a job runs.
The two counters above are the cheap way to ask how much the
card is really used — measured 2026-09-06, **3.1 % awake** (10.9 h suspended against 20.6 min
active, six wakes) across the boot that contained the most GPU work this card has ever
done. The link's true state is the
Data Link Layer Active bit in the root port's PCIe capability, not the sysfs speed file, which
keeps a stale value while the link is down.

## Open items

- ~~[[jellyfin-gpu-device-pin]]~~ **done 2026-09-05** — jellyfin transcodes on the iGPU, bound
  by PCI address, and this card is denied to it (Daniel's call: the iGPU is enough for its
  work, and the R9700 should stay asleep unless real work arrives). Rule 2 carries what the
  session measured.
- ~~The shape every consumer follows~~ **decided 2026-09-06 — ADR-0083**: one grant (the
  by-path render node + `/dev/kfd`, in one of three lane dialects), a uniform 30-minute
  residence hold whose expiry closes the handles (the 30 minutes reversed to 0 on 2026-09-12,
  [[gpu-job-queue]]; the expiry rule stands), a declared fallback instead of silent
  degradation, no estate-wide lock, one reader that gates on `runtime_status` and never wakes
  the card, and NVMe for live weights with the tank as an archive (imagegen's weights alone live on
  the tank and are read there since 2026-10-13 — §6's amendment). The lease/wake broker this
  line used to ask about was **rejected** there: residence, not the job, holds the VRAM.
  ~~Which workload goes first is still open~~ **whisper, 2026-09-09** (ADR-0084, the section
  above); [[tts-future]] may copy the shape.
- ~~Daily AER count once, for the record, under BACO.~~ **done 2026-09-09** — 213 correctable errors against 126 wakes at 1.46 days of uptime, every one around a wake or under work, none from idle BACO ([[msa2-gpu]]'s Log).
