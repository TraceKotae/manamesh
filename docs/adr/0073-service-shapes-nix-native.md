# 73. Service shapes: the estate goes nix-native, and one press updates it

- Status: Accepted — the **shape** is decided here. *Which* service lands in *which* shape
  is decided per service, by the procedure this ADR defines, and is deliberately not
  enumerated (see Migration).
- Date: 2026-08-16
- Deciders: Daniel, across the 2026-08-16 design session
- Amends: [0003](0003-per-service-pod.md) (the pod mold gains two more shapes),
  [0007](0007-container-runtime-compose-systemd.md) (compose stops being the only runtime),
  [0010](0010-image-pinning-renovate.md) (Renovate retires as the proposer),
  [0011](0011-backups-kopia.md) (the nightly backup gains a second caller: every update),
  [0017](0017-custom-image-build-and-gitlab-storage.md) (we stop building images into a
  registry), [0021](0021-reboot-required-updates-orchestration.md) (staging gives way to an
  unconditional reboot), [0031](0031-custom-image-pin-bot.md) (the pin-bot retires),
  [0049](0049-tiered-update-automation.md) and its amendment chain 0056/0059/0061/0065/
  0066/0069/0071 (the tier system loses its subject)
- Anchors: [0013](0013-access-control-model.md) — per-service mesh identity is the
  constraint that shapes all three forms and is preserved by every one of them;
  [0020](0020-gitops-engine-decoupled-deploy-path.md) (the pull loop, and *"no part of the
  loop depends on a box it deploys"*); [0057](0057-dedicated-ci-host-nixci.md) and
  [0060](0060-estate-nix-build-cache.md) (why nixci gates and msa2 builds)
- Amended by: [ADR-0101](0101-one-press-one-order.md) (2026-11-07) — one press, one order: every box stages at the merge, then
  the press reboots them one at a time — nas, kopia, msa2, nixci, the routers, the watch-tower,
  the forge last — and checks each booted what it staged.
- Amended by: [ADR-0102](0102-the-press-in-three-parts.md) (2026-11-11) — the press's routine becomes
  three parts — msa2 downloads and builds, every box stages, then each is backed up and rebooted, all
  six at every press — and the wall chooses how far a press runs. Rules 10 to 12, one nixpkgs
  revision for every repo and the timer's gate on boot counting stand. A design, not yet built.

## Context

The update machinery works and is exhausting. Measured this session, not recalled:

- **The two-phase rebuild/pin cycle is 80% of landings and 69% of wall-clock.** The train's
  own KV: the last 20 landings took 380 minutes, and 16 of them were phase-1 build-input
  bumps or their phase-2 `pin/<svc>` MRs — representing about **ten** actual upstream
  changes. Its cause is structural: every `:build`/`:pin` job is gated
  `$CI_COMMIT_BRANCH == "main"`, so the digest cannot exist until after merge.
- **42 pinned image sites are read by no Renovate manager at all**, and 36 of the 40 real
  ones are behind their tag's current digest. The cause is `enabledManagers`, a day-one
  allowlist that four later edits extended reactively — the GitLab-CI file class was
  created in the very commit that last extended it (2026-06-10, ADR-0025) and never added.
- **That failure is silent by construction.** Renovate is discovery-first: a manager that
  is not enabled emits no error, so "found nothing" and "never looked" are the same
  observation. Every other gap in the train announces itself as an open MR.
- **docker holds 314 GB to run 33 images** (84% reclaimable, six copies of kestra) because
  nothing garbage-collects it.

Against that, the estate **already runs the target model for two classes, and they are the
cheapest things it does**: a flake.lock bump moves hundreds of packages plus the kernel in
~17 minutes including a reboot round, and the t0 digest batch lands in 15.

The reason those two are cheap is the same reason `nix flake update` works on a laptop:
**nixpkgs carries the version and hash of every package, so updating is a pointer move.**
The estate's services are not in nixpkgs, so for each one we do a nixpkgs maintainer's job
by hand. The size of that burden is not a fact — it is the count of things living outside
nixpkgs, and that count is a choice.

## Decision

### Every service has one of three shapes

The discriminator is a single question, asked in this order:

| | shape | test | what it is |
|---|---|---|---|
| **0** | host service | *does it need its own mesh identity?* **No** | a plain NixOS service on the host. No container. |
| **2** | nix-native container | **Yes**, and nixpkgs has it or we build it | `containers.<name>` (systemd-nspawn) whose config is NixOS modules, with `services.netbird.clients.<n>` inside for identity |
| **1** | pinned container | **Yes**, and it is a third-party image with no nix path | today's shape: `compose.yaml`, a digest pin, a netbird sidecar |

**Shape 2 is the target; Shape 1 is the residue; Shape 0 is for what never needed a pod.**
Shape 1 is not deprecated — some software will never have a nix path, and running the
vendor's supported artifact is sometimes the correct engineering answer even when a nix
path exists.

Shape 2 keeps per-service mesh identity, which is why ADR-0013 survives intact:
`privateNetwork = true` gives the container its own netns, `allowedDevices` grants
`/dev/net/tun`, `additionalCapabilities` grants `CAP_NET_ADMIN`. The netbird client module
this needs is already in estate use on the hosts (`modules/netbird-host.nix`), so the
mechanism is moved, not invented. The sidecar stops being a second container and becomes a
second systemd unit inside the first.

### One update mechanism, one unit, two triggers

```
manamesh-update.service      ← the entire routine
manamesh-update.timer        ← fires it
hub button → systemctl start manamesh-update.service
```

Literally the same unit, not one script behind two doors. `$PRESS` retires with the pump it
existed to distinguish. The routine:

```
precondition  kopia reachable                        → else park + page
precondition  estate green                           → else park + page
resolve       ONE nixpkgs rev → every repo, + prefetch the Shape-1 pins
gate          nixci builds each repo's toplevels     → verdict
merge         commits land, deploy refs move
build         msa2 builds + pushes to harmonia       → artifacts
────────── INVARIANT: nothing has been touched up to this line ──────────
snapshot      ntfy first, while everything is still up
stop          all pods except ntfy
backup        msa2 local + nas (SSH) + forgepi (SSH) — start all, WAIT for all
────────── the point of no easy return ──────────
wave 1        wallpi          → verdict
wave 2        forgepi         → verdict
wave 3        nixci           → verdict
wave 4        kopia, nas, msa2 — storage-first on the way back up
soak          pods return
verdict       green → receipt │ red → restore + revert
```

**The invariant above the line is the design's strongest property**: everything expensive
and risky happens only after a successful build of *everything*. A failed resolve, gate or
build costs no downtime, no backup and no restore — the run stops and pings.

There is **no phase two**, because Shape 0 and Shape 2 have no artifact to pin and Shape 1
is not built here. Version *policy* (a held major, a channel constraint) is a pinned package
attribute in Shape 0/2 (`services.foo.package = pkgs.foo_31`) and a pinned tag in Shape 1 —
never a bot's config.

### One nixpkgs revision across every repo

The cycle spans four flakes — `manamesh` (msa2/nas/kopia), `forgepi`, `nixci`, `wallpi`.
nixpkgs is resolved **once** and that same revision is written into every lock. Without
this, wallpi is not a canary: it would prove a different revision from the one the triangle
later takes.

### Waves, and two canaries

`wallpi` → `forgepi` → `nixci` → the triangle. wallpi is aarch64 and its failure costs a
living-room screen; nixci is x86_64 and its failure costs a CI box. So **each architecture
is proven on a host whose failure costs nothing** before the estate takes it.

forgepi is the highest-risk host — it serves the origin the estate deploys from, and
ADR-0070 §7's recovery is manual. It sits at wave 2 **only because a bad boot self-reverts
locally without a network**; that is boot-counting doing its job, not optimism.

`rpi5` is never in the cycle (rule 9). `wallpi`'s placement is deliberate and first.

### All pods down, deliberately

An update is deliberate even on a timer, so pod downtime is not a cost worth designing
around. One all-down window is simpler than per-service staging, and it makes every backup
trivially consistent — in this path the per-service stop/start trap in
`hosts/msa2/backups.nix` is unnecessary, because the caller already owns the stop.

`ntfy` is the one exception: it stays up so the run can still reach a phone. It is **not**
stateless (`/var/lib/ntfy` holds `cache.db` + `user.db`), so it is snapshotted first, before
anything stops; neither database changes during an update window.

### The reboot is unconditional: always `boot`, never `switch`

Every update ends in a reboot, so nothing needs to decide whether a change *requires* one.
ADR-0021's kernel/initrd/kernel-modules triad detection retires with `staged`,
`staged_since`, the 24-hour debt aging and the attended round. A boot path exercised every
run is a boot path that cannot rot, and a bad boot is attributable to that run.

Escape hatch: a manual `nixos-rebuild switch` for a hotfix that cannot wait for a cycle.

⚠ **Boot-counting gates the TIMER, not the button.** A press is attended — a human is there,
which is exactly ADR-0021's stated reason Increment 1 is tolerable. A timer is not, and an
unattended bad kernel on nas takes estate storage down. Verified 2026-08-16 against the
pinned nixpkgs: `boot-complete.target` and `systemd-bless-boot.service` ship in NixOS's unit
set, but there is no `bootCounting` option and `systemd-boot-builder.py` emits no `+tries`
entries — so this is a bootloader-builder change.

### Rollback is a three-layer state vector

| layer | atom | restore |
|---|---|---|
| system | NixOS generation | `nixos-rebuild --rollback` / boot entry |
| config | `deploy` sha | revert commit → fast-forward (`deploy` is FF-only) |
| data | **kopia's restore pair** | restore the same run's msa2 + nas + forgepi sources together |

**kopia is the only backup mechanism.** A local copy does not survive the drive failing, and
`hosts/msa2/backups.nix` already provides exactly the property a rollback needs: *"a
multi-source service captures BOTH its sources in the one pod-stopped window (restore
pair)"* — the database on msa2's NVMe and the blobs on nas's ZFS, consistent with each
other. Measured cost: nextcloud's incremental ~9–15 min (tree-walk, not upload), every other
service seconds.

⚠ **A restore is a mesh re-enrollment event.** `nb-state` is deliberately not backed up —
every sidecar re-enrolls from its sops setup key — so a restore changes peer mesh IPs, which
are written literally into Gatus endpoints and implicitly into `netbird/` policy.

### The verdict

**Per wave: host-level health** — booted, converged, no failed units. Service probes cannot
be the test, because services are deliberately down. **Final: Gatus fully green** once pods
return.

Gatus's existing `maintenance: start 03:00, duration 4h` already covers a timer-driven run,
so stopping every pod pages nobody. A **button press outside that window must mute Gatus for
the run or accept the flood** — this is a decision, not a discovery.

### Twelve rules that bind every shape

1. **Peer identity is persistent** across restarts and shape changes, or an IP change is a
   planned, enumerated part of the migration.
2. **Secrets: the host decrypts, the container mounts.** sops-nix cannot run inside a
   container; rendered files are bind-mounted read-only, at a path that is not the host's.
3. **TLS: the cert is issued on the host and bind-mounted in**, and renewal needs a reload
   path into the container.
4. **Shapes coexist indefinitely.** Anything that enumerates pods — the reboot waves, the
   reaper, `deploy-pull`, every runbook — speaks both `manamesh-pod-*` and `container@*`.
5. **docker retention ≥ 90 days, and ≥ the nix generation retention.** Shape 1 rollback
   works because docker still holds the previous image; a prune on "reclaimable" logic
   deletes exactly what you would roll back to. *Amended by
   [0079](0079-estate-garbage-collection.md) (2026-08-22): the mechanism exists —
   estate-gc derives the docker keep-set from the retained generations themselves,
   so the two retentions cannot drift apart.*
6. **`app/<svc>/` stays the unit of a service** in all three shapes.
7. **Version-holding is a pinned attribute, not a bot rule.**
8. **The Gatus key and URL survive a migration** — or the probe change ships in the same PR.
9. **Which hosts are in the cycle**: msa2, nas, kopia, forgepi, nixci, wallpi. `rpi5` runs
   Raspberry Pi OS and keeps its own shape, permanently outside.
10. **nixci gates, msa2 builds — different boxes on purpose.** Same computation, opposite
    products (a verdict on a candidate vs artifacts for the fleet). Merging them would make
    the cache a gate (ADR-0060 invariant 2) and let a box gate its own config (ADR-0020).
11. **Nothing is touched before a successful build of everything.**
12. **No kopia, no update.** The backup is a precondition, not a step that may fail.

## Consequences

**Retires:** BuildKit and every `Dockerfile` for a migrated service · the registry's
self-built half (ADR-0017) · the pin-bot (ADR-0031) · Renovate and `renovate.json`
(ADR-0010's proposer half) · the tier system and its absolute-veto machinery (ADR-0049's
chain) · the two-phase cycle, structurally rather than by policy · ADR-0021's staging, triad
detection and debt aging · `$PRESS` · most of `update-train.yaml`.

**Survives untouched:** per-service mesh identity and default-deny (ADR-0013) · the pull
loop, health gate and auto-rollback (ADR-0008/0020) · FF-only `deploy` · Gatus and the probe
bars · the GitLab upgrade-ticket gate · the netbird canary (ADR-0072) · kopia (ADR-0011),
which gains a second caller.

**Costs, accepted knowingly:**

- **Shape 2 replaces the vendor's packaging with nixpkgs'.** For gitlab and nextcloud that
  means different bugs, different upgrade semantics and no vendor support story. Staying on
  Shape 1 for those is a legitimate outcome, not a failure to migrate.
- **`minimumReleaseAge` has no successor.** Renovate's 3-day soak against yanked releases
  goes away; cheap whole-estate rollback is what replaces it.
- **Blast radius per press goes up, deliberately.** One run moves the OS, the kernel, every
  service and every remaining pin. Maximum atomicity buys exactly one undo.
- **Every service is down for the whole run** — deliberate, and the reason the backup is
  consistent for free.
- **The estate is alerting-degraded during the run** beyond ntfy and Gatus's email path.
- **`nix flake check` becomes the real test.** Under Shape 2 it builds the services too,
  which is the closest thing the estate gets to Hydra's `tested` job. Pulled Shape-1 images
  stay out of `checks.*`: there is nothing to prove about a download.
- **Two prerequisites gate the unattended timer, not the button**: [[boot-counting]], which
  spans every host's own repo, and [[forgepi-self-update-round-retry]] — at a daily cadence
  its 1-in-5 false red becomes ~73 false pages a year.

## Migration

**Per service, never a big bang, and the assignment is deliberately not written here.** Each
migration follows one fixed procedure — classify, inventory state, plan identity, plan
secrets, plan TLS, establish reversibility, confirm probe continuity, cut over, and delete
the old machinery in the *same* change. That procedure is
[[service-shape-migration-procedure]]; the arc and its ordering are [[estate-nix-native]].

The arc's order is itself a decision: the builder first, then one last update on the old
machinery, then **retire Renovate and the train before building their replacement** — a
quiet workbench, with no foreign landings competing while the update path is rebuilt. The
accepted cost is a deliberate window with no update mechanism at all; being days behind is
not a risk this estate carries.

Deleting the old machinery in the same change is the rule most likely to be skipped and the
one that matters most: a service running in two shapes at once is worse than either.

## Amendment (2026-08-18): the run's routine, redesigned with Daniel

The design round of 2026-08-18 replaced this ADR's run description with the **easy-words
sequence 0–6 in [[update-one-press]]** — that task file is now the sequence's canonical
home (every MR in the arc claims points by number), and this amendment records only the
deltas from what is written above:

- **wallpi goes first**, before the stop/backup window — the aarch64 canary, and the wall
  then keeps showing the dashboard for the rest of the run.
- **ntfy is stopped, snapshotted and restarted first** (its own kopia job, new in
  `modules/backup-jobs.nix`) rather than snapshotted while up — then pages flow for the
  rest of the run. Its backup-exempt status is revoked.
- **Merge happens before the backups, safely**: press landings carry a stage-only marker
  in the squash commit message, and `modules/deploy-pull.nix` stages them via
  `nixos-rebuild boot` on every host — nothing activates until the ladder's reboots. This
  is the interim form of "always `boot`, never `switch`" above: non-press landings keep
  live-switch + ADR-0021 kernel staging until the full cutover.
- **No Gatus mute** — the red storm during the run is accepted (the "decision, not a
  discovery" above is decided). **No dedicated dead-man row**: a dead run is a failed
  unit → the health publisher reds `hosts_msa2`; a dead msa2 is the existing heartbeat.
  The condition that makes this sound: every phase, including the post-reboot resume
  tail, is a real unit whose failure is fatal.
- **kopia does not sleep** — the idle-shutdown watcher never shipped; the RTC-wake
  machinery that pre-armed for it (`hosts/kopia/power.nix`) is removed. Rule 12's v1
  form is "the kopia repo answers TCP", checked at point 0.
- **v1 waves are nas → kopia → msa2 only.** The Pis join the ladder when harmonia holds
  their artifacts ([[pi-nixcache-consumers]] / [[pi-nixpkgs-decouple]]); until then the
  wallpi/forgepi points are visible SKIPs in the run's state, never silent omissions.
  *(2026-08-25: the Pis are **round 2** — merged and verified only after this ladder
  has certified green, by their own unit; ADR-0078's amendment of the same date,
  [[press-arch-round-split]].)*

## Amendment (2026-11-04): the press says when it takes a box's source away

The ladder stops msa2's GitLab for its backups and reboots msa2 — about 14 minutes — and forgepi
and nixci pull their own config from it every 15. A tick inside that absence failed its unit, so
both rows went red and paged on every press since 2026-08-26, and `6-gatus` waited on rows the press
had caused itself ([[forgepi-self-update-round-retry]]; one of the two prerequisites above that gate
the timer). Daniel weighed a box that waits out any outage up to a bound and chose instead: *"tell
the units that a press is running"* — a bounded wait would hold back the one alarm for a box cut
off from a source that is fine.

- **The note.** When its merge has landed, the press leaves a note — `press=`, `until=` — on the
  branch `press-note/away` of the repo of every box whose source the ladder stops (`press_note` in
  `hosts/msa2/update-press.nix`), and deletes it at `6-gatus` once GitLab answers again; a run that
  ends red deletes it on the way out where GitLab is up. The note lives 90 minutes, so a run that
  dies leaves no lasting silence. It sits in the box's own repo, the press's existing write path and
  the box's existing read path, so it asks no trust the repo did not have (Daniel, over a file the
  press would write on each box by SSH).
- **The station.** `4-note` holds the ladder until every reader has had a tick to fetch the note —
  16 minutes after it went out, usually inside the staging — and until enough of it is left for
  the ladder and the restart; a note the staging used up is written again.
- **The reader** is estate-lib's `press-note.nix` (ADR-0096): a box defers only while its source
  does not answer and the note it last fetched holds, and fails by name otherwise — as before. It
  refuses a note more than two hours ahead, whatever wrote it.

What it does not cover: a hand reboot round of msa2 (`docs/runbook-reboot-round.md`) writes no
note, so there the two rows red as before.

## Amendment (2026-11-06): point 0 reads what a person read before the button

`6-gatus` waits for every row to be green, whatever made it red, so a press started against a red
row ended red there — after the estate had been stopped and rebooted, and without the Pi round —
and one started inside a NetBird outage left every peer it restarted off the mesh until NetBird
recovered (ntfy for 14½ minutes on 2026-10-12, [[landing-restarts-peer-in-netbird-outage]]). The
person at the button read the status page, msa2's disk and NetBird first; a press on a timer has
nobody to. Daniel chose, 2026-11-06 ([[press-preflight-reads]]):

- **Point 0 reads the estate after its config checks**: every row on the status page green, the
  reboot debt of the three hosts the ladder reboots excepted; msa2's root disk under 85 %, read as
  `hosts_msa2` reads it, which reds at 90; NetBird's management answering a request without a token
  as it does while it is up. A red row or a silent NetBird is waited on for up to 30 minutes and then
  refused by name, with nothing touched — the gate's bounded defer; a full disk refuses at once. A
  red row blocks the button too (*"2. A"*): that press would have ended red at `6-gatus` anyway,
  after the reboots.
- **The ladder asks NetBird again** at its door, the station `4-mesh`, just before 5.2 stops the
  services, for the same 30 minutes; past them the run stops red with nothing stopped, the landing
  staged for the next press's ladder.
- **Left to others**: the same hold for every other landing is the host's own apply's
  ([[landing-restarts-peer-in-netbird-outage]], Daniel's split), and a refused press still fails its
  unit and pages through `hosts_msa2` — how a timer's run that cannot start yet ends is
  [[press-timer]]'s.

With it, of the two prerequisites above only [[boot-counting]] still gates the timer.


## Amendment (2026-11-15): the one-press job can no longer run

The press this ADR introduced was one unit on msa2, `manamesh-update`, with a tail that
finished the run after msa2's own reboot. Both units and the `update-press` command left
msa2 on 2026-11-15 ([[pi-consolidation]] #35), the day the wall's button became the menu of
the press that replaces it part by part
([ADR-0102](0102-the-press-in-three-parts.md), its amendments of 2026-11-14 and 2026-11-15).
It could not land forgebee or wallbee, and from 2026-11-10 only a rule in prose had kept it
from being pressed.

The posture stands: everything autoupdates, through the press. So do the rules of what an
update moves and what it holds back, which live on in the old program's file and which the
rebuilt press takes over unchanged. Until its parts 2 and 3 exist, nothing moves the
estate's inputs (Daniel, 2026-11-10: *"even if its 14d for example"*). The timer this ADR
kept off behind [[boot-counting]] was the old unit's and never came; part 1 of the rebuilt
press runs on a schedule of its own, and what its later parts need before they run by
themselves is ADR-0102's to say.

## Amendment (2026-11-28): the old program's file is gone

The rules of what an update moves left the old program's file for one of their own,
`hosts/msa2/press/rules.py`, with their checks and every rule as it was, and the rest of that file
and its module were deleted ([[press-rules-own-file]];
[ADR-0102](0102-the-press-in-three-parts.md), its amendment of the day).

## Amendment (2026-12-01): rule 2 by shape, and a rotation reaches every reader

Daniel's call (D1 b, [[lane2-sops-binds]]): rule 2 is read by shape. A lane-1 container decrypts its
own file inside and binds no sops path: nothing restarts it when a value changes, so a bind would
hold the value from before a rotation for as long as it runs. A pod reads its secrets from env files
its host renders, or binds the one declared file a seat needs, read-only, by its literal path —
docker's own way to hand a container a secret file — and never a directory of them, which would hand
it the box's age key or every secret. Both are snapshots taken when docker makes the container (on
2026-12-01 the runner's bound config was generation 1's copy, deleted, on a box at generation 59), so
what follows a rotation is the restart: a new value in any sops file a pod reads, its own folder's or
another's, restarts it, and the pod module refuses what it cannot trace (`modules/service-pod.nix`).
A host daemon that reads a value once as it starts takes its files as restart triggers the same way.
Before this, livekit, kestra and hello read values another folder's file held, and games-control,
update-control, agenda-control and harmonia read theirs once, with nothing to restart them.

## Amendment (2026-12-02): a box's own start is waited for

The note covers an absence the press causes and says. A box that starts with its source meets one no
press says: every box after a power cut or the off button, and wallbee and probepi in part 3, which
reboots them just before the forge's box. Its first tick gave the source its five tries over two
minutes and failed, and the box's row paged until its next tick healed it — `hosts_wallbee` on
2026-12-02, red 00:17:06Z to 00:33:12Z, the forge answering about a minute after the tick gave up
([[self-update-gives-up-at-estate-start]]).

Daniel's call (*"1. a"*, *"2. 15"*): the box's own boot is the one other reason a source may be away.
In the box's first 15 minutes after its boot, a source that does not answer or answers 502/503/504 is
tried every 30 s until it answers or those minutes are up, and only then judged as the amendment of
2026-11-04 says — a note defers, anything else fails by name, and the verdict says what the wait did
(estate-lib's `press-note.nix`, «THE BOX'S OWN START»). The minutes are the kernel's count since the
boot, never the clock; a count that cannot be read waits for nothing. A source that answers anything
else is up and fails — inside those minutes at its second answer running: one that answers right after a
failed fetch may have come up between the two, and is asked once more, 30 s on (Daniel's call that day,
*"Two answers, in window"*, after the first replay found the gap: wallbee's fetch met the forge's 502 at
18:27:33Z and the probe its 302 a second later, and the tick failed as the forge came up). Past those
minutes nothing waits and nothing is asked twice: the quick red stays the alarm for a box cut off from a
source that is fine, held back only while the box itself has just started — such a box reds about 15
minutes after its boot instead of about two and a half.

- **The 15 minutes.** GitLab answered within 5 minutes of its own box's kernel at each start measured,
  and the longest wait on record from a box's boot to its source answering is 13 min 1 s (wallbee,
  2026-11-25, at forgebee's turn in part 3).
- **Not taken:** a wait for any absence up to a bound, deploy-pull's 16 × 30 s — the bound the call of
  2026-11-04 refused, which would hold back the quick red at every tick; and a later first tick, which
  a calendar tick in the box's first minutes still meets.
- **Not covered:** a source that goes away under a box that has been up longer — part 3's stop of
  msa2's GitLab under nixci's and forgebee's ticks ([[press-note-from-the-stop]]), and a hand round of
  msa2, which still writes no note.
