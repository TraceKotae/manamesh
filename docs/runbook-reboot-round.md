# Runbook: the reboot round (activating ADR-0021-staged generations)

> From 2026-08-18 to its last run on 2026-11-09 ([[update-one-press]] MR 2) a **press
> landing** ran this round itself: stage-only marker → backups → reboot waves nas → kopia →
> msa2 (`update-press.py` points 5.x). The old press's units are gone since 2026-11-15, and
> part 3 of the rebuilt press runs the round again for all six boxes since 2026-11-25
> (`hosts/msa2/press/README.md`, «A run of part 3»; ADR-0102), from the wall since its first
> real run on 2026-11-27 ([[press-backup-and-reboot]]). Whenever it cannot run, this runbook is
> the hand's way
> a staged generation is activated. What each of the six boxes booted, staged and runs is
> one command on msa2, `manamesh-press boxes` (`hosts/msa2/press/README.md`, «What every
> box says»): a box that says `staged … a reboot takes it live` waits for this round, and
> one that says `switched live to … since` waits for nothing.

A **t2 kernel-triad bump** (flake.lock: kernel / initrd / kernel-modules) does not live-switch:
the deploy loop stages it with `nixos-rebuild boot` and waits for an **orchestrated reboot**
(ADR-0021 Increment 1 — no auto-reboot; a human runs the round). t0/t1 updates structurally
cannot stage a reboot, so a round is rare and, by Daniel's simplification, **estate-wide**:
when one host has the debt the others typically share the same lock bump — stop everything,
reboot everything, verify everything once.

A landing **the switch refuses** stages the same way, on the host it changes and no other: one
that would restart dhcpcd or udevd, or flip dbus (`system.switch.inhibitors`, the header of
`modules/deploy-pull.nix`; [[landing-restarts-dhcpcd-live]]). The journal names what moved, in
the lines above `reboot-required change STAGED`. Either a reboot pays that debt, or a later sha
that takes the change back: it passes the check against the system still running, switches live
and clears the debt with no reboot. While a host is staged, `merge-watch.sh` holds everyone's merges;
`--anyway` is for that later sha. `nixos-rebuild switch` by hand meets the same refusal, and
`NIXOS_NO_CHECK=1` forces it, which is the restart the refusal was there to stop.

## Signals (Increment A, 2026-07-22)

- **Gatus `reboot` group** (`reboot_msa2` / `reboot_nas` / `reboot_kopia`): pushed only while a
  reboot is staged — green while the debt is **<24h** old, **red + email/ntfy once overdue**
  (error text carries the age in hours), one resolving green when the round completes. No
  heartbeat: stale green between rounds is normal. `deploy_<host>` stays green throughout
  (staged IS healthy — deliberate). `reboot_nixci` follows the same rules from another pusher: no
  round touches nixci, which boots its own kernel (nixci's README, *Its kernel*, has its words).
- On-host: `journalctl -u manamesh-deploy-apply` shows `reboot-required change STAGED`;
  state files `/var/lib/manamesh/state/{staged,staged_top,staged_since}` (`staged_since` =
  epoch when the debt began; survives restages).

## The round (~15 min, one sitting)

Do it **outside 03:00–06:00 UTC** — the deploy loop's quiet hours, where the post-reboot
finalize and the resolving Gatus push would wait for the 06:00 tick. That window already
contains the 03:05–03:55 backup window, so avoiding it covers both.

> Corrected 2026-08-09 (it read `00:00–06:00`, and a round was run at 01:50 UTC against the
> real cadence). ADR-0056 amendment #8 widened the loop's night window to **00:00–02:55** in
> lockstep with the train's merge window, so the small hours before 03:00 are a fine time to
> run a round. The live timer is the authority here, and since the poke became the fast path
> it ticks every 30 min: `OnCalendar=*-*-* 00..02,06..23:00/30:00 UTC` (read on msa2
> 2026-10-28). Each host pokes its own pull about two minutes after its boot
> (`modules/deploy-poke.nix`), so it finalizes then — on 2026-10-28, before that poke, it took
> 18 to 24 minutes ([[deploy-staged-reconcile-at-boot]]).

> **Since 2026-09-05 a stop pass force-kills nothing** ([[msa2-shutdown-no-dataloss]]).
> Until then every pass SIGKILLed 4–7 containers at compose's undeclared 10 s default —
> measured on eight consecutive passes, and on three nightly backups. The pod units now
> carry a stop leash (120 s floor, `modules/service-pod.nix`), the containers that cannot
> stop on a signal are declared at their seats, and nginx asks for fast shutdown instead of
> draining. Verified on the live estate the same evening: 25 units stopped, **0
> force-kills, 0 failed units, 11.6 s wall** — *faster* than the 14.6 s it used to take, on
> a day gitlab stopped in 7.66 s. ⚠ Budget for more: gitlab alone measured 7.6–36.1 s
> across four stops that day with no verified cause for the spread, so a pass can take
> ~40 s. `hosts_msa2` reds `container-force-killed` if docker ever has to force one again.

1. **Stop all services on msa2** — frees nas's NFS hard mount (nas's shutdown otherwise
   hangs while msa2 holds it — the lesson the estate's shutdown order is built on):

   ```
   ssh root@msa2 'systemctl start --wait manamesh-stop-pods.service'
   ```

   One unit, both dialects, keeping the wall and the pager up for the whole outage —
   `modules/stop-pods.nix` ([[msa2-stop-pods-unit]]). Prefer it over the glob: the list
   is baked at eval so it cannot miss a service a glob's pattern does not reach, it names
   any unit that would not stop instead of returning one exit code, and it publishes
   progress at `/run/manamesh-stop-pods.json` while it runs. The receipt is in
   `journalctl -u manamesh-stop-pods -b`. It only ever stops — bringing services back is
   `systemctl start` on whatever was up, and note that the on-demand game pods and the
   idle Foundry world are *supposed* to stay down (ADR-0045).
   The glob `systemctl stop "manamesh-pod-*" "container@*"` still works and is the
   fallback if the unit is ever broken; it sweeps hub and ntfy in too.

   **This step binds EVERY deliberate nas reboot, not only full rounds**
   (msa2's pods stop before nas reboots; measured 2026-08-23: a nas reboot under
   running pods froze tank-backed I/O for the outage — hard-mount semantics red nothing only
   because the window stayed short).

   ⭐ **Steps 2–4 are one command now** ([[msa2-safe-reboot]], 2026-09-06).
   `manamesh-safe-stop <reboot|poweroff>` (`modules/safe-stop.nix`) is on all three hosts
   and does the whole procedure: the stop unit above, then the wall and the pager, then
   `sync`, then the verb. On nas and kopia the stop list is empty by derivation, so it is
   exactly the `sync; reboot` those steps used to spell — one shape on three boxes rather
   than a real one and a cheap variant that drifts.
   - **Step 1 stays separate on purpose**: msa2's pods must be down before *nas* reboots,
     which is two steps earlier than msa2's own turn. Running the stop twice costs
     nothing — the second pass buckets everything as already down and returns in
     milliseconds.
   - **A dropped ssh session cannot break it.** The command is
     `systemctl start --wait manamesh-safe-<verb>.service`; the unit runs in the system
     manager, so killing the client kills the wait, never the shutdown.
   - ⚠ **It exits NON-ZERO on the happy path**, printing `Job for
     manamesh-safe-<verb>.service canceled.` — the verb the unit enqueues
     (`replace-irreversibly`) cancels the start job the client is waiting on, and by then
     the unit has already run and logged `clean`. Measured on the live reboot 2026-09-06.
     Read the receipt, never the exit code: `journalctl -b -1 -u manamesh-safe-<verb>`
     after the box is back. **A programmatic caller** — the old press at 5.8 from 2026-09-06
     ([[press-stop-pods-batch]]), and since 2026-11-24 the rebuilt press's part 3 on nas and
     kopia, through its lane's `reboot` ([[press-reboots-nas-and-kopia]]), and on msa2 itself
     ([[press-carries-on-after-msa2]]) — starts the unit
     with `--no-block`, as the estate's shutdown does (`off`), and the old press's resume
     tail read the receipt back by BOOT
     ID once the box returns: `journalctl -b <id>` with the id's hyphens stripped — the
     form `/proc/sys/kernel/random/boot_id` prints is refused with `Invalid argument`
     (measured 2026-09-06).
   - **It always reaches its verb**, even when the stop leaves survivors: the verb is the
     unit's `ExecStopPost`, which fires on a non-zero exit and on a `TimeoutStartSec`
     SIGKILL alike (measured 2026-09-05; forced again in `tests/safe-stop.nix`). It names
     survivors, it never refuses. There is deliberately **no dry run** — an off switch on
     this would be an off switch on the estate's shutdown; the drillable half is step 1, which
     takes nothing down.
   - **Measured end to end on 2026-09-06**, the first live run of the command: the stop
     pass 41.2 s (23/23, verdict green, 0 forced — and 41.0 s of it was gitlab alone), then
     `manamesh-safe-stop reboot` **prepared in 2.8 s** (`sync: 0.01s`) and msa2 was dark for
     **48.1 s** by tcp/22 probe, back to `systemctl is-system-running = running` with 0
     failed units, and the whole estate green on Gatus **5m24s** after the command — gitlab's
     start is most of that tail. From a fully running estate the command's own span is
     therefore ~90 s, which is the 76–92 s prepared figure, reached in one command instead
     of five steps. Earlier prepared runs measured **76–92 s dark**, and **36 s** on the
     fastest (2026-08-23). Skipping the stop+sync cost a measured **~8.5-min** dark window on
     2026-08-23: the 30 s shutdown sync TIMED OUT, then ~4.5 min of unjournaled
     per-unmount flushing. ⚠ Budget watchers at ~12 min, and **budget "never comes back"
     as its own outcome, not as a long timeout**: a PCI device wedged in a stuck driver
     probe hangs the reboot inside the kernel's device shutdown, and the SP5100 watchdog
     is stopped one step before that — hard power cycle only (measured 2026-09-05 on the
     GPU; [`hosts/msa2/dgpu.md`](../hosts/msa2/dgpu.md) rule 4).
2. **Reboot kopia** (independent): `ssh root@kopia manamesh-safe-stop reboot` — wait
   for ssh back.
3. **Reboot nas**: `ssh root@nas manamesh-safe-stop reboot` — wait for ssh back and
   `zpool list tank` healthy. Storage must be up **before** msa2 boots.
   The press's part 3 walks steps 1–3 itself since 2026-11-24 — msa2's services stopped and
   the snapshots taken, then nas and kopia, each through the safe stop its lane's `reboot`
   starts and read back on a new boot, its system and its pool ([[press-reboots-nas-and-kopia]];
   `hosts/msa2/press/README.md`, «A run of part 3») — and step 4 too: it reboots msa2 through
   its safe stop, carries itself on after msa2's boot and waits for every Gatus row to turn
   green ([[press-carries-on-after-msa2]]). Since 2026-11-25 a box that does not come back as it
   was to, or an estate that does not turn green, holds the press by name until
   `manamesh-press lift` ([[press-holds-at-a-box]]); a box it sent a reboot that is not back
   keeps msa2's services dark, and a hand starts them once it is. Since that evening it walks
   the boxes in repos of their own after the green too — nixci, wallbee, forgebee, below — and
   opens `main` ([[press-boxes-after-msa2]]).
4. **Reboot msa2**: `ssh root@msa2 manamesh-safe-stop reboot` — pods start on boot with
   `/tank` available. (If msa2 ever boots while nas is down, tank-backed pods strand with
   partial stacks: remedy = `ls /tank` to re-trigger the automount, then restart the
   affected pods.)
5. **Verify** (merged ≠ landed): on each host the pull its boot pokes — a few minutes after
   the boot; `merge-watch.sh` says `STAGED` until then, and a boot in the quiet hours waits
   for the 06:00 tick — logs
   `rebooted into staged <sha> — finalizing` then `switched to <sha> and healthy`;
   `deploy` group 3× green; `reboot_*` shows the resolving green; spot-check services
   from a client peer (never a hairpin curl from msa2 itself).

## Expected collateral, and the measurement traps (2026-08-15)

Both found running a real round (flake.lock → kernel 6.18.43→6.18.44 on all three hosts;
reboots 21:53–21:58 UTC, finalize complete 22:03, ~10 min end to end).

- **`hosts_forgepi` used to red here** whenever a round overlapped a forgepi self-update tick,
  about one round in five: the box took its updates from `gitlab.manamesh.org`, **msa2's**
  GitLab, which a round takes away for ~4 min. forgepi retired on 2026-11-11 and its row left
  with it ([[forgepi-retired]]). forgebee, which holds the forge now, takes its updates from the
  same GitLab; whether a hand round reds `hosts_forgebee` has not been measured. The forge itself
  never goes down in a round — check `deploy_forge-gate-manamesh`, which stays green, before
  believing deploys are paused.
- ⚠ **`hosts_nixci` reds in a hand round, and it had NO retry at all** (found 2026-09-06 on the
  first live `manamesh-safe-stop poweroff`). `nixci-self-update.service` polls
  **`gitlab.manamesh.org` — msa2's GitLab** — every 15 minutes, and its 22:29:30Z tick landed
  14 s into the outage: `Failed to connect to gitlab.manamesh.org:443 after 24 ms`,
  `status=128`, failed in 73 ms. It gave up on the first attempt then, so it reddened on a
  shorter msa2 gap than forgepi's unit, which retried 5 × 30 s. It cleared on
  its own at the next tick (22:44:08Z, 14 min) with no intervention — **do not nudge it**.
  Since 2026-11-04 nixci retries 5 × 30 s, and a press's absence is announced to it by a note on
  its repo ([[forgepi-self-update-round-retry]]); a hand round writes no note, so a tick inside
  its ~4 min still reds.
- ⚠ **`systemctl list-units "manamesh-pod-*" --state=running` reports ZERO on a perfectly
  healthy msa2.** The pod units are oneshot + `RemainAfterExit`, so their healthy state is
  `active (exited)` and the `running` filter matches none of them. Verify pods with
  `docker ps -q | wc -l` (72 containers on 2026-08-15) or by checking for `--state=failed`,
  never by counting `running`. This misreads a fully-up estate as a dead one.
- ⚠ **A Pi comes back from a power cycle believing it is the moment power was cut, and
  `uptime` keeps saying so all session** (found 2026-09-08 after a deliberate overnight
  power-off). The Pi 5s carry no battery-backed RTC, so systemd restores the clock from
  `/var/lib/systemd/timesync/clock` — the last stamp written before the outage — and the
  first NTP sync steps it forward by the whole outage a few seconds later. Measured on that
  boot: buildpi restored `2026-09-07 23:40:19` at `[5.7]` and synced to `06:24:36` at
  `[38.4]`. Because utmp and `btime` are stamped with the stale clock, at 08:19Z all three
  Pis reported `up 8:39` — a boot time 6h44m too early — while `/proc/uptime` said 7290 s
  (real boot 06:23:58Z). msa2, nas and nixci have RTCs and reported truthfully, which is
  what makes the split so convincing and so wrong: it reads as "the Pis stayed up through
  the outage". **Do not date a Pi's boot from `uptime`, `who -b`, or the first ~40 s of its
  journal after a power event** — read `/proc/uptime`, and read that window with
  `journalctl -o short-monotonic`, the only view the step cannot distort. The same step
  used to fail `tryboot-health` outright
  (pi-cold-boot-health-clock); that budget is
  monotonic now, but the reading trap is unchanged. **probepi's lookups wait for that step too**
  (since 2026-12-04): its unbound holds every signature's dates against the clock, so after a cut
  longer than about a day it refuses every name but the mesh's — NetBird's own come through the
  public fallback — until NTP sets the clock, about a minute into the boot. The time servers'
  names are the only ones it looks up without the check, which is what lets NTP do it (ADR-0105's
  amendment of 2026-12-04, [[own-resolver-probepi]]). Measured with its saved time five days back:
  on the mesh 49 s after the power returned, the clock stepped at +63 s — and after it NetBird's
  names stay on Google until resolved next reloads or the box reboots, by design.
- ⚠ **msa2's firmware keeps a Talos boot entry, and msa2 does not start it** (measured 2026-10-12).
  The machine ran Talos before NixOS. The entry, titled *Talos Linux UKI*, sits outside the boot order
  (*Linux Boot Manager*, *UEFI OS*, the built-in shell), and its file is the boot partition's fallback
  loader, which is NixOS's own. Nothing needs it gone; removing it is the firmware's setup. The
  loader's variable `LoaderEntryDefault` also named Talos, until it was cleared on 2026-11-01 (below).
  When that variable is set, the `Default Entry:` line under *Current Boot Loader* prints it, and a
  name with no entry behind it does nothing: read what a box starts next from `bootctl list`'s
  `(default)`.

**Taking the whole estate down** — one run on forgebee powers every box off in the order of
[`control/estate-off/order.json`](../control/estate-off/README.md) and then forgebee itself
(ADR-0026): msa2 first and alone; every other box once msa2 is dark or its deadline has passed;
nas only once msa2 is dark, however long that takes; forgebee once every box has been dark for 15
more minutes. A box is dark after a minute of silence on its mesh port 22.

- **From the wall:** *estate off* at the foot of the rail, then *shut everything down*, then
  thirty seconds that any touch cancels (`app/hub/README.md`, «the estate's off button»). The
  page shows what the wall's box answered. Once forgebee has accepted, the wall's box stops Gatus,
  so the estate going dark pages nobody.
- **By hand,** when the wall or the hub is not there: `ssh daniel@forgebee sudo systemctl start
  estate-off`. That start silences nothing — stop Gatus first, `ssh daniel@wallbee sudo systemctl
  stop manamesh-pod-gatus`, or its pages come.
- **Reading a run:** on forgebee, `journalctl -u estate-off -f` — every box: its shutdown sent,
  what its login said, dark after how many seconds. `sudo systemctl stop estate-off` there stops a
  run; a box already sent its shutdown still goes down.
- **Whether it would work today** is asked every 30 minutes: forgebee logs into every box and
  sends a word that changes nothing, and `hosts_forgebee` is red when a box would not take its
  shutdown — forgebee's `journalctl -u estate-off-check` names the box and what it said.
- **When forgebee itself is down,** the same order by hand, from an admin station:
  `ssh root@msa2 manamesh-safe-stop poweroff`, wait until msa2 is dark; then
  `manamesh-safe-stop poweroff` on nas and kopia as root, and `sudo systemctl poweroff` as
  `daniel@<box>` on nixci, wallbee and probepi, which have no safe stop. Done this way on
  2026-10-12, when the reaper — the Pi that did this until it retired on 2026-11-08 — did not
  reach the mesh ([[reaper-not-on-mesh]]).

**Switch nothing on before forgebee itself is off.** Once every box is dark the run watches
fifteen more minutes and sends its shutdown again to any box that answers — a shutdown hung at its
very end is reset by the box's watchdog after ten minutes and would boot it again — and only then
powers forgebee off. A box started inside those minutes goes down again.

Then power the hosts back on **storage-first — nas and kopia, then msa2** — then the rest in any
order, wallbee last: Gatus starts with that box, and it then finds the estate up instead of
watching it arrive. A Pi that was powered off starts only when its power is cut and returned.
The staged generations activate at boot. Each flake host's receipt is in `journalctl -b -1 -u
manamesh-safe-poweroff` once it is back, and the run's own is forgebee's `journalctl -b -1 -u
estate-off`. forgebee asks every box whether it would take its shutdown fifteen minutes after its
own boot, so a box still off by then holds `hosts_forgebee` red until the next check, half an hour
on. What else turns red by itself after such a start, and heals, and what waits, is under "After a
power cut".

Measured once, at the drill of 2026-11-14 ([[fleet-off-button]]): pressed at the wall, msa2 was
dark two minutes into the run — its prepared stop took 42 s, 29 services in 39 — every other box a
minute after it, and forgebee went 18 minutes after the press. Started again by hand, the seven
answering within four minutes of each other, every Gatus row was green six minutes after msa2's
kernel started but the three host rows named under "After a power cut", and those twenty minutes
after it, at their boxes' next ticks — reds each box's self-update waits out since 2026-12-02.

## A box in a repo of its own: wallbee and forgebee through the press's lane

nixci, wallbee and forgebee are in no round above: each takes its repo's `main` by itself
and switches live. One of them holds a staged system only after a landing whose commit
carries the press's stage marker, `Manamesh-Press: stage-only`, a line of its own in the
message — which the press will write, and a hand did once for wallbee and forgebee on
2026-11-21 ([[press-reads-every-box]]). Such a box is rebooted through the press's lane,
from msa2, with the one key that can say two words there:

    manamesh-press boxes        # on msa2: the box says `staged <commit> as <system>: a reboot takes it live`
    ssh -i /run/secrets/reboot_trigger_key reboottrigger@<address> reboot
    ssh -i /run/secrets/reboot_trigger_key reboottrigger@<address> status

The addresses are in each box's README, and the press's own are in msa2's roster
(`manamesh-press boxes` asks them). On wallbee the word is a plain `systemctl reboot`. On
forgebee it starts `forgebee-press-reboot`, which stops the forge, takes its snapshot and then
reboots the box — or, where a snapshot was not taken, leaves the box up with the forge started
again, so the box never goes down (forgebee's README, «The press's reboot»;
[[forgebee-in-the-press]]).
**After msa2 and its GitLab are back, nixci, then wallbee, then forgebee** (Daniel, 2026-11-20
and 2026-11-21): nixci and forgebee take their updates from msa2's GitLab, Gatus runs on
wallbee and is back to watch the forge go. Before nixci's word, as before forgebee's, no job
runs there — nixci is the forge's runner. The press's part 3 walks this order itself since
2026-11-25, after the estate has turned green, each box read back as below, wallbee after a
beat that lets the wall say it goes dark, and `main` opened at the end
([[press-boxes-after-msa2]]); its 20 minutes from the word are the same for every box, so a
job still running on nixci, or a tick or nightly snapshot on forgebee, can outlast them and
hold it — look at the forge's jobs first.

**A hand landing that must go live at a reboot** — a box's resolver of its own, which its NetBird
agent takes only at its start (ADR-0105's amendment of 2026-12-01) — takes the same road: the
marker goes into the squash message of the merge itself (`glab mr merge <n> --squash
--squash-message "$(cat msg)"`, since the box reads the messages its tick brings), the box's tick
is started by hand or waited for (`sudo systemctl start <box>-self-update`; it says `staged …`),
the lane's `status` names the stage, and the word goes. nixci took its resolver that way on
2026-12-01: staged in 20 s, the word at 16:55:08Z, dark 34 s, and the next tick wrote `applied`
([[own-resolver-box-repos]]). wallbee and forgebee took theirs the same evening with the marker in the
commit itself, the merge request opened and merged unsquashed, main's tip that commit (wallbee !54,
forgebee !46): each staged 15 to 19 s after its merge; wallbee was dark 38 s from its word; forgebee's
unit took its snapshot in 1 min 24 s, the box was dark 39 s, and the forge's page was away 4 min 35 s.

**Walked whole once, on 2026-11-21**, after the press's part 2 had staged all six boxes
([[pi-consolidation]] #16): msa2's services stopped, then kopia, nas and msa2 by their safe
stop, then nixci, wallbee and forgebee through the lane — 18 minutes from the first step to the
forge serving, each box dark 33 to 68 s, and `manamesh-press lift` after it. The press's
README, «Proven on msa2 (2026-11-21): part 2's first real run», has each box's numbers.

- **Read the answer, not the wait.** The box has booted its stage when `boot_id` is
  another and `booted` is the `staged_top` it named before the word. Back on any other
  system is the failure, and is read at the first answer. About two minutes after its
  boot the box's own tick writes the commit into `applied` and empties `staged`.
- **By hand, the marker reaches `main` only in a merge that is not squashed.** Every repo
  here squashes by default, and a squash commit carries the merge request's title alone.
  Turn the merge request's squash off and read it back — `glab api -X PUT
  projects/<id>/merge_requests/<iid> -F squash=false`, with `-F`: `-f squash=false` sends
  a word the forge does not take for a no — merge pinned to the commit, and read `main`'s
  tip back as the commit itself. wallbee's first such landing was squashed, lost its
  marker and switched live nineteen seconds after its merge.
- **Before forgebee's word, the forge is read**: no pipeline running and no merge request
  open in any project there, `tools/estate-sync.sh` saying `OK`, every Gatus row green.
  On 2026-11-21 that read found another landing between its merge and the boxes, and the
  word waited five minutes for it. Keep clear of the half hours as well: wallbee's tick
  fetches from the forge at :00 and :30, and a tick that meets the forge away fails its
  unit.
- **Measured on 2026-11-21**, each box staged sixteen seconds after its merge:

  | | wallbee | forgebee |
  |---|---|---|
  | the word | 11:33:33Z | 11:44:04Z |
  | the lane answers on the new boot, on the staged system | 44 s after it | 65 s after it |
  | what was dark | Gatus, through msa2: 52 s (11:33:34 – 11:34:26) | the forge's page: 3 min 42 s (11:44:08 – 11:47:50), `502` from 11:46:28 with nginx up and puma not |
  | its tick records the commit applied | 11:36:00Z | 11:46:39Z |
  | failed units after | none | none |
  | Gatus | no row red, no alert | `services_forge` failed twice (11:44:27, 11:46:27) and was green at 11:48:27: one short of the three that page. `deploy_forge-gate-manamesh` failed once and paged nothing. No alert sent |

  forgebee's window was 3 min 46 s from the word to the forge serving, where forgepi's was
  4 min 03 s (2026-08-27) — a plain reboot then, before forgebee's own unit. An admin
  station's own path to the forge dropped once more, for 33 seconds, ten minutes after the
  boot, while Gatus and msa2 reached it: the mesh finding its way to a peer that had
  rebooted, and no outage.
- **Measured on 2026-11-25, through forgebee's own unit** ([[forgebee-in-the-press]]), the
  word sent at 18:11:22Z with nothing staged: the forge's pod stopped 3 s after it, GitLab's
  snapshot took 4 min 20 s — at 03:08 the same job takes 56 to 108 s — and the box went
  down at 18:16:06, its kernel 23 s later, GitLab's containers at 18:17:20, Gatus's first
  502 at 18:18:42 and its green at 18:20:43: **the forge dark 9 min 16 s**. Gatus paged
  `services_forge` at its third failure and `hosts_nixci`, whose runner check asks the
  forge, at its second; the forge row alerts at six failures since that day (Daniel), which
  holds any dark window under ten minutes, and `hosts_nixci` still pages. An admin
  station's path came back only at 18:21:10, never seeing the 502 Gatus saw. With a
  snapshot that fails the box does not go down: on a drill the same evening the unit
  stopped the pod, took nothing, refused, and its stop step had the forge serving again
  3 min 16 s after it went dark, the unit failed until a reset, which `hosts_forgebee` pages
  at once.
- **A reboot by a hand at the box does no harm to a stage and takes none live that is
  not there.** wallbee was powered off and on by its button that morning with nothing
  staged, booted the system it had switched to live, and no alert followed.

## After a power cut

When the house loses power, every box goes down at once, with none of the careful stopping above,
and only the Pis start again by themselves when it returns. Both smart plugs come back switched
off, so the network and the three flake hosts stay dark until someone switches them on. And nothing
on the estate reaches anything else until the internet is back as well: after a boot, the mesh can
only form through NetBird's hosted management server (ADR-0002).

1. Press `plug-gear`'s button: the network comes back, and the internet after it.
2. Press `plug-estate`'s button: nas starts by itself.
3. Press msa2's, kopia's and nixci's buttons; the GPU dock follows msa2. Who is on which plug and
   what starts alone is [`control/lan/README.md`](../control/lan/README.md), "The power plugs".

msa2 waits up to 10 minutes from its first use of `/tank` for the mesh to reach nas
(`hosts/msa2/storage.nix`). If the internet is not back by then, the units that need `/tank` are
cancelled — inactive, not failed, so `systemctl --failed` misses them — and each wants a
`systemctl start` once it is; `systemctl list-dependencies --reverse tank.mount` names them.

- **Waits, and stays green:** each box's self-update while its source starts. It catches up its
  missed tick seconds after the box's boot (`Persistent=true`), and since 2026-12-02 a source that
  does not answer in the box's first 15 minutes after its boot is tried every 30 s until it answers —
  msa2's GitLab for nixci and forgebee, the forge for wallbee and probepi. Until then it gave GitLab
  two minutes, less than GitLab takes when it starts at the same time, and `hosts_nixci`,
  `hosts_forgebee` and `hosts_wallbee` were red until each box's next tick
  ([[self-update-gives-up-at-estate-start]]). A source still away when those minutes are up reds the
  box by name, the wait said in its journal; so can a box that started long before its source —
  switched on minutes ahead of msa2, or probepi, which starts by itself when the power returns. Its
  next tick clears it; do not nudge it. nas's `kopia-connect` fails its first run while kopia is
  still off and retries every two minutes by itself; that one never shows red.
- **Misleads, until 2026-11-12:** Gatus's history. watchpi had no battery clock (the Pi trap above),
  so until the internet was back Gatus stamped its results as far in the past as the power was gone,
  and the first failures after the boot read as if they came at the moment of the cut. Gatus runs on
  wallbee since, a box with a clock of its own. Harmless after any unclean
  stop: every Postgres logs `automatic recovery in progress`, NetBird logs `failed to restore
  residual state`, and its sidecars log `Try 'iptables -h'`.
- **Verify:** every Gatus row green, the `deploy` rows included; `systemctl --failed` empty on msa2,
  nas and kopia; `zpool status -x` on nas and kopia; on msa2, `findmnt /tank` and the `/tank` units
  above active; and the Pis without a login, at `https://hub.manamesh.org/api/host` — under `.pis`,
  each box booted on its committed system with nothing pending.

Measured once, on 2026-11-07, after about 23 minutes without power ([[power-cut-recovery]]): the
Pis started at once, the internet was back 5½ minutes after the power, every Gatus row but
`hosts_nixci` was green 4½ minutes after msa2's kernel started — gitlab last, as after a round —
and `hosts_nixci` 8 minutes after that, at nixci's next tick.

## One try at a new kernel

A flake host has no boot counting — 26.11 offers it (`boot.loader.systemd-boot.bootCounting`), off here
until [[boot-counting]] — so a staged generation becomes the default, and a kernel that will not boot
means the console. For a kernel line the box has never run, keep the generation before it as the
default and give the new one a single try (ADR-0097). On the box, once the landing has staged
generation N:

```sh
entry() {  # generation $1's entry, found by what it holds: 26.11 names an entry by a hash of it
  e=$(grep -l "^version Generation $1 " /boot/loader/entries/nixos-*.conf) || return 1
  [ "$(printf '%s\n' "$e" | wc -l)" -eq 1 ] && basename "$e"
}
old=$(entry <N-1>) && new=$(entry <N>) &&
  bootctl set-default "$old" &&                   # what every boot takes
  bootctl set-oneshot "$new"                      # except the next one; nothing is set unless both are found
bootctl status; bootctl list                      # read both back
manamesh-safe-stop reboot
```

- **An entry is found by its `version Generation <N>` line**, which 26.05 wrote too
  (`nixos-generation-<N>.conf` there) and 26.11 writes into `nixos-<sha256 of the entry>.conf`
  (`systemd-boot-builder.py`, `from_entry`); a generation with no entry, or with two, sets nothing.

- **A panic or a failed initrd falls back by itself on msa2**, which has `panic=10` and
  `boot.panic_on_fail` (`hosts/msa2/kernel.nix`). nas and kopia have neither, so they stop there.
- **On msa2 a freeze falls back by itself too, within 10 minutes:** systemd feeds the chipset's
  watchdog from about 4 s after the kernel starts, and a hard lockup panics (`hosts/msa2/kernel.nix`,
  ADR-0097's amendment of 2026-11-05, fired that day). nas and kopia have neither. A hand reboot or
  a drill takes msa2's GitLab away without telling nixci, so `hosts_nixci` reds until its next
  self-update tick finds GitLab back (2026-11-05).
- **A dead network needs a power cycle, and so does a hang on nas or kopia**, but no monitor or
  keyboard: the next boot takes the default. msa2's plug, `plug-estate`, also cuts nas and kopia
  (`control/lan/README.md`).
- **Clear it once the new kernel has proven itself:** `bootctl set-default ""`, then read back that
  `LoaderEntryDefault` is gone. Left set, it holds the box on the old generation through every later
  landing, a press's reboots included.
- `LoaderEntryOneShot` is consumed by the boot that reads it. The variable named Talos survived every
  landing since NixOS went on this box, so `nixos-rebuild` leaves these alone.
- Used once, on msa2 for 7.3 on 2026-11-01: 7.3 booted at the first try, 57 s dark. So the fallback
  itself has never fired on msa2. wallpi's tryboot drill fired the same panic path
  ([[pi-tryboot-fallback]]), and nixci, which takes a one try by machinery at every kernel it installs
  (ADR-0097's amendment), fired this loader's fallback on 2026-11-02: the failed boot panicked 2.5 s in,
  and the box was back on the default 59 s after the reboot ([[nixci-reboot-into-kernel]]).
- **To drill it, take `init=` out of the new generation's entry; do not point it elsewhere.** With no
  `init=`, `initrd-find-nixos-closure` fails, `initrd.target` falls to `emergency.target`, and
  `boot.panic_on_fail` panics there (fired). `[R]` The same unit takes `init=/nonexistent` for a system
  it need not activate and goes on to switch root; `[I]` PID 1 then falls back to the root's
  `/sbin/init`, so that boot would not fail, and the drill would prove nothing (not fired). A switch
  rewrites every entry, so the next landing repairs the broken one, and the drill's panic is in
  `/var/lib/systemd/pstore`, since that boot's journal never flushed.

## Bad-boot caveat (unchanged from ADR-0021)

A staged generation has **no pre-activation check**, and a post-reboot rollback is a no-op —
a kernel that fails to boot is **console recovery** until systemd-boot boot-counting lands
(the Increment 2 prerequisite) — the older generation from the boot menu, or root's console
login (README, *Hosts & deploying*; kopia needs a graphics card slotted in). This is why the round is attended, never scheduled. For a new kernel line, one try (above) narrows that.
