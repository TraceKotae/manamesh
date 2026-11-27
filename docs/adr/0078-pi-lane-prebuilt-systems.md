# 78. The Pi lane — buildpi evals and builds, every aarch64 box downloads

- Status: Accepted — decided by Daniel in the 2026-08-21 evening design session
  (this session's discussion IS the design round [[buildpi-prebuilt-systems]] called
  for; the calls quoted below were made live in it). **Landed the same night:** all
  four aarch64 hosts cut over by 2026-08-22 morning; the ADR-0074 decision-5 release
  proof ran 03:04Z (wallpi landed the held rev 5880666 substitute-only), and the
  press's probe machinery was deleted with the last flip (decision 7).
- Date: 2026-08-21
- Deciders: Daniel
- Amends: [0060](0060-estate-nix-build-cache.md) (invariant 1 — *"the cache is NEVER
  a dependency"* — is deliberately narrowed: the cache becomes a dependency for
  **aarch64 host updates**, never for running systems; msa2 stays the sole signer and
  the only writer), [0074](0074-aarch64-builder-and-cache.md) (decision 5's alignment
  hold RETIRES per host as each cuts over — the press's probe was the hold's
  enforcement and leaves with it; decision 2's emulation lane stays exactly what 0077
  demoted it to: a backstop, never a first pass), [0077](0077-buildpi-native-aarch64-builder.md)
  (extended: buildpi **evals** too, and becomes the Pi lane's orchestrator rather than
  a passive remote CPU)
- Anchors: [0062](0062-wallpi-wall-display-host.md) (the self-update shape this
  replaces on the Pis), [0076](0076-watch-tower-watchpi.md) (watchpi's 1 GB eval
  hazard, resolved here), [0020](0020-gitops-engine-decoupled-deploy-path.md) (the
  deploy path may not depend on a box it deploys — buildpi deploys no one and no one
  deploys through it; the exception analysis is §Consequences), ADR-0073 (one press,
  one rev everywhere — the goal this lane serves)
- Amended: 2026-08-28 — **a buildpi self-reboot mid-copy is a bounded WAIT on msa2, not a
  failed unit** ([[pibuilder-fetch-buildpi-reboot]]). The publish half's failure posture
  had two rules that this case satisfies at once: *a dark buildpi must not red msa2* (it
  reds `hosts_buildpi` and the `pibuilder` row) and *a failed copy while the manifest
  answers is a real lane fault, fail loudly*. Since buildpi self-reboots after every
  landing it takes, a reboot arriving mid-copy is the FIRST rule's situation wearing the
  SECOND rule's clothes — and the second one won. Measured 2026-08-28: copy start
  13:43:00Z → `Connection closed by remote host` + `Nix daemon disconnected unexpectedly`
  13:43:11Z → `pibuilder-fetch` failed 13:43:12Z → `hosts_msa2` `1-failed-units` 13:44:27Z,
  which **pages on the first red**; the next tick fetched it cleanly at 13:49:52Z. Under
  the always-reboot rule that is a page per press that moves nixpkgs, on a healthy estate.
  The repair keeps both rules and ORDERS them: the manifest read and the copy now run
  through the estate's shared bounded wait (`modules/deploy-pull/forge-retry.sh`, the
  deploy-pull lib — second consumer, not a second copy) at 16 × 15 s = 4 min, ~8× buildpi's
  measured ~28 s dark window (sshd and `nix-daemon.socket` back at 13:43:35Z,
  network-online 13:43:39Z; its last three reboots show a 13–15 s journal gap each). Only
  once the bound is spent does the unit ask *which* rule applies, by re-reading the
  manifest: gone → `DEFERRED:<target>`, exit 0, buildpi's own rows own it; answering →
  `FAILED:<target>`, exit 1, exactly as before. The lib gained two defaulted seams
  (`FORGE_RETRY_HINT`, `FORGE_RETRY_GAVE_UP`) so the Pi lane's journal sends a reader to
  buildpi instead of to the forge; defaults are unchanged, so deploy-pull's and watchpi's
  output is byte-identical. **Not covered**: how long the DEFERRED verdict may repeat
  across runs is [[pi-lane-defer-bound]]'s, for all three consumers of this lane at once —
  a counter invented here would have been a fourth private one; and buildpi's own
  `self_reboot()` still cannot see msa2's copy in flight (its repo, its MR).
  **Proven the same evening against a real buildpi reboot** (forced on the bench): the copy
  was severed mid-stream at 20:24:20Z with the incident's own words — `Connection reset by
  peer` / `Nix daemon disconnected unexpectedly` — retried at 20:24:20Z and 20:24:36Z
  (`No route to host`), and completed at 20:25:09Z, unit exit 0. `hosts_msa2` stayed
  `success=True` across the whole window and watchpi dispatched **zero** alerts; recovery
  took 51 s inside one run, against ~6.5 min and a page before. The two post-bound verdicts
  (`FAILED`, `DEFERRED`) remain stub-proven only — reaching them live needs a builder dark
  for over 4 minutes.
- Amended by: [ADR-0101](0101-one-press-one-order.md) (2026-11-07) — the 2026-08-25 split into two rounds holds for the Pis
  alone, inside the press's one order and before the forge, and is deleted when buildpi retires.


## Context

The press's alignment probe held BOTH Pis this morning (2026-08-21 08:42Z receipt,
[[update-one-press]] Log), naming `rustc-1.95.0.drv` — and that hold is the steady
state, not bad luck: the vendor overlay re-derives the jemalloc-16k/Rust chain at
every nixpkgs rev, and the vendor cachix only holds it at the vendor's own lock rev
(ADR-0074, measured). Without an estate-side builder in the loop, the Pis fall behind
indefinitely.

The builder exists since this morning (ADR-0077): buildpi builds aarch64 natively,
proven end-to-end over msa2's ssh-ng dispatch lane. What did not exist was any
connection between a press and that capability — and the missing piece cannot be
synchronous, because a perturbed-chain build is hours-class on a Pi 5 while a press
is an attended ~40-minute affair that ends with msa2 (the dispatch client) rebooting
itself.

Daniel's calls, made in this session's design round:

- **"Everything Pi-related handled by buildpi — its only job."** Not just the named
  offenders of a held press: each aarch64 host's complete system, built ahead of the
  consumer.
- **Native only.** A two-stage pass (msa2 binfmt emulation first, buildpi mopping up)
  was proposed and discarded in the same discussion: emulation runs every test suite
  under qemu-user, which is not a faithful CPU (the measured `zram-generator` failure
  that killed emulated toplevels on 2026-08-18), qemu's ~5–10× per-core cost cancels
  msa2's core-count advantage, and the expensive part is one dependency chain, which
  two lanes cannot parallelize anyway.
- **Decoupled.** The press never waits on a build; the Pi half of a landing arrives
  when it is built and served, loudly and visibly.
- **The new dependency gets eyes.** A cache that updates now depend on is probed like
  any service, and the build lane's progress is visible on the wall so "is anything
  stuck" is answerable at a glance.

## Decision

1. **buildpi orchestrates the Pi lane: it clones, evals and builds.** One registry on
   buildpi (its own repo, `architecture/buildpi`), one target per aarch64 host repo —
   wallpi, forgepi, watchpi, and buildpi's own. Eval is native and cheap there
   (measured peak ~604 MB per Pi config, ADR-0076 — trivial on 8 GB); building is
   what ADR-0077 already decided. msa2's x86 estate lane is untouched.
2. **The trigger is the existing summon lane, plus a fallback tick.** buildpi
   subscribes to the `manamesh-builders` ntfy topic — the same topic the Pi repos'
   merges already poke (ADR-0060 §Revision) — and keeps a coarse fallback timer so a
   lost poke is a delay, never a silent never-built. No per-repo webhook changes.
3. **msa2 publishes what buildpi builds — and stays the only signer.** After a build,
   msa2 pulls the closure over the existing ssh-ng lane (`nix copy --from`), GC-roots
   it, and harmonia serves it signed (ADR-0060's one-writer rule unchanged; buildpi
   still holds no signing key). buildpi asserts "served" only after reading the
   toplevel's narinfo back from harmonia — the status never advertises what a
   consumer could not actually fetch.
4. **The rev → system manifest is buildpi's status file**, served read-only on a mesh
   port (the kopia hubstats mold: state JSON + stdlib server + a named policy per
   consumer). Three consumers: the Pis (their update gate looks up their own
   `(host, rev)` entry), msa2's hoststats (the wall's builder card: per-target rev,
   phase, elapsed, last result), and Gatus (asserts on the body: a target failed or
   stale beyond its bound reds the row — the bounded-defer escalation). Trust,
   stated: as the builder, buildpi already chooses the *content* of every Pi system;
   the manifest adds no authority beyond that, and the bytes a Pi fetches remain
   msa2-signed.
5. **Each Pi's self-update becomes fetch-only.** Per tick: `ls-remote` its repo's
   main tip → look the rev up in the manifest → if served, realise the toplevel from
   harmonia with **`--max-jobs 0`** (the ADR-0077 fail-loud rule: substitution or
   nothing — on-box compilation cannot silently return) → set the system profile →
   switch. An unserved rev is a **visible defer** (state names the awaited rev), not
   a red — the red lives at the builder (its unit fails loud; Gatus asserts the
   staleness bound). Cutover order: **wallpi first** (this session's proof), then
   watchpi (the 1 GB motivation), then forgepi. **buildpi itself keeps the on-box
   lane** — the builder must not need the builder.
6. **The break-glass path is the old lane, kept and documented.** Every Pi retains
   the ability to run repo → eval → build on-box *by hand* (the pre-cutover module
   stays in git history, and the runbook records the manual sequence). msa2's binfmt
   emulation lane stays the builder-down backstop for derivations (ADR-0077
   decision 4, unchanged). The narrowed 0060 invariant is exactly this: updates
   depend on msa2 + buildpi; running systems and break-glass recovery depend on
   neither.
7. **The press's Pi machinery shrinks as cutovers land.** A cutover Pi's sibling
   entry flips to the prebuilt lane: no alignment probe, no hold — resolve, gate,
   merge, done; the lane takes it from there. The probe (and its classifier) is
   deleted with the last on-box Pi. The press's receipt names the lane so a reader
   knows the Pi half is in flight, and the builder card carries it live.

## Consequences

- **One press moves every repo again** — the Pis land the same nixpkgs rev the estate
  took, hours later at worst, announced on the wall and ntfy. ADR-0074 decision 5's
  release proof (a vendor-unaligned rev built in-estate, served, substituted by a Pi)
  happens at the first cutover Pi's first rev move — the exact rev held this morning.
- **watchpi's converge stops being the estate's blind window**: no eval, no build on
  1 GB — fetch and switch. The 2026-08-20 baseline (7m38s converge, 509 MB peak,
  Gatus starved into a red storm) is the number the cutover must beat, measured.
- **New failure surface, named:** a dead buildpi or dead harmonia pauses Pi *updates*
  (only). Eyes: `hosts_buildpi` (exists), the harmonia Gatus row (exists — its alert
  text updates: "nothing is broken" is no longer the whole truth), the new builder
  status row, and the wall card. Recovery: fix the builder, or break-glass per
  decision 6.
- **ADR-0020 audit**: the deploy loop (forge gate → deploy branch → host pulls) does
  not run through buildpi; buildpi red never pauses estate deploys. The Pi lane's
  dependency on msa2 predates this ADR (harmonia, poke topics). No box deploys
  through a box it deploys.
- **Multi-repo change**: the consumer module lands per Pi repo, one cutover per
  landing, one-change-in-flight. watchpi and buildpi joining the press's *resolve*
  (so their nixpkgs moves by press too) stays a separate small task — it needs two
  more press credentials, nothing architectural.

## Rejected, with reasons — do not re-derive

- **Two-stage build (msa2 emulation first pass, buildpi second)** — Daniel's own
  proposal, discarded by its author against the measurements above: unfaithful-CPU
  test suites (the withdrawn 2026-08-18 class), no net speed, no chain parallelism.
- **Synchronous build inside the press** — hours-class build vs an attended run that
  reboots the dispatch client at 5.8.
- **Building only the probe's named offenders** — leaves the probe as a veto and
  re-holds on the next missing derivation; the whole toplevel is the unit of "this
  rev is takeable", and nix's incrementality makes the steady-state delta small.
- **buildpi signs its own output / Pis fetch from buildpi directly** — a second
  signer/writer is the moment ADR-0060 said to reconsider the design; not needed.
- **Pi-side eval to verify the manifest** — re-imports the eval cost the lane exists
  to remove; buildpi's content authority is inherent to being the builder.

## Amendment (2026-08-25): the lane gains a return channel — each Pi publishes what only it knows ([[pi-kernel-lag-visibility]])

Decision 4 gave the lane one manifest, flowing **builder → estate**: buildpi says which
rev it built and whether msa2 serves it. That answers everything up to the moment the
bytes are fetchable, and nothing after. Decision 5's "visible defer" is visible only in
a journal, and the final legs — *did the box switch*, *is it running what it switched
to* — have no fact anywhere. Between a press and a converged Pi the estate's only
symptom was network activity.

**Each Pi therefore serves its own small facts file, read-only on wt0:8733, using
decision 4's mold verbatim** (state JSON + stdlib server + one named policy —
`srv_acc_pihealth_tcp`, msa2 the only source). msa2's hoststats polls it live-or-cached
onto `/api/host.pis`, and the wall renders it without re-judging. The payload
(`pihealth/v1`) is what *only the box* can know: the store paths and revs of the system
it **booted** versus the one it has since **switched to**, the two baked version
strings, and the two derived booleans `reboot_pending` / `kernel_pending`.

Three points that are decisions, not detail:

- **Gatus cannot carry this.** Its push API is `?success=<bool>&error=<str>` — a verdict
  channel. A rev is not a verdict, and smuggling one into `error` would put a fact the
  wall renders as a *fault* on every healthy box. The prior task file assumed this fact
  could "ride each Pi's health publisher"; it cannot, and that is why a data path exists
  at all.
- **`reboot_pending` and `kernel_pending` are two different facts, not one.** On the
  three vendor Pis the kernel comes from the pinned `nixos-raspberrypi` input, so
  booted-kernel and current-kernel are the *same store path* while the box is days
  behind on generations (measured on wallpi 2026-08-25: identical kernel path, five days
  of generation debt). Only watchpi is mainline and has a kernel that moves with
  nixpkgs. A single "kernel lag" number would have read as aligned on exactly the boxes
  that were not.
- **A dark Pi is not a fault.** wallpi is switched off by design — the reason its Gatus
  row deliberately carries no heartbeat ([[wallpi-health-publisher]]). The relay holds a
  silent box's last facts with their age, and a box that has never spoken is absent;
  neither is written into `degraded`. Without this the mold's own
  "unreachable, no cached state" line would put standing warnings on the wall for boxes
  behaving correctly.

Trust is unchanged from decision 4's statement: the payload names store paths and revs
of the estate's private repos — nothing secret, kept fleet-only anyway — and the reverse
direction grants msa2 no authority over a Pi it did not already have.

**Not bought by this amendment, said plainly:** the age of the *vendor* input itself
(how long since `nixos-raspberrypi` was bumped) is not a Pi-side fact at all — the
prebuilt lane leaves no `flake.lock` on the box. It belongs to buildpi, which holds
every checkout, and rides the decision-4 manifest instead ([[pi-vendor-input-age]]).

## Amendment (2026-08-25): the press splits by architecture — round 1 to green, then the Pi round ([[press-arch-round-split]])

Decision 7 said *the press just merges; the lane lands it*, and the Context said *the
press never waits on a build*. Both stay true of the press — points 0–6. What changes is
**when** the Pi repos merge and **who watches them land**.

- **Round 1 (points 0–6) merges manamesh + nixci and certifies green with nothing aarch64
  in flight.** Two of the three certifiers are Pis: the forge on forgepi merges three of
  the sibling MRs, Gatus on watchpi decides `6-gatus`. Merging the Pi repos at the top
  of the wave (the old `after_staged` position) put those instruments *inside* the round
  they certify — measured 2026-08-25: the run declared green at 08:02:44Z and the estate
  reddened five more times inside the next 44 min while watchpi pulled its own closure,
  and `RESUME_GATUS_MAX_S` had already been doubled to budget for exactly that. Daniel's
  model, verbatim: *"update round 1 depends on the forge. the forge depends on msa2.
  decoupling is the cleaner model."*
- **Round 2 (point 7) is `manamesh-update-pi-round.service`**, started by the resume tail
  at `6-done`. The Pi MRs are gated at point 3 like everyone's and held `gated`; round 2
  re-verifies each gate at the head it was green on, merges **wallpi → watchpi → buildpi →
  forgepi** — the forge-restarter last, since the other three `ls-remote` that forge — and
  then watches the lane to **a verdict of its own**: buildpi's manifest (built + served at
  the merged tip) and each box's own `pihealth` (`current_system` == that toplevel), read
  through hoststats' relay so the verdict is the fact the wall shows. Gatus is not
  consulted. A **dark box is deferred**, never a red (wallpi is off by design); a builder
  error, or a live box not landing inside the bound (2 h; normal ≈ 50 min worst), reds
  the unit — the msa2-side defer bound [[pi-lane-defer-bound]] asks for, for presses.
- **"Never waits on a build" is narrowed, not broken.** The press does not; the Pi round
  waits, bounded, in its own unit, after msa2's reboot. The original rationale — an
  attended run that ends with the dispatch client rebooting itself — does not apply past
  `6-done`, and *"hours later at worst"* with nothing watching was the silence the
  defer-bound task names. Its own unit so round 1's verdict stands whatever round 2 does,
  its failure is a real failed unit (→ `hosts_msa2`), and the wall's band — gated on
  *a point with no verdict* — folds at `6-done` while the round draws its own area
  ([[pi-lane-progress-visibility]]).
- **The split key is architecture, stated per repo** (`arch` in `update-press.nix`) —
  never the lane. buildpi is aarch64 on the on-box lane (decision 5); a lane-keyed split
  would leave it switching while round 1 certifies, silently, and it would be the one Pi
  whose landing no round verifies.
- **A Pi reboot stage is deliberately not built.** [[pi-reboot-round]] stays blocked on
  [[pi-tryboot-fallback]]: the Pis boot firmware-direct with no menu, so a bad generation
  is a house call — and no msa2 → Pi reboot lane exists (the `reboottrigger@` lane is
  nas/kopia only). The shape decided for it, so that session starts from a decision: the
  box reboots itself after a successful switch when `kernel_pending`, tryboot-guarded;
  round 2 verifies via `pihealth` (`booted_system`, `booted_at`). No new lane needed.
  *Amended 2026-08-27 (Daniel: "Always reboot on update press. Always." — and, asked
  which landings, "Every landing"):* **the delta test is dropped — the box reboots after
  every successful switch, press-landed or hand-merged**, tryboot-guarded, once per
  toplevel (a reverted box never retries by itself), so round 2 expects a reboot after
  every landing by construction. What was weighed and why it lost: neither an initrd nor
  a kernel-modules move touches the running box (kmod reads the booted tree, the initrd
  is read only at boot), and on the vendor Pi 5s the kernel had not moved in 108
  generations while stage-1 moved 7 times — so a delta trigger either never fires
  (kernel-only) or fires on debt that is not a hazard (the triad); "always" makes every
  landing exercise the fallback net and needs no press-vs-hand test on the box. Cost
  accepted: a forgepi landing darkens the forge ~4 min ([[pi-reboot-collateral]] sized
  the `services/forge` leash to it); a buildpi one no longer empties the manifest — it
  is served from `/var/lib/pibuilder/www` since buildpi `4ea6a855` (2026-08-27), and a
  reboot costs the lane only the ~45 s the box is down. Measurements:
  [[pi-reboot-round]]'s Briefing.
  *Built, box side, 2026-08-27/28 ([[pi-self-reboot-on-kernel]]):* all four Pis run
  `tryboot-self-reboot` after every switch and on every no-op tick (watchpi `51377e1`;
  wallpi `8d75847`, buildpi `a6ea955`, forgepi `1b68ed6` — the Pi 5 tryboot files stay
  byte-identical), the marker `/var/lib/tryboot/tried` on the wire as `tried_systems`
  beside `self_reboot: true`. Every Pi self-update waits out a dark forge for 6 min
  (forgepi's reboot darkens it 4:03; measured absorbed on the first one, 2026-08-28),
  and buildpi's reboot waits while its own `pibuilder` is building for the other boxes.
  *Built, round side, 2026-08-27 ([[press-pi-round-reboot-stages]]):* round 2 derives
  `rebooting → booted → committed` and the red `reverted` from `pihealth` on every
  read, inside a per-box window (`PI_BOX_WINDOW_S`, 20 min); a landed box that never
  reboots is green by name until the box publishes `self_reboot: true`, and
  `tried_systems` (the one-try marker) makes `reverted` provable without the round
  having seen the landing — both fields relayed by hoststats, emitted by the boxes
  from [[pi-self-reboot-on-kernel]] on.
- **Not bought, said plainly:** a hand merge of a Pi repo still lands through the
  unbounded lane — the round bounds presses only. And `RESUME_GATUS_MAX_S` keeps its
  60 min until the first split run measures the drain it no longer has to budget for.

## Amendment (2026-08-25): a failed Pi boot falls back by itself — firmware tryboot ([[pi-tryboot-fallback]])

The split amendment above left one thing deliberately unbuilt: the Pis boot
firmware-direct with no menu, so a bad generation was a house call, and that alone
blocked unattended Pi reboots ([[pi-reboot-round]]). The measured state made it worse
than "no menu": the stock installer made the NEWEST generation the firmware default at
every switch, so wallpi's nightly power-on booted a kernel+initrd nobody had tried
(gen 29 as default, the box booted on the Aug-20 gen); `panic=0` and stage-1's `fail()`
on `read -n 1` meant a panic or an initrd failure hung forever; and the "rescue SD in
the slot" the README promised was not there (`lsblk`: NVMe only).

**The mechanism is the firmware's own, and it is documented verbatim** (Raspberry Pi
docs, `bootflow-eeprom.adoc`): a one-shot `tryboot` flag, set by the reboot argument
(`reboot "0 tryboot"`; the vendor kernel's `rpi_firmware_notify_reboot` passes it), is
"cleared before starting the firmware, [so] a crash or reset will cause the original
`config.txt` file to be loaded"; while set, `tryboot.txt` is loaded instead of
`config.txt`; the OS reads it at `/proc/device-tree/chosen/bootloader/tryboot`. Ladder
rung 3 — nothing to invent, only to wire.

Decisions (wallpi repo, `modules/tryboot.nix`, drilled there 2026-08-25 — D1 commit,
D2 panic → reset → committed, D3 unhealthy → 10-min revert → committed; buildpi and
forgepi carry a byte-identical copy, the per-box job unit set beside the unit via
`tryboot.healthUnits`):

- **`nixos/default/` means the committed generation** — the last one that booted and
  passed health. `config.txt` stays nix-generated and untouched. The installer wrapper
  hands the stock nixos-raspberrypi builder `-c /run/booted-system` through its
  documented `firmwarePopulateCmd` hook (no fork), so `default` is regenerated from the
  *booted* system and everything else — numbered dirs, pruning, firmware blobs — is
  upstream's; a new toplevel gets `tryboot.txt` = config.txt with
  `os_prefix=nixos/<N>-default/`, no extra copy. A gcroot on the committed system
  closes the window in which a Persistent `estate-gc` could collect it.
- **Health is `boot-complete.target`** — systemd's own "boot succeeded" vocabulary,
  the same one the x86 hosts' [[boot-counting]] will use: sshd, `netbird-mesh`,
  greetd active and wt0 addressed within 5 min. `tryboot-commit` requires it;
  `tryboot-revert` fires 10 min after boot and answers an uncommitted tryboot boot
  with a *plain* reboot. `boot.panic_on_fail panic=10` and the 15 s BCM2835 watchdog
  turn the deaths that never reach userspace into resets.
- **A plain reboot or a power cycle boots the committed generation, never an untried
  one.** `reboot-tryboot` is the one spelling — for hands now, for the reboot round
  next — that boots what was switched to, exactly once.
- **Two Pi classes, said plainly.** The three Pi 5s boot firmware-direct on the vendor
  kernel and take this module. watchpi boots through U-Boot on a *mainline* kernel,
  which has no reboot-flag notifier (and the Pi 3 firmware exposes no tryboot/count at
  all — `/proc/device-tree/chosen/bootloader/` is empty, measured 2026-08-26), so the
  one-shot property is rebuilt in the loader — the watchpi paragraph below.
- **watchpi (2026-08-26, [[watchpi-bootcount]]): the same shape over U-Boot.** The loader
  on FIRMWARE is the watchpi repo's own build of the pin's `ubootRaspberryPi3_64bit`
  (buildpi's native build reproduces Hydra's bit-for-bit, measured) plus two Kconfig
  lines: `CMD_SYSBOOT` and `BOOTCOMMAND="if fatsize mmc 0:1 tryboot; then fatrm mmc 0:1
  tryboot; sysboot mmc 0:3 ext2 ${pxefile_addr_r} /extlinux/trial.conf; fi; bootflow
  scan"` — the flag is a *file* the loader deletes before the trial boots (no U-Boot
  env: a missing or corrupt `uboot.env` is still this compiled default), and the trial
  goes through the stock extlinux parser. `extlinux.conf`'s DEFAULT is the committed
  generation (the stock builder handed `-c /run/booted-system` through `populateCmd`),
  `trial.conf` carries only the new generation's entry with `tryboot=1` appended (so
  `/proc/cmdline` is the loader's own word, and a trial that fails to load falls
  through `sysboot` into `bootflow scan` — pxe_utils would otherwise try the file's
  other labels), `uboot-sync` keeps the binary on the card equal to the closure's
  (`.prev` kept). Health adds gatus and pihealth-server. Proven in QEMU raspi3b before
  it touched the card (flag consumed, trial booted once with `tryboot=1`, second boot
  skipped it), then drilled on the box. One refinement the Pi 5 module lacked until
  2026-08-27: a switch DURING an uncommitted trial boot keeps DEFAULT on the committed
  generation instead of promoting the booted one — ported to all three Pi 5s the same
  day, harness-gated ([[tryboot-switch-promotes-untried]]). Not bought: a hang
  inside U-Boot itself (no loader watchdog in this build) — SD card in a reader,
  `config.txt` → `u-boot-rpi3.bin.prev`.
- **Not bought:** a kernel that hangs before PID 1 (the firmware has no boot watchdog)
  and an image the firmware cannot load (that falls through `BOOT_ORDER`, and on
  wallpi nothing is behind the NVMe). Those stay house calls; every other failure
  class measured in the task's drills is not.

## Amendment (2026-08-28): the vendor kernel input moves by press ([[pi-vendor-input-on-press]])

The three Pi 5s' kernel comes from `nvmd/nixos-raspberrypi`, held out of the press since
the lane's cutover because a vendor move changes the kernel and nothing rebooted. With every
landing booting its trial itself (the 2026-08-27 amendment above) that reason is gone, and
the input joins `update_inputs` for wallpi, forgepi and buildpi (`hosts/msa2/update-press.nix`).
Two facts decided the shape, both measured 2026-08-28:

- **The input tracks the vendor's `main`** (Daniel's call; supersedes ADR-0062's branch
  choice). nvmd's `nixos-26.05` is a one-day cut — `16e7150a`, 2026-07-07, no commit since,
  no release branch kept — and our lock was its tip; `main` moved to nixpkgs 26.05 the same
  day and is the line their README says to follow. wallpi took the move first: the kernel
  rehashed (`6i7szy9q…` → `x7p2m64a…`, same 6.18.34 — the vendor's overlay changed), the
  vendor cachix served it at the *estate's* nixpkgs rev, buildpi built the system in 1:46,
  the box committed the trial in 37 s. forgepi and buildpi were re-pointed with the rev
  HELD so the first press-driven move is the goal's proof.
- **A release-branch guard rides the resolve.** ADR-0074's rule stands: the alignment is
  branch-local, and at a release change (26.05 → 26.11, which `main` will take when nvmd
  does) every vendor path rehashes — buildpi would build the Rust chain and the kernel
  itself, hours-class, and nothing would say why. `vendor_release_mismatch` compares the
  vendor's own nixpkgs ref in the sibling's freshly updated lock with the estate's; a
  mismatch, or a ref it cannot read, HOLDS that sibling by name (`held`, no MR, the reason in
  the press state and ntfy) — [[pi-vendor-trust]]'s alignment hold in its cheapest form.
  Self-tested at build (the guard's every branch), proven once against the real locks and a
  synthetic 26.11 vendor lock before landing. The estate's own release move therefore goes
  first, or waits for nvmd — never a Pi ahead of the vendor.
- **Not bought, said plainly:** the kernel *version* moves only when nvmd bumps
  `linux-sources.nix` on `main`; a press moves whatever `main` carries. sops-nix bumps
  stay deliberate manual MRs *(superseded 2026-09-02: every input of every Pi repo moves
  by press, sops-nix included — the lists became `[ ]`, the vendor guard is by name and
  unaffected; [[pi-repos-resolve-all-inputs]])*. watchpi (mainline) has no vendor input
  and is untouched.

## Amendment (2026-10-23): every merge pokes the builder, no poke is swallowed, and the box is poked when it is served ([[pi-repos-builder-poke]], [[pi-lane-poke-absorbed]], [[pi-lane-poke-before-served]])

Decision 2 calls `manamesh-builders` "the same topic the Pi repos' merges already poke" and
says "No per-repo webhook changes". The premise held for wallpi's repo and forgepi's alone:
watchpi's and buildpi's never had the hook and probepi's joined the lane without one, so their
merges waited for the fallback tick or a hand poke (measured 2026-10-23: probepi !10 merged at
10:32:49Z and was built on the 10:43:37Z tick). Daniel read the line as a premise, not a ban
(*"agree"*): the hooks are declared — the forge's in forgepi's `modules/forge-users.nix`, one list
of its Pi repos, forgepi's own in `hosts/msa2/gitlab-users.nix` — and a repo that joins the lane is
one more name in that list.

Two holes in the same trigger closed with it:

- **No poke joins a run already going.** buildpi's listener and msa2's fetch listener each
  `systemctl start`ed a oneshot, and a start while it runs joins it — while the run had read its
  input once, at its start. Measured in buildpi's journal: 11 of 94 pokes since 2026-09-23 joined
  a running pass, and in every press's Pi round but one forgepi's was among them (twice costing 15
  min after a 3-hour pass). Each listener now drops a flag that a systemd path unit
  (`PathExists=`) acts on; the run takes the flag before it reads anything, and systemd looks
  again whenever the run ends, so a poke that lands mid-run gets a run of its own. The summon
  mold (`hosts/msa2/nixcache-poke.nix`) was weighed and not copied: it queues behind a run
  already going, and still swallows a poke that lands while its own summoned run is in flight.
- **The box's poke comes from the pass that flips `served`.** msa2's fetch poked `wallpi-deploy`
  and `forgepi-deploy` the moment its copy finished; the box read `served=false` and deferred a
  whole tick (receipts 2026-08-25, 10-08, 10-18). buildpi, which writes `served`, now pokes a
  box's topic in the pass that first says it, after the manifest is written; msa2's fetch only
  re-pokes the builder. Nothing polls (Daniel). probepi and watchpi cannot reach ntfy and buildpi
  keeps its tick, so those three land on their own quarter-hour ticks (Daniel: *"ok"*).

## Amendment (2026-11-13): the Pi 3's systems are built on msa2 ([[pi-consolidation]] #6, [[probepi-without-buildpi]], [[pi3-without-buildpi]])

buildpi retires with the Pi consolidation ([[buildpi-retired]]), and probepi — the Pi 3 that routes
to the printers — is the one box of this lane left beside buildpi itself. The lane's rule stands:
an aarch64 box never builds its own update, it downloads a finished system. What changes is who
finishes it.

Asked to choose, Daniel first asked for research — *"i find it hard to believe that there is no way
to make a pi "glue" itself together, provided all packages can be downloaded"* — then chose, on
2026-11-13: *"Lets go with A. The pi should have a minimal set of packages anyways (ssh, netbird
etc.)"*. A is the decision below; the others, measured or read that day:

- **The Pi evaluates and builds itself** — not for a router. Evaluating probepi's config takes at
  least about 600 MB of resident memory (632 MB measured on NixMain; with the evaluator's heap
  capped at 350 MB it ran out), on a board with 905 MiB and its own services running, and
  watchpi's on-box install thrashed swap for seven hours before it panicked (watchpi
  `docs/runbook.md`, "the one rule").
- **msa2 evaluates, the Pi builds its own glue natively** — feasible: a store trusting
  cache.nixos.org's key alone took a derivation's whole `.drv` closure from harmonia, accepted by
  content address (884 paths, `ca` on each). It would need no emulation and no trust in msa2's key;
  unmeasured is what about 350 native builds and two compiles cost a Pi 3 at every nixpkgs move.
  The way out if emulation stops being enough, beside Raspberry Pi OS — not decided (below).
- **Raspberry Pi OS** — probepi's jobs rewritten outside the repo's NixOS. Daniel's lean if NixOS
  becomes a hassle: *"Should nixos be too much of a hassle on the pi (harmonia, builds failing
  etc.). The simplest possible setup may really just be raspios"*.

### Decision

1. **msa2 builds probepi's systems, in the existing cache builder** (Daniel: *"in the existing cache
   builder"*): a `probepi` target in `hosts/msa2/nixcache.nix`, built locally under binfmt — no
   dispatch, no vendor cache — summoned by architecture/probepi's push-to-main hook on
   `manamesh-builders`, which already summoned that builder. Its read credential is a deploy token
   of its own on the repo.
2. **The builder publishes what it built in this lane's manifest**, buildpi's `pibuilder/v1` shape,
   served read-only on msa2's wt0:8732 (`nixcache-manifest`), so probepi's self-update changed one
   URL. probepi and Gatus's identity may read it through `srv_acc_pibuilder_tcp` (Daniel, on the new
   door: *"ok"*); the firewall opens the port on wt0 alone.
3. **Emulation holds for this box where this ADR rejected it for the Pi 5s.** The rejection above
   ("Two-stage build") and `nixcache.nix`'s ⚠ on aarch64 toplevels are the Pi 5s': their vendor
   kernel and 16K-page overlay re-derived whole toolchains, test suites and all — on 2026-08-18
   wallpi's emulated build reached `nix-functional-tests` before zram-generator's Rust tests died
   under qemu. probepi is mainline: everything with a test suite comes from cache.nixos.org, and msa2
   builds glue plus two compiles that run none — U-Boot's tryboot fallback and sops-nix's
   `sops-install-secrets` (a dry run against cache.nixos.org alone at probepi `78b276b`: 350
   derivations, those two the only compiles). Measured 2026-11-08 on the same nixpkgs: a Pi 3
   system of probepi's shape built from an empty store in 6 min 46 s, all 752 paths bit-identical
   to buildpi's native build ([[pi3-without-buildpi]]).
4. **No new trust.** probepi keeps trusting `nixcache.manamesh.org-1`, msa2's key, as it has since
   this ADR. ADR-0102 declined *"msa2 building each box's whole system, and the boxes trusting its
   signature"* for the x86 boxes, which build their own glue, and left the routers' footing open:
   a Pi 3 cannot build its own glue from its own evaluation, so this is the routers' answer.
   Decision 6's narrowing of ADR-0060 — updates depend on msa2 + buildpi — becomes msa2 alone for
   probepi; the cache builder's header names it as the one target that is a dependency.

### Consequences

- **A build that fails under emulation fails by name**: `state/probepi.failed`, which
  `services_nixcache-build` pushes red, with the reason in the manifest's `last_error`; probepi
  keeps the system it runs. A failed write of the manifest leaves the one before it and a marker of
  its own, red the same way.
- **What has no signal: a commit no summon reached.** The builder is summoned, never polled
  (ADR-0060's revision of 2026-08-18), and a poke that lands while a summoned run is in flight joins
  it ([[poke-listeners-join-running]], the hole the 2026-10-23 amendment closed for buildpi's lane
  and not for this one). Such a commit waits for the next summon — a press, a merge to another repo
  on the same topic, a poke by hand, Friday's clock — and probepi defers meanwhile, in its journal.
- **buildpi builds only itself** from this change until it retires; its token on probepi's repo is
  revoked once it has stopped building probepi. The press's round 2 is untouched here and goes with
  [[pi-round-retired]]; who moves probepi's inputs once it is gone is that session's question.
- **The fall-back on probepi's own card**, the one branch of its path no record shows fired on its
  layout, is fired once in a session of its own (Daniel: *"yes ok"*).

## Amendment (2026-11-13): buildpi retires — the lane is msa2's cache builder alone ([[pi-consolidation]] #8, [[buildpi-retired]])

No Pi 5 is left — forgepi and wallpi retired with their vendor kernels ([[pi-consolidation]] #20,
#3) — and probepi, the one box of this lane, takes its systems from msa2 since the amendment above.
buildpi built only itself, so it retires, its way back closed (Daniel: *"ok"*), and what existed
only for it and the Pi 5s leaves msa2:

- **ADR-0077's dispatch lane** — `nixremote` over ssh-ng, its key (`secrets/hosts/msa2-builder.yaml`),
  buildpi's host-key pin, the `dispatch` flag — and the Pi vendor cache msa2 passed the Pi 5 targets.
- **`pibuilder-fetch`**, which pulled buildpi's finished systems onto msa2, with the press's counter
  of it, since msa2's build asserts that each counter's unit exists (Daniel: *"as recommended"*).
  Every other press line that names buildpi or round 2 stays until [[pi-round-retired]].
- **buildpi's Gatus rows and the wall's pi builder card** (Daniel: *"yes delete it"*). A failed build
  of probepi pages through `services_nixcache-build`, a manifest that no longer names its system as
  served through `services_nixcache-manifest`.

**The names stay** (the agent's call): the manifest keeps the `pibuilder/v1` schema on port 8732,
read through `srv_acc_pibuilder_tcp`. probepi's self-update and Gatus's row read them, and renaming
them would write NetBird objects on probepi's only update path for no change in behaviour.

**Consequence: the estate has no native aarch64 builder.** An aarch64 system is built under msa2's
emulation or not at all: a vendor-kernel board such as a Pi 5 has no lane, and a probepi build that
outgrows emulation takes one of the ways the amendment above names — the Pi building its own glue
from msa2's evaluation, or Raspberry Pi OS, Daniel's lean — chosen when it happens.

## Amendment (2026-11-13): the press stops landing Pis — round 2 is deleted ([[pi-consolidation]] #11, [[pi-round-retired]])

The round split of 2026-08-25 (the amendment above) held the Pi repos' merges back so that the forge
and Gatus, both on Pis then, were never updated while they certified. Neither is on a Pi now — the
forge runs on forgebee, Gatus in a pod on wallbee — and four of the five Pi repos the press moved
belong to retired boxes. The round has nothing left to hold, so it leaves the press with everything
that existed only for it (Daniel's order for the arc, step 2: *"Remove the pis from the press"*):

- `manamesh-update-pi-round.service` and the press's `--pi-round` mode, which the script now refuses
  by name, since an argument it did not know would otherwise start a whole press; the `pi_round`
  record, the hub's Pi-round lanes and hoststats' relay of it; `estate-sync`'s "Pi round running".
- The five Pi siblings — wallpi, forgepi, watchpi, buildpi and probepi — with their `update-press`
  tokens, revoked (Daniel: *"ok as recommended"*); the vendor release-branch guard, whose only
  subjects were the Pi 5s' vendor input; the drills `pi-merge-reject` and `vendor-hold`.
- The ladder's two Pi stations, `5.1-wallpi` and `5.5-forgepi`. The other stations keep their ids.
- forgepi's last line, the read of the forge's GitLab version from forgepi's repo (Daniel: *"ok"*).
  The press reads no forge pin now, so the GitLab hop holds by name, msa2's half with the forge's,
  until the rebuilt press reads it where forgebee keeps it ([[forgebee-in-the-press]]).

**What it leaves:** the press lands manamesh and nixci in ADR-0101's order, and no press runs until
it is rebuilt (ADR-0102). probepi, this lane's one box, takes no input moves meanwhile; its landing
path — msa2's cache builder, the manifest on msa2:8732, its self-update and its tryboot — is
untouched. Who moves its inputs was this session's question, which ADR-0102 left here; Daniel's
answer is ADR-0102's amendment of the same day.

## Amendment (2026-11-28): probepi's self-update is estate-lib's, and a press's landing is staged ([[pi-consolidation]] #28, [[probepi-in-the-press]])

probepi still never evaluates or builds: msa2's cache builder builds its system for each commit and
the manifest on msa2:8732 names it. What takes it changed, on Daniel's call (*"D1 A"*): estate-lib's
self-update with its `prebuilt` option, so probepi clones its repo — 82 KiB packed — where it read
main's tip alone, and writes the stage and the receipts the press's lane reads. A landing that
carries the press's stage marker is staged and the press's part 3 boots it (ADR-0102's amendment of
this day); any other is switched to and booted once, as since [[pi-self-reboot-on-kernel]].
