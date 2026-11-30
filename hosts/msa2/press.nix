# hosts/msa2/press.nix — the rebuilt press (ADR-0102), as far as it is built: part 1,
# part 2's four stations — of which a run on this box walks two — and part 3 whole, its start
# and every station to `main` opening.
# `manamesh-press-prepare.service` reads each repo's `main` with a token that cannot write,
# decides what an update moves — every flake input once, and every pin by the old press's
# rules, which `press-pins` (press/pins.py) runs as they are — and writes it into each repo
# as a commit of its own, kept on msa2 and pushed nowhere. It then
# builds every box's system from those commits on msa2, reads what each of the other boxes
# would build and fetch itself, fetches what msa2's store lacked of that, and keeps the run
# under /var/lib/manamesh-press — per repo the commit, per box the system and its view.
# A hand starts it — the wall's menu or `systemctl start` — and nothing else while the roster's
# schedule line is null, as it is since 2026-11-30; a calendar there gives it its timer again;
# `manamesh-press-report.service` pushes where part 1 stands to its Gatus row,
# `services_press-prepare`, after every run and every thirty minutes, and pages a hold of the
# press once on ntfy, at the roster's `pages` (press/report.py, A HOLD'S PAGE): every part's
# unit starts it when it ends, which an assertion below holds. A run and the reporter
# also write the press's entry on the hub's feed (press/feed.py), which hoststats relays as
# `press`: where the press stands, the part in flight with its walk — the stations a run
# goes through, press/walk.py — and each part's answer to "would you start now". The wall's
# menu draws it, and its taps start a part through update-control.nix,
# which is handed this module's `answerCommand` and `partUnits`. `press-pins` is a program of
# its own, which a run starts once, after the locks are written; it is on root's PATH too,
# for a walk by hand. A run fetches an image once: it hands that program the newest prepared
# update's commits, and the program answers an image's hash from there while msa2's store
# still holds the archive (press/pins.py, «A RUN FETCHES AN IMAGE ONCE»). How to start a run,
# read its record, change its schedule and fire its sad paths: press/README.md.
#
# `manamesh-press-stage@<update>.service` is part 2 as far as it is built (press/stage.py;
# ADR-0102's amendments of 2026-11-17): started by hand, it takes a prepared update — the one
# its instance names by the run that prepared it, or `newest` — reads the four repos' `main`
# with the SAME tokens that cannot write, puts the update's moves onto each `main` that has
# moved since and builds the six systems once more. Then it pushes each repo's commit to the
# press's own branch there, opens a merge request in each of the four, waits for their gates
# and stops — with the tokens that merge, which no other unit reads. Nothing is merged: a run
# closes its merge requests and deletes its branches as it ends. The program can do more —
# merge each commit as it is and close `main`, in its own entry and on both GitLabs
# (ADR-0102's amendment of 2026-11-18), and then read from every box, through the press's
# lane, that it staged the system msa2 built (the amendment of 2026-11-21) — and does it
# where its roster says so; this box's says `gates` (press/roster.nix, `through`), until
# the part has run whole. `manamesh-press`, on root's PATH, is the hand's: `lift` opens
# `main` again and takes a hold away — with an update staged it reads the boxes first, and
# marks the update live once each has booted it — and `boxes` asks every box what it
# booted, staged and applied, and changes nothing. The wall's menu starts part 2 too, on the
# update its row showed (`partUnits` below; [[press-stage]]) — and only where the roster lets
# a run walk the part whole: every program here is handed the roster's `through` as
# PRESS_THROUGH, and the part's answer to the wall says no while it is anything but `stage`
# (press/feed.py, PART 2'S ANSWER). A hand's start is not held to that.
#
# `manamesh-press-live.service` is part 3, built whole since 2026-11-25 (press/live.py; ADR-0102's
# amendments of 2026-11-23 to 2026-11-25): it asks every box and the backup box, stops msa2's
# services through the estate's one stop (modules/stop-pods.nix), judges the stop's own receipt,
# takes every snapshot the nightly jobs take but the forge's — by those jobs' own units — then
# reboots each box the roster has before this one, nas and then kopia, through the press's lane,
# which starts their safe stop, each read back on the system it was to boot; then this box
# through its own safe stop, which ends the run waiting to be carried on. Once msa2 is back,
# `manamesh-press-carry-on.timer` starts the unit again for that run, which reads msa2 back,
# waits for the estate to turn green — asked of press/estate.py, the one place that knows how —
# reboots nixci, wallbee and forgebee in turn through the lane, wallbee after a beat that lets
# the wall say it goes dark, and opens `main` by the lift's own work, which marks a staged update
# live. Its stop step starts the services again once no snapshot runs and every box it sent a
# reboot is back, however a run that ended before msa2's reboot ended; after msa2's reboot its
# boot has started them. A hand starts it, and the wall does on an update every box has staged
# (press/feed.py, PART 3'S ANSWER).
#
# The old press's units went on 2026-11-15 and its file on 2026-11-28: the rules that decide what
# an update moves live in press/rules.py, which `press-pins` runs and this file's build tests
# ([[press-rules-own-file]]), and what its module still declared for the rebuilt press — the
# two older merge tokens, the reboot lane's key, kopia's and nixci's host keys — is declared here.
#
# Why this shape:
#   * The roster (press/roster.nix) is the one list of the press's repos and boxes. The program
#     is handed it as a file and names none of them, and the later parts read the same list.
#   * The build runs as root in THIS unit's cgroup — root's `nix build` opens the store itself,
#     with no daemon in between — so the cache builder's containment binds here as it does
#     there, and is taken from that unit by reference: the memory caps and the cores are sized
#     together (hosts/msa2/nixcache.nix, `localBuildCores`), and one home keeps them together.
#     They are sized for ONE build, so a run and the cache builder take turns on msa2's one
#     build lock, whose path that module resolves once and the roster hands on (`runCeilingS`,
#     below, for the numbers).
#   * The suites run HERE, at the build, on the units' own PATH (the old press's rule, kept: a
#     tool the unit lacks must fail the build, not the first run). msa2's system holds this
#     package, so the forge gate's flake-check runs them on every pipeline.
#   * Part 2's unit is a TEMPLATE, and its instance is the update (Daniel, 2026-11-17: an
#     update is named by hand as `manamesh-press-stage@newest` or `@<run>`). A oneshot takes no
#     argument but its instance, and the wall's start will name the update its row showed
#     ([[press-stage]]): one unit, whoever starts it, and the journal says which update. It is
#     handed the roster part 1 is handed, and nothing of its own: the same repos, tokens,
#     boxes, state folder and build lock.
#   * A repo's GitLab is read off its address, here, once (`gitlabOf`): the roster the
#     program is handed names the API to ask and the project there for every repo, and the
#     file of the token that merges. The estate has two GitLabs, and the program spells
#     neither. Part 1 is handed the same roster and reads none of that.
#   * The roster msa2 renders is loaded HERE, at the build, by the program's own loader
#     (`press-roster-loads`, below). The suites walk rosters of their own, so a key this file
#     writes and the loader does not know would pass every one of them and stop the next
#     morning's run of part 1 at its first line.
#   * The schedule is ONE line (press/roster.nix, `schedule.prepare`; Daniel, 2026-11-15: the
#     cadence is not fixed and is easily changed). The timer runs on it and the reporter is
#     handed the same line, from which it asks systemd when a run was due — so the row's
#     lateness is no number that a change of cadence would leave behind. It ends in UTC, by an
#     assertion below: report.py's header says what any other reading costs. It is null since
#     2026-11-30 (Daniel: part 1 does not run by itself at all): this box then declares no timer,
#     the build parses no calendar, and the reporter counts no run late.
#   * EVERY BOX IS ASKED THROUGH ONE LANE, and its command is made here, once (`laneOf`):
#     ssh onto the lane's one user with the lane's key at the address this box pins that
#     box's host key for — so an address the press dials is, by construction, one whose key
#     is pinned — and, for this box itself, the lane's own status script, started with no
#     login. That script is estate-lib's (reboot-lane.nix, imported below with the lane NOT
#     enabled: no user, no key, no door onto msa2), handed the deploy loop's state folder,
#     so all six boxes answer in one format and the program spells no box, no address and
#     no key (press/boxes.py).
#   * A box's view is asked of the one cache every box trusts, under that cache's key alone
#     (press/prepare.py's header says why msa2's own cache is not in the question). The key is
#     estate-lib's — the one the boxes' own Nix is set to trust (nix-cache.nix) — resolved
#     here, at eval, so the press and the boxes cannot come to disagree about it. The box
#     this roster is rendered on is the store itself and gets no view: told by its host name.
{ config, lib, pkgs, estate-lib, ... }:
let
  cfg = config.manamesh.press;
  roster = import ./press/roster.nix;

  # A read of a repo waits out a dark forge, bounded — the estate's bound, which lives in
  # modules/deploy-pull/forge-retry.sh as its two defaults. They are spelled once more here
  # because that file is bash; the assertion below holds the two spellings together.
  fetchRetries = 16;
  fetchWaitS = 30;
  retrySrc = builtins.readFile ../../modules/deploy-pull/forge-retry.sh;

  secretPath = name: config.sops.secrets.${name}.path;

  # The stage marker — the line in a commit's message that makes a box stage a landing and not
  # switch to it — has one text in two homes: deploy-pull's, which msa2, nas and kopia read,
  # and estate-lib's, which nixci, forgebee and wallbee read. Part 1 writes it into the commit
  # it makes for every repo, so the two are held together here too, by an assertion below.
  pressNote = import "${estate-lib}/press-note.nix" { inherit pkgs; };

  # How long a copy of an input that trails its home is asked again before the run gives the
  # input up by name (press/roster.nix, `copies`): the old press's ten minutes, twenty seconds
  # apart — "a push mirror lands in seconds; ten minutes is a broken one".
  copyWaitS = 600;
  copyPollS = 20;

  # The press's state folder: the unit's StateDirectory, and the one spelling every reader of
  # it is handed — the roster, the reporter, the feed's program, and hoststats through
  # `feedFile` below.
  stateName = "manamesh-press";
  stateDir = "/var/lib/${stateName}";

  # The one cache whose key every box of the estate trusts: Nix's own default substituter,
  # and the key estate-lib hands every box (nix-cache-settings.nix).
  upstream = {
    url = "https://cache.nixos.org";
    public_key = (import "${estate-lib}/nix-cache-settings.nix").publicKey;
  };

  # Part 1's schedule, the one line the timer and the row's lateness both read — or null, and
  # part 1 has no timer and no run is ever late (the roster says why).
  schedule = roster.schedule.prepare;

  # WHEN THE ESTATE LAST WENT LIVE ON AN UPDATE, until the rebuilt press has taken one live:
  # the old press's last run ended green at this second (`updated` in its record on msa2,
  # read 2026-11-15). The wall's chip counts the days since the estate last took an update
  # from `stands.live` on the press's entry, which part 3 will write; until it does, this is
  # the one value there is — `run` is null in it, since no update of the rebuilt press has
  # gone live. It seeds <state>/stands.json ONCE: tmpfiles copies the file only where none
  # is, so a later part's write is never touched. The seed goes when part 3 writes its own
  # ([[press-backup-and-reboot]]); press/README.md, «Where the press stands».
  standsSeed = pkgs.writeText "press-stands-seed.json" (builtins.toJSON {
    schema = "press-stands/v1";
    live = { at = "2026-11-09T00:27:50Z"; run = null; by = "the old press"; };
  });

  # The watch-tower's push door (Gatus :8080 on its mesh address; no DNS record, so by its
  # address — nixcache-reporter.nix's idiom), and the row this module's reporter pushes to.
  gatus = "100.94.182.150";
  rowKey = "services_press-prepare";

  reportConfig = pkgs.writeText "press-report.json" (builtins.toJSON {
    schema = "press-report/v3";
    state_dir = stateDir;
    inherit schedule;
    # A run started by the timer begins within seconds of its time, and one caught up after a
    # boot within seconds of the timers; an hour is what a slow boot may take, not a cadence.
    grace_s = 3600;
    push_url = "http://${gatus}:8080/api/v1/endpoints/${rowKey}/external";
    # Declared in health-publisher.nix, co-imported on msa2 (the reporters' shared token).
    token_file = config.sops.secrets.GATUS_PUSH_TOKEN.path;
    # Where a hold's page goes (press/report.py, A HOLD'S PAGE): the roster's address, which
    # checks.ntfy-door holds to a door that takes a page. ntfy takes it with no login, as
    # every publisher on the mesh does.
    pages_url = roster.pages;
  });

  # HOW A PART'S UNIT TELLS THE REPORTER IT ENDED — one spelling, which part 1's unit carries,
  # part 2's inherits and an assertion below holds every part's unit to. The reporter writes
  # the wall's entry anew and pages a hold only when it runs, so a part whose unit did not
  # start it would leave the wall behind and a hold of its own unpaged until the timer's next
  # pass, up to thirty minutes later. `restart`, not `start`: a report in flight read the
  # status before the run wrote its ending, and a start would join it. The `-`: a poke that
  # systemd turns down — the box is going down — must not make a run that ended well a failed
  # unit; the reporter's own timer comes round within thirty minutes.
  reporterPoke = "-${config.systemd.package}/bin/systemctl restart --no-block manamesh-press-report.service";

  # A RUN'S CEILING, and its wait for msa2's build lock (hosts/msa2/nixcache.nix, `buildLockLib`,
  # says why there is one lock: the cache builder builds on this box under the same caps, and
  # the two take turns — Daniel, 2026-11-16).
  #   * Six hours end a run, as its unit's start timeout: the backstop for a build that hangs,
  #     and the one bound on an image that a build fetches and that trickles (prepare.py's
  #     header says why no watchdog sits on the build). msa2's own stage of an eleven-day move
  #     took 21 minutes ([[host-nix-scheduler-memory]]), and a run must be over before the next
  #     day's. The cache builder waits longer than this for the lock, by the assertion below:
  #     a run cannot outlive that wait, so the builder never gives up on a run that is healthy.
  #   * Two hours a run waits for the lock, then it ends `not prepared` by name with nothing
  #     read or built: a cold Surface kernel, the builder's longest job on record, takes about
  #     twenty minutes on this box (nixcache.nix's header), and four of the six hours stay
  #     for the run itself.
  runCeilingS = 6 * 60 * 60;
  buildWaitS = 2 * 60 * 60;

  # PART 2'S WAIT FOR ITS GATES (press/stage.py, THE GATES). The old press's three numbers,
  # each with the reason it had there (the old press's file, `GATE_POLL_S`):
  #   * Every twenty seconds a run reads each gate, and each `main`.
  #   * Thirty minutes with nothing running and nothing changing in any of a run's gates end
  #     it by name: no job waits that long for a free slot on a runner that is there.
  #   * Three hours from a run's first push end it by name whatever its gates do — the
  #     backstop for a hang. A job that runs is bounded by its gate's own `timeout:`; the
  #     slowest gate on record is manamesh's at 88 minutes (pipeline 4238, 2026-10-31).
  # A run waits for msa2's build lock first and for its gates after, and its unit must
  # outlast both and the merge's own wait (`mergeAwayS`, below): the assertion below holds
  # them together, with `firstBuildsS` left for the builds of the first round.
  gatesPollS = 20;
  gatesQuietS = 30 * 60;
  gatesCeilingS = 3 * 60 * 60;

  # PART 2'S MERGE (press/stage.py, THE MERGE). Fifteen minutes, in all, a run waits at its
  # merge for a GitLab that does not answer — across every call of the station, the closing
  # of `main` among them — and then ends by name: with nothing merged while nothing is, with
  # a hold after its first merge. Sized for what the estate has to expect (Daniel,
  # 2026-11-18: the home's line drops for a few minutes at night), for a GitLab that
  # restarts (76 s) and for msa2's own reboot (about six and a half minutes, 2026-08-15).
  # The old press waited thirty for a GitLab that its own staging had restarted under the
  # merge; this press stages after the merge. The assertion below holds it into the run's
  # ceiling with the gates' wait, where the builds of the first round have what is left.
  mergeAwayS = 15 * 60;
  # The builds of a run's first round: 29 minutes for all six on 2026-11-16, msa2's own
  # nineteen of them.
  firstBuildsS = 45 * 60;

  # PART 2'S READ OF EVERY BOX (press/stage.py, EVERY BOX STAGES; Daniel's calls of
  # 2026-11-20 and 2026-11-21):
  #   * Every thirty seconds each box is asked what it staged — the old press's cadence
  #     down the same lane, whose user lingers on every box for exactly that reason
  #     (estate-lib's reboot-lane.nix).
  #   * Twenty-five seconds one ask may take: ssh gives up on a connection after ten, and
  #     the rest is the box's own answer.
  #   * Five hours from the FIRST merge, one clock (Daniel, 2026-11-23): the wait for the
  #     estate's own gate on main, which the other repos merge after (press/stage.py, THE
  #     MERGE), the merges after it and every box's stage; then the press holds at that
  #     gate, or at every box that has not staged. That gate takes 16 to 88 minutes for an
  #     update, and until the hosts' quiet hours are gone a merge whose poke a box dropped
  #     is staged when its timer comes round at 06:00 UTC ([[quiet-hours-removed]]): three
  #     hours would hold the press for a box that is only waiting.
  #   * At its SECOND failed try of the update's commit a box that keeps trying holds the
  #     press (Daniel, 2026-11-20: «the second it is.»): a download that broke fails one
  #     tick and passes the next, fifteen to thirty minutes later.
  stagePollS = 30;
  stageAskS = 25;
  stageCeilingS = 5 * 60 * 60;
  stageTries = 2;

  # PART 2'S UNIT lives for as long as its waits add up to — eleven hours (Daniel,
  # 2026-11-21, told that «about nine» had left out the wait for msa2's build lock): the
  # lock, the builds of the first round, the gates, the merge up to its first merge, and
  # the one clock from there — the wait for the estate's own gate on main, the merges
  # after it and the boxes (Daniel, 2026-11-23: one clock, the unit's hours kept). Each wait
  # ends by name before the unit does; a run its unit ends is a failed unit, which pages,
  # and one it ends after the merge is a hold. msa2's build lock is NOT held that long:
  # the run ends its own builds at `runCeilingS` from its start — part 1's ceiling, and
  # the number the cache builder outwaits (the assertion below) — so the three numbers of
  # the lock keep their order for both parts (press/stage.py, THE BUILDS' BOUND).
  stageUnitCeilingS = buildWaitS + firstBuildsS + gatesCeilingS + mergeAwayS + stageCeilingS;

  # PART 3'S STOP (press/live.py, WHAT IT IS HANDED): the estate's one stop as
  # modules/stop-pods.nix declares it on this box — its unit, its progress file, the units it
  # keeps up as eval resolved them — and two waits read off the units themselves, never typed:
  # the stop module's own rule for two numbers that must agree. A run waits for the stop as
  # long as the stop's unit may run, and a margin for its receipt; the unit's stop step waits
  # for the units it starts again as long as the slowest of them may take to start — a pod's
  # 300 s, a container's three minutes (measured off msa2's evaluation, 2026-11-23) — and a
  # margin. A unit that declares none rides systemd's compiled-in DefaultTimeoutStartSec, 90 s
  # (the stop module's `systemdDefaultStopSec` says the same of the stop side). A form this
  # file cannot read throws, rather than dropping out of the max.
  liveUnit = "manamesh-press-live.service";
  stopUnit = "manamesh-stop-pods.service";
  spanS = what: v:
    let
      s = toString v;
      m = builtins.match "([0-9]+)(s|min)?" s;
    in
    if m == null
    then throw "hosts/msa2/press.nix: ${what} declares TimeoutStartSec=${s}, which part 3's waits cannot read — write it as seconds or whole minutes"
    else lib.toInt (builtins.elemAt m 0) * (if builtins.elemAt m 1 == "min" then 60 else 1);
  liveStopWaitS = 30 + spanS stopUnit
    config.systemd.services.${lib.removeSuffix ".service" stopUnit}.serviceConfig.TimeoutStartSec;
  liveStartWaitS = 30 + lib.foldl' lib.max 0 (map
    (u: spanS u (config.systemd.services.${lib.removeSuffix ".service" u}.serviceConfig.TimeoutStartSec or 90))
    config.manamesh.stopPods.units);

  # PART 3'S SNAPSHOTS (press/live.py, THE SNAPSHOTS): the backup jobs' one table
  # (modules/backup-jobs.nix), read here once. A job that lives on forgebee is left to that
  # box's own turn, whose reboot unit stops the forge and takes its snapshot right before the
  # box goes down (ADR-0102, decisions 5 and 6; [[forgebee-in-the-press]]); part 3 takes every
  # other — a job whose service the stop keeps up first and alone, since it stops and starts
  # that service itself (ntfy's, the pager), and the rest side by side. The units are
  # hosts/msa2/backups.nix's, spelled once here and held by an assertion below to what this box
  # declares; the stamps' folder is theirs, read off them.
  backupJobs = config.manamesh.backups.jobs;
  backupLeft = lib.attrNames (lib.filterAttrs (_: job: job.forgebeePaths != [ ]) backupJobs);
  backupTaken = lib.attrNames (lib.filterAttrs (_: job: job.forgebeePaths == [ ]) backupJobs);
  backupFirst = lib.filter (svc: lib.elem svc config.manamesh.stopPods.keepUp) backupTaken;
  backupRest = lib.filter (svc: !(lib.elem svc config.manamesh.stopPods.keepUp)) backupTaken;
  backupUnitOf = svc: "kopia-backup-${svc}";
  backupStamps = lib.unique (map
    (svc: config.systemd.services.${backupUnitOf svc}.serviceConfig.StateDirectory or null)
    backupTaken);
  # Three numbers no unit declares. The spacing is Daniel's for the old press's 5.4 —
  # 2026-08-22, "overlap fine", one minute down to 20 s — kept for part 3 (D2 of #54); the bound
  # is the old press's on all of its backups, 90 minutes (its file's BACKUP_MAX_S), a
  # backstop for a job that hangs: last night's jobs took 1 to 46 s each (msa2's journal,
  # 2026-11-23); and the patience with the backup box is the jobs' own pre-flight, 24 asks ten
  # seconds apart (hosts/msa2/backups.nix), which part 3 asks before it stops anything (D1).
  backupSpacingS = 20;
  backupBoundS = 90 * 60;
  backupAskS = 240;

  # THE LIFT, by its name on root's PATH (`manamesh-press`, below): what a hold in the
  # press's entry says lifts it, and what the wall prints (the design sitting's stills,
  # 2026-11-15, drew this very line). And the command a hand asks every box with.
  liftCommand = "manamesh-press lift";
  boxesCommand = "manamesh-press boxes";

  # THE LANE ONTO A BOX (the header): the command that asks it for its status. The address
  # is the one this box pins the other's host key for (`programs.ssh.knownHosts.<box>-mesh`
  # — hosts/msa2/backups.nix for nas, forgebee and wallbee, below for kopia, nixci and
  # probepi), so no address is typed here and none is dialled without a pinned key; an
  # assertion below refuses a box with no such pin. Only the lane's key is offered, to a
  # host whose key must match, with no question asked of anyone.
  laneKey = config.sops.secrets.reboot_trigger_key.path;
  pinOf = name: config.programs.ssh.knownHosts."${name}-mesh" or null;
  # The lane says two words (estate-lib's reboot-lane.nix): `status`, and `reboot`, which part 3
  # sends each box it reboots through the lane — every one but this box, whose reboot is part 3's
  # own ([[press-carries-on-after-msa2]]). What the word does is the box's: on nas and kopia it
  # starts their safe stop (`rebootUnit`, each host's configuration.nix; checks.safe-stop-invariants).
  laneSays = name: word: [
    "${pkgs.openssh}/bin/ssh"
    "-o" "BatchMode=yes"
    "-o" "StrictHostKeyChecking=yes"
    "-o" "IdentitiesOnly=yes"
    "-o" "ConnectTimeout=10"
    "-i" laneKey
    "reboottrigger@${builtins.head (pinOf name).hostNames}"
    word
  ];
  laneOf = name:
    if name == config.networking.hostName
    then [ "${config.manamesh.rebootTrigger.scripts.status}" ]
    else laneSays name "status";
  rebootOf = name: if name == config.networking.hostName then null else laneSays name "reboot";

  # PART 3'S REBOOTS (press/live.py, THE REBOOTS): how long a box may take to come back from the
  # reboot part 3 sent it, and how often it is asked meanwhile — the old press's numbers for its
  # nas and kopia reboots (its file's WAVE_MAX_S and WAVE_POLL_S), kept by Daniel (2026-11-24,
  # D2 of [[pi-consolidation]] #55: «20m is ok»). Both were dark about a minute in the hand round
  # of 2026-11-21 (kopia 68 s, nas 49 s); the runbook budgets a watcher at twelve minutes, and a box
  # that never comes back is a bound's end, named. A box is asked before its reboot eight times, a
  # poll apart, before it is given up (live.py, BEFORE_TRIES); each ask is the lane's own bound,
  # `stageAskS`. So a box's turn takes at most its bound and ten asks with their polls — the unit's
  # time below counts it for every box part 3 reboots before this one. Handed as a default, never as
  # a fixed value, as `estateFirstS` below (Daniel, 2026-11-26, at #64's proof: *"Show it at
  # kopia"*): a drill shortens it with a runtime drop-in on the unit, which lives until this box's
  # own reboot — so for nas and kopia alone; the run carried on after the boot reads its bounds
  # afresh — and nothing here sets another.
  rebootBoundS = 20 * 60;
  rebootPollS = 15;
  # A BOX'S OWN WAY DOWN (press/live.py; Daniel, 2026-11-26, D1 of [[pi-consolidation]] #64: «A»):
  # while the reboot unit a box's lane names is at work — nixci waits out a self-update tick and
  # drains a CI job, up to 45 and 130 minutes (its modules/kernel-reboot.nix); forgebee waits out a
  # tick and the nightly snapshot, then takes the forge's, inside its unit's 90 minutes (its
  # modules/kopia-backup.nix) — part 3 waits for it, up to three hours from the send; the 20
  # minutes above then count from the last ask that found it at work. A box's turn holds both.
  rebootUnitBoundS = 3 * 60 * 60;
  rebootTurnS = rebootUnitBoundS + rebootBoundS + 10 * (rebootPollS + stageAskS);
  # Before anything stops, every box the run reboots is asked those eight times as well (live.py,
  # EVERY BOX FIRST): at most ten asks with their polls each, which the unit's time counts too.
  everyBoxS = lib.length roster.boxes * 10 * (rebootPollS + stageAskS);

  # PART 3'S OWN REBOOT (press/live.py, THE PRESS'S OWN REBOOT; [[pi-consolidation]] #56): this
  # box goes down through its safe stop, which part 3 starts itself — by the unit's name in
  # modules/safe-stop.nix, which checks.safe-stop-invariants holds the press to (`ownRebootUnit`,
  # an option below) — and is given that unit's own start bound and a minute to be on its way
  # down: past it the run says it never went down. Its turn before the shutdown takes the run is
  # its asks and that wait (`ownTurnS`). The run is carried on after the boot in its own unit
  # (THE CARRY-ON), whose run reads this box back within the reboots' bound and then waits for
  # the estate to turn green (`carryOnS`).
  ownRebootUnit = "manamesh-safe-reboot.service";
  ownDownS = 60 + spanS ownRebootUnit
    config.systemd.services.${lib.removeSuffix ".service" ownRebootUnit}.serviceConfig.TimeoutStartSec;
  ownTurnS = 10 * (rebootPollS + stageAskS) + ownDownS;
  carryOnS = rebootBoundS + 10 * (rebootPollS + stageAskS) + greenBoundS + greenPollS + 60
    + rebootsAfter * rebootTurnS + wallBeatS + openS;

  # PART 3'S GREEN (press/live.py, THE ESTATE TURNING GREEN; press/estate.py, the one place that
  # knows how): every row's newest result on the watch-tower's Gatus, one a row, at the address
  # its reporter pushes to (`gatus`, above), asked every thirty seconds — the old press's cadence
  # for the same wait — for fifty minutes (Daniel, 2026-11-24, D3 of #56: «50min»). msa2's GitLab
  # is away from part 3's stop until msa2's boot, and forgebee's half-hourly update that fails
  # inside the absence keeps its row red until its next tick: 27 minutes on 2026-11-23.
  gatusStatuses = "http://${gatus}:8080/api/v1/endpoints/statuses?page=1&pageSize=1";
  greenBoundS = 50 * 60;
  greenPollS = 30;
  # PART 3'S START (press/live.py, THE ESTATE FIRST; [[press-refuses-on-red]]): the same question,
  # asked at the same cadence before any box is asked and before anything stops, waited on for
  # thirty minutes — the old press's bound for the same wait (ADR-0073's amendment of 2026-11-06;
  # Daniel, 2026-11-26, D4 of [[pi-consolidation]] #62: «as recommended») — then the run ends
  # `not live` with nothing touched. Handed as a default, never as a fixed value: a drill shortens
  # it with a runtime drop-in on the unit (`systemctl edit --runtime`, `Environment=`), as the old
  # press's ESTATE_WAIT_S was (D7), and nothing here sets another.
  estateFirstS = 30 * 60;
  ownAt = lib.lists.findFirstIndex (b: b.name == config.networking.hostName) null roster.boxes;
  rebootsBefore = if ownAt == null then 0 else ownAt;
  rebootsAfter = if ownAt == null then 0 else lib.length roster.boxes - ownAt - 1;

  # PART 3'S LAST STEPS (press/live.py, THE BOXES AFTER THE PRESS'S OWN, THE WALL'S OWN BOX and
  # MAIN OPENS; [[pi-consolidation]] #59). Once the estate is green the run reboots the boxes
  # after this one, in the roster's order, as any box — the reboots' bound each — then opens
  # `main` by the lift's own work, which waits for a GitLab that does not answer as the merge
  # does (`mergeAwayS`): the forge's GitLab serves again some four minutes after forgebee is
  # back (measured 2026-11-25, [[forgebee-in-the-press]]). Before the wall's box goes down its
  # station says so and waits thirty seconds (Daniel, 2026-11-25, D2 of #59): the page on the
  # wall asks the hub every five seconds, and a run's end reached the wall 14 s after it on
  # 2026-11-15 (app/hub/README.md), so the page draws its calm line before the reboot takes it.
  wallBeatS = 30;
  openS = mergeAwayS + 6 * stageAskS + 60;

  # The roster's boxes, in its order, and this box: handed to every program that answers for a
  # part or writes the press's entry, beside `through`, so that the wall's third row can name the
  # box part 3 is built as far as without a file of the press spelling one (press/feed.py,
  # PART 3'S ANSWER).
  feedBoxes = lib.concatStringsSep " " (map (b: b.name) roster.boxes);

  # A repo's GitLab, read off its address: `https://<host>/<group>/<project>.git` is asked
  # at `https://<host>/api/v4` about the project `<group>/<project>`. null for an address of
  # another shape, which the assertion below refuses.
  gitlabOf = url:
    let m = builtins.match "(https://[^/]+)/(.+)\\.git" url;
    in if m == null then null else {
      api = "${builtins.elemAt m 0}/api/v4";
      project = builtins.elemAt m 1;
    };

  rosterFile = pkgs.writeText "press-roster.json" (builtins.toJSON {
    schema = "press-roster/v11";
    state_dir = stateDir;
    # A prepared update is kept seven days (Daniel, 2026-11-14; ADR-0102's amendment).
    keep_days = 7;
    cores = config.manamesh.nixcache.localBuildCores;
    fetch_retries = fetchRetries;
    fetch_wait_s = fetchWaitS;
    build_lock = config.manamesh.nixcache.buildLock;
    build_wait_s = buildWaitS;
    # Where a run of part 2 ends its own builds, counted from its start (`stageUnitCeilingS`).
    build_ceiling_s = runCeilingS;
    # What a run writes into the commit it makes for each repo, and how it treats an input
    # that is read from two places (`pressNote` and `copyWaitS`, above; press/roster.nix).
    marker = config.manamesh.deployPull.pressStageMarker;
    inherit (roster) committer copies;
    copy_wait_s = copyWaitS;
    copy_poll_s = copyPollS;
    # The program that decides the pins — started by a run as a child, once, after the locks
    # are written — and the roster's own rule for a pin that is in two repos.
    pins = {
      command = [ "${press-prepare}/bin/press-pins" ];
      inherit (roster.pins) same;
    };
    # What a hand holds back, each line null or its reason (press/roster.nix, `holds`): the
    # program's own loader refuses a hold without one, where this box's system is built
    # (`press-roster-loads`, below).
    holds = { inherit (roster.holds) update gitlab; };
    inherit upstream;
    # Part 2's wait for its gates: the roster's branch and rounds, and the three numbers
    # above (`gatesPollS`).
    gates = {
      inherit (roster.gates) branch rounds;
      poll_s = gatesPollS;
      quiet_s = gatesQuietS;
      ceiling_s = gatesCeilingS;
    };
    # How far a run of part 2 walks on this box — the roster's one line — and its merge: how
    # long it waits for a GitLab that does not answer, and the command that opens `main`.
    inherit (roster) through;
    merge = {
      away_s = mergeAwayS;
      lift = liftCommand;
    };
    # Part 2's read of every box (`stagePollS`, above).
    stage = {
      poll_s = stagePollS;
      ask_s = stageAskS;
      ceiling_s = stageCeilingS;
      tries = stageTries;
      boxes = boxesCommand;
    };
    repos = lib.mapAttrs
      (_: r: {
        inherit (r) url;
        branch = r.branch or "main";
        token_user_file = secretPath "${r.token}_user";
        token_file = secretPath r.token;
        # For part 2: the repo's GitLab, the token that merges there, and the rule its
        # `main` has there while it is open.
        inherit (gitlabOf r.url) api project;
        merge_token_file = secretPath r.merge_token;
        open = { inherit (r.open) push merge; };
        # Whether its boxes take a merge only once its own gate has passed on `main`.
        gated_main = r.gated_main or false;
      })
      roster.repos;
    boxes = map
      (b: {
        inherit (b) name repo;
        attr = b.attr or "nixosConfigurations.${b.name}.config.system.build.toplevel";
        # The box whose store this is takes nothing from it, so it has no view to read.
        own_store = b.name == config.networking.hostName;
        # A box that takes msa2's build whole has none either (press/roster.nix, `prebuilt`).
        prebuilt = b.prebuilt or false;
        # The command that asks it what it booted, staged and applied (`laneOf`), and the one
        # that sends it its reboot — none for this box (`rebootOf`).
        lane = laneOf b.name;
        reboot = rebootOf b.name;
        # For the wall: what its reboot takes away, and whether it is the wall's box or the
        # watch-tower's (press/roster.nix, FOR THE WALL).
        away = b.away or null;
        wall = b.wall or false;
        watch = b.watch or false;
      })
      roster.boxes;
  });

  # The nix this box itself runs: the same commit gives the same system path on msa2 and on the
  # box (measured 2026-11-14), and that was measured with the hosts' own nix.
  pressTools = [ pkgs.git config.nix.package pkgs.coreutils ];

  # What a NixOS service's PATH holds before a wrapper adds anything (measured on msa2
  # 2026-09-14, on a unit of the old press: coreutils, findutils, gnugrep, gnused, systemd): the
  # suite runs on the tools above and these, and nothing else. The sandbox's own PATH is richer
  # than a unit's — a self-test of the old press called `sh`, passed the build and failed its
  # unit at msa2's activation (f54169b, `FileNotFoundError: 'sh'`), which rolled the landing
  # back.
  servicePath = [ pkgs.coreutils pkgs.findutils pkgs.gnugrep pkgs.gnused config.systemd.package ];
  unitPath = lib.makeBinPath (pressTools ++ servicePath);

  # The reporter asks systemd about the schedule (`systemd-analyze calendar`): the systemd
  # this box runs, the one its timer is run by.
  reportTools = [ config.systemd.package ];
  reportPath = lib.makeBinPath (reportTools ++ servicePath);

  # WHAT THE PINS' WALK RUNS (press/pins.py, which runs the press's rules, press/rules.py): the
  # tools those rules call, as their own list names them (`REQUIRED_TOOLS`, which says what
  # each is for) — the two image and source prefetchers, yarn's, the `tar` yarn's needs from its
  # caller's PATH, gpgv for GitLab's signature on a runner release, and `manamesh-follow`,
  # under which every download runs. `nix` is this box's own, as for the builds; it brings
  # `nix-hash` and `nix-prefetch-url`. The program refuses to walk when one is missing, and its
  # suite holds this list to the rules' own where the system is built — so a tool the walk
  # lacks fails the build.
  follow = import ../../modules/follow { inherit pkgs; };
  pinsTools = [
    config.nix.package
    pkgs.git
    pkgs.coreutils
    follow
    pkgs.nix-prefetch-docker
    pkgs.nix-prefetch-git
    pkgs.prefetch-yarn-deps
    pkgs.gnutar
    pkgs.gnupg
  ];
  # What the walk sees when a run starts it: its own tools ahead of the unit's.
  pinsPath = lib.makeBinPath (pinsTools ++ pressTools ++ servicePath);
  # GitLab's release key for nixci's runner: the armored key as GitLab publishes it ships beside
  # the rules, reviewable (press/gitlab-runner-release-key.asc); gpgv reads only a binary
  # keyring, so it is dearmored here once. The rules pin its fingerprint (RUNNER_KEY_FPR), and
  # their self-test reads this keyring for exactly that key.
  runnerKeyring = pkgs.runCommand "gitlab-runner-release-keyring"
    { nativeBuildInputs = [ pkgs.gnupg ]; } ''
      gpg --homedir "$TMPDIR" --dearmor < ${./press/gitlab-runner-release-key.asc} > $out
    '';

  # WHERE AN IMAGE'S ARCHIVE IS IN THE STORE is asked of nixpkgs' own `pullImage`, with one
  # text (press/image-paths.nix) that two readers evaluate: the pins' program on msa2, once a
  # walk, and this module, here — over a pin that is no image, with this system's own nixpkgs.
  # The program's suite cannot evaluate nixpkgs, so this is where that text meets the real
  # `pullImage` before a run does: an assertion below holds it to one store path per pin, and
  # a nixpkgs whose `pullImage` no longer takes these arguments fails this evaluation in
  # nixpkgs' own words — the gate's, and part 1's own build of the update that brings it.
  # What the path is is not held to anything: that is nixpkgs' to say.
  imagePathsSample = import ./press/image-paths.nix {
    inherit pkgs;
    pins = [{
      imageName = "example.invalid/no-image";
      imageDigest = "sha256:0000000000000000000000000000000000000000000000000000000000000000";
      hash = "sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=";
      finalImageName = "no-image";
      finalImageTag = "0-000000000000";
      os = "linux";
      arch = "amd64";
    }];
  };

  # The interpreter is named, not found (modules/follow's rule). The files are copied one by
  # one, so an edit to the folder's README builds nothing — and into ONE folder, because the
  # programs import each other: part 1's and the reporter's both import the feed's, for
  # the press's lock, the status's one reader and the entry, and the reporter imports part 1's
  # for `alive` — so no two of them can come to read the status differently. Part 1's also
  # imports the walk's, the stations it goes through; part 2's imports all three — what the
  # two parts do alike is written once, in part 1's (press/stage.py's header says what) —
  # and gitlab.py, what the press says to a GitLab, and boxes.py, what it asks a box, which
  # import nothing of the folder and whose suite is part 2's; part 3's imports the feed's, part
  # 1's and the walk's, and its suite runs on part 1's rig; the feed's imports nothing of the
  # folder, and is handed out as a file by itself (flake.nix, update-control's suite). Each suite runs
  # on its own program's PATH, as its unit has it (the feed's program starts nothing, and runs
  # on part 1's); the schedule is parsed by systemd here, so a line systemd would refuse fails
  # the build and not the timer.
  #
  # The pins' program imports none of the four and none imports it: it is started as a program
  # of its own. Beside it go the rules it runs (press/rules.py, handed to it by path), and its
  # suite walks with exactly that copy, on the PATH a run starts it with (`pinsPath`), told by
  # PRESS_UNIT_PATH that this PATH is the one to hold to the rules' list of tools. The rules'
  # own self-test runs first, on the same PATH and with the keyring a run is handed: a rule an
  # edit broke fails here, in the forge's gate, before any walk meets it. And beside them goes
  # image-paths.nix, which the pins' program reads as text and hands to `nix eval`.
  press-prepare = pkgs.runCommand "press-prepare"
    { nativeBuildInputs = [ pkgs.makeWrapper ]; } ''
      mkdir -p $out/lib/press suite
      cp ${./press/feed.py} $out/lib/press/feed.py
      cp ${./press/walk.py} $out/lib/press/walk.py
      cp ${./press/prepare.py} $out/lib/press/prepare.py
      cp ${./press/stage.py} $out/lib/press/stage.py
      cp ${./press/live.py} $out/lib/press/live.py
      cp ${./press/gitlab.py} $out/lib/press/gitlab.py
      cp ${./press/boxes.py} $out/lib/press/boxes.py
      cp ${./press/estate.py} $out/lib/press/estate.py
      cp ${./press/report.py} $out/lib/press/report.py
      cp ${./press/pins.py} $out/lib/press/pins.py
      cp ${./press/image-paths.nix} $out/lib/press/image-paths.nix
      cp ${./press/rules.py} $out/lib/press/rules.py
      cp $out/lib/press/feed.py $out/lib/press/walk.py $out/lib/press/prepare.py \
        $out/lib/press/stage.py $out/lib/press/live.py $out/lib/press/gitlab.py $out/lib/press/boxes.py \
        $out/lib/press/estate.py $out/lib/press/report.py $out/lib/press/pins.py \
        $out/lib/press/image-paths.nix $out/lib/press/rules.py suite/
      cp ${./press/test_feed.py} suite/test_feed.py
      cp ${./press/test_walk.py} suite/test_walk.py
      cp ${./press/test_prepare.py} suite/test_prepare.py
      cp ${./press/test_stage.py} suite/test_stage.py
      cp ${./press/test_live.py} suite/test_live.py
      cp ${./press/test_estate.py} suite/test_estate.py
      cp ${./press/test_report.py} suite/test_report.py
      cp ${./press/test_pins.py} suite/test_pins.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${pinsPath} PYTHONDONTWRITEBYTECODE=1 \
        RUNNER_KEYRING=${runnerKeyring} \
        ${pkgs.python3}/bin/python3 suite/rules.py --self-test
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${pinsPath} PYTHONDONTWRITEBYTECODE=1 \
        PRESS_UNIT_PATH=1 RUNNER_KEYRING=${runnerKeyring} \
        ${pkgs.python3}/bin/python3 suite/test_pins.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_feed.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_walk.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_prepare.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_stage.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_estate.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${unitPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_live.py
      env -i HOME="$TMPDIR" TMPDIR="$TMPDIR" PATH=${reportPath} PYTHONDONTWRITEBYTECODE=1 \
        ${pkgs.python3}/bin/python3 suite/test_report.py
      ${lib.optionalString (schedule != null)
        "env -i TZ=UTC ${config.systemd.package}/bin/systemd-analyze calendar ${lib.escapeShellArg schedule}"}
      # Every program that writes the press's entry, or answers for a part, is handed how far
      # part 2 walks on this box — the roster's `through`, resolved here once — since part 2's
      # answer to the wall says no unless it is `stage` (press/feed.py, PART 2'S ANSWER); and the
      # roster's boxes with this one, from which part 3's answer names the box it is built as far
      # as (`feedBoxes`, above; PART 3'S ANSWER).
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-prepare \
        --add-flags $out/lib/press/prepare.py \
        --set PRESS_THROUGH ${lib.escapeShellArg roster.through} \
        --set PRESS_BOXES ${lib.escapeShellArg feedBoxes} \
        --set PRESS_OWN_BOX ${lib.escapeShellArg config.networking.hostName} \
        --prefix PATH : ${lib.makeBinPath pressTools}
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-stage \
        --add-flags $out/lib/press/stage.py \
        --set PRESS_THROUGH ${lib.escapeShellArg roster.through} \
        --set PRESS_BOXES ${lib.escapeShellArg feedBoxes} \
        --set PRESS_OWN_BOX ${lib.escapeShellArg config.networking.hostName} \
        --prefix PATH : ${lib.makeBinPath pressTools}
      # Part 3 is handed the estate's one stop as this box declares it, its own unit's name, the
      # backup jobs it takes, its reboots' two numbers, this box's own way down and where it asks
      # whether the estate is green (`liveStopWaitS`, `backupJobs`, `rebootBoundS`, `ownRebootUnit`
      # and `gatusStatuses`, above, say the rest; press/live.py, WHAT IT IS HANDED).
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-live \
        --add-flags $out/lib/press/live.py \
        --set PRESS_THROUGH ${lib.escapeShellArg roster.through} \
        --set PRESS_BOXES ${lib.escapeShellArg feedBoxes} \
        --set PRESS_OWN_BOX ${lib.escapeShellArg config.networking.hostName} \
        --set PRESS_STOP_UNIT ${stopUnit} \
        --set PRESS_STOP_PROGRESS ${lib.escapeShellArg config.manamesh.stopPods.progressFile} \
        --set PRESS_KEEP_UP ${lib.escapeShellArg (lib.concatStringsSep " " config.manamesh.stopPods.keepUpUnits)} \
        --set PRESS_STOP_BOUND_S ${toString liveStopWaitS} \
        --set PRESS_START_BOUND_S ${toString liveStartWaitS} \
        --set PRESS_LIVE_UNIT ${liveUnit} \
        --set PRESS_BACKUP_FIRST ${lib.escapeShellArg (lib.concatStringsSep " " backupFirst)} \
        --set PRESS_BACKUP_REST ${lib.escapeShellArg (lib.concatStringsSep " " backupRest)} \
        --set PRESS_BACKUP_LEFT ${lib.escapeShellArg (lib.concatStringsSep " " backupLeft)} \
        --set PRESS_BACKUP_UNIT ${lib.escapeShellArg "${backupUnitOf "%s"}.service"} \
        --set PRESS_BACKUP_STAMPS ${lib.escapeShellArg "/var/lib/${toString (lib.head backupStamps)}"} \
        --set PRESS_BACKUP_SPACING_S ${toString backupSpacingS} \
        --set PRESS_BACKUP_BOUND_S ${toString backupBoundS} \
        --set PRESS_BACKUP_ASK_S ${toString backupAskS} \
        --set PRESS_KOPIA ${config.manamesh.kopiaClient.package}/bin/kopia-mesh \
        --set-default PRESS_REBOOT_BOUND_S ${toString rebootBoundS} \
        --set PRESS_REBOOT_UNIT_BOUND_S ${toString rebootUnitBoundS} \
        --set PRESS_REBOOT_POLL_S ${toString rebootPollS} \
        --set PRESS_OWN_REBOOT_UNIT ${ownRebootUnit} \
        --set PRESS_OWN_DOWN_S ${toString ownDownS} \
        --set PRESS_GATUS ${lib.escapeShellArg gatusStatuses} \
        --set PRESS_GREEN_BOUND_S ${toString greenBoundS} \
        --set PRESS_GREEN_POLL_S ${toString greenPollS} \
        --set-default PRESS_ESTATE_FIRST_S ${toString estateFirstS} \
        --set PRESS_WALL_BEAT_S ${toString wallBeatS} \
        --prefix PATH : ${lib.makeBinPath [ config.systemd.package ]}
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-report \
        --add-flags $out/lib/press/report.py \
        --set PRESS_THROUGH ${lib.escapeShellArg roster.through} \
        --set PRESS_BOXES ${lib.escapeShellArg feedBoxes} \
        --set PRESS_OWN_BOX ${lib.escapeShellArg config.networking.hostName} \
        --prefix PATH : ${lib.makeBinPath reportTools}
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-feed \
        --add-flags $out/lib/press/feed.py \
        --set PRESS_THROUGH ${lib.escapeShellArg roster.through} \
        --set PRESS_BOXES ${lib.escapeShellArg feedBoxes} \
        --set PRESS_OWN_BOX ${lib.escapeShellArg config.networking.hostName}
      makeWrapper ${pkgs.python3}/bin/python3 $out/bin/press-pins \
        --add-flags "$out/lib/press/pins.py --rules $out/lib/press/rules.py" \
        --set RUNNER_KEYRING ${runnerKeyring} \
        --set PRESS_RUNNER_TOKEN_FILE ${config.sops.secrets.press_runner_read_token.path} \
        --prefix PATH : ${lib.makeBinPath pinsTools}
    '';

  # WHAT A HAND SAYS TO THE PRESS BY NAME. `manamesh-press lift` opens `main` again on every
  # repo's GitLab and in the press's entry, and takes a hold away; with an update staged it
  # reads the six boxes first and marks the update live once each has booted it, and
  # `--anyway` opens `main` all the same and marks nothing live (press/stage.py, THE LIFT).
  # `manamesh-press boxes` asks every box what it booted, staged and applied, and changes
  # nothing (WHAT EVERY BOX SAYS). Commands and no units: a hand reads what they did where
  # it typed them, and their exit — a lift's 0 when `main` is open everywhere, a read's 0
  # when every box was read. What a lift says goes to the journal too, under its own name,
  # so that a lift is on record (`journalctl -t manamesh-press`); a read of the boxes is no
  # event, and is not. A hold fails its part's unit — part 2's, or part 3's since #57
  # (press/live.py, WHERE A RUN HOLDS) — which is what keeps hosts_msa2 red for as long as it
  # stands: a lift that went through clears both.
  manamesh-press = pkgs.writeShellApplication {
    name = "manamesh-press";
    runtimeInputs = [ press-prepare config.systemd.package pkgs.coreutils ];
    text = ''
      usage() {
        {
          echo "usage: manamesh-press lift [--anyway] — open main again on every repo of the press, and lift a hold;"
          echo "                                         with an update staged, only once every box has booted it — or anyway"
          echo "       manamesh-press boxes            — what every box booted, staged and applied; changes nothing"
        } >&2
        exit 2
      }
      lift() {
        rc=0
        press-stage --roster ${rosterFile} "$@" 2>&1 | tee >(systemd-cat -t manamesh-press) || rc=$?
        if [ "$rc" -eq 0 ]; then
          systemctl reset-failed 'manamesh-press-stage@*.service' ${liveUnit} 2>/dev/null || true
        fi
        exit "$rc"
      }
      [ "$#" -ge 1 ] || usage
      if [ "$(id -u)" -ne 0 ]; then
        echo "manamesh-press: the press's state, its tokens and its lane's key are root's — run it as root" >&2
        exit 2
      fi
      case "$*" in
        boxes) exec press-stage --roster ${rosterFile} --boxes ;;
        lift) lift --lift ;;
        "lift --anyway") lift --lift --anyway ;;
        *) usage ;;
      esac
    '';
  };

  # The roster this box renders, loaded by the program's own loader where the system is
  # built (the header says why here). It reads the one file both units are started with and
  # opens nothing the file names: a path of a secret is held to being a path, and no more.
  press-roster-loads = pkgs.runCommand "press-roster-loads" { } ''
    env -i HOME="$TMPDIR" PYTHONDONTWRITEBYTECODE=1 ${pkgs.python3}/bin/python3 -c '
    import sys
    sys.path.insert(0, sys.argv[1])
    import prepare
    roster = prepare.load_roster(sys.argv[2])
    print("the roster loads: %d repos, %d boxes" % (len(roster["repos"]), len(roster["boxes"])))
    ' ${press-prepare}/lib/press ${rosterFile}
    touch $out
  '';
in
{
  # The lane's status script, for this box's own answer (the header; `laneOf`). The module
  # is estate-lib's whole lane, and it is NOT enabled here: msa2 gets no lane's user and no
  # key onto itself, only the script the other five boxes answer with.
  imports = [ "${estate-lib}/reboot-lane.nix" ];

  options.manamesh.press.enable = lib.mkEnableOption ''
    the rebuilt press (ADR-0102), as far as it is built: part 1's run, by hand and on its
    schedule where the roster names one, which decides what an update moves — every flake
    input once, every pin by the old press's rules — and writes it into each repo as a commit
    of its own on msa2 that is pushed nowhere, builds every box's system from those commits,
    reads and fetches what each other box would fetch itself and keeps each run under
    /var/lib/manamesh-press — the reporter of its Gatus row, and the press's entry on the hub's
    feed; and part 2 as far as its roster lets a run walk, started by hand: it takes a
    prepared update, puts its moves onto each repo's main as it stands, builds the six
    systems once more, opens a merge request in each of the four repos and reads their
    gates, with nothing merged — the merge, the closing of main and the read of every box's
    stage are built and stay behind the roster's `through` — part 3, which takes a staged
    update live: the services' stop, the snapshots, every box's reboot in order and main's
    opening — and `manamesh-press`, the hand's command that opens main again (`lift`) and asks
    every box what it staged (`boxes`)
  '';

  # The press's entry on the hub's feed (press/feed.py), by its path: hoststats, which relays
  # it, is handed this and spells the path nowhere.
  options.manamesh.press.feedFile = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    default = "${stateDir}/feed.json";
    description = "Where the press writes its entry on the hub's feed; read by the collector that relays it.";
  };

  # The ntfy address the press's pages go to (press/roster.nix, `pages`), for checks.ntfy-door,
  # which holds it to a door that takes a page. The reporter pages a hold there
  # (press/report.py, A HOLD'S PAGE).
  options.manamesh.press.pagesTopic = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    default = roster.pages;
    description = "The ntfy address the press's pages go to: the reporter pages a hold there.";
  };

  # What the wall's button is handed (update-control.nix): the command that asks a part for its
  # own answer — a part's number is appended, and part 2's update after it — and the unit each
  # BUILT part starts: part 2's a template, started on the update its row showed. Both are
  # resolved here, where the press's programs and units are declared, so the daemon spells
  # neither, and a part that is built later is one more entry in this list.
  options.manamesh.press.answerCommand = lib.mkOption {
    type = lib.types.listOf lib.types.str;
    readOnly = true;
    default = [ "${press-prepare}/bin/press-feed" "--state" stateDir "--answer" ];
    description = "The command that prints a part's answer to \"would you start now\"; the part's number is its last argument.";
  };
  # The unit part 3 starts to take this box down when it reboots it itself (press/live.py, THE
  # PRESS'S OWN REBOOT): checks.safe-stop-invariants holds it to the box's prepared reboot.
  options.manamesh.press.ownRebootUnit = lib.mkOption {
    type = lib.types.str;
    readOnly = true;
    default = ownRebootUnit;
    description = "The unit part 3 starts to reboot the box it runs on: its prepared reboot.";
  };
  options.manamesh.press.partUnits = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    readOnly = true;
    default = {
      "1" = "manamesh-press-prepare.service";
      "2" = "manamesh-press-stage@.service";
      # A plain unit: part 3 takes the one update that is staged, and a start has no update to
      # name (ADR-0102's amendment of 2026-11-23). The wall starts it only once it is built
      # whole and an update is staged (press/feed.py, PART 3'S ANSWER).
      "3" = liveUnit;
    };
    description = "The systemd unit each built part of the press starts, by the part's number; a template (`…@.service`) is started on the update the wall's start names.";
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = lib.all (b: roster.repos ? ${b.repo}) roster.boxes;
        message = "hosts/msa2/press/roster.nix: a box names a repo the roster does not hold.";
      }
      {
        assertion = lib.allUnique (map (b: b.name) roster.boxes);
        message = "hosts/msa2/press/roster.nix: a box is named twice.";
      }
      {
        assertion = lib.all (s: roster.repos ? ${s.repo} && roster.repos ? ${s.as.repo}) roster.pins.same;
        message = "hosts/msa2/press/roster.nix: `pins.same` names a repo the roster does not hold.";
      }
      {
        assertion = lib.count (b: b.name == config.networking.hostName) roster.boxes == 1;
        message = ''
          hosts/msa2/press.nix: the roster does not hold this box, ${config.networking.hostName}, exactly
          once. The box the press runs on is the store the others take from, and the one box
          whose view is not read: with it missing from the roster every box would be read as
          taking from this store.
        '';
      }
      {
        # The wall's button starts these by name (update-control.nix): a name this generation
        # does not declare would be a tap answered "started" that starts nothing.
        assertion = lib.all (u: config.systemd.services ? ${lib.removeSuffix ".service" u})
          (lib.attrValues cfg.partUnits);
        message = "hosts/msa2/press.nix: `partUnits` names a unit this host does not declare: ${toString (lib.attrValues cfg.partUnits)}.";
      }
      {
        # A part holds by writing the hold and failing its unit; the reporter pages it when
        # the unit's end starts it (`reporterPoke`). A part whose unit did not would hold
        # with nothing said by name until the timer's next pass, and leave the wall behind.
        # FIRST among its stop step's lines: a line that fails skips every line after it
        # (systemd 260.5, measured 2026-11-23), and part 3's start-back fails on purpose.
        assertion = lib.all (u: lib.take 1 (lib.toList
            (config.systemd.services.${lib.removeSuffix ".service" u}.serviceConfig.ExecStopPost or [ ]))
            == [ reporterPoke ])
          (lib.attrValues cfg.partUnits);
        message = ''
          hosts/msa2/press.nix: a part's unit does not start the reporter first when it ends —
          every unit in `partUnits` (${toString (lib.attrValues cfg.partUnits)}) takes
          `reporterPoke` as the first line of its ExecStopPost, so that a hold it leaves is
          paged at once and the wall is told how it ended (press/report.py, A HOLD'S PAGE),
          even where a later line of its stop step fails.
        '';
      }
      {
        # Part 3 starts the backup jobs by the name spelled once above (`backupUnitOf`): a job
        # this box declares no unit for would be a start refused mid-press with the services
        # down. And each job writes its stamp into the one folder part 3 reads it from.
        assertion = backupTaken != [ ]
          && lib.all (svc: config.systemd.services ? ${backupUnitOf svc}) backupTaken
          && lib.length backupStamps == 1 && lib.head backupStamps != null;
        message = ''
          hosts/msa2/press.nix: part 3 takes the backup jobs ${toString backupTaken}, and this
          box does not declare a unit `kopia-backup-<job>` for each, all writing their stamps
          into one StateDirectory (found: ${toString backupStamps}). hosts/msa2/backups.nix makes
          the units from the one table, modules/backup-jobs.nix; the two have parted.
        '';
      }
      {
        assertion = schedule == null || lib.hasSuffix " UTC" schedule;
        message = ''
          hosts/msa2/press/roster.nix: part 1's schedule, "${toString schedule}", does not end in UTC.
          Without a zone systemd reads it in this box's own, Europe/Berlin, and the row's
          reporter, which asks in UTC, would take the timer's time for another — an hour apart,
          and two in summer. The estate's hours are UTC; write the line in them.
        '';
      }
      {
        assertion = config.manamesh.deployPull.pressStageMarker == pressNote.stageMarker;
        message = ''
          hosts/msa2/press.nix: deploy-pull's stage marker (${config.manamesh.deployPull.pressStageMarker})
          is not estate-lib's (${pressNote.stageMarker}). Part 1 writes one line into every repo's
          commit; msa2, nas and kopia look for the first and nixci, forgebee and wallbee for the
          second, so with two texts a press's landing would go live on one set of boxes.
        '';
      }
      {
        assertion = buildWaitS < runCeilingS && runCeilingS < config.manamesh.nixcache.buildLockWaitS;
        message = ''
          hosts/msa2/press.nix: the three numbers of msa2's build lock are out of order. A run
          waits ${toString buildWaitS} s for the lock, its unit ends it after ${toString runCeilingS} s — part 1's; a
          run of part 2 ends its own builds then, by the program — and the cache
          builder waits ${toString config.manamesh.nixcache.buildLockWaitS} s for a run (hosts/msa2/nixcache.nix, `buildLockWaitS`).
          They must rise in that order: a run that could wait as long as it may live would be
          ended by its unit while waiting — a failed unit, which pages — and a builder that
          waits less than a run may live gives up on a run that is healthy.
        '';
      }
      {
        assertion = lib.all (r: gitlabOf r.url != null) (lib.attrValues roster.repos);
        message = ''
          hosts/msa2/press/roster.nix: a repo's address is not `https://<host>/<group>/<project>.git`.
          Part 2 reads the repo's GitLab off it — the API it asks and the project there — and
          has no other way to know either.
        '';
      }
      {
        assertion = buildWaitS + gatesCeilingS + mergeAwayS + firstBuildsS <= runCeilingS;
        message = ''
          hosts/msa2/press.nix: a run of part 2 waits ${toString buildWaitS} s for msa2's build lock, then
          ${toString gatesCeilingS} s for its gates and ${toString mergeAwayS} s at its merge for a GitLab that does not answer,
          and ends its own builds ${toString runCeilingS} s after its start. The three and ${toString firstBuildsS} s for the
          builds must fit into that: every build of a run happens before its merge, and a
          run whose builds its own bound ends is an update not taken that was healthy.
        '';
      }
      {
        # Each box the press asks over ssh has its host key pinned on this box, under one
        # address: that address is the one the lane dials (`laneOf`).
        assertion = lib.all
          (b: b.name == config.networking.hostName
            || (pinOf b.name != null && builtins.length (pinOf b.name).hostNames == 1))
          roster.boxes;
        message = ''
          hosts/msa2/press.nix: a box of the press's roster has no host key pinned on this box
          as `programs.ssh.knownHosts.<box>-mesh` with exactly one address. The press asks
          each box through its lane at that address, and dials none whose key it cannot
          check: pin the box's key (hosts/msa2/backups.nix has nas's, forgebee's and
          wallbee's; this file kopia's, nixci's and probepi's).
        '';
      }
      {
        # press/image-paths.nix, evaluated here with this system's nixpkgs (`imagePathsSample`,
        # above, says why here): one pin in, one store path out.
        assertion = builtins.length imagePathsSample == 1
          && lib.all (path: lib.hasPrefix "${builtins.storeDir}/" path) imagePathsSample;
        message = ''
          hosts/msa2/press/image-paths.nix: handed one pin, nixpkgs' pullImage did not give one
          store path (${toString imagePathsSample}). The pins' program asks msa2's store for an
          image's archive by that path before it skips a download (press/pins.py, «A RUN
          FETCHES AN IMAGE ONCE»): with no path it downloads every image at every run again.
        '';
      }
      {
        assertion = lib.hasInfix "\${FORGE_RETRY_MAX:-${toString fetchRetries}}" retrySrc
          && lib.hasInfix "\${FORGE_RETRY_SLEEP:-${toString fetchWaitS}}" retrySrc;
        message = ''
          hosts/msa2/press.nix: the press waits out a dark forge ${toString fetchRetries} × ${toString fetchWaitS} s, and
          modules/deploy-pull/forge-retry.sh no longer has those two defaults. They are one
          bound: move both, or say here why the press's differs.
        '';
      }
    ];

    # The two repos msa2 had no token for (Daniel, 2026-11-14: *"8. yes"*): `msa2-press-read`,
    # a read_repository deploy token on each, no expiry. A file each, so that adding one was a
    # plain encrypt and the next repo's will be too (.sops.yaml). manamesh is read with the
    # pair msa2 already holds (press/roster.nix), whose secret its own module declares, and
    # nixci with the pair below.
    sops.secrets.press_token_forgebee_user.sopsFile = ../../secrets/hosts/msa2-press-forgebee.yaml;
    sops.secrets.press_token_forgebee.sopsFile = ../../secrets/hosts/msa2-press-forgebee.yaml;
    sops.secrets.press_token_wallbee_user.sopsFile = ../../secrets/hosts/msa2-press-wallbee.yaml;
    sops.secrets.press_token_wallbee.sopsFile = ../../secrets/hosts/msa2-press-wallbee.yaml;
    # nixci's repo is read with the pair the cache builder read it with, `msa2-nixcache-pull`
    # on manamesh/nixci: read_repository, no expiry. The builder's module declared it until
    # nixci left its targets on 2026-11-15, when part 1 got its timer; the secret keeps the
    # name and the file it was minted under, since a new name is a YubiKey touch for nothing.
    sops.secrets.nixcache_token_nixci_user.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;
    sops.secrets.nixcache_token_nixci.sopsFile = ../../secrets/hosts/msa2-nixcache-nixci.yaml;
    # The forge's API, asked once a walk of the pins for nixci's runner's running version, the
    # floor GitLab's hop is held to (press/rules.py, `nixci_runner_version`; press/pins.py, the
    # forge's token). `msa2-press-runner-read`, a project access token on architecture/manamesh:
    # `read_api`, which writes nothing, with Maintainer, since listing a project's runners wants it
    # (Reporter's read-only token is refused, 403, measured 2026-11-29); expires 2027-11-29 — a
    # walk then holds GitLab by name, saying the forge refused this token. Minted 2026-11-29 over
    # the API from NixMain into a file of its own, a plain encrypt with no YubiKey touch (Daniel,
    # that day: a new read-only token, where the old press handed this read the token that
    # merges; [[press-reads-forge-pin]]).
    sops.secrets.press_runner_read_token.sopsFile = ../../secrets/hosts/msa2-press-runner-read.yaml;

    # The tokens part 2 MERGES with (press/roster.nix, `merge_token`). The old press's two came
    # first, declared by its module until its file went (2026-11-28): `update-press`,
    # Maintainer, `api`, on architecture/manamesh, and the same on manamesh/nixci — forgepi's
    # key sits beside nixci's in that file, a revoked value, until the file is next edited under
    # a YubiKey.
    sops.secrets.forge_update_token.sopsFile = ../../secrets/hosts/msa2-forge-update.yaml;
    sops.secrets.gitlab_nixci_update_token.sopsFile = ../../secrets/hosts/msa2-gitlab-update.yaml;
    # The two tokens that MERGE which msa2 lacked (ADR-0102's amendments of 2026-11-17): part
    # 2 pushes its branch, opens its merge request and — once the merge is built — merges in
    # all four repos, and the old press's two, above, are manamesh's and nixci's. These are
    # their twins for wallbee's and forgebee's repos:
    # `update-press`, a project access token, Maintainer, `api`, minted 2026-11-17 over the
    # API from NixMain with the far expiry nixci's carries (2999-12-31: both GitLabs refuse a
    # new token without a date). A file each and a plain encrypt, so no YubiKey touch
    # (Daniel, 2026-11-17; .sops.yaml says what that leaves unproven). Each can merge into
    # the `main` its box applies by itself within seconds, as the two older ones can into
    # manamesh's and nixci's. No unit reads them yet: part 2's second station does, with the
    # roster's second name for a repo's token ([[press-opens-and-gates]]).
    sops.secrets.press_merge_token_wallbee.sopsFile = ../../secrets/hosts/msa2-press-merge-wallbee.yaml;
    sops.secrets.press_merge_token_forgebee.sopsFile = ../../secrets/hosts/msa2-press-merge-forgebee.yaml;
    # probepi's repo, when probepi joined the press ([[probepi-in-the-press]]): the same token, minted
    # 2026-11-27 over the API from NixMain into a file of its own, no YubiKey touch. Its repo is read
    # with the pair the cache builder reads it with, `msa2-nixcache-pull` (nixcache.nix declares it).
    sops.secrets.press_merge_token_probepi.sopsFile = ../../secrets/hosts/msa2-press-merge-probepi.yaml;

    # THE LANE'S KEY (`laneKey`, above): the ssh key part 2 and part 3 ask every other box of the
    # roster with, and `manamesh-press boxes` too; its public half is on each of them, for the
    # lane's one user. Declared by the old press's module until its file went (2026-11-28).
    sops.secrets.reboot_trigger_key = {
      sopsFile = ../../secrets/hosts/msa2-reboot.yaml;
      key = "ssh_key";
      mode = "0400";
    };

    # kopia's host key, read live 2026-08-18 (root@kopia:/etc/ssh/ssh_host_ed25519_key.pub)
    # — pinned for the lane's StrictHostKeyChecking=yes; nas's, forgebee's and wallbee's are
    # pinned in hosts/msa2/backups.nix. Re-read + re-pin if kopia is ever reinstalled.
    programs.ssh.knownHosts.kopia-mesh = {
      hostNames = [ "100.94.4.51" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFsrPzBQ9rwIC4+YFIXA+DXn4ZZ9tsM04puFquQMhAeT";
    };
    # nixci's host key, read live 2026-11-08 (ssh-keyscan over the mesh) and matched against its
    # sops identity (ssh-to-age gives the nixci repo's `host_nixci` recipient) — pinned for the
    # lane onto nixci ([[press-one-order]], netbird `srv_acc_nixci_ssh_tcp`). The address is
    # lan-accept-reporter.nix's; re-read and re-pin both if nixci is ever reinstalled.
    programs.ssh.knownHosts.nixci-mesh = {
      hostNames = [ "100.94.167.39" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHak6YT33alwS2l24IdyvlO8QBJxcslxZ9D4j01DzO71";
    };
    # probepi's host key — its sops age identity too (probepi repo .sops.yaml `host_probepi`, which this
    # key converts to by ssh-to-age, read on the box 2026-11-27) — pinned for the press's lane alone, at
    # the address every estate box pins it at (control/estate-off/order.json, bambu-stats.nix).
    programs.ssh.knownHosts.probepi-mesh = {
      hostNames = [ "100.94.130.54" ];
      publicKey = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGDiKG0QFscE0TnvAKDUkdDLQQdZZqSjrYyFv1tt483W";
    };

    # A dependency of the build and no part of the built system (NixOS's own option for a check
    # that validates a configuration): the roster this box renders loads.
    system.checks = [ press-roster-loads ];

    # On root's PATH for a drill, which is this program with a doctored roster — and `jq`,
    # which that drill and every read of a record in press/README.md are written with, and
    # which msa2 did not have (read 2026-11-15: `jq: command not found`).
    environment.systemPackages = [ press-prepare manamesh-press pkgs.jq ];

    # What the lane's status script reads on THIS box (`laneOf`; the module is imported above
    # and stays disabled): the deploy loop's state folder, as on nas and kopia. msa2 has no
    # ZFS pool, so the script's last line says `pool=none`.
    manamesh.rebootTrigger.stateDir = "${config.manamesh.deployPull.workDir}/state";

    # Where the press stands, seeded once (`standsSeed`, above): `C` copies only where no
    # file is. The folder is the unit's StateDirectory and is named here too, so that a box
    # set up anew has it before the seed is copied in.
    systemd.tmpfiles.rules = [
      "d ${stateDir} 0755 root root -"
      "C ${stateDir}/stands.json 0644 root root - ${standsSeed}"
    ];

    systemd.services.manamesh-press-prepare = {
      description = "The press's part 1: decide what moves in every repo — its lock and its pins — build every box's system from it, read each box's view and keep the run (ADR-0102)";
      # A landing that changes this unit must not end a run that is building: the change
      # takes effect at the next start (the cache builder's rule).
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      # nix keeps its git and evaluation caches under ~/.cache; the cache builder's are there.
      environment.HOME = "/root";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-prepare --roster ${rosterFile}";
        StateDirectory = stateName;
        # A run's ceiling (`runCeilingS`, above, says what it bounds and what is held to it).
        TimeoutStartSec = "${toString runCeilingS}s";
        inherit (config.systemd.services.nixcache-build.serviceConfig)
          CPUWeight IOSchedulingClass MemoryHigh MemoryMax;
        # The row hears of every ending at once, a run that was killed included — and so does
        # the wall, since the reporter writes the feed's entry anew at every pass, which a
        # killed run left saying "part 1 is running", and so does the phone, since the same
        # pass pages a hold a run left: this runs however the unit ends, where a line at the
        # program's end would not (`reporterPoke`, above, says the rest).
        ExecStopPost = reporterPoke;
      };
    };

    # Part 2, as far as this box's roster lets a run walk (press/stage.py; press/roster.nix,
    # `through`). A template, whose instance names the update — the run that prepared it, or
    # `newest` (the header says why a template). No timer starts it. The wall's menu does,
    # on the update its row showed, where the roster says `stage` (`partUnits` above); a hand
    # does at any time (`systemctl start manamesh-press-stage@newest`), and on a roster that
    # says `gates` that run opens four merge requests on the real repos and closes them
    # again. It is part 1's unit in every setting that bounds a
    # build on this box, taken by reference: the same caps, the same ceiling and the same one
    # build lock, under which the two parts and the cache builder take turns.
    systemd.services."manamesh-press-stage@" = {
      description = "The press's part 2, as far as its roster lets it walk: take the prepared update %i, put its moves onto each repo's main as it stands, build every box's system from it, open a merge request in every repo and read their gates; past them, merge, close main and read every box's stage — this roster has a run stop after `${roster.through}` (ADR-0102)";
      # A landing that changes this unit must not end a run that is building (part 1's rule).
      restartIfChanged = false;
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      environment.HOME = "/root";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-stage --roster ${rosterFile} --update %i";
        StateDirectory = stateName;
        # Every wait of a run, added up (`stageUnitCeilingS`, above): the wait for the boxes
        # is in it, and the run's builds are bounded by the program, not by this.
        TimeoutStartSec = "${toString stageUnitCeilingS}s";
        # A run that is stopped tidies the repos behind it before it ends — a pipeline
        # cancelled, a merge request closed and a branch deleted in each of the four, six
        # seconds a call at most (press/stage.py, `LEAVE_TIMEOUT_S`) — after its build has
        # had ten to end. systemd's ninety would cut the last repo short. One stopped under
        # its merge writes its hold in the same two minutes.
        TimeoutStopSec = "120s";
        inherit (config.systemd.services.manamesh-press-prepare.serviceConfig)
          CPUWeight IOSchedulingClass MemoryHigh MemoryMax ExecStopPost;
      };
    };

    # Part 3, built whole since #59 (press/live.py; `stop` since 2026-11-23, [[pi-consolidation]]
    # #53, `backup` since #54, the reboots of the boxes before this one — nas and kopia, through
    # their safe stop — since #55, since #56 this box's own reboot, the run carried on after its
    # boot, and the estate turning green, and since #59 the boxes after this one and `main`
    # opening). No timer starts a run; the wall does on an update every box has staged
    # (`partUnits` above), and a hand does: `systemctl start manamesh-press-live`. A run asks
    # every box and the backup box, stops msa2's services through the estate's one stop, takes the
    # snapshots, reboots nas and then kopia, then this box through its safe stop — and msa2's
    # shutdown ends it, waiting to be carried on; once msa2 is back the carry-on's trigger (below)
    # starts this unit again, whose run reads msa2 back, waits for the estate to turn green,
    # reboots nixci, wallbee and forgebee in turn, opens `main` and ends `live`. Its STOP STEP
    # starts the services again however a run
    # that ended before msa2's reboot ended (Daniel, 2026-11-23, D3 of #53), once no snapshot job
    # runs (D4 of #54) and every box it sent a reboot is back — they stay dark while one is not
    # (D1 of #55); after msa2's reboot it starts nothing, msa2's boot having started them (D5 of
    # #56). The order of the two lines is the point — measured on systemd
    # 260.5 on 2026-11-23: a failing ExecStopPost line
    # fails the unit and skips every line after it, and a killed run's stop step still runs,
    # told SERVICE_RESULT=signal. So the reporter's poke comes first, and hears of every
    # ending; the start-back comes last with no `-`, so that a service that did not come back
    # fails the unit and reds hosts_msa2. Its waits are the stop's, the units' own, the
    # snapshots' and the reboots' (`liveStopWaitS`, `backupBoundS`, `rebootTurnS` and `ownTurnS`,
    # above): the run's start timeout is its wait for the estate to be green and one more ask
    # (`estateFirstS`), its first ask of every box (`everyBoxS`), the backup box's patience and
    # one more asking, the stop's wait, the snapshots' bound, a turn for each box it reboots
    # before this one, this box's own turn and a minute for the writes — or, for the run carried
    # on after msa2's boot, its read of msa2, the green wait, a turn for each box after this one,
    # the wall's beat and `main`'s opening (`carryOnS`), whichever is longer; its stop timeout
    # bounds the start-back too — which may first wait for this box to go down (`ownDownS`), for
    # a stop the run left going, then for the snapshot jobs, then for the boxes it sent a reboot,
    # then for the starts.
    systemd.services.manamesh-press-live = {
      description = "The press's part 3: stop msa2's services through the estate's one stop, take the snapshots, reboot nas, kopia and msa2 through their safe stop, carry on after msa2's boot, wait for the estate to turn green, reboot nixci, probepi, wallbee and forgebee and open main; its stop step starts the services again (ADR-0102)";
      # A landing that changes this unit must not end a run under way (part 1's rule).
      restartIfChanged = false;
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-live --roster ${rosterFile}";
        StateDirectory = stateName;
        TimeoutStartSec = "${toString (lib.max (estateFirstS + greenPollS + everyBoxS + backupAskS
          + 120 + liveStopWaitS + backupBoundS + rebootsBefore * rebootTurnS + ownTurnS + 60)
          carryOnS)}s";
        TimeoutStopSec = "${toString (ownDownS + liveStopWaitS + backupBoundS
          + rebootBoundS + 2 * (stageAskS + rebootPollS) + liveStartWaitS + 60)}s";
        ExecStopPost = [
          reporterPoke
          "${press-prepare}/bin/press-live --roster ${rosterFile} --start-back"
        ];
      };
    };

    # THE CARRY-ON'S TRIGGER (press/live.py, THE CARRY-ON; Daniel, 2026-11-24, D1 of
    # [[pi-consolidation]] #56: «as recommended»). Once after a boot it asks whether a run of
    # part 3 waits to be carried on — one that sent this box its reboot in an earlier boot — and
    # starts part 3's own unit for it, which carries the run on; it does nothing anywhere else,
    # and fails its unit, so that hosts_msa2 reds, only where it cannot tell or cannot start it.
    # OnActiveSec, NOT OnBootSec — modules/deploy-poke.nix's lesson: an OnBootSec long past
    # fires at once when a switch starts the timer, inside that switch. Thirty seconds: it reads
    # this box's own lane, which needs no network, and the run it starts waits for the mesh in
    # its green wait. A switch that changes this timer re-arms it: one read that finds nothing.
    systemd.services.manamesh-press-carry-on = {
      description = "Start the press's part 3 again where its run waits to be carried on after msa2's own reboot (ADR-0102)";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-live --roster ${rosterFile} --after-boot";
      };
    };
    systemd.timers.manamesh-press-carry-on = {
      description = "Once after a boot: carry on a run of the press's part 3 that msa2's own reboot ended";
      wantedBy = [ "timers.target" ];
      timerConfig.OnActiveSec = "30s";
    };

    # Part 1 by itself, on the roster's one schedule line — none while the line is null, as it
    # is since 2026-11-30 (Daniel: part 1 does not run by itself at all). Persistent: a time
    # that passed while msa2 was off is caught up when it is back (estate-gc's and deploy-pull's
    # rule), so a morning the box slept through is not a morning without a run. A timer that is
    # new has no stamp and waits for its first time; one whose schedule was changed runs at once
    # only when the new schedule had a time since its last run.
    systemd.timers.manamesh-press-prepare = lib.mkIf (schedule != null) {
      description = "The press's part 1 on its schedule: ${schedule}";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnCalendar = schedule;
        Persistent = true;
      };
    };

    # The row's reporter (press/report.py's header says what it pushes and why it never
    # fails), which also writes the press's entry on the hub's feed anew at every pass. A
    # unit of its own, so that it speaks while a run is in flight; its thirty minutes round
    # the clock are what the row's two-hour heartbeat watches.
    systemd.services.manamesh-press-report = {
      description = "Push where the press's part 1 stands to its Gatus row, and write its entry on the hub's feed (ADR-0102)";
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${press-prepare}/bin/press-report --config ${reportConfig}";
      };
    };

    systemd.timers.manamesh-press-report = {
      description = "The cadence of the press's row reporter";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        # :07/:37 — off the deploy loop's :00/5 and the cache reporter's :12/:42.
        OnCalendar = "*:07/30";
        Persistent = true;
        RandomizedDelaySec = "20s";
      };
    };
  };
}
