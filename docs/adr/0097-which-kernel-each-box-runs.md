# 97. Which kernel each box runs

- Status: Accepted — Daniel's calls of 2026-11-01, in session 1 of [[kernel-tracks]], on the agent's
  proposals (the goal's Briefing carries his words): msa2 on the newest line — *"msa2 lets move it to
  latest"*; the rest on their default — *"default is ok"*, *"yes they can stay on default"*; the Pi 5s
  on their vendor's `main` for now, the question left open for his own research — *"A right now - i
  want to spend more time researching here"*.
- Date: 2026-11-01
- Amended: 2026-11-01 — nixci boots the kernel it has installed, with one try at it (below);
  2026-11-05 — a freeze resets msa2 too (below); 2026-11-22 — the boxes that remain: forgebee and
  wallbee on their default, msa2 stays on the newest line (below); 2026-12-06 — nixci's one try on
  26.11 finds its entries by what they hold, until boot counting reaches it (below)
- Amended by: [0099](0099-pi5s-leave-their-vendor.md) (2026-11-07) — decision 3: the Pi 5s leave their
  vendor for nixpkgs' newest line, booted from their NVMe by a loader of the estate's; not carried out,
  the Pi 5s retired instead
- Deciders: Daniel
- Anchors: [0021](0021-reboot-required-updates-orchestration.md) (a kernel lands by a reboot),
  [0073](0073-service-shapes-nix-native.md) (the press moves it),
  [0078](0078-pi-lane-prebuilt-systems.md) (the Pi lane and its vendor input),
  [0082](0082-msa2-discrete-gpu-oculink.md) (the card)

## Context

Every box ran the kernel its NixOS release or its vendor handed it, and nobody had chosen that. Daniel
wants kernel fixes to arrive faster and leaned towards the newest line for every box. Measured on
2026-10-30 and 11-01 (the goal's Briefing holds the numbers and how each was taken):

- 77 % of kernel fixes reach 6.18 the same day and 10 % within a week, while 575 bugs exist only on
  lines above it. So the newest line buys little speed on its own, and costs a new line about every
  nine weeks, days after its release.
- msa2 has a bug only a newer line fixes today. Since 6.18.57 the speech engine loads its model in
  about 500 s instead of 7, because 6.18 took half of an amdgpu fix (`hosts/msa2/dgpu.md`).
- ZFS refuses a line it does not know: 2.4.4 stops at 7.2, so nas and kopia are refused on 7.3 at
  evaluation. A short-lived line's own name becomes a `throw` when the line ends, which reds the gate.
- The largest lag is not 6.18 against 7.x. It is three Pi 5s on their vendor's 6.18.34, which `latest`
  does not reach.

## Decision

1. **msa2 runs `linuxPackages_latest`** (`hosts/msa2/kernel.nix`). The press moves it with no hand. A
   panic or a failed initrd resets the box.
2. **nas, kopia, nixci, watchpi and probepi run nixpkgs' default**, which is 6.18 today and moves when
   NixOS moves it. Nothing on them needs a newer line, and on nas and kopia nothing else evaluates
   for long.
3. *Amended by [ADR-0099](0099-pi5s-leave-their-vendor.md) (2026-11-07): the Pi 5s move to nixpkgs'
   `linuxPackages_latest`, one box at a time, and nvmd leaves.* As decided on 2026-11-01:
   **wallpi, buildpi and forgepi stay on their vendor's `main`** for now, at 6.18.34. Daniel is
   researching this himself. The vendor's `main` is an older snapshot of its `develop`, which has
   6.18.59; what following it would and would not promise is in the goal's Briefing.
4. **The first boot of a new line on msa2 gets one try** when someone is attending it
   (`docs/runbook-reboot-round.md`), until 26.11's boot counting ([[boot-counting]]) does that by itself.

## Consequences

- A press can carry a new line to msa2 a day or two after its release. The press stays a button, so
  someone is there, and its title says so with `(new line)` before its reboots
  ([[press-title-names-kernel]]).
- The card was only measured on 6.18 before this move. `hosts/msa2/dgpu.md` says what has been re-read
  on 7.3, and the rest holds on 7.x only once it has been.
- A slow card job now pages (`services_tts-lane`, ADR-0085 §7's amendment), the failure signal this move
  would otherwise lack: the bug that prompted it ran three days with every row green.
- A bad line's way back is deleting one line. 6.18 stays available, with the speech bug until stable
  takes `342981fff328`; the previous short-lived line does not stay. *(Stable took it in 6.18.63, and
  the estate's 6.18 carries it since the press of 2026-11-29: the amendment of 2026-11-22.)*
- A panic now reboots msa2 instead of leaving its message on the screen.
- Nothing says when nixci lags its installed kernel; [[nixci-reboot-into-kernel]] holds that.

## Alternatives considered

- **`latest` on every box**, Daniel's lean. Refused at evaluation on nas and kopia, and out of reach on
  the Pi 5s. On watchpi, probepi and nixci it works, and buys little: nothing there needs a newer line.
- **msa2 stays on 6.18, carrying the fix as our own patch.** The patch needs rebasing by hand, and every
  press that moves the kernel would compile one on nixci's four cores, past the public cache.
- **msa2 waits for stable to take the fix.** It has not in three releases, and the commit carries no
  stable tag. A request goes out under Daniel's name either way.
- **A named line on the storage boxes (7.2).** It evaluates, but its name is about to end.
- **Following the vendor's `develop`, or pinning one of its commits.** Open, in Daniel's hands.

## Amendment 2026-11-01 — nixci boots the kernel it has installed

nixci's self-update only switches, so a kernel a press moved sat installed and unused until someone
rebooted the box: 15 days on 6.18.55 with 6.18.59 installed, and without the fix for CVE-2026-98432.
Daniel: *"we should add a followuptask for something to reboot it"*. On the agent's three options for
its net, a plain reboot, one try, or only a signal until boot counting: *"one try as proposed"*.

**nixci reboots itself** (`modules/kernel-reboot.nix` and the README in its own repo, which hold the
operating detail). At the end of each self-update tick whose fetch passed, when the kernel, initrd or
modules installed differ from the ones booted and no container is running, it gives the new one one
try and reboots: the newest generation that boots the running kernel becomes the default, the new one
boots once, and the runner finishes what it holds first. A tick on the new kernel that has fetched over
the mesh with the runner running clears the default. Each kernel gets one try. `reboot_nixci` carries
the debt under the rules of the estate's other reboot rows, and reds at once on a kernel it tried and
is not running.

*Amended 2026-12-06 (below): the departure lasts until boot counting reaches nixci, and on 26.11 the
one try finds its entries by what they hold.* **This departs from ADR-0021 for one box until 26.11.**
ADR-0021 makes boot counting the prerequisite
of an unattended reboot, and 26.05 has none. The one try is the hand procedure of
`docs/runbook-reboot-round.md` done by machinery, with `panic=10` and `boot.panic_on_fail`, so a panic
or a failed initrd falls back with nobody there (fired on 2026-11-02: 59 s dark, back on the running
kernel, the row red; [[nixci-reboot-into-kernel]]). A hang or a dead network is a press of the power
button, with no monitor or keyboard. What a bad boot costs here is smaller too: a dark nixci pauses
deploys and no service, the box is stateless, and a kernel reaches it by a press, which someone is
attending. It retires when [[boot-counting]] reaches this box: 26.11's `bootCounting` does the same
thing, and renames the entries this finds by name, so until then it refuses by name instead of
rebooting without a net.

ADR-0057's *"estate reboots/reaps no longer touch CI"* stands: this reboot is the box's own, not a wave
of the press's ladder, and the press needs nothing of nixci after merging it but its rows green. This
closes the last bullet of Consequences.

## Amendment 2026-11-05 — a freeze resets msa2 too

Decision 4 gives a new line on msa2 one try, and `panic=10` with `boot.panic_on_fail` turns a panic or a
failed initrd into the reset that makes the try fall back. A freeze made no reset: msa2 stayed dark until
someone reached it, or cut `plug-estate`, which takes nas and kopia down with it
(`docs/runbook-reboot-round.md`). Measured 2026-11-04: `RuntimeWatchdogUSec=0`, the chipset's SP5100 TCO
loaded and idle, `hardlockup_panic=0`. On the agent's proposal, Daniel: *"1+2 as recommended"*.

**systemd feeds the SP5100 TCO with a 10-minute timeout, and a hard lockup panics**
(`hosts/msa2/kernel.nix`). A kernel that stops scheduling is reset when the timer runs out. A CPU stuck
with interrupts off can leave PID 1 running on the others and the watchdog fed, so the NMI watchdog
panics instead, and `panic=10` resets. Behind one try, either lands on the generation before.

Ten minutes, because PID 1 arms `recording-ingest.path`'s watch on `/tank`, a hard NFS mount, at every
reload: while nas is away, a reload can hold PID 1 inside NFS with nothing wrong on msa2. A nas reboot
must not reset msa2, and a freeze still ends in minutes instead of when someone notices.

Not covered: a box that runs with no network, and a hang inside the kernel's device shutdown, where the
TCO driver has already stopped the watchdog (`hosts/msa2/dgpu.md`). Those stay with [[boot-counting]].
The hard-lockup panic is declared and unfired: msa2's kernel carries no lkdtm to provoke one.

Fired 2026-11-05 ([[msa2-freeze-resets]]): with every service stopped, the watchdog was started and left
unfed at 17:28:37Z. msa2 went dark 81 s later and was back on its next generation, taken through one try,
and its kernel read `Previous system reset reason [0x02000800]: hardware watchdog timer expired`, the driver's
`bootstatus` 32. systemd took the watchdog with its 10 minutes 4.2 s after the kernel started. The initrd's own
systemd did not: it retries a missing device only every 5 s, and the driver appears just after it starts,
while the initrd is over at 3.5 s. Loading the driver in the initrd is what lets the system's systemd take it
at once; an initrd that runs past 5 s would take it too (systemd 260's `watchdog.c`, unfired).

## Amendment 2026-11-22 — the boxes that remain

Read in session 16 of [[kernel-tracks]], whose Briefing says how each fact was taken. The three Pi 5s
retired on their vendor's 6.18.34, and watchpi with them, between 2026-11-11 and 11-13
([[pi-consolidation]]), so decision 3 has no box left and ADR-0099 was never carried out. forgebee
(2026-11-09) and wallbee (2026-11-11) came after decision 2 and have run nixpkgs' default since their
install, only because nothing in their repos sets another. And stable took the speech fix: 6.18.63
(2026-11-10) carries `342981fff328`, so after the first press that moves nixpkgs, 6.18 has neither of
msa2's two faults; the read-around one is only on 7.2 and later (ADR-0098). On the agent's proposals,
Daniel:

1. **forgebee and wallbee run nixpkgs' default** — *"ok"*. Decision 2 now reads: nas, kopia, nixci,
   forgebee, wallbee and probepi run nixpkgs' default.
2. **msa2 stays on `linuxPackages_latest`**, though 6.18 now carries the speech fix — *"latest -
   perhaps once the stuff we use is better supported we can go with default, not now or in 6
   months."*
3. **Decision 4 stands as written.** On the agent's proposal that the rebuilt press's part 3 give
   msa2 that one try by machinery until boot counting reaches it — *"the press will not run that often
   and will be attended as its not done building. lets not build boot counting ourselves a few days
   before upstream has it."* So a new line on msa2 gets the runbook's one try from whoever presses.

Every box but msa2 now runs nixpkgs' default, and none runs a vendor's kernel. The Consequences'
*"with the speech bug until stable takes `342981fff328`"* holds for the estate's 6.18 until a press
lands 6.18.63 or later; msa2's kernel docs say so then ([[msa2-kernel-upstream-reports]]). The press
of 2026-11-29 (`d46df95a`) landed 6.18.65, which every box but msa2 runs since (read on each on
2026-11-30), and 6.18.64 to 6.18.66 leave the fix in: the estate's 6.18 carries it, and
`hosts/msa2/kernel.nix` and `hosts/msa2/dgpu.md` say so.

## Amendment 2026-12-06 — nixci's one try on 26.11

Read in session 3 of [[release-2611-upgrade]] ([[release-2611-nixci]]). 26.11 names every boot entry
`nixos-<sha256 of its text>.conf` and renames them all at its switch — msa2's ESP holds nothing else
since its move of 2026-12-05 — where 26.05 named them `nixos-generation-<N>.conf`, and both write
`version Generation <N> …` into the entry (`systemd-boot-builder.py`). The amendment of 2026-11-01 had
nixci's one try refuse by name on 26.11 until boot counting reached it. Since then the press reboots
nixci through the same one try (ADR-0101), so a refusal would stop every part 3 that moves a kernel at
nixci, and nixci's own move to 26.11 would have needed a hand reboot with no net. On the agent's three
options — find the entries by what they hold, turn boot counting on for nixci now, or let it refuse as
written — Daniel: *"a"*.

- **The one try finds an entry by what it holds:** the installed generation's and the fallback's, each
  by its `version Generation <N>` line, exactly one entry each — the rule `docs/runbook-reboot-round.md`
  gives the hand procedure. None or two refuses by name, and entries that cannot be read are said as
  unread, never as none (`modules/kernel-reboot.nix` in nixci's repo, its header «THE ENTRIES»).
- **The departure from ADR-0021 lasts until [[boot-counting]] reaches nixci**, not until 26.11: 26.11
  offers `boot.loader.systemd-boot.bootCounting`, and the estate turns it on in that task, not with the
  release.
