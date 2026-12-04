# 33. Observability & alerting: Gatus on the Pi + ntfy + Mailgun

- Status: Accepted
- Date: 2026-06-14
- Deciders: Daniel
- Amends: 0015 (supersedes its deferred design; ADR-0015 → Superseded by 0033)
- Amended: 2026-07-22 — the "who watches the Pi" residual gap is closed by a **reverse dead-man on nas** (`hosts/nas/pi-watchdog.nix`): nas probes Gatus's `/health` every 5 min over the existing :8080 grant and pages the phone directly via ntfy (which runs on msa2 — no shared component with the Pi) after 3 consecutive misses, with a recovery push. The Pi and nas now watch each other; both-at-once stays accepted.
- Amended: 2026-07-25 — the Pi now watches its **own units** too: `control/rpi5/manamesh-health-publisher` pushes failed-units + root-disk to the local Gatus (`hosts_githubpi`, the msa2/nas Increment-3 pattern over 127.0.0.1) every ~5 min. Closes the Phase-9 "wire OnFailure" TODO the tofu units carried — the #595 reconcile wedge had looped red ~42h unalerted because the reverse dead-man covers a dark Gatus, not a sick host.
- Amended: 2026-08-10 — **forgepi gets the inside view.** `modules/health-publisher.nix` (in forgepi's own repo) pushes failed-units + root-disk + MemAvailable to `hosts_forgepi` every ~5 min against an 11m heartbeat — the msa2/nas Increment-3 pattern, over the existing `hosts` → rpi5:8080 grant. Until then the only signals on the box that **hosts the origin** were outside-in HTTP (`services_forge` + the two gate probes), which answer "is GitLab answering?" and never "is the host healthy?": a failed `forgepi-self-update` left the box silently not converging while every probe stayed green. This tile's red parks the update train (`app/kestra-flows/update-train.yaml` §1 walks `results`, never `alerts`) — legitimate here rather than collateral, since a sick forgepi means nothing can be merged or deployed anyway. Drilled the day it shipped: planted failed unit → red 22:35:13 → `reset-failed` → green 22:35:50, inside the 2-miss ntfy threshold. Paired with `modules/flight-recorder.nix`, a 60-second sampler that `sync --data`s each line to the NVMe *before* taking the next — journald buffers and dies with the box, which is exactly why that day's hard hang left no tail to read.

- Amended: 2026-08-16 — **kopia gets the inside view; it was the last box without one.** `hosts/kopia/health-publisher.nix` pushes failed-units + `tank` health/capacity + `/tank/kopia` mounted + root-disk to `hosts_kopia` every ~5 min against an 11m heartbeat — the same Increment-3 shape as msa2/nas/githubpi/forgepi. The gap was *documented and never closed*: the Gatus config itself said "kopia's ONLY mesh-level monitor (no service probe, no host-health publisher)". What it cost is the 2026-08-10 forgepi lesson repeating on the backup box — `modules/deploy-pull.nix` exits **before** its verdict push on `ls-remote`/`fetch`/`checkout` failure, so a loop that cannot reach the forge wedges while `deploy_kopia` holds its last GREEN until the 7h dead-man; msa2 and nas surface the identical wedge in ~5 min because their publishers count failed units. Built as [[nixpkgs-lane]] PR 2, whose admission ticket requires that a host silently failing to converge pages by itself. ⚠ **Coupled to ADR-0011 Phase 10**: the 11m dead-man is correct only while the box is up 24/7 (measured 2026-08-16 — 11h51m up, 6d15h before; the idle-shutdown *watcher* is still deferred). A watcher that powers the box off makes it go silent on purpose, which this endpoint cannot distinguish from a wedge — the constraint is recorded in `hosts/kopia/power.nix` where that watcher would be built. Drilled both edges the hour it shipped, the forgepi precedent: planted failed unit 10:02:24 → red 10:06:48 (`1-failed-units,`, 4m24s) → `reset-failed` 10:07:21 → green 10:12:05 — and the **alert dispatch itself** was read from the Pi's journal rather than inferred from the tile (`handleAlertsToTrigger` email + ntfy at 10:06:48, `handleAlertsToResolve` both at 10:12:05), because a tile that flips without a page is the failure this estate keeps meeting.
- Amended: 2026-08-30 — **the status pod becomes a lane-1 container** ([[service-shape-migrate-status]], ADR-0080): the same peer (identity seeded from the pod's volume), the same door (`acc_status` → `scar_status:443`), the same pass-through to the Pi's Gatus — nginx as `services.nginx` inside an nspawn netns instead of an image beside a sidecar. **No Gatus row for the page, by decision** (Daniel, 2026-08-30 — the task's Log holds the case analysis): the page is the window onto Gatus, so a row could not fire when Gatus is down and would only duplicate `hosts_msa2` when msa2 is down; the doorman broken with Gatus fine now reds `hosts_msa2` through the lane-1 inner-unit sweep (`status-inner-N-failed`) — more than the pod ever had.
- Amended: 2026-08-28 — **msa2's lane-1 inner-failed sweep had never once looked, and the
  machine list stops being parsed at runtime.** The check added at ADR-0080's first
  container (2026-08-22) asks each lane-1 container for the failed units the host's own
  count cannot see. It swept **zero containers for its entire life**, twice over and for
  two different reasons: v1 passed `machinectl list --plain` — `--plain` is systemctl's
  flag, not machinectl's — and the usage error went into `2>/dev/null`; v2 (the fix for
  v1, 2026-08-23) replaced it with `awk`, which was never added to the unit's `path`, so
  every 5-minute run logged `awk: command not found` (measured live 2026-08-28 19:04Z,
  still failing). Both times a guarded assignment turned *the tool failed* into *there are
  no containers* — the silence class CLAUDE.md's sad-path rule names, on the check whose
  own comment block documents the first occurrence. **The fix is shape, not a package on
  `path`**: the machine list is now baked at EVAL from `config.containers`
  (`hosts/msa2/health-publisher.nix`), which is ADR-0073 rule 4 as ADR-0080 revives it and
  the rule the press's stop list already obeys — *never a runtime glob*
  (`hosts/msa2/update-press.nix`). A declared list cannot fail to parse and needs no tool
  at all, so this class of blindness cannot recur here. Two behaviours ride along: only
  **active** `container@` units are looked into (a stopped one is already in the host
  failed-count, and the press stops every container for its ~13 min backup window — reding
  on that would have manufactured a fourth press-time false page), and *could not query an
  active container* is its own `<machine>-inner-unreadable` verdict rather than a zero,
  with its stderr left in the journal. Estate-wide sweep the same day — every unit script
  on all seven boxes, each command word resolved against the PATH that script actually
  runs with — found **exactly one** instance of the class, this one
  ([[unit-script-set-e-lint]] Log holds the method and the gate shape it implies).
  **Drilled on the live estate the hour it landed**, the forgepi/kopia precedent: a failed
  unit planted INSIDE the dndlog container 19:29:48Z → the first push after it, 19:34:51Z,
  pushed `success=false` `dndlog-inner-1-failed,` — the sweep's first true statement about a
  container in its life → `reset-failed` 19:36:16Z → green 19:36:17Z. And the drill corrected
  a second stale fact: `hosts_msa2` carries `failure-threshold: 1` on BOTH email and ntfy
  (set by `heartbeat-threshold-audit` 6a267ef, 2026-08-13), so **email and ntfy TRIGGERED at
  19:34:52Z**, one second after the red, and RESOLVED at 19:36:17Z — read from watchpi's
  gatus journal, not inferred from the tile. The publisher's header had promised "roughly one
  push of slack ... without paging anyone", true when written 2026-08-09 and falsified four
  days later; it now says the opposite in the same place, with these receipts.
- Amended: 2026-09-27 — **docker's own verdict on each container reds `hosts_msa2`**
  ([[container-unhealthy-red]]) — lane 2's twin of the inner-unit sweep above. Docker runs a
  health check in many of msa2's containers — the compose file's, or the image's own, which
  docker runs undeclared — and marks a container `unhealthy` when it fails `retries` times in a
  row. Nothing read the mark, and a restart policy acts only on exit, so a process hung inside a
  running container stayed up and unseen: `matrix-lk-jwt` sat unhealthy for weeks while the
  wall stayed green ([[matrix-lk-jwt-healthcheck]]). The publisher now asks docker each tick
  through `hosts/msa2/container-health-check.nix`, whose build proves every verdict against a
  stub docker: `<container>-unhealthy`, `<container>-restarting`, or `docker-unread` when docker
  fails or stays silent past 20 s. `restarting` is there because **a crash loop is never
  `unhealthy`** — every start resets the mark and its failing streak (moby `daemon/health.go`
  at docker-v29.8.0) — and a container that dies at start, Authentik's worker after a bad
  upgrade being the case that opened this, would otherwise have no witness at all. Class-wide,
  by Daniel's call, rather than one watcher per service. **The consequence is a contract: a
  container's health check now pages** — on the first red (threshold 1), outside the
  03:00–07:00 window — so a check must fail only when its service is broken, and one that
  fails while the service is well is a fault to fix, not noise to mute. A container left
  unhealthy or looping after a press also holds point 6's drain, by name. **Drilled the hour it
  landed**: two throwaway containers on msa2 — one whose check always fails, one exiting under
  `--restart always` — pushed `cur-drill-unhealthy,cur-drill-loop-restarting,` at 15:19:01Z;
  email and ntfy TRIGGERED 15:19:01/02, read from watchpi's gatus journal; `docker rm -f` →
  green 15:19:12, RESOLVED 15:19:12/13. `rm -f` takes docker's kill path, so no "using the
  force" line and no `container-force-killed`.
- Amended: 2026-10-12 — **ntfy's front door takes a page on three addresses and a poke on every other** ([[poke-topics-fixed-body-row]], ADR-0008's amendment of the same day). The pager and the pokes share one ntfy, and with no login (this ADR: the mesh is the gate) every peer that reaches it reads every topic for twelve hours. So the door tells them apart by address: `/manamesh-alerts` and `/manamesh-update`, the phone's two topics, and `/`, where Gatus publishes ntfy's JSON with the topic inside, take a page under ntfy's own 128K; every other address takes 128 bytes and is answered 413 above that, before ntfy is asked. **A new publisher of pages therefore needs its address in `pageDoors` (`app/ntfy/container.nix`) before it publishes** — its pages are refused otherwise, and a publisher's refused page turns nothing red; `checks.ntfy-door` holds the four that exist to the list (the press, Gatus, the games reaper, nas's Pi watchdog), each read from where it is declared. What the door does not stop is a peer that means to publish: ntfy's JSON at the root may name any topic, and a message in the address or a header has no body to measure — said in `app/ntfy/README.md`, and not what the rule is for.
- Amended: 2026-10-27 — **a unit systemd keeps restarting reds its host's row by name**
  ([[restart-loops-unseen]], [[press-runs-itself]] #3) — the failed-units count's blind spot. A
  unit between a crash and its automatic restart is `activating`, then `active` again, never
  `failed`, so a crash loop went by under green rows: msa2's dhcpcd 295 times in two days,
  imagegen-control 121 times in an evening. The publishers of msa2, nas and kopia now read
  systemd's own record of each automatic restart — the journal entry PID 1 writes with `UNIT=`
  (catalog `5eb03494…`) — through `restart-loop-check.nix` (in `architecture/estate-lib` since
  2026-10-28, ADR-0096), whose build proves every
  verdict against a stub journalctl: `<unit>-restarted-<n>x-in-30min` for a unit restarted **3
  or more times within 30 minutes of this boot**, `<machine>-inner-…` for one inside a lane-1
  container, and `restarts-unread` when a journal cannot be read. Daniel's rule, and his *"no
  exceptions"* (2026-10-27). A deliberate restart writes no record, so a press's stops and
  starts do not count; thirty minutes lets a loop that has ended clear inside the press's
  6-gatus wait. Rejected: the unit's `NRestarts` (found zeroed with the restarts behind it),
  systemd's start limit as the detector (it turns a self-healing loop into an outage, and a
  crash minutes apart never trips it), coredumps (blind to a loop of plain exits). **The
  contract is the docker amendment's twin: a unit restarts only when broken.** A unit built to
  retry an absent dependency says so on its host's row after its third try in thirty minutes
  — nas's `kopia-connect`, every 2 minutes while kopia is away, did that once since August —
  the dependency's absence seen from that side. **Drilled the hour it landed**: two throwaway
  units failing every start, restarted every 15 s — on msa2 and inside dndlog — turned
  `hosts_msa2` red by both names at 19:48:13Z (15 restarts each); email and ntfy TRIGGERED
  19:48:13/14Z, read from watchpi's gatus journal. Stopped 19:48:43Z, the names stayed through
  the push of 20:14:09Z and were gone from the push of 20:19:12Z, the first after their
  third-last restart (19:48:06Z) left the window. The first real loop it named was dhcpcd's, at
  20:09:05Z, inside the drill's red ([[dhcpcd-veth-segfault-loop]]).
- Amended: 2026-10-28 — **the boxes in repos of their own say what they could not read, and their
  loops** ([[box-publishers-green-on-unread]], [[restart-loops-unseen]], [[press-runs-itself]]
  #31). probepi's, wallpi's, buildpi's and watchpi's publishers pushed a disk or a failed-unit
  count they could not read as zero — a green row from a publisher that could not look. Each now
  says it on the row (`root-disk-unread`, `failed-units-unread`) and names a unit systemd keeps
  restarting, through the same check manamesh's hosts run, imported from `architecture/estate-lib`
  (ADR-0096). Each repo's gate runs its publisher's own text, as the unit runs it, into every
  verdict through estate-lib's harness, and before each push both seeded reds were watched failing
  in that check — the old `|| nf=0`, and the restart guard dropped. Read over each box's whole
  journal before it landed, the rule named nothing still running: nixci's four GitHub runners
  until 2026-08-09, probepi's netbird-mesh once at its 2026-10-17 boot. Each box's first push after
  booting the change was green, 17:26–18:01Z; nixci and forgepi follow (#35).
- Amended: 2026-11-01 — **a journal check reads the speaker's own lines, and asks for one**
  ([[force-kill-check-reads-quotes]]). msa2's publisher searched the whole journal for the words
  docker and systemd log, and every container's log reaches that journal, so a commit message quoted
  in GitLab's log paged `hosts_msa2` with nothing killed. Both checks, and the stop pass's receipt,
  now name the identifier (`-t dockerd`, `-t systemd`), because neither the unit nor the process
  tells a container's log from docker's own. Since a named tag can go blind, `docker-journal-unread`
  reds when docker is up and its tag has said nothing for an hour; PID 1's tag has no such signal.
  Both checks also ask for one line (`-n 1`). `grep -q` leaves at the first match, journalctl dies
  writing the rest, and under `pipefail` that read as no match: past about 4 KB of matches the red
  never fired, so a pod that kept ignoring its signal would have turned the row green again.
- Amended: 2026-11-15 — **a disk's own health record reds its host's row** ([[disk-health]]). No
  box read its disks' health: smartd ran nowhere, and the only disk fact on a row was how full it
  is, so msa2's NVMe, which holds every database, could wear out or warn of its own failure under a
  green row. estate-lib's `disk-health-check` reads each disk a box declares with smartctl and names
  on the row the drive's own critical warning, one word per bit (`disk-<name>-spare-low`,
  `-temperature`, `-degraded`, `-read-only`, …), media errors past a declared count, wear at a
  declared limit — 0 and 80 % unless the box says otherwise — and a disk it could not read
  (`disk-<name>-unread`); a kind of disk it does not judge yet, any but NVMe today, reds as
  `-not-judged` instead of passing. The set is Daniel's call. The two counters only grow, so their
  limits live in the box's repo, and a page that stays is answered by a new disk or a raised limit —
  a red that could not clear would hide every other fault on the row. Every run logs each disk's
  numbers, data written among them, in the publisher's journal. msa2's NVMe is the first
  (`hosts/msa2/health-publisher.nix`); nas's and kopia's disks and the boxes in repos of their own
  follow, a landing each. Fired on purpose the day it landed: a planted critical warning through the
  check's seam reds the row at 17:43:42Z, Gatus's log on wallbee sends email and ntfy within a
  second, and a plain run turns it green 19 s later with both resolves.
- Amended: 2026-11-15 — **nas's and kopia's disks, and whether their pools' data is intact, red
  their rows** ([[disk-health]] #2). Each box hands estate-lib's `disk-health-check` its three
  disks — the NVMe it boots from, and its pool's two IronWolfs by the paths `tank.nix` declares —
  and the check now judges a SATA hard disk too, by Daniel's set: the drive's own verdict FAILED
  (`disk-<name>-failing`), an attribute at or below its threshold now
  (`disk-<name>-<attribute>-failing`), and reallocated, pending, offline-uncorrectable and
  reported-uncorrectable sectors past a declared count, 0 to start. Command timeouts — which a link
  or a power event causes more often than the disk, and nas's two IronWolfs counted 6 and 5 the day
  this landed — CRC errors, the temperature and the rest are logged only; a SATA SSD reds
  `-not-judged` until the session that wires the first. Beside it, `modules/pool-health-check.nix`
  reads `zpool status -j` and names, also by Daniel's set, a read, write or checksum error the pool
  or any device in it counted since the counters were last cleared (`zpool clear` after looking; a
  boot zeroes them too), files ZFS holds damaged, a last scrub older than 65 days
  (`tank-scrub-<n>d`; `modules/storage-zfs.nix` scrubs monthly, so one missed month stays green and
  a second reds), a pool never scrubbed, one whose last scan says nothing of when a scrub last
  finished — a scrub stopped by hand, a resilver since — and a pool it could not read
  (`tank-integrity-unread`). The pool's state and how full it is stay the publishers' own lines.
  Fired on purpose the hour it landed, on kopia: a pending sector planted on one IronWolf and a
  checksum error on the other's counter, through the two seams, red the row at 22:35:42Z with both
  words; Gatus's log on wallbee sends email and ntfy that second, and a plain run turns it green 9 s
  later with both resolves.
- Amended: 2026-11-21 — **nixci's, forgebee's and wallbee's SSDs red their rows** ([[disk-health]]
  #3). Each box hands estate-lib's `disk-health-check` its one disk, by the path its `disko.nix`
  installs onto, and the check now judges a SATA SSD, by Daniel's set: the drive's own verdict
  FAILED, an attribute at or below its threshold now — one smartctl has no name for by its number,
  `disk-<name>-attribute-<id>-failing` — reallocated sectors past a declared count, pending,
  offline-uncorrectable and reported-uncorrectable sectors past declared counts where the drive keeps
  them, and the drive's own wear gauge, ATA Device Statistics' Percentage Used Endurance Indicator, at
  a declared limit, 80 % to start (`disk-<name>-worn-<n>pct`). SSD makers keep what they like —
  nixci's keeps none of the three sector counters, forgebee's and wallbee's no 187 — so a counter an
  SSD does not keep is not judged and logs `-`, where a hard disk's reads unread; an SSD without the
  verdict, attribute 5 or the gauge reads unread. The gauge is asked of an SSD alone, in a second
  call, so the NVMe and hard-disk call stays as it was, and a second answer that fails costs the
  gauge, never what the first one said. Unsafe shutdowns, CRC errors, the temperature and data
  written — from Device Statistics' logical sectors, never attribute 241, which these makers count in
  GiB or 32 MiB — are logged only. That is every disk on the estate that keeps a health record:
  probepi's SD card keeps none smartctl can read — smartctl 7.5 has no device type for one, and the
  kernel shows its identity and nothing of its health. Fired on purpose the hour it landed, on
  wallbee: a pending sector and the gauge at 85 % planted through the seam red the row at 11:18:52Z
  with both words; Gatus's log on wallbee sends email and ntfy that second, and a plain run turns it
  green 9 s later with both resolves.
- Amended: 2026-11-23 — **ntfy runs its official image in a pod again** ([[ntfy-docker]],
  [[docker-lane-migration]] #3; ADR-0080's amendments of 2026-11-14 and 2026-11-23). The lane-1
  container of 2026-08-31 took the hosts' NixOS release, and 26.11's module made ntfy DynamicUser-only
  under it; on `binwiederhier/ntfy` from Docker Hub (`app/ntfy/image.nix`, the press's version-tag
  class), a release upgrade no longer touches the pager. What the pager is to this ADR does not change:
  the same peer `ntfy` at the same address — the container's identity carried into the sidecar's
  volume before the pod's first start (`modules/identity-carry.nix`), after the pod era's stale copy
  of June went at Daniel's go — the same grants, the same tree under the same uid 1400, the same
  settings (`app/ntfy/config/server.yml`), and the same front door. **The door rule of 2026-10-12
  lives in `app/ntfy/config/nginx.conf` now**: `client_max_body_size 128;` in the server, and a
  `location = /<address>` for each page door — a new publisher of pages adds one there before it
  publishes, where it added to `pageDoors` in the container. `checks.ntfy-door` runs that file as the
  pod runs it, the nginx and the ntfy unpacked from the two images the pod loads, so a move of either
  recipe proves the door again. The container's inner-unit sweep (`ntfy-inner-N-failed`) gave way to
  docker's health check on the app, ntfy's own `/v1/health`, whose `unhealthy` and `restarting` red
  `hosts_msa2` by name (the 2026-09-27 amendment's check); `services_ntfy` is unchanged.
- Amended: 2026-12-04 — **wallbee's and forgebee's rows name a container docker had to force, over 25
  hours or since a later switch** ([[box-sidecars-stop-in-netbird-outage]], [[ongoing-fixes]] #21). msa2's
  row has named docker's force line since 2026-09-05; the boxes in repos of their own read nothing of it,
  and forgebee's journal held it at every nightly snapshot of the forge from 2026-11-17 to 2026-12-03
  under green rows ([[forge-gitlab-killed-at-stop]]). Both publishers now call estate-lib's
  `force-kill-check` (ADR-0096): `container-force-killed` for dockerd's own line, `-t dockerd` as on msa2,
  and `force-kills-unread` when it could not look. **Its window is not msa2's** (Daniel, 2026-12-04,
  *"1. c"*): a kill counts from the later of 25 hours ago and 5 minutes before the running system was
  switched in. msa2 reads from the switch itself, which misses a landing's own stop — NixOS stops a
  changed pod before it moves `/run/current-system`, and forgebee's landing of 2026-12-03 logged its kill
  of GitLab 3.75 s before the link moved ([[msa2-force-kill-read-misses-landing-stop]] takes msa2's) — and
  on a box that switches seldom a kill that is over would hold the row, and with it the press's veto,
  until the next switch. The 25 hours keep a fault the 03:08 snapshot fires every night red with no green
  moment between two nights, and carry a kill in the quiet hours past them. **Nor is its blind check
  msa2's**: dockerd is quiet for 19 h on forgebee and 27 h on wallbee at a time (measured 2026-12-04), so
  an hour of silence would red both rows most of the day; a boot that holds no line of docker's — dockerd
  writes its start lines at every boot — reads unread instead, as does a journal that refuses or hangs,
  and a running system whose time cannot be read. `journalctl --grep` exits 1 for no match and for a
  failure alike, so the check reads the window whole and searches it. Fired in estate-lib's gate, every
  verdict and both edges of the window, and in each box's, its publisher's push of both words; live
  without a page, by Daniel's call (*"3. ok as recommended"*): a line quoting docker's words in each
  sidecar's log left the row green, and the deployed check, run by hand over forgebee's retained kills of
  2026-12-03, printed `container-force-killed,`, and nothing over its own window. In the same change both
  sidecars run under docker's init with TINI_KILL_PROCESS_GROUP, as msa2's have since 2026-11-24, and
  estate-lib's pod mold refuses a seat without the two.
- Amended: 2026-12-04 — **msa2's row reads docker's force line through the same check, over the same
  window** ([[msa2-force-kill-read-misses-landing-stop]], [[ongoing-fixes]] #32). Its read opened at the
  switch itself, so a kill in a landing's own stop went unseen: msa2's landing of that day at 12:21Z
  stopped three containers before its link moved, as forgebee's had. msa2's publisher now calls
  estate-lib's `force-kill-check`, as wallbee's and forgebee's do (Daniel, *"D1 a"*), over its own
  `-t dockerd` line: `container-force-killed` from the later of 25 hours ago and 5 minutes before the
  running system was switched in, and `force-kills-unread` when it could not look. msa2 moves that link
  at every landing, a docs-only one too, so there a kill holds the row until the first landing more than
  5 minutes after it, or for 25 hours when none comes. Its own blind check stays beside it,
  `docker-journal-unread` after an hour of dockerd silence that msa2's dockerd never keeps, and the
  ordering-cycle read keeps its window from the switch. Fired in the gate: the publisher's push of both
  words and of a check that could not run, each red once with the push taken out. Live, at one page by
  Daniel's call (*"D2 a"*): a throwaway container that ignored SIGTERM, stopped with a 1 s leash as msa2
  applied the change, was forced 11.6 s before the link moved, and the first push after the switch read
  `container-force-killed`, a kill the read from the switch held outside its window.

## Context

ADR-0015 captured the *intent* — a **minimal operational safety net** (above all "did the backup
run, and is a host/disk healthy?") on a **self-hosted push server + SMTP**, explicitly **not** a full
metrics/log stack (Prometheus + Grafana + Loki, torn down in the foundation switch as over-built for
the actual threat model) — but **deferred the detailed design to a future ADR**. This is that ADR.
Until now the estate has had **zero automated alerting**: NetBird's dashboard shows mesh connectivity
only, never service, host, or backup health (a consciously-accepted, tracked gap).

Daniel's instinct was Uptime Kuma (his prior tool), but Kuma is configured by **clicking** into a
SQLite DB — wrong for an estate where *nothing* is configured by dashboard (ADR-0002/0013), everything
is git. The requirement is Kuma's three jobs — black-box probing, a status page, and alerting — but
**as code**.

This is the first half of **Phase 9** (`implementation-checklist.md`); the second half (Kopia backup
orchestration, ADR-0011) is built in parallel. The two meet at one seam (below).

## Decision

**Gatus is the engine.** A single declarative YAML (`control/rpi5/gatus/config.yaml`, in git, pulled
via `deploy`) defines every check, the status page, and alert routing with **failure/success
thresholds** — which give flap-control/dedup for free (the "hard part" ADR-0015 flagged). It is *not*
Prom/Graf/Loki: a ~single-binary uptime/health checker + status page, the minimal net wanted.

**It runs on the rpi5 Pi — the outside observer.** The Pi is already named "the observability node"
(ADR-0008, its README); it is always-on, holds **no `hosts:22`** (`frd_me_rpi5`, not `admin`), and
reaches the estate **read-only over the mesh** plus the internet/NetBird-API off the data plane
(ADR-0020). The observer *must* outlive msa2/nas being down — a msa2-resident observer is blind
exactly when needed, and could not send the "msa2 is down" alert (the ADR-0015 nas-down candidate).
The Pi's inability to log into what it watches is the **correct** role split (ADR-0013), not a
limitation.

**Packaging: a digest-pinned Podman container** (`ghcr.io/twin/gatus@sha256:…`). Upstream Gatus ships
**no release binaries** (Docker-only); the Pi had no container runtime, so Podman (apt, daemonless)
is added — consistent with the imperative-island model (`control/rpi5/`, bump-by-hand, the rpi5
precedent). Secrets reach it via `sops exec-env` → passthrough env, substituted into the config with
Gatus's `${VAR}` support (no plaintext on disk; the Pi's existing age-key pattern). *Fallback if
Podman ever bites: a `go install` static binary — same config, same unit.*

**Two probe directions.**
- **Pull (black-box).** Gatus fetches each H2S service over the mesh — `https://<svc>.manamesh.org`
  → `[STATUS]` + `[CERTIFICATE_EXPIRATION] > 240h` (a free, genuinely useful watch on the ACME
  wildcard). Because every H2S pod lives on msa2, a probe sweep also catches msa2-down.
- **Push (white-box).** Each always-on host (msa2, nas) runs a declarative `OnActiveSec` timer
  (the gitlab-mirror #47 mid-switch-quarantine lesson) computing what only it can see — `zpool status`
  / disk % / `systemctl --failed` / `/tank` mount — and POSTs success/failure to a Gatus
  **external-endpoint**. The host computes and publishes; the observer needs no exec rights. A
  **missing push** (`heartbeat.interval`) is the dead-man's-switch for a host that is fully down.

**Channels: email (independent) + ntfy (push).**
- **Email via Mailgun** is the load-bearing channel — a dedicated `alerts@mg.manamesh.org` SMTP
  credential (the per-purpose-credential pattern, e.g. `nextcloud@mg`), sent **by the Pi**, off-estate.
  It is the *only* channel that still works when msa2 itself is down.
- **ntfy** is the self-hosted push server (the ADR-0015 "custom notification server") — an H2S pod on
  msa2 (`ntfy.manamesh.org`, `acc_ntfy`), mobile-app push for the common "one service hiccuped" case.
  It lives on msa2, so email backs up the estate-down case. *(A Matrix alert room was considered —
  Daniel already lives in Element X — but deferred: it is estate-dependent like ntfy, and email +
  ntfy already cover the independent + push axes. The Gatus→ntfy path is a plain POST, trivially
  swapped/added later.)*

**Status page = a dedicated `app/status/` reverse-proxy pod** on msa2 (sidecar + nginx → the Pi's
Gatus over the mesh) *(a lane-1 nspawn container since 2026-08-30 — see the amendment; the door,
the peer and the proxy are unchanged)*. This gives `status.manamesh.org` browser-trusted TLS + `acc_status` + split-DNS
exactly like every H2S service (the Pi cannot easily hold the wildcard cert). The page is unreachable
during an msa2 outage — acceptable, because that is precisely when the email is doing its job; you do
not need a dashboard to learn msa2 is down when your inbox already told you.

**Access (no re-key).** The Pi, msa2, and nas are already enrolled, so `auto_groups` cannot retag
them (the groups.tf seed-only-at-enrollment rule). Therefore:
- Pi prober reach = a new **`srv_acc_monitor`** group (`peers = [<pi>]`, machine ⇒ no posture floor),
  policy `srv_acc_monitor → [all H2S scar_*]:443`.
- Host→Pi push reach = the existing **`hosts`** aggregate as source, policy `hosts → frd_me_rpi5:8080`
  (also forward-covers a future kopia backup-status push).
- ntfy/status are ordinary H2S onboardings (`scar_*`/`acc_*`/setup-key/DNS/posture'd `acc_*_tcp`).

**Secrets (sops).** `secrets/monitoring.yaml` (Pi + admin): `mailgun_alerts_password`,
`ntfy_publish_token`. `secrets/gatus-push.yaml` (Pi + msa2 + nas + admin): the shared
`gatus_push_token` external-endpoint bearer. ntfy/status sidecar keys are co-located
`app/<svc>/secrets.yaml` (the `app/.*` rule).

**The backup seam (Phase 9).** Gatus defines a `backups_nightly` external-endpoint
(`heartbeat.interval ≈ 26h`, the `gatus_push_token`); the Kopia orchestrator on msa2 — already in
`hosts`, already permitted to `frd_me_rpi5:8080` — POSTs `…/external?success=true` after each nightly
window. A skipped night alerts. This is the one wire between this work and the parallel Kopia session.

## Consequences

- The estate gains its **first automated alerting**: service-down, host-down (dead-man's-switch),
  TLS-cert-expiry, zpool/disk, and (Phase 9) backup-skipped — to email + push, with flap control,
  all declarative and verifiable through the loop.
- **Residual gap — CLOSED 2026-07-22 (see header amendment):** who watches the Pi? The nas
  reverse dead-man (`hosts/nas/pi-watchdog.nix`) probes Gatus's `/health` and ntfy-pages the
  phone after 3 misses (~15 min), plus a recovery push. The daily all-clear digest stays as the
  human-noticed backstop; a simultaneous Pi+nas death remains accepted residual risk.
- Monitoring must **keep pace with new services**: `new-service-onboarding.md` gains a step to
  register each new H2S service in `gatus/config.yaml` + the `srv_acc_monitor` destinations.
- The Pi grows a **container runtime** (Podman) and read-prober reach to every H2S service — a modest
  footprint increase on a node that already holds the NetBird admin token. Reach is `srv_acc_*`
  (machine, posture-free), scoped to `:443` health probes, never credentials.
- The Gatus config rides `deploy` like all config; a config edit reloads Gatus (verified, else the
  Pi's reconcile loop restarts it on change).

## Alternatives considered

- **Uptime Kuma** — Daniel's prior tool; rejected: imperative (clicked into SQLite), no config-in-git.
  Gatus is the declarative equivalent and does the same three jobs.
- **Prometheus + Grafana + Loki** (ADR-0015's named alternative) — out of scope for the minimal net;
  the previous estate's full stack was deliberately torn down. Revisit only if needs genuinely grow.
- **Push-only, no dashboard** (pure systemd `OnFailure` + msmtp/ntfy) — the most minimal, but
  reinvents Gatus's thresholds and gives no glanceable page; and the host-down case still needs the
  Pi's poll regardless, so it does not actually remove the poller. Gatus subsumes it.
- **Gatus on msa2 (a normal pod)** — rejected outright: the observer would die with the estate it is
  meant to watch, and could not send the outage alert.
- **Healthchecks.io self-hosted** (a dead-man's-switch specialist) — a strong fit for the backup-ran
  signal specifically, but a second tool (Django + Postgres) for what Gatus's external-endpoint
  heartbeat already covers. Kept in mind for richer backup-job tracking later, not adopted now.

## Field amendments (built 2026-06-14, #186–#201)

Built + verified live in four increments (ntfy → Gatus → host-health → status.manamesh.org). Six
bugs caught by verify-after-deploy — recorded so the next mesh service avoids them:

- **NetBird peer names are case-sensitive.** The Pi enrolled as `GitHubPi` (its hostname); the
  `data.netbird_peer.rpi5` lookup must match exactly — the lowercased `githubpi.netbird.cloud`
  FQDN 404s ("Peer not found") and the reconcile fails.
- **Gatus config auto-reload can't cross the bind-mount.** Its fsnotify watcher runs *inside* the
  container and never sees a host `git pull` (inotify events don't cross a Podman bind-mount). So a
  Pi-side **`gatus-reload.path`** restarts Gatus on a config change (a fresh `podman run`
  re-resolves the mount) — the msa2 `*-cert-reload` precedent. This corrects the Consequences note
  above ("a config edit reloads Gatus"): it reloads via a *restart*, not in-process.
- **Gatus follows redirects** by default → conditions are `[STATUS] == 200` (the followed page),
  not the raw 302/307, for gitlab/foundry/craig.
- **sops secret key-names must match** the `sops.secrets."NAME"` declaration; the mismatch is
  caught by `nix build` (the sops-install-secrets manifest), **NOT `nix eval`** — always build for
  sops changes.
- The `ghcr.io/twin/gatus` image has **no `printenv`** — verify container env with `podman inspect`,
  not `podman exec … printenv` (which silently produces nothing).
- **Split-horizon DNS quirks:** a host's resolver **negative-caches** a mesh name looked up before
  its record existed (`resolvectl flush-caches`); and a browser with **DoH/"secure DNS"** bypasses
  the NetBird mesh resolver entirely (a public resolver returns NXDOMAIN for the mesh-only name) —
  the shell/phone reach the page while that browser cannot.

Implemented 2026-06-18: the **`backups_nightly`** seam — msa2's `backup-reporter` unit
(`hosts/msa2/backup-reporter.nix`) POSTs the night's backup status to the external-endpoint once
after the window (07:10 UTC, just outside the maintenance mute so a failure pages); the 26h
heartbeat catches a skipped night. A failed `kopia-backup-<svc>` oneshot stays `failed` until its
next run, so it is still visible to the post-window check → `success=false`.

Also implemented 2026-06-18: the **mesh peer check** — one Gatus endpoint per always-on infra host
(`netbird-{msa2,nas,kopia}`, group `mesh`) hitting `https://api.netbird.io/api/peers?name=<h>`
(NetBird admin token reused from `secrets/netbird-token.yaml`, which the Pi already holds) and
asserting `[BODY][0].connected == true`. Scoped to those three deliberately — friend/laptop/reaper/
disabled-world peers are legitimately off, so a blanket check would page constantly — and it is
kopia's ONLY mesh-level monitor (no service probe, no host-health publisher). Connection-only (the
API exposes no per-peer relay flag). **Gatus-jsonpath lesson** (cost a fix-forward): Gatus
conditions use a limited internal jsonpath, NOT gjson — `#(...)` array-filter queries silently
return the whole `[BODY]`, and `len([BODY])` returns the body's byte length, not the element count.
So filter server-side with `?name=` (a single-element array) and read `[BODY][0]` by index.

Drill ✅ 2026-06-18: a stopped `hello` pod drove Gatus through detect→alert→resolve end-to-end —
ntfy published + email sent on the way **down** (09:47/09:51 UTC) and **resolved** on the way **up**
(09:57), each confirmed landing on **both** Daniel's phone (the ntfy app on the Pixel 6 — the first
live subscriber, set up during this drill) **and** email. **All ADR-0033 follow-ups are now closed.**
