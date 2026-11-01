# 97. Which kernel each box runs

- Status: Accepted — Daniel's calls of 2026-11-01, in session 1 of [[kernel-tracks]], on the agent's
  proposals (the goal's Briefing carries his words): msa2 on the newest line — *"msa2 lets move it to
  latest"*; the rest on their default — *"default is ok"*, *"yes they can stay on default"*; the Pi 5s
  on their vendor's `main` for now, the question left open for his own research — *"A right now - i
  want to spend more time researching here"*.
- Date: 2026-11-01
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
3. **wallpi, buildpi and forgepi stay on their vendor's `main`** for now, at 6.18.34. Daniel is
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
  takes `342981fff328`; the previous short-lived line does not stay.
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
