# manamesh — working agreements

Self-hosted estate for friends and family over a NetBird (Business-tier) mesh — NixOS
hosts, mesh-only H2S service pods, everything declared in this repo (`hosts/`, `modules/`,
`app/`, `netbird/` = OpenTofu, `dns/`, `secrets/` = sops, `ci/`, `docs/adr/`). Solo
operator (Daniel) + heavy AI assistance. The repo is the intended state: when reality
disagrees, reconcile by PR, never by hand.

## Prime rule

**Look it up and verify — don't assume.** Read the file, the ADR, the live endpoint before
asserting. Prior knowledge of this estate is a hypothesis to check, not a fact — doubly so
for numbers (ports, subnets, versions, dates) and anything "remembered" from an earlier
session — and triply so for subagent reports: an agent's claim about the estate is
verified against the repo before it becomes a proposal or a diff. Auto-memory is off by
choice: the repo is the only memory.

## Task-relevant context

**The goal is the best possible outcome; the route is investigation.** Both failure modes
are known: context stuffed with stale memory, and context empty. The target is
task-relevant context, built fresh each session: `README.md` is the estate map — read it
and follow its pointers before planning estate-shaped work. Who-may-reach-whom lives
declaratively in `netbird/` (groups → policies, default-deny); a service is its
`app/<svc>/` pod plus the `hosts/` entry that enables it; the why behind any shape is its
ADR. Investigation is sized to the task at hand — and it is never the thing to economize.

- **A proposal states what it read.** An impossibility verdict carries the heaviest
  burden of all: it names the invariant, ADR or platform limit that blocks it, found this
  session after walking ladder rungs 2–4 for a way through. No blocker named = "no path
  found yet" — never "can't be done".
- **Broad in exploration, conservative in diffs.** The minimal-boring rule governs what
  ships, not what's considered: when the path isn't obvious, lay out the real options
  before choosing. Constraints (mesh-only, sops, ADRs) shape solutions — they don't veto
  problems; process rules (one-in-flight, session-sized) are scheduling, never
  feasibility.

## How work ships

- **The forge is `forge.manamesh.org`** — GitLab EE on `forgepi`, mesh-only, ADR-0070.
  `architecture/manamesh` is the origin; github.com hosts nothing the estate deploys.
  MR → squash-merge to `main` → the gate fast-forwards `deploy` (`ci/forge-gate.yml`'s
  `advance-deploy`; the FF gate is the safety boundary) → hosts self-pull and converge on
  their own timers. There is no push-deploy.
- **A red forge gate means deploys are paused** — nothing advances `deploy` while it
  fails. Recovery is ADR-0070 §7: nixci is a LAN-reachable box, and an Owner
  override-merge exists on the forge. There is no cloud un-wedge lane.
- Work reaches the forge over the mesh, so **a NetBird policy that cuts a host off can
  block the fix for itself**. Host-level breakage still self-heals — quarantine and
  rollback are local and need no network.
- **Merged ≠ landed. Done = outcome-verified**: the change observably behaves on the live
  estate, checked from the right vantage (Gatus, the hub, curl from a mesh peer). A green
  pipeline is necessary, never sufficient. Exception — repo-only changes (prose nothing on
  the estate consumes): done at the green main gate + `deploy` fast-forward. The boundary
  is consumption, not file type: CI workflows, `tools/`, `control/` files and anything
  nix-built keep full verification.
- **One change in flight** — merge, watch it land, verify, only then the next.
- **Docs ship with the change.** An MR that alters behavior updates the front-door README
  of what it touched in the same MR (placement law: `docs/README.md`) — merged without
  docs is unfinished the same way merged without verification is.
- **Best practice is the default; departing from it is Daniel's call.** When a change
  strays from how it's usually done, say so before building — name the convention and why
  it exists — then wait for the call on that point. Conventional work needs no pause, and
  departures already recorded (ADRs) stay decided.
- Agents merge and babysit deploys autonomously. Ask first only for: destructive or
  hard-to-reverse operations, secret rotation, spending, and anything touching other
  people's devices or accounts.
- SSH to hosts is for verification, not mutation. Let the reconcile loops converge — and
  disconnect root sessions after checking; a held session can wedge a host's deploy.
  **Access pattern:** flake hosts (msa2/nas/kopia) take `root@<host>`
  (`modules/base.nix`, prohibit-password); standalone boxes refuse root —
  `daniel@<host>` with the nixmain key (nixci, forgepi, watchpi, buildpi; each box's own
  repo is the truth). Bare peer names resolve from an admin workstation via NetBird peer
  DNS (`getent hosts <peer>` → `<peer>.netbird.cloud`) — the always-on watch-tower is
  peer `watchpi` (own repo `architecture/watchpi`; its Gatus config lives HERE in
  `control/watchpi/gatus/`). **Gatus from a workstation is
  `https://status.manamesh.org/api/v1/…`** — the Pi's mesh `IP:8080` (what pods push to)
  is policy-blocked from workstations and just times out, so a watcher polling it reads
  "no answer" as "keep waiting" forever.

## Estate invariants

- No-third-party posture: services are mesh-only, TLS terminates only on estate hardware,
  nothing is exposed to WAN. Third parties may carry ciphertext (NetBird's control plane
  and relays) but never read, terminate or reach anything. New capability fits this
  posture or does not ship.
- Container/pod networks live in `172.16.0.0/12`. Never a `192.168.*` docker subnet
  (ADR-0063).
- Secrets are sops-managed (`nix develop --command sops`). Secret plaintext belongs only
  in the session scratchpad — never in the repo working tree, not even transiently; the
  reason does not depend on where the checkout sits (`docs/runbook-sops.md`). Editing is
  full of silent traps (CWD picks the `.sops.yaml`, flag position decides whether a flag
  works at all, a failed encrypt can truncate the target) — **follow
  `docs/runbook-sops.md` for any sops edit** and always verify the recipient set after
  writing: no gate can see a wrong-recipient encryption, the box only
  fails at activation. An editing wrapper that makes the traps impossible is queued
  (sops-edit-wrapper).
- Estate hosts have no mesh DNS — from a host, reach mesh services via `curl --resolve` to
  the pod's mesh IP (pattern: `hosts/msa2/kestra-stats.nix`).
- Architecture changes ship their ADR in the same PR (`docs/adr/`, index in its README).

## Before writing code — the ladder

Stop at the first "yes": 1. Does this need to exist at all? (No scaffolding, no filler
commits, no speculative features.) 2. Does the estate already do it — an existing module,
pod mold, or pattern to reuse? 3. Does NixOS/systemd/the platform have it built in?
4. Does an already-running dependency cover it? 5. Only then write new code — the minimal,
boring, explicit diff.

**Fix the class, not the instance.** A lesson or new rule becomes machinery wherever it
can — a gate job, a lint check, a module default that makes the wrong thing impossible —
and prose only where it can't. Enforce > default > document.

## Lessons

Short rules, distilled from measured incidents; the stories live in the chronicle
(`docs/tasks/done/`) and this file's git history.

- **"A unit is active" is not "the work is happening" — ask the WORK for its own state.**
  A unit that runs for reasons of its own is no evidence of the job it is named after:
  `manamesh-update-resume.service` is `wantedBy multi-user.target` and `Type=oneshot`, so
  **every `switch-to-configuration` starts it**, not every boot (measured 2026-08-24
  23:54:16 CEST — an ordinary deploy converge started it; it no-opped in under a second).
  The wall read that momentary `active` as "a press run is live" and unfolded its largest
  area on the LAST run's state file, at the final station, then folded it away again. The
  producer is not the bug — that unit is also the death-detector for a press killed by an
  unplanned reboot, so it must run broadly; the CONSUMER was wrong to read a unit as a
  verdict. The press writes `point` on entering a station and `verdict` when it ends, so
  "a point with no verdict" is the run itself, and it stays true through the reboot where
  no unit is alive at all. Corollary, measured 2026-09-03 07:30Z: the same false premise sat
  inside the producer — a press landing whose msa2 toplevel was byte-identical to the running
  one live-switched (nothing to stage), the switch started the resume tail, and the tail
  called the LIVE run dead, failed the activation and quarantined a sha that changed nothing.
  Fixed the same morning: the run records its boot id and the tail judges only a state from
  an EARLIER boot ([[press-resume-boot-premise]]).
- **A path unit on a SYMLINK never fires — and looks perfectly healthy while not
  firing.** `PathChanged` waits for a write-and-close; `switch-to-configuration`
  REPLACES `/run/current-system` with `ln -sfn`, a rename with no write. Measured
  2026-08-25 on a scratch path unit doing exactly that replacement: it never triggered
  once, while the real units sat `active (waiting)` on four boxes and every run in every
  journal was on the plain timer grid. This is the mirror of the sad-path rule above — a
  SUCCESS path that never executed, which nothing reds and no alarm catches; the only
  way to find it is to ask "has this ever actually fired?" and check the timestamps
  against the cadence it was supposed to beat. For *"run when the system changes"* the
  estate already had the answer, measured from the other side: `wantedBy
  multi-user.target` + `Type=oneshot` is started by **every** `switch-to-configuration`
  (the lesson above, where that same behaviour was the trap). Watch a file something
  WRITES, or hang the work off the switch itself — and prove it by firing it once.
- **systemd breaks an ordering cycle by DELETING an arbitrary job — a different victim
  each boot, and a deleted start leaves its unit `inactive`, never `failed`, invisible to
  every failed-unit sweep.** Measured across two msa2 boots: an early-activation path unit
  (implicit `Before=paths.target`) ordered after the mesh-gated tank mount closed a loop
  through `basic.target`; the 08-30 boot deleted the path unit's own start (a later
  transaction happened to re-pull it), the 09-01 boot deleted **netbird-mesh's** instead —
  which dropped `tank.mount` and both its Requires-consumers with it, so the media server
  sat down behind a green `hosts_msa2` (its own Gatus row was the only alarm) and the
  ingest watch went dark with NOTHING watching it. One journal line names the event
  (`deleted to break ordering cycle`); the canceled dependents get none, and
  `systemd-analyze verify` does not reproduce the cycle. The rules: an early-activation
  unit (path/timer/socket — each carries an implicit `Before=<its>.target`) must never
  order after a network/mesh mount — activate it from `multi-user.target` with
  `DefaultDependencies=false` instead (`hosts/msa2/recording-ingest.nix` is the exemplar);
  the tell for a silently-canceled unit is an EMPTY `ActiveEnterTimestamp` beside
  `WantedBy`; and msa2's health publisher reds `boot-ordering-cycle` on any cycle line
  newer than the running generation (fired once for real before it shipped).
- **A reused unit name makes the journal lie about work that never happened.**
  `journalctl -u <unit>` is persistent across boots, so a newly-landed unit whose name
  existed before shows its PREDECESSOR's tidy "Finished … Deactivated successfully" lines
  as the most recent entries — a green history for a unit that has not run once (measured
  2026-08-25: wallpi's restored `health-publisher` showed four clean runs dated **Aug 03**,
  the day the old module was deleted). Scope every post-landing journal read to `-b`, and
  confirm with `ActiveEnterTimestamp` (empty = never ran this boot) rather than the log's
  tone. Same family as "a unit is active is not the work is happening" — the observable is
  real, it is just about a different run. ⚠ **The tell is for units that REACH `active`:**
  a plain `Type=oneshot` (no `RemainAfterExit`) goes activating → inactive and never enters
  it, so its `ActiveEnterTimestamp` is empty on a unit that DID run — read
  `ExecMainStartTimestamp` + `Result` there (measured 2026-09-03: msa2's CI images loader,
  `ActiveEnterTimestamp=` empty beside `Result=success` and a 4.4 s run in the journal).
  ⚠⚠ **And that second read only works INSIDE A WINDOW nobody had named: once the unit is
  gone from memory, `systemctl show` answers a finished oneshot and a unit that never
  existed with the SAME BYTES.** systemd garbage-collects an inactive, unreferenced unit,
  and a later `show` then reports pure defaults. Measured 2026-09-05, minutes after
  `manamesh-stop-pods` did 40 seconds of real work: `list-units --all` had **0 rows** for
  it, and `Result=success` sat beside an empty `ActiveEnterTimestamp`, an empty
  `ExecMainStartTimestamp`, an empty `InactiveEnterTimestamp` and `ExecStart`'s own
  `start_time=[n/a]` — while `manamesh-nosuchunit.service`, which has never existed,
  returned **byte-identical** values in the same minute. So `Result=success` on a finished
  oneshot is not weak evidence of a run, it is *no* evidence; `LoadState` is the only field
  that differs, and it says nothing about running. The witness that survives is the
  **journal scoped `-b`**, or a file the work itself wrote — which is why
  `manamesh-stop-pods` publishes one ([[msa2-stop-pods-unit]]). Ask a unit for its own state
  only while it still HAS one; otherwise ask the WORK.
- **A Python narrator's stdout to the journal is block-buffered — its lines land at exit or
  every 8 KB, ALL stamped at the flush, and a unit killed mid-run loses everything since the
  last one.** Measured 2026-09-06: msa2's whole persistent press journal held **zero**
  `5.2-stop-pods` lines across every full press since 08-30, and seven `4-staged` polls 30 s
  apart carried one identical timestamp — every line after the last flush died with the 5.8
  reboot (SIGTERM flushes nothing), so the ladder's durable record ended wherever the buffer
  happened to fill, and nothing red'd; the 2m38s baseline had come from the state file's
  stamps, which is why nobody noticed. Two rules: before trusting a journal for TIMING,
  check that two lines you know were seconds apart carry different stamps; and fix the
  class — `DefaultEnvironment=PYTHONUNBUFFERED=1` in the manager's own config on every host
  (`modules/base.nix`, `systemd.settings.Manager`), which no Python unit can inherit around.
  ⚠ Not `systemd.globalEnvironment`, which reads like the option for exactly this: nixpkgs
  merges it into EVERY unit's own `Environment=` lines (its nixos/lib/systemd-lib.nix), so the
  switch that landed it would have rewritten every unit file on every host and restarted them
  all — dhcpcd included, the config-knob restart-footprint lesson below. Read how an option
  RENDERS before believing its name ([[press-stop-pods-batch]]).
- **A bind mount is a NUMBER and a SNAPSHOT — never a name, never a link.** Both halves
  bit the same migration, and neither reds. *The number:* uids cross a bind mount as raw
  integers, so a container user declared `isSystemUser` with no uid — a DYNAMIC allocation
  — writes the host tree as whatever that number means THERE. Measured 2026-08-29:
  vaultwarden's container took 997/995, which on msa2 is **`sshd`** / `systemd-coredump`,
  so the password vault's db and JWT key would have sat inside another service's identity,
  invisibly, with the next rebuild free to move it again. Pin the uid on BOTH sides (the
  container's `users.users` and the host's tmpfiles) — the jellyfin/kestra lockstep rule,
  now also vaultwarden's 1300. *The snapshot:* `mount --bind` resolves its source exactly
  ONCE, at mount time, so a bind of anything sops manages is a stale-forever read —
  sops swaps a generation symlink (`/run/secrets -> /run/secrets.d/N`) and the container
  keeps the old inode with nothing to notice; a custom `sops.templates.<n>.path` is itself
  a symlink into that dir, so it *dangles* inside. Ask of every bind mount: *what does this
  number mean on the other side, and what happens when the source is replaced rather than
  written?* Corollary, measured the same day: **`EnvironmentFile` cannot read a systemd
  credential** (neither `%d/<id>` nor the literal `/run/credentials/<unit>/<id>`), which is
  why 0 of nixpkgs' 141 `LoadCredential` modules do it — a secret reaches a container as
  sops-inside-the-container, and the container is a RECIPIENT like any host (ADR-0009).
  Second corollary, measured 2026-09-04 on nixci: **a named docker volume mounted over a
  directory the image itself depends on is a SNAPSHOT of the FIRST image that mounted it**
  — docker seeds an empty volume from that image once, then the volume hides every later
  image's copy. The gate's `/nix` volume held 2.34.8's store under a 2.35.2 job image, so
  the new image's own `/bin/sh` (a symlink into its hidden `/nix`) dangled and eleven gate
  jobs died with `shell not found` the first time the press moved that line — with nothing
  wrong in either image. A cache mounted where the image keeps things it needs is a failure
  mode, not a cache: the image must keep nothing under the mount — and `streamLayeredImage`'s
  `contents` are SYMLINKS into the store, so a store-free image copies its tree into the
  root layer instead (`includeStorePaths = false` + `fakeRootCommands`; measured the same
  day: a 226 KB image whose `/bin/bash` pointed at a path it did not carry). The fix that
  shipped: nixci's own build with static tools outside `/nix`, the volume created non-empty
  by the box so docker can never seed it, roots per pipeline ([[gate-image-nix-cache]]).
- **Under docker's containerd image store, `docker image inspect … .Id` is the MANIFEST
  digest, not the config digest** — so the ID the daemon reports for a `docker load`ed nix
  stream differs from the tar's config sha256 by construction, and "does the daemon hold
  the generation's image?" is answered by comparing `RootFS.Layers` with the tar's
  `rootfs.diff_ids`, never by the ID (measured 2026-09-03 on msa2, docker 29.7.2, driver
  `overlayfs` / `io.containerd.snapshotter.v1`: 56 diff IDs equal, IDs different).
- **A store-built image ships no CA store, and "the job needs no network" is a claim about
  EVERY consumer of the image.** nixpkgs' node, curl and git read OpenSSL's default store,
  which a `streamLayeredImage` carries only if `pkgs.cacert` is in `contents` and
  `SSL_CERT_FILE` names it. Measured 2026-09-03: quartz-builder's first landing dropped the
  bundle because five of the six publish configs fetch nothing — the sixth, the stock config's
  Open-Graph fonts, died in `fetchTtf` with `fetch failed`, and only the job's order (build
  before rsync) kept the served site whole. The vendor image it replaced carried Debian's CA
  store; parity with it is the floor. Enumerate an image's consumers and their reach before
  declaring it network-free, and assert the declaration in the gate where the effect cannot be
  observed there (`checks.quartz-builder-fixture` does). ⚠ **The CA store is one item on a
  list, and the item that bites is rarely the one you predict — so BUILD THE IMAGE WITHOUT
  IT AND LOOK.** Measured 2026-09-04 on the Kestra task image: a variant with no
  `dockerTools.fakeNss`, loaded into the real sandbox, resolved DNS and completed a TLS
  handshake perfectly well (glibc falls back to a built-in `files dns` when
  `/etc/nsswitch.conf` is absent), so the reason that was about to be written into the file
  and its gate assert — "without nsswitch nothing resolves" — was simply false; what the
  variant actually lost was `/etc/passwd` and `/etc/group`, i.e. every getpwuid caller
  (`pwd.getpwuid(0)` → `KeyError`, `getpass.getuser()` → `OSError`), which the vendor image
  had for free. The second trap sat one step further on: the obvious follow-up probe ran
  under the sandbox default `--network none`, where podman writes no `/etc/resolv.conf`, and
  its name-resolution failure would have "confirmed" the discarded cause. **A negative probe
  that also removes the mechanism under test proves nothing** — hold everything but the one
  variable, and write down what the missing file actually broke, never what it plausibly
  would.
- **A poke's health lives at the CONSUMER, and "nothing there" must be proven once against
  a place known to be full.** A GitLab webhook's own `alert_status` stayed green through
  deliveries ntfy had dropped with 429 (measured 2026-08-16), so a Gatus check on it would
  have shipped a green tile over a live fault; the signal that cannot lie is the consumer
  comparing what LANDED with what it HEARD (`recording-stats`' dead-men, 2026-08-27). Same
  family, other direction: a reader that gets 404 from the wrong repo reports "queue
  empty", and it did for two weeks — recording-stats walked the job-file queue on the
  `-recordings` twins while the job-files land on the CONTENT repos (measured 2026-08-27,
  the notes act blind for both D&D campaigns). Every "none" a collector emits has to have
  been seen returning "some" at least once from the same URL, or it is unread, not empty.
- **"Best-effort" turns a broken read into a PERMANENT lie — and the lie wears the word
  FAILED.** A guard that swallows errors so it can never block must still tell "this failed"
  from "this was never mine to do", or it reports the second as the first forever.
  `deploy-pull`'s pre-pull greps compose `image:` lines, and its comment named the invariant
  it rested on: *refs are always literal `tag@sha256:`*. **ADR-0075 ended that invariant from
  a different file**, and nothing broke — awk simply handed `docker pull` a fragment of an
  error message, which failed, which the best-effort branch logged as `pre-pull: FAILED …`
  for five perfectly healthy store-loaded images on every deploy: **472 lines in 14 days**
  (measured 2026-08-28; the sidecar sweep would have taken it to 30 seats). Nothing was
  broken and nothing would ever red — the only casualty is the reader, trained that FAILED
  here means nothing, on the one line that would announce a real registry outage. Ask of
  every tolerant guard: *what does it print when the input was never its business?* — and
  when an ADR retires an invariant, grep for the code whose COMMENTS still cite it, because
  that code is not failing, it is lying.
- **A lane-1 container gets its cable AFTER its inner boot says READY, and READY means "no
  jobs left" — so a start-pre that waits for the network deadlocks the container.**
  `container@` is `Type=notify`, and NixOS adds the host side of the veth (address + route) in
  `ExecStartPost`, i.e. only once the inner systemd has signalled READY — which it does when
  its boot JOB QUEUE is empty, not when a target is reached. Any `ExecStartPre` in that
  transaction that waits for the mesh (whoever wants the unit — a sibling's `Wants` pulls it in
  just the same) holds READY, which holds the veth, which holds the mesh. Measured twice on
  2026-08-30 (obsidianai's worker): 90 s of netbird `dial context deadline exceeded` until the
  start-pre timed out; then, when a longer `TimeoutStartSec` removed that escape hatch, a full
  container start timeout and a deploy-pull **quarantine** — the gate caught what the VM test
  could not, because the test asserted the target, not the queue. A wait for the network runs
  INSIDE `ExecStart` (a `Type=simple` job ends at fork — no job, no deadlock), bounded by wall
  clock (a `curl -m 3` plus a `sleep 1` is not one second per iteration), and the VM test pins
  `systemctl list-jobs` empty while the wait is still running.
- **`raise X(sanitized) from e` logs `e` RAW — a chained exception is an unscrubbed log line.**
  obsidianai's `git_ops` scrubbed every GitError message it raised, and `logger.exception`
  still printed the GitLab write token: the CHAINED `subprocess.TimeoutExpired` carries the
  whole command — token-in-URL and all — and the traceback printer walks the chain (measured
  2026-08-30 at the container cutover, in msa2's journal; the pod era had the same path). The
  same is true of an implicit chain (`raise` inside `except` without `from`). Scrub the cause or
  drop it (`from None`), and test the FORMATTED traceback (`traceback.format_exception`), never
  just `str(exc)` — the message is the one part that was already clean.
- **A replacement ships its failure signal in the same change** — the smarter mechanism
  usually fails more quietly than the thing it replaced (a red unit becomes an unread API
  field; a stuck-detector reset by the very thing it watches). Say plainly when the
  signal is missing, and prove the new one by firing it once on purpose.
- **A gate placed late is not merely late — on some shapes of the run it is NEVER, and the
  question that finds this is "which paths reach this line at all?"** The press announced an
  armed drill, and refused an unknown one, at `5-config` — inside the ladder. The ladder is not
  on every path: a SIBLING-ONLY press (manamesh's lock current, a sibling's not) returns at
  `4-siblings` and never calls `orchestrate()`. Measured 2026-09-05: the run that proved the
  vendor-hold drill was exactly that shape — green in 81 seconds, no reboot — so under the old
  placement the drill would have held wallpi with **no announcement anywhere**, and its `/run`
  drop-in would have sat armed for whoever pressed next (no 5.8 reboot to clear it). A refusal
  or an announcement belongs at the first point EVERY shape of the run passes through — here
  point 0, where the red table already says *"nothing touched"* and `REQUIRED_TOOLS` already
  refuses by name. Same family as "refuse by name at the cheapest point", one step sharper:
  cheapest is about cost, reachable is about existence, and only the second one can be zero.
- **A self-test that runs only when the unit starts is invisible to the gate.**
  `update-press.py` proved its teeth at every run (`_self_test()` always-on) and the
  forge gate had never executed it once — the package was a bare `install` (measured
  2026-08-27): a check broken by an edit shipped green and would have redded the
  ROUND's unit at the next press, the first place the code ran. Run the self-test in
  the BUILD (`runCommand`'s script, a `checkPhase`) so `flake-check` and the box's own
  converge both fail instead — and prove it by reading the self-test's line in the
  gate's trace once (`gitlab-preflight` was the convention; `update-press` now follows).
- **A failure branch that has never executed is unshipped code.** Force each named sad
  path once (test seams exist for exactly this) before trusting a unit's reds — and check
  the sad path's tools are in the unit's `path`: a dependency used only on failure is
  invisible until the failure is real.
- **A verdict rollup keyed on "is there an error string?" cannot tell a failed SUBJECT
  from a failed CHECK** — and the check fails far more often. buildpi's `all_ok` was
  `[targets[].last_error] | all(== null)`, and an unreachable source wrote a
  `last_error`; so a row promising "a Pi system build FAILED or went stale" reddened on
  every press, because a press stops msa2's gitlab pod by design (measured across three
  drills 2026-08-23 — `stale` stayed false and all four targets were current AND served,
  the row's own second condition already disagreeing with its verdict). Worse, the press
  then waited at point 6 for the estate to drain green, i.e. for an alarm its own ladder
  had set off. Fix the shape, not the threshold: split the fields (`probe_error` beside
  `last_error`), leave the state you learned NOTHING about untouched, keep the unknown
  visible where a human reads it, and bound it — an hour, promoted into the real error —
  because an unbounded defer is the new silence. **Ask of every rollup: what does it say
  when it could not look?**

- **A gate on a shared host needs three verdicts: proceed, refuse, and defer** — don't
  act, retry next tick, with the wait visible and the reason attached (a named red, never
  a green "stuck"). Bound the defer (N attempts, then escalate) or it becomes the new
  silence. Refuse-or-proceed alone makes every transient cost a human and pause the host.
- **A run with many exits records which one it took — and which item.** A dozen decisions
  otherwise share one observable state, and a reader under time pressure infers the
  alarming one. Corollary: your own hand-merges are foreign landings to any queue you are
  babysitting — merging receipts mid-watch stops the queue you are watching.
- **NixOS prepends `set -e` to every `systemd.services.<n>.script`** — a bare
  `x=$(cmd | …)` aborts on the assignment, one line before the guard written to handle
  it, losing the diagnostic. Guard the assignment with a **sentinel** (`|| x="<unread>"`)
  or open with `set +e` and say why; a repro that copies the script but not the wrapper's
  options proves nothing. **Never a bare `|| true`** — when the thing that failed to read
  and the thing that failed to change are the same object, the survivors agree, the guard
  passes and the unit exits GREEN (measured 2026-08-23 against a fixture sysfs: one
  unreadable CPU, exit 0, that core still on the driver default).
  Lint queued: unit-script-set-e-lint.
- **A "not found" that exits 0 turns a sentinel into a lie.** The `set -e` rule above
  says guard every assignment with a sentinel — but a sentinel only fires on a non-zero
  exit, so it is worth nothing against a tool that reports absence as success.
  `readlink -f` requires only the LEADING components of a path to exist: on a system
  path with no `kernel` link it prints `<toplevel>/kernel` and exits **0** (measured
  2026-08-25). The sentinel never fired, a label parsed out of it became the toplevel's
  own name, and — the part that mattered — two absent kernels compared **EQUAL**, so the
  unit reported `kernel_pending: false` about a fact nothing had read. `readlink -e`
  demands the final target exist. Ask of every guarded read: *does this tool distinguish
  "absent" from "fine"?* — and force the absence once, because that branch is where the
  answer lives (`-f` vs `-e`, `grep -q` on an empty file, `jq // empty` on a missing
  key). Same family as the rollup rule: what a probe could not look at is not a state it
  learned.
- **A probe you can summon beats one that always runs.** When a check consumes the
  capacity it tests, fire it when something needs proving, keep a cheap read-side
  dead-man beside it (never a slower copy of the probe), and make the summon path itself
  provable. An on-demand signal cannot carry a liveness heartbeat — it has no cadence to
  be late against; size that heartbeat as a rot detector or drop it.
- **A job's `rules:` are read only if its include is loaded — an include gated to push
  pipelines hides every manual web/api job inside it.** `claude:gate` (`when: manual` on
  `web|api`) sat in the claude service's own CI lane file behind the root file's push-only include guard
  from 2026-08-13 to 2026-08-30 and could not be played at all; its README kept describing
  the click (measured 2026-08-29: a web pipeline on the mirror listed only the two lane probes).
  Manual diagnostics live in an always-included file (`ci/diagnostics.yml`), and "can this job
  be played?" is answered by creating the pipeline once, not by reading the job's rules.
- **Parser and trigger are one capability.** When a parser learns a new input, whatever
  decides WHEN it runs (a CI `changes:` rule, a dispatch site) learns it in the same
  change — otherwise the gate silently skips exactly the inputs the new shape produces.
  Grep for the dispatch site before calling the parser change done.
- **A removal takes effect where the thing is read from, not where it is deleted.** A
  frozen mirror keeps running what you deleted, with credentials that still work; a
  capability switched OFF is a behavior change, never a cosmetic setting. Ask where the
  thing is READ from and check there — that question, not the diff, finishes an exit.
- **Verify the property you care about, not the one that is easy to print** — asserting
  `masked` says nothing about a value a length-comparison would have caught without
  leaking. When a credential or capability MOVES, the proof belongs BETWEEN the create
  and the delete: create, prove with a real run, only then remove the old one.
- **A config knob's unit-restart footprint is part of its blast radius.** A
  harmless-looking option can restart the interface manager (`networking.nat` →
  dhcpcd), and dhcpcd's stop deletes the default route — on a remote box that is
  self-inflicted lockout of host AND every sidecar riding its WAN (measured:
  msa2, 2026-08-22, ~75 min dark). Before a live switch lands host-networking
  config remotely, read `switch-to-configuration dry-activate`'s would-restart
  list; dhcpcd or udevd there means redesign (one subnet's NAT is an iptables
  rule, not a networking.nat flip) or reboot-lane the change.
- **Storage reboots only under stopped consumers.** msa2's tank-backed pods hold
  nas's `/tank` as an NFS **hard** mount: rebooting nas under running pods freezes
  their I/O for the whole outage (a longer one strands them with partial stacks),
  and nothing reds while the window stays short — green-after is luck, not proof.
  The runbook order (stop msa2's pods → storage boxes → msa2) binds EVERY
  deliberate nas reboot, not only full rounds (measured 2026-08-23: an
  out-of-order debt reboot froze tank I/O ~83 s; caught by Daniel, not a pager).
  ⭐ **Take a box down with `manamesh-safe-stop <reboot|poweroff>`, never a bare
  `systemctl reboot`** (Daniel, 2026-08-23; shipped 2026-09-06, `modules/safe-stop.nix`,
  on all three hosts). It runs the estate's one stop, drops the wall and the pager, and
  flushes while the box is still up — the same flush inside the shutdown transaction is
  bounded at 30 s, and blowing that bound cost ~8.5 min dark against a prepared 36–92 s.
  The ORDER above still binds: msa2's pods go down before *nas* reboots, which is two
  steps before msa2's own turn, so step 1 stays its own command
  (`docs/runbook-reboot-round.md`).
- **A live switch races every transient user manager on the box.**
  `switch-to-configuration` runs USER ACTIVATION for each running `user@<uid>.service`
  and fails the WHOLE switch with **status 4** if one is mid-teardown — which
  deploy-pull reads as an activation failure, so it rolls back and *quarantines a
  perfectly good sha*. A machine account polled on a timer makes that race systematic
  rather than unlucky: the press's own 4-staged poll opens the reboot lane every 30 s,
  so `user@<uid>` cycles up ~11 s / down ~19 s for the whole wait (measured on kopia
  2026-08-23: 23 logins in 25 min; the switch died on
  "user activation for reboottrigger failed"; with the press stopped the identical
  switch took 3.8 s). **Any account something logs into on a schedule sets
  `linger = true`** — the manager stays up, so there is no teardown window to race.
  Ad-hoc human SSH is the same class, just rarer; suspect it when a switch fails
  status 4 with nothing else wrong — **and a babysit watcher that ssh-polls the box it
  is waiting on IS a scheduled login** (measured 2026-08-25: a 30 s ssh poll as `daniel`
  failed buildpi's tryboot landing with "user activation for daniel failed"; the
  system switch had completed, the unit reddened the `hosts_buildpi` row for 11 min). Watch a
  landing from a side that needs no login — the hub's `/api/host` relay, Gatus — and
  log in once, afterwards.
  ⚠ **Status 4 is the SWITCH's failure code, not this race's signature — read the switch
  unit before believing the story you know.** `switch-to-configuration` exits 4 for an
  ordinary unit that would not start, too: measured 2026-08-30, msa2 quarantined a sha on
  `status=4/NOPERMISSION` with `user@*.service` showing **no entries at all** in the
  window, because `nixos-rebuild-switch-to-configuration` had logged
  `Failed to start container@obsidianai.service`. "Status 4 with nothing else wrong" is
  only half a diagnosis; the other half is checking that nothing else IS wrong. And look
  in the right unit: the reason lives in the DETACHED transient
  `manamesh-deploy-apply.service` (systemd-run, so the switch cannot kill it mid-verdict —
  `modules/deploy-pull.nix`), while `manamesh-deploy-pull.service`'s own journal shows the
  failure with **no explanation at all** — a silence that reads like a missing log.
- **When a property cannot be observed deterministically, change the QUESTION — do
  not accept a flaky gate.** Headless Chromium's `--virtual-time-budget` does not
  drive the animation clock, so "did it move" is answered by machine load: the same
  assertion passes or fails per run, and a flaky gate is worse than no gate because
  its reds get ignored. "Is the mechanism DECLARED" is the same failure surface asked
  deterministically — reading `animation-name` / `transition-property` back out of a
  rendered page caught both rules that had vanished silently (a malformed comment ate
  one; a doubled timing function in one shorthand made Chromium drop the other, and
  neither changed how the page looked). Corollary: assert the OFF branch too — under
  forced reduced motion the same reads must come back `none`, or "quiet" is only
  untested. Applies past CSS: whenever the thing you want to catch is a
  configuration that either exists or does not, assert its existence, not its effect.

- **A declared watcher row and its pusher run on three clocks: the merge, the
  watcher's config reload, and the first push.** A verdict pushed into the gap
  between merge and reload vanishes *successfully* — fail-open pushers swallow the
  404 by design, so exit 0 proves delivery to nobody. "Land the row with the pusher"
  therefore also means: fire the pusher only after the row is LIVE on the watcher,
  and prove the pair by reading the row back, never by the push's exit code (the
  gc-rows landing: three first pushes fell into that gap; only the box that fired
  last proved the config had loaded).

- **A provider that models a SUBSET of a whole-object API clears every field it does not
  model — and only when it WRITES, which is exactly when it is doing its job.**
  `netbird_account_settings` (netbirdio/netbird 0.0.9 *and* 0.0.10) carries 22 of the
  account's ~25 settings and PUTs the whole object; the first apply of a two-line block
  took the unmodeled `ipv6_enabled_groups` from `[All]` to `null` — mesh IPv6 off, every
  peer's v6 address re-issued, nothing red (measured 2026-08-24, ADR-0002 amendment).
  `network_range_v6`, also unmodeled and also non-zero, survived: the clearing is
  per-field, so "unmodeled" alone does not predict it. The shape is the trap, not the
  bug: at REST the resource is harmless (Read → plan → no diff → no PUT), so a green
  plan proves nothing about the next enforcement. Before adopting a partial-model
  resource over a singleton object, **diff the FULL object before and after the first
  apply**, field by field, against the API — never against the provider's schema. And
  read the result honestly: a field already at its zero value is indistinguishable
  between preserved and cleared, so it taught you nothing.

- **"Nix-native" names the ARC, never the requirement — the target is the best shape per
  service, and ADR-0080's lane 2 is a destination, not a waiting room.** The arc is called
  [[estate-nix-native]] and its ladder reads top-down, so every reader arrives biased toward
  lane 1 and reaches for it before asking whether it fits. Both lanes are wins; picking the
  wrong one is not. Measured 2026-08-23 on tts, which ADR-0080 had DESIGNATED lane 1 and
  which landed lane 2 on the merits:
  - **Ask whether nixpkgs packages THE THING THE POD RUNS** — not whether a package of that
    name exists. `python3Packages.kokoro` is in the pin, but it is the *library*; the pod
    runs remsky's FastAPI **server**, which upstream ships only as an image. Lane 1 therefore
    meant authoring the upstream's missing server and moving onto a library dormant a year,
    to replace one released nine days earlier. A bare `pkgs.<name>` hit is a hypothesis; a
    NixOS *module* is evidence.
  - **A shared-netns pod takes the lane of its LEAST nix-native member** — one netns is one
    runtime, so members cannot split lanes and a single vendor-only member decides for all.
  - **Measure the lane you reject, before rejecting it**, so the record says "we chose" and
    not "we couldn't" — and so a future revisit starts from evidence instead of re-deriving
    it (tts's rejected lane 1: 2.6× realtime, 3.25 GiB closure, every path already cached,
    weights loadable straight from the store; rejected on maintenance, not capability).
  - **Name what the chosen shape does NOT buy.** tts's lane 2 bought a readable version in
    place of `:latest@sha256:` — visibility, not automation: at the time `prefetch_pins()`
    resolved only the gitlab pair, so those bumps stayed manual until the walker
    (2026-09-03, `update-guide.md` §Vendor recipes). A migration that quietly implies
    coverage it did not deliver is the same silence class as a green unit that never looked.

- **A new shape's doors are reachable from sides nobody drew — measure reachability from
  the OTHER side, not only from the consumer you built it for.** Four lane-1 containers were
  each proven over the mesh; nobody asked their cable. Measured 2026-08-29 with one throwaway
  container on a docker street: every pod on msa2 could reach every container's veth address
  (claude-usage `:8080`; vaultwarden `:443`, whose ACL says Daniel's devices only), containers
  could reach each other, and obsidianai ↔ claude-usage had quietly gone P2P over that path.
  Docker's own isolation had hidden the class — pod→pod was closed, so "same box, no path"
  felt proven. The posture is **policy = reachability**: every workload-to-workload path is a
  NetBird policy, relayed on one machine if need be — enforced as a class (`MANAMESH-VETH`,
  ADR-0068 #2). Ask of every new runtime, interface or mount: *who can reach this that
  `netbird/` does not name?* — and answer it with a probe from that side before the second
  instance ships.
- **A service that changes DIALECT leaves its old unit name behind in every operator
  that spelled it — and a stale name reds on the day it matters, not the day it goes
  stale.** The hub became `container@hub.service` in session 10 and ntfy in session 12;
  the press's stop list is derived from the declarations and never noticed, but two
  literal `manamesh-pod-hub.service` checks in `update-press.py` (the post-stop assert at
  5.2, the wall-is-back read at point 6) outlived the moves by three days. Measured
  2026-09-02 21:49Z: the first press after the migrations stopped 24 units, asserted the
  retired pod name, and red-lined "hub pod not active" with the estate down and the hub
  container up; the pods came back by hand. The rule: a name that lives in two dialects
  is resolved ONCE, at eval, from the declaration (`keepUpUnits` beside `stopUnits`,
  handed over as `KEEP_UP_UNITS`) and never spelled in a script — and a migration that
  moves a service between dialects greps the estate for `manamesh-pod-<svc>` and
  `container@<svc>` literals before it calls itself done (`serviceUnitsFor` in
  backups.nix already asserts; the press now does too). Addendum, measured the next morning:
  the grep that found the first literal was `manamesh-pod-hub` only, and a THIRD literal
  (ntfy, at 5.3) red-lined the next ladder with the estate stopped again — a grep is only as
  wide as its pattern, so the rule became machinery: the press's self-test scans its own
  source for any quoted keep-up unit and fails the build.
- **A tool that rewrites a tracked file on its own leaves the checkout dirty by construction —
  and a bounded wait wrapped around a COMPOSITE command reports the local half's refusal as
  the remote being dark.** watchpi's `tofu init` wrote the arm64 `h1:` hash into both tracked
  lock files on 2026-08-20; the first lock change on main (2026-09-02) made its
  `pull --ff-only` refuse, and git's own message (`Your local changes … would be overwritten`)
  printed under six `pull attempt N failed (forge dark? …)` lines over 2 min 36 s against an
  8-minute budget, on every tick, until a hand discarded the two files — the forge was up the
  whole time. The fix that shipped 2026-09-03 is not a smarter retry, it is a smaller one:
  **`forge_retry` wraps only a command whose failure a REMOTE can explain** (fetch, ls-remote,
  curl, copy), and the local half — `reset --hard origin/deploy`, the press's workspace rule,
  pristine by construction — runs outside the loop and fails at once with git's line. A
  classifier over error text was considered and rejected: after the split there is nothing
  left for it to catch, and git's wording is not an API. Enforced in watchpi's own gate (a
  grep for a composite inside the loop, its sad path fired once). ⚠ And `reset --hard` is
  safe there precisely because it never touches untracked or ignored files: the applier's
  OpenTofu state lives INSIDE that checkout on the box (the netbird root's `terraform.tfstate`
  is 220 KB, measured) —
  `git clean -x` would delete the estate's mesh state ([[watchpi-applier-pristine-checkout]]).
- **A packaged tool's wrapper is not its dependency closure — it inherits from YOUR PATH the
  binaries its rarer branches shell out to. And a throw inside `finally` REPLACES the pending
  exception, so the error you are shown is the cleanup, and the cause is gone.** Both halves
  were the same incident. `prefetch-yarn-deps`' wrapper prefixes only `nix-prefetch-git` and
  coreutils, but one entry in craig's 1039-line `yarn.lock` (`eris@github:CraigChat/dysnomia`,
  a `codeload…/tar.gz/` URL) takes its `downloadGit` branch, which packs the fetched repo with
  **`tar`** — absent from the press's systemd PATH, present in every dev shell, which is why
  the identical command exited 0 on the workstation and 1 on the box. What the receipt showed
  was none of that: the tool runs four download workers under one `Promise.all` and cleans up
  in a `finally`, so when one throws the other three keep writing into the temp dir the
  `finally` is deleting — `rm: cannot remove '/tmp/tmp.XXXX': Directory not empty` — and that
  throw destroyed the `spawn tar ENOENT` underneath it. **The masked error pointed at /tmp,
  which is not where any part of the fault was.** The rules: enumerate a wrapped tool's own
  subprocesses before putting it in a unit (`grep` its script for `exec`/`spawn` — the branch
  that bites is the one your input rarely reaches, and one line in a thousand is enough);
  declare those inherited binaries where the requirement can be READ (`REQUIRED_TOOLS` in
  `update-press.py`), refuse by name at the cheapest point rather than 30 minutes in; and when
  a tool reports a failure in its own cleanup, **suspect masking and re-run it in whatever
  mode has no cleanup** (`--builder` here) before believing one word of what it printed. The
  same shape as "ask the WORK for its own state": the observable was real, it was about a
  different event ([[craig-upstream-on-press]], measured 2026-09-04, three runs for three).
- **When an excerpt is the only thing a reader gets, size it for the sentence, not the
  screen.** The hold above truncated at 300 chars mid-message — `rm: cannot remove
  '/tmp/tmp.kMyzVLpQRP': ` and nothing after it — so the receipt named a path and hid the
  verb, and the diagnosis had to start over on the box. A held pin is rare by construction:
  its whole text costs nothing and is the entire budget a 2am reader has. Drop the noise
  instead of the tail (node's deprecation banner and stack frames went; the `Error:` line and
  the object dump stayed).

- **A guarantee that has to hold WHEN THE CODE FAILS cannot live in the code.** A trap does
  not survive SIGKILL, so "this always ends in a poweroff" written as `trap … EXIT` is a
  promise kept only on the paths that were already fine. Put it where the supervisor keeps
  it: measured on msa2 2026-09-05 against scratch transient units, `ExecStopPost` fires
  when `ExecStart` is SIGKILLed by its own `TimeoutStartSec` (`Result=timeout`) **and**
  when it exits non-zero (`Result=exit-code`) — so `manamesh-safe-stop` carries the verb
  in the unit and the script never shuts anything down (`modules/safe-stop.nix`; the
  estate already had the shape in `reaper-mission.service`'s always-ends-powered-off
  `ExecStopPost`). This matters exactly where the failure is silent: a stop that could
  block a poweroff makes the reaper's kill *silently not kill*, and its dark-probe then
  waits out the deadline and takes nas down with msa2 still holding the hard mount.
  Corollaries, all measured the same session:
  **a `systemd-run` transient unit gets NO PATH** on NixOS — the first probe died with
  `sleep: command not found` — so a detached command uses absolute paths or comes from a
  declared unit that has `path`; ⚠ and that absolute path is the **profile symlink**
  (`/run/current-system/sw/bin/dd`), never `readlink -f` of it — that resolves to the
  multi-call `coreutils` binary and destroys the `argv[0]` which is the only thing selecting
  the applet (measured 2026-09-05 on a device-fence probe: the bare-name and the readlink
  form each failed on BOTH arms of the test, identically, which reads exactly like the
  "denied" the probe was hunting — only a positive control caught it);
  **name the thing the forced command starts, not a store path**, so `authorized_keys` and
  `sudoers` stay byte-stable across rebuilds and a break-glass entry can be eyeballed
  against yesterday's — with a gate check that the two still agree *exactly*, because a
  drift makes sudo refuse and any auth do nothing;
  and ⚠ **an argument you do not understand is a refusal, never something to drop** —
  `manamesh-safe-stop reboot --dry-run` read `$1`, ignored the rest and **rebooted the
  machine**, on a command that deliberately has no dry run. Found by its own VM test on the
  first run it ever made ([[msa2-safe-reboot]]).
- **`RebootWatchdogSec` does not cover a hang in the kernel's device shutdown — the watchdog
  is stopped one step before it.** msa2's `systemctl reboot` with a PCI device wedged in a
  stuck driver probe (a D-state `bash` holding the device lock) hung in `device_shutdown()`
  for 17 min until a hand hit the power button, while `systemd-shutdown` had armed the
  SP5100 TCO for 10 min (measured 2026-09-05; source: `sp5100_tco` sets
  `watchdog_stop_on_reboot`, and `kernel_restart_prepare` runs the reboot notifiers BEFORE
  `device_shutdown`). The backstop the runbook counts on ends at the notifier chain. Two
  rules: a device in a wedged probe is a hard-power-cycle situation, not a reboot — say so
  before issuing the reboot, with someone at the rack; and a watcher on a reboot budgets
  for "never comes back" as a distinct outcome, not a long timeout (`hosts/msa2/dgpu.md`).

## Sessions & the task queue

- **The live queue is `docs/tasks/`** — one file per task, slug = identity, board via
  `tools/tasks.sh list`, format law in `docs/tasks/README.md`. Any branch whose work
  opens, advances or closes a task updates the task file in the same branch (`tasks.sh
  lint` before committing task changes).
- **In a design session the agent proposes and Daniel settles — nothing else closes a
  question.** Never write *settled*, *decided*, *agreed* or *done* about a question Daniel has
  not closed in his own words; keep his positions and the agent's proposals visibly separate,
  because a recap that merges them is how a proposal quietly becomes state; and a question he
  asked is not answered by a precedent, an ADR or a measurement — those are inputs to his
  decision, not the decision. **The session's product is the design in as few words as it
  survives**, not a record of how it was reached (Daniel, 2026-09-06, after a session that did
  all three: it folded his calls and its own proposals into one settled-sounding list, answered
  his open question by citing an ADR as though the precedent decided it, and closed with "does
  that hold?" — asking in form, finished in substance).
- **Sessions start at the board: `tasks.sh list --live`, then `tasks.sh next` and
  `tasks.sh brief` for the session you take.** Goals are lanes: at most one session
  `running` per goal (lint), sessions of different goals run in parallel in their own
  worktrees, and `active` means *being worked in a session* — not landing. **Landing stays
  one change at a time estate-wide, and that is a live fact, never a file's**: worktrees
  cannot see each other, so read `tools/estate-sync.sh` before merging (`WARN` = something
  is converging, staged, quarantined or a press is running; `UNKNOWN` = could not look,
  which is not OK). It is a hint by design — a check the repo could not override would be a
  risk, not a rule. Parked or absorbed intent is untrusted — its work restarts at
  re-verifying the premise, never at build.
- Work session-sized: one PR per session is the ideal shape. Oversized intents get split
  into queued tasks before work starts, not discovered mid-flight.
- When context grows heavy, write the handover *before* quality degrades: update the task
  file's Log (state, verified facts, exact next step), finish the smallest shippable unit,
  and prefer a fresh session over pushing on. Before a compaction, put the same handover
  in a scratchpad note and re-read it after.
- **A CURRENT count belongs in a command, not in prose — write how to count, not the
  number.** A tally is stale the day after it is written and nothing reds when it drifts:
  [[estate-nix-native]]'s Briefing said "twenty remain" while counting two services the
  previous session had already resolved, and the number read as authoritative because it was
  marked `[M]`. Measuring it once does not keep it true. Replace the tally with the grep that
  produces it, paste that day's output beside it as a *self-check that the reader ran it
  right* — never as the answer — and **run the command verbatim out of the rendered file
  before shipping it**, because an escaped-for-the-heredoc grep that no longer copy-pastes is
  a worse lie than the number. Two corollaries, both measured 2026-08-29: grep the field you
  mean (`^\s*image:.*@sha256:`, not a bare `@sha256:` — a COMMENT discussing a pin counted
  tts as unmigrated), and say what the count does NOT mean (image-shape complete is not
  at-final-shape; three pods were store-fed with a lane-1 session still ahead of them).
  A PROJECTION is different and safe to write down — an end state derived from decisions
  cannot drift the way a tally of today does.
- **A handover marks HOW each fact was established — read, measured, or inferred.**
  Line-number anchors tend to hold while behavioural claims tend to be wrong, and the
  next session's re-checking instinct is exactly backwards; marking the inferred ones as
  questions points its budget where the risk is.
- Exploration fans out to subagents (broad searches, audits, multi-file sweeps) so the
  main context receives conclusions, not file dumps. Known target → read it directly.
- Durable lessons land in the repo in the same PR that learned them: rule-shaped → this
  file; procedure-shaped → the relevant runbook/README/ADR.
- **Tasks are not docs.** A task file holds intent, state and provenance in transit;
  durable knowledge it learns lands in its `docs/README.md` home before the task closes,
  with the Log pointing at it. Nobody answers "how does this work" from `docs/tasks/`.

## Canon

- `docs/adr/` — decisions of record. `update-guide.md` — the current update posture
  (the old machinery retired, **the press** live — ADR-0073); read it before touching
  updates, don't re-derive it.
- `README.md` — the estate map: architecture, services, hosts, repo layout, ADR pointers.
  Session orientation starts here; the ADRs it cites are the truth.
- `docs/README.md` — the documentation map: where a doc lives (scope decides — service
  folder, code comment, ADR, central shelf, or chronicle), how docs are written
  (plain language first, one fact one home), and the estate graph (declared edges,
  materialized backlinks). Placing or moving any doc starts there.
- `new-service-onboarding.md`, `service-offboarding.md`, `new-user-onboarding.md` — the
  onboard/offboard guides (`implementation-checklist.md` is the historical build ledger,
  not live process).

## Repo cautions

- **`git checkout -- <file>` restores from the INDEX, not from HEAD.** Forcing a sad path is
  `sed`, `git add` (the flake reads the index), build, restore — and that restore silently
  keeps the sad-path edit if it was `git add`-ed (measured 2026-08-30: a toplevel was built
  and dry-activated with the forced firewall line still in, and the "restored" check stayed
  red). Restore with `git checkout HEAD -- <file>` and read the line back before the next build.
- **`git fetch` before you branch.** `origin/main` is a local ref, only as fresh as your
  last fetch — cut from a stale one and the branch silently omits merges already on the
  forge, including your own from earlier in the session.
- **On a NixOS box, verify a daemon's config where the UNIT reads it, not at its
  conventional `/etc` path** — which often does not exist. Measured 2026-08-23: msa2 has
  no `/etc/dhcpcd.conf` at all (dhcpcd runs `--config /nix/store/…-dhcpcd.conf`), so
  grepping `/etc` reported "no deny line" for `ve-*`/`vb-*` when the deny line was in fact
  present — a false negative that would have reboot-laned a landing needing no reboot.
  `systemctl show <unit> -p ExecStart --value` names the file the daemon actually parses.
  The trap is worst exactly when the answer decides a blast-radius question.
- **`journalctl --since` reads the BOX's timezone, and msa2 runs CEST while the Pis run UTC.**
  A UTC stamp passed bare to msa2's journalctl lands two hours early and returns nothing —
  five empty reads in a row on 2026-08-28 looked like "nothing failed" until `TZ=UTC` in
  front of the command found the failed unit at once. Prefix `TZ=UTC` on every remote
  journal read, and treat an empty journal window as unread until one line proves the
  window itself.
- Run `date -u` before writing any timestamp into docs, PRs or logs — never narrate time
  from memory or a plan.
- **A broken CI config is a pipeline that FAILED with no jobs and no `yaml_errors` — the
  API will not tell you what is wrong, but its CI-lint endpoint will, in one call.** A plain YAML scalar
  cannot contain `: ` — measured 2026-09-03 on watchpi's gate, where a one-line
  `if grep …; then echo "reconcile: a composite…"; fi` parsed as a nested map: the MR
  pipeline came back `status: failed`, `jobs` **empty**, `yaml_errors: null`, which reads
  exactly like a job that died with its log missing. `POST /projects/:id/ci/lint` with the
  file's content named it at once (`jobs:flake-check:script config should be a string or a
  nested array of strings`). Lint a CI edit against `POST …/ci/lint` BEFORE pushing, and write
  multi-command steps as a literal block (`- |`), which cannot be re-parsed.
- **A flake reads the git INDEX, not the worktree — and a gate piped into `tail` cannot
  fail.** `nix eval .#…toplevel.drvPath` on a tree with an un-`add`ed new file errors with
  "path … is not tracked by Git", and `… | tail -3` reported exit 0 over it (measured
  2026-08-27: a first eval "passed" without the new script it was meant to prove).
  `git add` before any local flake gate, and read the gate's exit, not its tail.
- **A babysit watcher watches for FAILURE with the same priority as success.** Every
  watcher enumerates its failure states (unit `failed`, a REFUSING/error line naming the
  awaited rev, a dead pipeline) and exits IMMEDIATELY on any of them with the journal
  attached — the timeout is the backstop for hangs, never the failure detector; a
  success-only poll turns every refusal into silence that looks like "still running".
  Run watchers in bash: zsh does not word-split unquoted `$var`, so `set -- $line`
  matching spins silently past a green gate. Merge race-safe and sha-pinned:
  `glab api -X PUT "projects/…/merge_requests/N/merge" -f squash=true -f sha=<head sha>`
  (`glab mr merge` fails wanting a SHA) — **and title the MR yourself**: `glab mr create
  --fill` on a branch with MORE THAN ONE commit titles it after the BRANCH, and the squash
  commit on `main` inherits that title as its whole message (measured 2026-08-30: `2f76e16`
  reads "exit lane1"; the narrative survived only in the MR body and the deleted branch's
  commits). Pass `--title` and `--description` explicitly whenever the branch carries two
  commits — and match verdicts on the right commit: a
  squash lands on main wrapped in a merge commit, so the squash sha never tips main —
  and the merge API HANDS you `squash_commit_sha`, the most convenient value and the
  wrong one (measured 2026-08-25: three sibling watchers read "waiting" while all three
  boxes were already publishing). Read the branch tip back instead. **A recovery
  watcher keys on an observation NEWER than the trigger** — a Gatus result stamped the
  same second as the reboot command is the previous state, and a watcher that accepted
  it declared the forge green four minutes before it was (measured 2026-08-27); see the
  failure first, or compare timestamps against the trigger. **And match the SIDE you mean,
  not the value** — a converge watcher grepping for the target sha went green on `applied
  bc780f7, deploy is d299615`, because the sha it waited for appears on both sides of the
  very comparison that says NOT YET (measured 2026-08-28, first tick). When a tool prints a
  comparison, the success condition is its verdict string (`estate in sync`), never an
  operand. **Keep the checker
  in its own FILE**, never inline `python3 -c '…'` inside a quoted script: the checker's
  own quotes terminate the shell's, and the watcher then writes syntax errors into its
  log at every tick while looking exactly like a watcher that is polling (measured
  2026-08-25 — twice in one session).
  A reusable watcher tool is queued: merge-watch.
- Updates: Renovate, the train and the pin-bot are retired (ADR-0073); **the press** is
  the mechanism. **The goal is that EVERYTHING autoupdates** (Daniel, 2026-08-29,
  ADR-0075 amendment) — path-ruled services like gitlab need *more* care, not less, and
  the **one exception is minecraft** (`app/minecraft/README.md`). Every recipe but minecraft
  declares a tracked tag and moves on every press (the walker, parts 1 and 2, 2026-09-03 —
  a name tag re-resolved, or the highest version tag matching a declared shape); the CI and
  Kestra YAML homes are [[press-recipe-versions]] part 3, and "days behind" is a
  **tradeoff the estate is paying down, not a state it wants** — read it as a gap, never as
  a settled preference. Details: `update-guide.md`.
