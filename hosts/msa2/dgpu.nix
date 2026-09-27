{ pkgs, ... }:
# msa2's DISCRETE GPU — an AMD Radeon AI PRO R9700 (32 GB, RDNA4 / gfx1201) in a Minisforum
# DEG1 dock, attached over OCuLink through the EOP4A adapter in the box's PCIe slot. ADR-0082;
# the operating knowledge (behaviour asleep and under load, the rules, the tests) is dgpu.md.
#
# What the host provides is small, and most of it was already here: the in-tree amdgpu driver
# and the firmware set (`hardware.enableRedistributableFirmware`, igpu.nix) initialised the card
# on its first boot with no configuration change at all — 32 GB of VRAM, MES firmware 0x91,
# /dev/kfd, a render node with AV1 encode, ROCm agents visible (measured 2026-09-05, twice:
# first boot and a cold start from the rack). Every ROCm/HIP/PyTorch userspace lives INSIDE the
# consumer that needs it (ADR-0080's lane rule, the same way the iGPU's VAAPI userspace is inside
# jellyfin's container); the host carries only what a kernel needs.
#
# The one thing the host adds here is OverDrive: RDNA4 exposes no manual fan duty through hwmon
# (no pwm1_enable on this generation — measured), fan control lives behind amdgpu's OverDrive
# interface (`gpu_od/fan_ctrl/`: curve, minimum duty, acoustic targets, zero-RPM), and that
# interface exists only when bit 14 of `amdgpu.ppfeaturemask` is set. The card idles at 30 %
# duty / ~1950 rpm on a blower (measured), audible in the rack — [[msa2-gpu-fan-control]] is the
# session that reads the knobs and lands a curve; this file only opens the door.
#
# The mask: the kernel's own default on 6.18 is 0xfff7bfff (read from /sys/module/amdgpu on the
# running box), and this sets ONLY bit 14 on top of it. The NixOS option's default
# (0xfffd7fff) is an older kernel's default with the bit added; taking it here would ALSO flip
# GFXOFF and stutter mode relative to what the box runs today — one variable at a time.
# A kernel-parameter change takes effect at the next boot (the deploy loop live-switches it;
# `current` ≠ `booted` until then).
#
# What is deliberately NOT set, because it was measured rather than assumed (the vault's
# research proposed both as candidates):
#   - `amdgpu.runpm=0` — runtime PM stays ON. Every wake worked (vainfo, rocminfo, torch), and a
#     card that lost dock power while asleep resumed like any other wake (measured 2026-09-05).
#     Awake-idle is 10 W package. What the sleep IS was corrected the same day: amdgpu says
#     "Using BOCO" (the BIOS declares _PR3 on the card's switch), but the platform's D3cold
#     template is switched off in the ACPI tables (power-resource lists renamed XPR*, the slot
#     method M241 undefined), so BOCO degrades to a plain D3hot — the SMU keeps running while the
#     card sleeps and the blower holds its 30 % floor; asleep sounds like awake (by ear).
#   - `pcie_aspm=off` — the OCuLink link (Gen4 x4 at root port 00:01.1) logged correctable AER
#     errors ONLY in the fraction of a second around each D3cold→D0 retrain (15 by the end of
#     the first boot's session, 0 at the second boot's init, 0 during a 24 GiB upload + matmuls).
#     Correctable-at-retrain is noise the link fixes itself; errors under load or a failed wake
#     would be the trigger to revisit both knobs.
#
# DEVICE ORDER FLIPPED with the card in: the R9700 took renderD128 and the iGPU moved to
# renderD129, and cardN numbering differed BETWEEN two boots of the same day — bind a GPU by
# /dev/dri/by-path/pci-<BDF>-render, never by number. That is not advice, it is the estate's
# only device-naming rule (ADR-0082 decision 4), and flake.nix's `gpu-device-by-path` check
# refuses a number in any unit. The one grant that named one has been fixed: jellyfin ran on the
# R9700 by accident of enumeration from 2026-09-05 until [[jellyfin-gpu-device-pin]] pinned it to
# the iGPU by PCI address. THREE consumers may open this card, all lane-2 pods granted deliberately:
# whisper since 2026-09-09 ([[whisper-card-lane]], ADR-0084), the tts pod's speech engine since
# 2026-09-12 ([[tts-card-lane]], ADR-0085) and the imagegen pod's ComfyUI since 2026-09-17
# ([[imagegen-pod]], ADR-0088). The declaration below is what every grant is rendered from, and
# the host still keeps only rocm-smi.
#
# SINCE 2026-09-12 THEY TAKE TURNS ([[gpu-job-queue]], ADR-0083 §2/§4 amended). One job runs on the
# card at a time, in the order the jobs arrived, and nothing stays loaded between them — because
# three consumers do not fit in 31.86 GiB and the third needs more than half the card alone. The
# hold that used to insure a warm model was measured paying 67:1 (a 26.9 s render held the card
# 1811 s afterwards for nothing), so it is zero and the queue does the coordinating instead.
# The third consumer takes its turn in the same queue, as a SESSION: a person at a tab, held while
# he works (`session` below; ADR-0088 amends §2/§4 for it alone), and the two jobs wait it out.
#
# ⚠ That is an ACCESS fact, not a power one: "sleep" / "chip off" below is a low-power mode,
# and the card never powers off (Daniel, 2026-09-05). Idle is fans under 30 %.
{
  # `amdgpu.runpm=1` — THE fan fix (decided 2026-09-05, [[msa2-gpu-fan-control]]; dgpu.md is
  # the front door). Forces the card's own BACO sleep ("bus active, chip off": the SMU powers
  # the die down itself) in place of the platform-degraded D3hot above. Measured the same
  # evening: dmesg "Forcing BACO for runtime pm"; asleep, the blower drops WELL UNDER the 30 %
  # duty OverDrive refuses to go below — quiet at the rack — and the link idles at Gen1. It does
  # NOT stop (Daniel, 2026-09-06): the fan is audibly spinning while the card sleeps, at a speed
  # nothing can read, because hwmon is EBUSY until the card wakes. The "0 rpm" this comment used
  # to claim was a post-wake tachometer read (dgpu.md). Wakes take milliseconds plus a ~1 s
  # firmware re-init, retrain with zero AER, and the load curve is unchanged (3500 rpm plateau
  # at the 300 W cap). The kernel
  # picks BOCO over BACO whenever _PR3 is present and offers exactly this override
  # (amdgpu_device_detect_runtime_pm_mode, `case 1`, granted because the card's VBIOS table
  # declares BACO). Revisit only on a failed wake or errors under load (dgpu.md).
  # `amdgpu.pcie_gen_cap=0x00070007` — the link held at Gen3 (Daniel, 2026-09-18: "the correctable
  # errors would be nice if they could get a 'class fix'"; [[gpu-link-correctable-errors]]). The
  # generic OCuLink cable runs the root-port↔card segment at Gen4 x4 and logs correctable Data
  # Link Layer errors under every real load — dgpu.md, "PCIe errors": about two a minute under
  # diffusion, 9–23 per 40-step Qwen edit on the card's port. The mask is the driver's own
  # (amd_pcie.h): bits 0–15 the ASIC's speeds, 16–31 the platform's, Gen1|Gen2|Gen3 on both, so
  # the SMU's PCIe DPM table tops out at 8 GT/s and never asks the cable for 16. Measured the
  # same day against the same Qwen loop: zero correctable errors over a full boot where Gen4
  # logged 9–23 per edit, no render slower (the weights come off the NVMe, not the link), the
  # same pixels, and the card's sleep (BACO, Gen1 while asleep) and wake unchanged — Daniel's
  # condition. Retire it when a cable proves clean at Gen4 the same way.
  boot.kernelParams = [ "amdgpu.runpm=1" "amdgpu.pcie_gen_cap=0x00070007" ];

  hardware.amdgpu.overdrive = {
    enable = true;
    ppfeaturemask = "0xfff7ffff"; # 6.18's default 0xfff7bfff | 0x4000 (PP_OVERDRIVE_MASK)
  };

  # THE CARD, DECLARED ONCE (modules/gpu.nix, ADR-0083 §1/§2/§4). Every consumer's grant renders
  # from this: the by-path render node (never a renderD<n>), the root port whose AER counters
  # a receipt reads, the hold, the queue every consumer takes its turn through, and the
  # environment the card is handed WITH — the CTranslate2 allocator pin, whose removal
  # condition is in dgpu.md ("Wrong answers, 2026-09-07").
  #
  # `holdMinutes = 0` is spelled out rather than left to the option's default, because it is a
  # REVERSAL of what this file said from 2026-09-09 to 2026-09-12 and the number is the point:
  # the model unloads when its job ends. The hold loop still runs at 0 as the backstop for a
  # child orphaned by a path that never reaches the unload. `queueDir` is the default and is
  # named here anyway, so `grep dgpu.nix` shows the whole contract a consumer is handed.
  manamesh.gpu.dgpu = {
    bdf = "0000:06:00.0";
    rootPort = "0000:00:01.1";
    holdMinutes = 0;
    queueDir = "/var/lib/gpu-queue";
    env.CT2_CUDA_ALLOCATOR = "cub_caching";
    # THE ONE SESSION-SHAPED CONSUMER (ADR-0088): imagegen's ComfyUI holds the card while Daniel
    # works, so `holdMinutes = 0` above is not its rule. His numbers: the card goes back six hours
    # after his last prompt and five minutes after the last tab closed (2026-09-27 — 30 minutes and
    # 2 minutes before that, [[imagegen-session-clocks]]), and a session takes no new prompt past
    # 12 hours — the session's own clock, ended with it (2026-09-17). Declared here because three
    # readers must agree: the pod's supervisor (hosts/msa2/services.nix renders them), the imagegen
    # lane check, and the tts lane check, which calls a wait behind a session healthy only while
    # that session is inside them.
    session = {
      who = "imagegen";
      idleMinutes = 360;
      tabGraceSeconds = 300;
      maxHours = 12;
    };
  };

  # `rocm-smi` — the card's temps, fan, power and clocks from the host, the way igpu.nix carries
  # `vainfo`: bring-up validation and future diagnosis. Never a ROCm runtime for workloads.
  environment.systemPackages = [ pkgs.rocmPackages.rocm-smi ];
}
