#!/usr/bin/env python3
"""press-stage — the press's part 2 (ADR-0102): its four stations, `take`, `gates`, `merge`
and every box's stage. msa2 takes a prepared update — the newest, or the one a hand names —
reads each repo's `main` as it stands now, puts the update's moves onto it where it has
moved since and builds every box's system from the result once more. Then it pushes each
repo's commit to a branch of the press's own, opens a merge request in every repo and waits
for their gates. Where its roster lets it go on, it merges each commit as it is and closes
`main`, and then reads from every box that the system msa2 built is the one staged there;
where the roster has it stop after the gates — msa2's own does — nothing is merged, and no
box is touched.

    press-stage --roster FILE --update RUN|newest
    press-stage --roster FILE --lift [--anyway]
    press-stage --roster FILE --boxes

FILE is the roster part 1 is handed (hosts/msa2/press.nix): the same repos, boxes, state
folder and build lock, and for each repo its GitLab, the token that merges there and the
rule its `main` has while it is open, and for each box the command that asks it what it
staged. RUN is the name of the run that prepared the update, `20261117T064500Z`; `newest`
is the newest run that ended prepared. `--lift` opens `main` again, by hand (THE LIFT,
below), and `--boxes` says what every box booted, staged and applied, and changes nothing
(WHAT EVERY BOX SAYS, below). This program names no repo, no box and no update.

WHAT IS BUILT, AND WHAT IS NOT. Part 2 is built along its walk, a session a station
(ADR-0102's amendments of 2026-11-17): take, the gates, the merge, every box's stage. All
four are built. A run that walks them all ends `staged`, part 2's product; one that stops
earlier — by its roster, or by something in its way — ends `not staged`, with `taken`,
`gated`, `merged` and `staged` beside it: whether each station made what the next one
takes. A run is started by hand (the README, «A run of part 2»), or by the wall's second
row, on the update the row showed and only where the roster says `stage` (feed.py, PART
2'S ANSWER).

HOW FAR A RUN WALKS is its roster's word, `through`: the station it stops after — `gates`,
`merge`, or `stage`, the part whole (Daniel, 2026-11-18). The merge and the read of the
boxes are proven on drill projects, one on each GitLab, with lanes of the drill's own, and
not on the estate's repos: from the merge on every box stages, and a stage ends only in a
reboot. So the roster msa2 renders said `gates` between the part's first real runs, and a
start by hand there merged nothing; a drill's roster says `merge` or `stage`. Since the
first run msa2's says `stage`, and stays so (Daniel, D3 of [[pi-consolidation]] #13).

THE UPDATE IS TAKEN, NEVER DECIDED AGAIN (Daniel, 2026-11-14: «We explicitly use what part
1 delivered and not more»). A prepared update is one commit per repo, kept in msa2's bare
copy under refs/prepared/<run>, on top of the `main` part 1 read (`base`). This program
asks no source for a tip and walks no rule; what it takes is that commit:
    * `main` stands where it stood: the commit is part 1's own, hash for hash, and the
      systems part 1 built from it are the systems (`own`).
    * `main` has moved — the usual case, several times a day: the same moves go onto the
      new tip. git does it (Daniel, 2026-11-17: «lets keep it as simple as possible - git
      sounds good»): a three-way merge of the prepared commit onto today's tip, with the
      commit the update was prepared on as their common ancestor, in the bare copy and
      with no checkout (`git merge-tree --write-tree --merge-base`). The result is a commit
      of its own on today's tip, with part 1's message byte for byte — the stage marker in
      it — the roster's committer, and the date of the tip it sits on: the same update on
      the same `main` is the same commit, whoever makes it and whenever (`made`).
    * A landing changed the very lines the update moves (Daniel, 2026-11-14): git says so
      as a conflict and names the file, the prepared update is refused, and a new one is
      prepared (`clash`). A merge that went through is held to the same rule before it is
      believed: what the new commit changes on today's `main` must be, file by file and
      line by line, what the prepared commit changed on its own. So a landing that made
      one of the update's changes itself is a clash too — git merges two sides that made
      the same change without a word, and the update would no longer move what its record
      says it moves. The record's `again_reason` says which of the two it was.
A merged flake.lock is text git put together, not a lock Nix wrote. It is therefore read
back by meaning: every input the update moves stands at the update's revision, and every
other input where today's `main` has it. And each system is built with
--no-update-lock-file (prepare.py, `build_box`), under which Nix refuses a lock that does
not fit its flake.

THE GATES (Daniel's calls of 2026-11-17, [[pi-consolidation]] #41). What `take` made is
taken to the repos, and each repo's own gate judges it:
    * One branch, one merge request. Each repo's commit is pushed to the roster's
      `gates.branch` there — the press's own branch, pushed with force, with the token that
      merges — and one merge request is opened from it into `main`, titled as the commit
      is, unsquashed, its branch to go with its merge. A gate runs for a merge request and
      for nothing else, in all four repos, so the push alone starts none.
    * What an earlier run left is taken over first: a run that was killed cannot close what
      it opened, so before a repo's first push every open merge request from that branch is
      closed — its pipeline cancelled where it still runs — and the branch deleted. Every
      run's merge request is its own, and no verdict of another run's pipeline is read.
    * A verdict counts for the commit this run pushed and for no other, and is read off the
      merge request (gitlab.py, A GATE'S VERDICT): green when its pipeline passed, red when
      it ended any other way or one of its jobs has failed. One red gate ends the wait: the
      run names it, with its pipeline's address, and what the other gates had said by then.
    * `main` is read again before the push and at every read of the gates. When it has
      moved in any repo, the commit taken for that repo can no longer become its `main`: the
      run goes BACK TO `take` by itself — the same moves onto the new tip, every system
      built again — and pushes and waits again, `gates.rounds` times at most in all. A
      repo whose `main` stood keeps its commit, its merge request and its verdict.
    * A GitLab that does not answer is UNREAD and waited for, never red and never green. So
      is a `main` that could not be read. What bounds every wait is the same two numbers:
      `gates.quiet_s` with nothing running and nothing changing in any of the run's gates
      — a runner that is not there — and `gates.ceiling_s` from the first push, across
      every round. Past either the run ends by name.
    * Between runs nothing of the press is open on the repos. A run that ends without a
      merge — every run, until the merge is built — closes its merge requests and deletes
      its branches, cancelling a pipeline it leaves running; so does one that is stopped
      or crashes, as far as it gets in a few seconds. What it could not close it says, and
      the next start takes over. A gate stays readable at its pipeline's address.
msa2's build lock is held while a run builds and given back while it waits on gates, which
build nothing on this box: the cache builder does not wait an hour behind a waiting run.

THE MERGE (Daniel's calls of 2026-11-18, [[pi-consolidation]] #42; ADR-0102's amendment of
that day). With every gate green on a `main` that stood, each repo's commit becomes its
`main`, and `main` is closed until a hand opens it:
    * A merge request is a DRAFT while its gate runs (gitlab.py, `DRAFT`): GitLab merges no
      draft, for no account, so a hand cannot land the press's commit — squashed, by the
      projects' default — while a run waits. The run takes the word away right before its
      own merge, and puts it back when it has to go back to its gates.
    * Before anything is merged, everything a wait cannot change is read: each project
      merges fast-forward; each `main` stands on its GitLab as the roster declares it for
      an open `main`; each merge request, out of its draft, is one its GitLab would merge
      AND one the token that merges may merge — two words of GitLab's, since it calls a
      merge request `mergeable` whoever asks (`user.can_merge` is the other; both GitLabs,
      2026-11-18); and each `main` still stands where the run read it. One that does not
      is the run's ending, by name, with nothing merged — or, for a `main` that moved, the
      way back to `take`, as under the gates.
    * `main` is closed TWICE (Daniel, 2026-11-17). First in the press's own entry,
      <state>/stands.json, before the first merge is sent — tools/estate-sync.sh reads it,
      and tools/merge-watch.sh holds a landing behind it. Then on each GitLab, right after
      that repo's own merge, so that no account can push or merge there (gitlab.py, HOW A
      BRANCH STANDS): the covering rule goes on, the branch's own rule comes off, and
      `main` is never unprotected in between.
    * The repos merge in the press's order — the order of their boxes, so the estate's own
      repo first: its `main` moves most, and a merge its GitLab refuses there is refused
      while nothing is merged anywhere.
    * THE OTHERS WAIT FOR THE ESTATE'S OWN GATE (Daniel, 2026-11-23, [[pi-consolidation]]
      #50). A repo whose boxes take a merge only once its own gate on `main` has passed
      (`gated_main`: the estate's own) merges before every other, wherever its boxes stand,
      and the others merge only once that gate has passed for the merged commit: their
      merge requests go back to draft, the gate is read every `gates.poll_s`, and then they
      are readied, read again and merged. That gate runs on nixci, beside nixci's own build
      of its system: the boxes in repos of their own build theirs after it. A gate that is
      red, or has not passed when the run's one clock runs out (ONE CLOCK, below), is a
      hold at that gate with no other repo merged — their merge requests closed by the
      run's ending, their `main`s as they were, so the lift opens the one repo that merged.
      A gate its GitLab will not show is unread and asked again, never red and never
      green. A `main` of the others that moved while the press waited is a hold by name: a
      run takes no repo again once it has merged.
    * The merge is pinned to the commit the run pushed, unsquashed. In a project that
      merges fast-forward that commit is then `main`'s tip under its own hash — the commit
      msa2 built every system from — and the run reads the tip back at the repo's home.
    * THE FIRST MERGE IS THE POINT OF NO RETURN. Up to it every ending leaves the repos as
      they were: the entry opened again, the merge requests closed. From it on a box
      stages, and whatever then stands in the way is a HOLD: the run ends `held`, `main`
      stays closed, and the entry names the repo, the reason and the lift. A hold fails
      the unit, so hosts_msa2 is red for as long as it stands. A run that is stopped or
      crashes while it has `main` closed in the entry leaves a hold too, whatever it had
      merged by then: what it could not say is not taken for "nothing".
    * Each repo's `main` is closed on its GitLab only once GitLab has made the merged
      commit's pipeline there (PIPELINE_WAIT_S): GitLab makes it a moment after the merge,
      and only for a pusher who may still update the branch, so a closing that came first
      left the commit with no pipeline on `main`, ever — wallbee's merge of 2026-11-21, and
      the drill of 2026-11-23, whose forge said «You do not have sufficient permission to
      run a pipeline on 'main'». Where a repo's boxes wait for that gate (`gated_main`), a
      commit GitLab made none for is a hold at once, by name; for any other repo it is
      said, and the run goes on.
    * Each repo's `main` is closed on its GitLab before its tip is read back at the repo's
      home, so the tip that is read is the one a box stages. One that is not the commit
      this run merged — a landing got in beside the merge — is a hold, by name.
    * A GitLab that does not answer is waited for, `merge.away_s` in all up to the first
      merge (Daniel, 2026-11-18: the home's line drops for a few minutes at night), and as
      long again for the merges after a gate's wait, never past the one clock — and read
      before anything is sent again: a merge whose answer was lost may have landed. A wait
      that runs out is the station's ending: not merged while nothing is, a hold after.

ONE CLOCK (Daniel, 2026-11-23). From the first merge one number bounds all that follows it:
`stage.ceiling_s` — the wait for the gates the others wait for, the merges after it and
every box's stage. So part 2's unit keeps the hours it had (hosts/msa2/press.nix): a gate's
wait comes out of the boxes' hours. The record's `clock` says when it started.

EVERY BOX STAGES (Daniel's calls of 2026-11-17, 2026-11-20 and 2026-11-21, [[pi-consolidation]]
#43; ADR-0102's amendment of 2026-11-21). After the merge each box learns of it by itself —
its poke, or its timer — builds its own system and sets it for its next boot. The press
starts none of that. It reads it:
    * Every box is asked through the press's lane (boxes.py), all of them at every pass,
      `stage.poll_s` apart: the five msa2 reaches over ssh, and msa2 itself by the lane's
      own status script, so all six answer in one format.
    * A box is held to two things the run's record names: its repo's commit, which is its
      `main`'s tip since the merge, and the system msa2 built for it from that commit. It
      counts as staged when it names the commit as staged with that system as its next
      boot — or names it as applied and booted that system already, which is what a box
      does that the update changes nothing on. The record says which (`staged`, `running`).
    * A failure with a name ends the wait AT ONCE, and is a hold: a box that quarantined
      the commit; one that staged it with another system than msa2 built; one that took
      it live with no reboot; one whose receipt counts `stage.tries` failed tries of the
      commit (Daniel: the second). Every failure a pass found is named, not the first
      alone. A repo's own gate on `main`, where its boxes wait for it (`gated_main`), has
      passed before this station begins: the merge waited for it.
    * A box that could not be asked is UNREAD and asked again, never failed and never
      staged: a lane that is away, a state file the box could not read.
    * A try that failed and is waited on is said once in the journal for each count, with
      how the box's unit ended: its next tick is up to half an hour on, and a journal
      that fell silent for that long would not say why.
    * What bounds the wait is the run's one clock, `stage.ceiling_s` from its FIRST merge
      (ONE CLOCK, above). Past it every box that has not staged is where the press holds,
      each with the last thing it said. A box that never learned of the merge says
      nothing new, and is found here.
    * Every ending but the first is a HOLD, as after the first merge: the run ends `held`,
      the entry names the boxes and the lift, `main` stays closed, the unit fails. What
      the other boxes staged stays staged.
    * With every box staged the run ends `staged`: the press's entry says which update is
      staged, since when and by which run (`staged` in <state>/stands.json), and `main`
      stays closed until part 3 has taken the update live — or a hand's lift.
The builds of a run are ended at `build_ceiling_s` from its start, by the program: the
unit's own ceiling now holds the wait for the boxes too, and msa2's build lock must not be
held that long (prepare.py, MSA2'S BUILD LOCK; hosts/msa2/press.nix has the numbers).

THE LIFT. `--lift` is a hand's (the module's command for it is the roster's `merge.lift`):
it opens `main` on every repo's GitLab — the branch's own rule back as the roster declares
it, then the covering rule off — and, once every one is open, in the press's entry. A repo
whose rules the press did not make is left as it is, by name, and then nothing is said to
be lifted. It runs under the press's one lock, so never beside a part. What it finds
decides what it does (Daniel, 2026-11-20 and 2026-11-21):
    * A hold: it opens `main` and takes the hold away. What a lift does NOT do is undo a
      merge or a stage: after a hold the repos that merged stay merged and the boxes that
      staged stay staged, and the record of the run that stopped says which. A hold of
      part 3's (live.py, WHERE A RUN HOLDS) is lifted alike: the stage stays, and part 3
      then walks again on the same update, from its start (Daniel, 2026-11-22, D3 of #52) —
      but for part 3's hold at its last station, `open`, where every box had booted the
      update and `main` did not open: that one is lifted as an update staged with no hold,
      below, the boxes read first and the update marked live (Daniel, 2026-11-25, D3 of
      #59; `reads_the_boxes`).
    * An update staged, and no hold: it reads the six boxes FIRST. When each has booted
      what it staged (boxes.py, `boot`), it marks the update live — `live` in the entry,
      `staged` gone — and opens `main`. Otherwise it names the boxes and opens nothing.
      Given `--anyway` it opens `main` all the same and takes the stage out of the entry,
      names the boxes, and does not mark the update live: the days since the estate last
      took an update go on counting. A box that was not rebooted still boots the update at
      its next reboot.
    * Neither: every `main` that stands closed is opened, and one that is open is left.
The lift's work is `open_doors`, and part 3's last station, `open`, runs it under the lock
that part's run holds (live.py, MAIN OPENS): one way to open `main`, by hand or by the press,
which names who marked an update live — `the lift, by hand`, or `part 3, run <id>`.

WHAT EVERY BOX SAYS. `--boxes` asks all six through the lane and prints one line each,
held to an update where the press's entry leads to one: the update that is staged; the
one a hold's run was staging; or, with `main` closed and neither a hold nor a stage
named, the one of the run that closed it — this part's newest, which is still walking
when the boxes are asked beside it, or ended on a roster that stops at the merge, or died
there, and the line says which its status says. Otherwise each box says of itself what
it is, a stage told from a system the box switched to live and runs already (boxes.py,
`stands`), and the first line says why: nothing is staged and nothing holds the press, or
a hold stands that names no run of this part. An entry or a status that could not be read
is said so, and nothing is claimed of it. It takes no lock, writes nothing and can be
asked beside a run. Exit 0 when every box was read, 1 when one was not: a box that could
not be asked is never shown as fine.

WHAT A RUN LEAVES. One folder per run under <state>/runs-2, named by the run's start in
UTC — part 1's are under <state>/runs, and neither program lists the other's:
    record.json      the run's record, renamed into place after every step
    systems/<box>    the system built for that box: the out-link, which is its GC root
    logs/<box>.log   what nix said while it built
In each repo's bare copy, refs/taken/<run> keeps the commit the run took for as long as
the run is kept. <state>/status-2.json says where part 2 stands, in part 1's shape, and the
press's entry on the hub's feed carries the run's walk to the wall (feed.py).

THE RECORD, a `press-stage/v5`:
    update    the update that was taken: `run`, the run that prepared it; `asked`, the name
              the start was handed — a run's, or `newest`; when it was `prepared`, and its
              `moves` and `held` as part 1 counted them
    repos.<repo>: `prepared`, the `base` and `commit` of part 1's record; `base`, the tip
              of `main` as this run last read it; `moved`, whether that is another commit;
              `commit`, the commit this run took and pushed; `again` — `own`, `made`,
              `clash` or `unmade` — with `again_reason`, and for a clash the files in
              `clash`; `changed`, every file the commit changes. And of its gate:
              `pushed`, the commit it pushed to the press's branch there, and
              `pushed_at`, the second it did; `request`, its merge request — `iid`, `url`;
              `pipeline`, the one that judges the commit — `id`, `url`, `status`; `gate`
              — `pending`, `waiting`, `green`, `red`, `gone` or `unread` — with
              `gate_reason`, and `gate_s`, how long its verdict took from the push;
              `swept`, the merge requests of an earlier run it closed first; `tidied`,
              whether the run closed its merge request and deleted its branch when it
              ended, with `tidied_reason` where it could not. And of its merge: `ready`,
              whether its merge request is out of its draft; `merged` — `pending`,
              `asked` (the merge was sent, or was about to be, and nothing says how it
              ended), `merged` or `refused` — with `merged_reason` and `merged_at`; `tip`,
              its `main` at its home as read back after the merge; `door` — `open`,
              `closed`, `between`, `other` or `unread`, how its `main` stands on its
              GitLab as this run last read it — with `door_reason`. And where its boxes
              wait for its own gate on `main` (`gated_main`): `main_gate` — `pending`,
              `wait`, `green`, `red` or `unread` — with `main_gate_reason`, and
              `main_gate_at`, when the run read it green. And for every repo
              `main_pipeline`, the pipeline GitLab made for the merged commit on `main`,
              which the closing waited for — None where it made none
    boxes.<box>: `system`, what this run built; `prepared_system`, what part 1 built; and
              `same`, whether they are one path. From a commit of part 1's own they must
              be: the same commit gives the same system (measured 2026-11-14), and a box
              whose system is another is `failed`, by name. From a commit made again they
              differ wherever the system holds something a landing changed, and always on
              the boxes that stamp their commit into their system. And of its stage:
              `stage` — `pending`, `waiting`, `staged`, `running` (it runs the update
              already), `failed` or `unread` — with `stage_reason`; `said`, the lane's
              lines as the box last answered them, and `read_at`; `staged_at`, when it
              first counted as staged
    taken     whether `take` made what the next station takes: every repo's commit, and
              every box's system built from it
    gated     whether `gates` did: every repo's commit pushed and its gate green, on a
              `main` that stood through it. None for a run that never reached the gates
    merged    whether `merge` did: every repo's commit its `main`'s tip. None for a run
              that never reached the merge — every run on a roster that stops at `gates`
    staged    whether every box staged the update, or runs it already. None for a run that
              never reached the boxes
    clock     the run's one clock (ONE CLOCK): `from`, the second of its first merge, and
              its `ceiling_s`. None for a run that merged nothing
    stage     the wait for the boxes: when it `began`, the `ceiling_s` of the one clock,
              the `tries` a box is held at — and `held_at`, the boxes the press was held at
              when it was
    closed    whether `main` is closed, in the press's entry and on every repo's GitLab.
              None for a run that never reached the merge
    through   the station the roster had the run stop after
    entry     what this run did to `main` in the press's entry: None, `closed`, or `opened
              again` when nothing was merged after all
    rounds    how often the update was taken: 1 when no `main` moved under the run
    turned    each time a `main` moved under it: the `round`, the `repo`, the tip the run
              had read (`from`) and the one it found (`to`), and `where` — before the
              push, or under the gates
    detail    the run's sentence, which the wall says under the walk: which update it
              carries and, once it has ended, how — gated, and in which repos the commit was
              made again; not gated, or not taken, and why. The wall's band shows a part's
              sentence in place of a run's reasons (app/hub/site/app.js, `words`), so the
              reasons are in it
    walk      the run's stations (walk.py): `take`, `gates` and — where the roster lets
              the run go on — `merge` are walked, the others wait. The one line the band
              has under a station is what it did and how long it took, in about 27
              characters: `take` says how many systems it built, `gates` how many are
              green and `merge` how many are merged, and when one is bad the count or the
              kind first and the names after. Each box is a station of its own from the
              merge on, `stage-<box>`: they begin together, and each ends by itself
    headline  the few words the wall says in place of a station's name while the merge
              waits for a gate on `main`, `waiting for manamesh's gate`, and while the boxes
              stage side by side, `3 of 6 staged`

HOW A RUN ENDS — the record's `outcome`:
    staged       every repo merged, `main` closed, and every box read as staged on the
                 system msa2 built: part 2's product                               exit 0
    not staged   the ending of a run that ended by itself with the repos as they were,
                 or — on a roster that stops there — with the update merged whole and
                 `main` closed. `taken`, `gated` and `merged` say how far it came, and
                 `why` what stood in the way — or that the run stops there         exit 0
    held         it stopped after its first merge with something in the way — at the
                 merge, at the gate on `main` it waited for there, or at a box that did
                 not stage: a hold is in the press's entry, `main` stays closed, and a
                 hand lifts it                                                     exit 1
    crashed      the program met something it has no name for                      exit 1
    stopped      it was told to stop (SIGTERM, SIGINT)                             exit 1
    died         it ended without a word: written by the NEXT start
A run that crashed or was stopped after its first merge leaves a hold too.
An update is taken whole or not at all: a repo that cannot be read, a clash, a commit that
cannot be made again and a box that will not build each leave it not taken, by name. Every
repo is read, and every clash named, before the first build: nothing is built from a part
of an update. And it is gated whole or not at all: a push or a merge request a GitLab
refuses, a red gate, a merge request another hand closed, a wait that ran out and a `main`
that moved once too often each leave it not gated, by name. Exit 0 for those is on
purpose, as it is for a run of part 1 that is not prepared: nothing is broken on msa2, and
a failed unit pages through hosts_msa2. A hold is the other thing: the estate is in
between and needs a hand, so it fails the unit and that row is its red — and the reporter,
which the unit's end starts, pages it once by name with what lifts it (report.py, A HOLD'S
PAGE; [[press-hold-page]]). Part 2 has no Gatus row (Daniel, 2026-08-18):
what says how a run ended is its last line, its record and the wall's band, which draws any
run that did not end `staged` in red for three minutes — and a hold for as long as it
stands.

A START THAT IS REFUSED writes no record, starts no run and exits 0 (ADR-0102's amendment
of 2026-11-14: the refusal is the part's own, at its start, the same for the button, a
timer and a hand). The check is feed.py's (PART 2'S CHECK) — a part is running, the name
is no update's, the press is held, an update is staged, `main` is closed, nothing is
prepared, the named run is not kept or did not end prepared — and one more here, which
needs the roster: an update that was prepared for other repos or boxes than the press has
today. The hosts' quiet hours are NOT among them, and no merge is refused for them (Daniel,
2026-11-18, against ADR-0102's decision 1 and his own call of 2026-11-17: the quiet hours
go — [[quiet-hours-removed]]). Until they have gone, a merge whose poke reaches a box
between 03:00 and 06:00 UTC is staged there when the box's timer comes round at 06:00, with
`main` closed over it.

IT BUILDS UNDER MSA2'S BUILD LOCK and the press's one lock, as part 1 does (prepare.py,
MSA2'S BUILD LOCK; feed.py): one build at a time on this box, and one part of the press.
While it runs, a start of part 1 is told `part 2 is running`.

WHAT IT SHARES WITH PART 1 is imported from prepare.py and not written twice: the roster,
the read of a repo, the build of a box, the build lock, the record's write, the sweep of
dead runs and the prune. What those say is said under this program's name.
"""
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boxes  # noqa: E402 — what the press asks a box, and how a box stands to an update
import feed  # noqa: E402 — the press's lock, part 2's check, and the entry on the hub's feed
import gitlab  # noqa: E402 — what the press says to a GitLab, and a gate's verdict
import prepare  # noqa: E402 — what part 1 and this part do alike (the header's last paragraph)
import walk  # noqa: E402 — each part's stations, and the one way a walk moves

PART = 2
SCHEMA = "press-stage/v5"
TAG = "[press-stage]"
USAGE = "usage: press-stage --roster FILE (--update RUN|newest | --lift [--anyway] | --boxes)"
# The stations this program walks, by their names in walk.py's list of part 2: three of its
# own, and one for each box — `stage-<box>` — from the merge on. STAGE is the roster's word
# for a run that walks them all (`through`).
STATION = "take"
GATES = "gates"
MERGE = "merge"
STAGE = "stage"
# Where a run's commit is kept in a repo's bare copy for as long as the run is kept.
REFS = "refs/taken/"
# How a run ends that ended by itself short of the part's product — the repos as they were,
# or as far as its roster let it walk — and how one ends that stopped after its first merge
# with something in the way. With every box staged it ends on the product's own word
# (feed.PRODUCT).
NOT_STAGED = "not staged"
HELD = "held"
STAGED = feed.PRODUCT[PART]
# A run's one `why` when it made everything its roster let it make: on a roster that has it
# stop after the gates, and on one that lets it merge.
STOPS_HERE = ("the update is taken, pushed and gated — every gate is green on a main that stood "
              "— and nothing was merged: this roster has a run stop after `gates`, its merge "
              "requests closed. The merge is proven on the drill projects and not on these "
              "repos yet")
MERGED_STOPS_HERE = ("the update is merged — each repo's commit is its main's tip — and main is "
                     "closed, in the press's entry and on each repo's GitLab; this roster has "
                     "a run stop after `merge`, so the boxes' stage was not read. main stays "
                     "closed until a hand opens it, on msa2: %s")
# The hold a run leaves when it stops after its first merge: what the wall names it by —
# the merge itself, or the boxes' stage, where a failure names the box.
HOLD_AT = "the merge"
HOLD_AT_BOXES = "the boxes' stage"
# The name a push signs in with. A GitLab takes any name beside a project's access token:
# the token is the credential.
PUSH_USER = "update-press"
# How long one push may take. And how long each call may take while a run that was stopped
# or crashed tidies the repos behind it: its unit gives it two minutes (hosts/msa2/press.nix),
# and four repos take four calls each at most.
PUSH_TIMEOUT_S = 300
# How long GitLab is given to make a merged commit's pipeline on `main` before the press
# closes that `main` (the header, THE MERGE): it made them 0.4 s and 1.4 s after a merge on
# the forge on 2026-11-23, and makes none at all once its pusher may no longer update the
# branch. Asked every second.
PIPELINE_WAIT_S = 60
LEAVE_TIMEOUT_S = 6
# How often a merge request's opening is tried: GitLab can answer one that lands a few
# hundred milliseconds after its branch's push with 400 (the old press, 2026-08-13).
OPEN_TRIES = 4

# What a box's record says when the run's bound for builds ended its build, or kept it from
# starting (`run`, THE BUILDS' BOUND).
BUILDS_OVER = ("the run's %d s for its builds were over: msa2's build lock is not held "
               "longer than that, and the cache builder waits for it")

# What the shared functions say is said under this program's name.
prepare.TAG = TAG
clip, say, now, iso = prepare.clip, prepare.say, prepare.now, prepare.iso


class Refusal(Exception):
    """Arguments this program does not understand: exit 2, nothing touched."""


class Clash(Exception):
    """A landing changed what the update moves. `files` names where; `why` is the sentence
    the record carries — git's own conflict, or a merge that went through and is not the
    update (the header, THE UPDATE IS TAKEN)."""

    def __init__(self, files, merged=False):
        self.files = list(files)
        self.why = (("on today's main the update would no longer change what it changed when "
                     "it was prepared, in %s: a landing made part of the same change"
                     if merged else "a landing changed the lines the update moves in %s")
                    % (prepare._some(self.files) or "a file git did not name"))
        super().__init__(self.why)


class Unmade(Exception):
    """The update's commit could not be put onto today's main, or what was made is not the
    update. The message is the reason the record carries."""


class Ungated(Exception):
    """A repo's commit could not be taken to its home. The message is the reason the record
    carries."""


class Waited(Exception):
    """A GitLab, or a repo's home, did not answer until the merge's wait was over. Nothing
    was read: the message says what was asked, for how long, and what was last heard."""


class Odd(Exception):
    """A repo's `main` stands on its GitLab in a way the press did not make — rules of
    another hand's — or would not come to stand as asked. The message says how."""


def parse_args(argv):
    """(the roster's file, what is asked, its word): (`update`, the update's name), (`lift`,
    whether `--anyway` came with it) or (`boxes`, None)."""
    if len(argv) >= 3 and argv[0] == "--roster":
        rest = argv[2:]
        if rest == ["--lift"] or rest == ["--lift", "--anyway"]:
            return argv[1], "lift", len(rest) == 2
        if rest == ["--boxes"]:
            return argv[1], "boxes", None
        if len(rest) == 2 and rest[0] == "--update":
            return argv[1], "update", rest[1]
    raise Refusal("it takes --roster FILE and then --update RUN|newest, --lift [--anyway] or "
                  "--boxes, and nothing else, not: %s" % (" ".join(argv) or "(no argument)"))


# ---------------------------------------------------------------- git, in a bare copy

def git(mirror, args, fine=(0,), stdin=None, env=None, raw=False):
    """git in a repo's bare copy: (its exit, what it printed). An exit that is not among
    `fine` is Unmade, in git's own words — a question git could not answer is never taken
    for an answer. `stdin` is bytes handed to it; `raw` returns what it printed as bytes."""
    handed = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    p = subprocess.run(["git", "--git-dir", mirror] + list(args), capture_output=True,
                       env=dict(prepare.git_env(), **(env or {})), **handed)
    if p.returncode not in fine:
        said = (p.stderr or p.stdout).decode("utf-8", "replace")
        raise Unmade("git %s: %s" % (args[0], clip(said or "exit %d, and it said nothing"
                                                   % p.returncode, 200)))
    return p.returncode, p.stdout if raw else p.stdout.decode("utf-8", "replace")


def changed(mirror, before, after):
    """The files that differ between two commits or trees, by git's own word."""
    _, out = git(mirror, ["diff-tree", "-r", "--no-renames", "--name-only", "-z", before, after])
    return sorted(path for path in out.split("\0") if path)


def entries(mirror, rev, paths):
    """{path: (its mode, its content's name)} of these files at a commit or a tree, for the
    ones that are there."""
    found = {}
    if paths:
        _, out = git(mirror, ["ls-tree", "-z", rev, "--"] + list(paths))
        for row in out.split("\0"):
            if row:
                meta, path = row.split("\t", 1)
                mode, _kind, name = meta.split()
                found[path] = (mode, name)
    return found


def lines_changed(mirror, before, after, path):
    """What one file's change is made of: the lines it takes away and the lines it adds, in
    order, with nothing of where in the file they stand — or None for a change that is not
    one of lines (a file's mode, a file git reads as binary)."""
    _, out = git(mirror, ["diff-tree", "-p", "-U0", "--no-renames", before, after, "--", path])
    lines = out.split("\n")
    first = next((at for at, line in enumerate(lines) if line.startswith("@@")), None)
    if first is None:
        return None
    return [line for line in lines[first:] if not line.startswith("@@")]


def message_of(mirror, commit):
    """A commit's message, as the bytes git keeps: what follows the first empty line."""
    _, text = git(mirror, ["cat-file", "commit", commit], raw=True)
    return text.partition(b"\n\n")[2]


# ---------------------------------------------------------------- the update, on today's main

def not_the_same(mirror, was_base, was_commit, tip, tree, names):
    """The files in which the update, put onto today's `main`, does not change what it
    changed when it was prepared — none, when the moves are the same moves. `names` is what
    the prepared commit changes; `tree` is what git's merge made of it on `tip`. A file no
    landing touched must simply be the prepared commit's; one a landing touched too must
    take away and add the very same lines — which also names a file that only one of the
    two changes."""
    paths = sorted(set(names) | set(changed(mirror, tip, tree)))
    then, then_moved = entries(mirror, was_base, paths), entries(mirror, was_commit, paths)
    today, today_moved = entries(mirror, tip, paths), entries(mirror, tree, paths)
    differ = []
    for path in paths:
        if today.get(path) == then.get(path):
            same = today_moved.get(path) == then_moved.get(path)
        else:
            was = lines_changed(mirror, was_base, was_commit, path)
            same = was is not None and was == lines_changed(mirror, tip, tree, path)
        if not same:
            differ.append(path)
    return differ


def locked(mirror, rev):
    """What a commit's or a tree's flake.lock holds each of the flake's own inputs at: the
    whole of what it locks — the revision, its content's hash, when it was changed. An
    input that follows another is left out: it stands wherever that one does."""
    return {name: node["locked"] for name, node in prepare.lock_roots(
        json.loads(prepare.show(mirror, rev, "flake.lock"))).items() if node["own"]}


def _at(node):
    """Where a lock holds an input, in a sentence: its revision, cut short."""
    return (node.get("rev") or "no revision")[:12] if isinstance(node, dict) else "nothing"


def lock_holds(mirror, was_base, was_commit, tip, commit):
    """The lock of the commit made again, read back by what it means (the header): every
    input the update moves stands where the update moves it, and every other where today's
    `main` has it — else Unmade, by name. Held to the whole of what a lock says of an
    input, never to its revision alone: Nix itself takes a revision whose content hash is
    another's without a word, for as long as the store holds that content (measured with
    nix 2.34.9 on 2026-11-17: the README, «The same moves on today's `main`»)."""
    try:
        was, will, has, got = (locked(mirror, rev) for rev in (was_base, was_commit, tip, commit))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unmade("a lock could not be read back: %s"
                     % clip("%s: %s" % (type(e).__name__, e), 200))
    for name in sorted(set(has) | set(got) | set(will)):
        moves = name in was and name in will and will[name] != was[name]
        want = will[name] if moves else has.get(name)
        have = got.get(name)
        if have != want:
            raise Unmade("the lock made again holds %s at %s%s, where %s %s"
                         % (name, _at(have),
                            " with another content hash" if _at(have) == _at(want) else "",
                            "the update moves it to" if moves else "today's main has it at",
                            _at(want)))


def take_commit(mirror, was_base, was_commit, tip, roster):
    """The commit this run takes for one repo (the header, THE UPDATE IS TAKEN): part 1's
    own where `main` stands where the update was prepared, else the same moves on today's
    tip. Returns (the commit, whether it is part 1's own, the files it changes). Clash when
    a landing changed what the update moves; Unmade when the commit could not be made, or
    what was made is not the update."""
    rc, _ = git(mirror, ["rev-parse", "--verify", "--quiet", was_commit + "^{commit}"], fine=(0, 1))
    if rc != 0:
        raise Unmade("msa2's copy of the repo does not hold the commit the update names (%s)"
                     % was_commit[:12])
    rc, parent = git(mirror, ["rev-parse", "--verify", "--quiet", was_commit + "^"], fine=(0, 1))
    if rc != 0 or parent.strip() != was_base:
        raise Unmade("the commit the update names (%s) does not sit on the main its record "
                     "names (%s)" % (was_commit[:12], was_base[:12]))
    body = message_of(mirror, was_commit)
    if roster["marker"].encode() not in body.split(b"\n"):
        # The line that makes a box stage a landing and not switch to it: without it the
        # merge of this commit would go live on every box at once.
        raise Unmade("the commit the update names (%s) does not carry the stage marker, `%s`, "
                     "as a line of its own" % (was_commit[:12], roster["marker"]))
    names = changed(mirror, was_base, was_commit)
    if tip == was_base:
        return was_commit, True, names
    rc, _ = git(mirror, ["merge-base", "--is-ancestor", was_base, tip], fine=(0, 1))
    if rc != 0:
        raise Unmade("today's main (%s) no longer holds the commit the update was prepared "
                     "on (%s): its history was rewritten" % (tip[:12], was_base[:12]))
    rc, out = git(mirror, ["merge-tree", "--write-tree", "--no-messages", "--name-only", "-z",
                           "--merge-base=" + was_base, tip, was_commit], fine=(0, 1))
    fields = [field for field in out.split("\0") if field]
    if rc == 1:
        raise Clash(sorted(set(fields[1:])))
    if not fields or not prepare.COMMIT_RE.match(fields[0]):
        raise Unmade("git merge-tree ended well and named no tree")
    tree = fields[0]
    differ = not_the_same(mirror, was_base, was_commit, tip, tree, names)
    if differ:
        raise Clash(differ, merged=True)
    when = "@%s +0000" % git(mirror, ["show", "-s", "--format=%ct", tip])[1].strip()
    who = roster["committer"]
    _, out = git(mirror, ["commit-tree", tree, "-p", tip, "-F", "-"], stdin=body,
                 env={"GIT_AUTHOR_NAME": who["name"], "GIT_AUTHOR_EMAIL": who["email"],
                      "GIT_COMMITTER_NAME": who["name"], "GIT_COMMITTER_EMAIL": who["email"],
                      "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when})
    commit = out.strip()
    if not prepare.COMMIT_RE.match(commit):
        raise Unmade("git commit-tree ended well and named no commit")
    lock_holds(mirror, was_base, was_commit, tip, commit)
    return commit, False, names


# ---------------------------------------------------------------- the status, and the wall

def write_status(state, process=None):
    """Where part 2 stands, in one file and in part 1's shape (feed.py reads both alike),
    renamed into place: the run that started last and the newest that has ended, each with
    the update it carries, and the newest run's walk and sentence under that run's own
    name. `process` is the caller's own name while its run is in flight. A record that
    cannot be read is `unread` by name and counts as the newest and as ended."""
    runs_dir = feed.runs_path(state, PART)
    newest = finished = staged = acts = detail = headline = None
    for run_id in sorted(os.listdir(runs_dir)):
        path = os.path.join(runs_dir, run_id, "record.json")
        if not prepare.ID_RE.match(run_id) or not os.path.exists(path):
            continue  # not a run of this program's, or a start that never wrote a record
        try:
            started = prepare.started_of(run_id)
        except ValueError:
            continue  # shaped like a run's name and no moment in time: not a run either
        entry = {"id": run_id, "started": started, "ended": None, "outcome": "unread",
                 "why": [], "update": None}
        acts = detail = headline = None
        try:
            with open(path) as f:
                rec = json.load(f)
            outcome, why = rec.get("outcome"), rec.get("why") or []
            if not isinstance(outcome, str) or not isinstance(why, list):
                raise ValueError("it names no outcome this program wrote")
            update = rec.get("update") if isinstance(rec.get("update"), dict) else {}
            # When each of the three products of the update this run carries was made: the
            # first is part 1's, the second this part's — the moment a run ended with every
            # box staged — and the third part 3's.
            entry.update(outcome=outcome, why=[clip(line) for line in why], ended=rec.get("ended"),
                         update={"prepared": update.get("prepared"),
                                 "staged": rec.get("ended") if outcome == STAGED else None,
                                 "live": None})
            acts = prepare.walk_of(rec)
            detail = rec.get("detail") if isinstance(rec.get("detail"), str) else None
            headline = rec.get("headline") if isinstance(rec.get("headline"), str) else None
        except (OSError, ValueError, AttributeError) as e:
            entry["why"] = ["its record was not read: %s" % clip(e, 200)]
        newest = entry
        if entry["outcome"] != "running":
            finished = entry
        if entry["outcome"] == feed.PRODUCT[PART]:
            staged = entry
    in_flight = newest is not None and newest["outcome"] == "running"
    status = {"schema": feed.STATUS_SCHEMA, "written": iso(now()), "newest": newest,
              "finished": finished, "prepared": None, "staged": staged,
              "process": process if in_flight else None,
              "walk": ({"run": newest["id"], "point": walk.point(acts), "acts": acts,
                        "detail": detail}
                       if newest is not None and acts is not None else None)}
    if status["walk"] is not None and headline is not None:
        # The few words in place of a station's name, where the run has them: while the
        # boxes stage side by side, and for as long as a hold shows that walk.
        status["walk"]["headline"] = headline
    tmp = feed.status_path(state, PART) + ".tmp"
    with open(tmp, "w") as f:
        json.dump(status, f, indent=1)
        f.write("\n")
    os.replace(tmp, feed.status_path(state, PART))


# What a write of the status last said it could not do: said once, and again when the
# reason is another (prepare.py's rule for a run's writes for the wall).
_SAID = {"status": None}


def told(state, run_dir, rec, acts):
    """The run's walk has moved: write the record, then the status and the press's entry on
    the hub's feed, which carry the walk to the wall. The record is what a run stands on; a
    status or an entry that could not be written is said, and the run goes on."""
    rec["walk"] = acts
    prepare.write_record(run_dir, rec)
    try:
        write_status(state, prepare.process_of(os.getpid()))
        _SAID["status"] = None
    except Exception as e:  # noqa: BLE001 — the wall's picture is not what a run stands on
        words = clip("%s: %s" % (type(e).__name__, e))
        if _SAID["status"] != words:
            say("part 2's status was not written at a station, and the wall is not told "
                "where the run stands: %s" % words)
        _SAID["status"] = words
    tell_feed(state, "running", station=True)


def tell_feed(state, mine, station=False):
    """The press's entry on the hub's feed, written anew as a run of this part's (prepare.py,
    `tell_feed`, says what a failure to write it costs: nothing of the run)."""
    prepare.tell_feed(state, mine, station=station, part=PART)


def earlier_walks(runs_dir):
    """The walks of the kept runs of this part: what a station's usual length is taken from.
    A station counts only where it ended well (walk.usual), however its run ended."""
    walks = []
    for run_id in sorted(os.listdir(runs_dir)):
        try:
            with open(os.path.join(runs_dir, run_id, "record.json")) as f:
                acts = prepare.walk_of(json.load(f))
        except (OSError, ValueError):
            continue
        if acts is not None:
            walks.append(acts)
    return walks


# ---------------------------------------------------------------- the station

def fits(roster, prepared):
    """Why an update is not one for the press as it is today, or None: it was prepared for
    the repos and the boxes the roster holds, each box in the repo it is in today."""
    was = {name: box.get("repo") for name, box in prepared["boxes"].items()}
    today = {box["name"]: box["repo"] for box in roster["boxes"]}
    if set(prepared["repos"]) != set(roster["repos"]) or was != today:
        def listed(boxes, repos):
            return "the boxes %s, in the repos %s" % (", ".join(sorted(boxes)), ", ".join(sorted(repos)))

        return ("run %s prepared its update for other repos or boxes than the press has today "
                "— then %s; today %s — a new update has to be prepared"
                % (prepared["id"], listed(was, prepared["repos"]), listed(today, roster["repos"])))
    return None


def take(roster, state, run_id, run_dir, rec, child, moved, cut):
    """The station: read every repo's `main`, take each repo's commit — part 1's own, or
    the same moves on today's tip — and build every box's system from it. Returns why the
    update was not taken, a line each; nothing, when it was. `cut` says when the run's
    bound for builds was reached (`run`, THE BUILDS' BOUND): a build that was ended by it
    says so, and none is started after it."""
    boxes = roster["boxes"]
    moved(walk.begin(rec["walk"], STATION, time.time(), doing="reading the repos", n=len(boxes)))
    mirrors = {}
    for name, repo in roster["repos"].items():
        entry = rec["repos"][name]
        say("%s: reading %s of %s" % (name, repo["branch"], repo["url"]))
        try:
            mirror, tip = prepare.read_repo(state, name, repo, roster["fetch_retries"],
                                            roster["fetch_wait_s"])
        except prepare.Unread as e:
            entry.update(read="unread", reason=clip(e))
            say("%s: unread — %s" % (name, entry["reason"]))
            continue
        entry.update(read="ok", base=tip, moved=tip != entry["prepared"]["base"])
        mirrors[name] = mirror
        say("%s: %s at %s — %s" % (name, repo["branch"], tip,
                                   "it has moved since the update was prepared on %s"
                                   % entry["prepared"]["base"][:12] if entry["moved"]
                                   else "where the update was prepared"))
    prepare.write_record(run_dir, rec)
    unread = [name for name, entry in rec["repos"].items() if entry["read"] != "ok"]
    if unread:
        moved(walk.fail(rec["walk"], STATION, time.time(), "%d of %d repos unread: %s"
                        % (len(unread), len(rec["repos"]), ", ".join(unread))))
        return ["%s: unread — %s" % (name, rec["repos"][name]["reason"]) for name in unread]

    moved(walk.count(rec["walk"], STATION, 0, doing="putting the update onto today's main"))
    for name in sorted(mirrors):
        entry = rec["repos"][name]
        was = entry["prepared"]
        try:
            commit, own, files = take_commit(mirrors[name], was["base"], was["commit"],
                                             entry["base"], roster)
            # The ref is what keeps the commit in the bare copy while the run is kept, and
            # what lets nix fetch it by its hash (prepare.py's rule for part 1's commits).
            git(mirrors[name], ["update-ref", REFS + run_id, commit])
        except Clash as e:
            entry.update(again="clash", clash=e.files, again_reason=e.why)
            say("%s: refused — %s" % (name, entry["again_reason"]))
            continue
        except Unmade as e:
            entry.update(again="unmade", again_reason=clip(e))
            say("%s: its commit was not made again — %s" % (name, entry["again_reason"]))
            continue
        entry.update(again="own" if own else "made", commit=commit, changed=files)
        say("%s: %s" % (name, "part 1's own commit, %s" % commit[:12] if own
                        else "the same moves on today's main — its commit is %s, where part "
                             "1's was %s" % (commit[:12], was["commit"][:12])))
    prepare.write_record(run_dir, rec)
    clashes = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "clash")
    unmade = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "unmade")
    if clashes or unmade:
        # The band's line under a station is short: the kind first, the repos after. Which
        # files, and why, is the run's sentence and its record.
        failed = (["a clash in %s" % ", ".join(clashes)] if clashes else []) + (
            ["not made again: %s" % ", ".join(unmade)] if unmade else [])
        moved(walk.fail(rec["walk"], STATION, time.time(), "; ".join(failed)))
        return (["%s: %s — this prepared update is refused, and a new one has to be prepared"
                 % (name, rec["repos"][name]["again_reason"]) for name in clashes]
                + ["%s: the update could not be put onto today's main — %s"
                   % (name, rec["repos"][name]["again_reason"]) for name in unmade])

    why = []
    for box in boxes:
        name = box["name"]
        entry, repo = rec["boxes"][name], rec["repos"][box["repo"]]
        if cut["at"] is not None:
            # The bound was reached under an earlier build, or while the run waited: this
            # box's build is not started, and msa2's build lock is given back.
            entry.update(state="failed", reason=BUILDS_OVER % roster["build_ceiling_s"])
            say("%s: not built — %s" % (name, entry["reason"]))
            why.append("%s: not built — %s" % (name, entry["reason"]))
            continue
        entry["state"] = "building"
        moved(walk.count(rec["walk"], STATION,
                         sum(1 for other in rec["boxes"].values() if other["state"] == "built"),
                         doing="building %s" % name))
        say("%s: building %s at %s" % (name, box["attr"], repo["commit"]))
        began = time.monotonic()
        system, reason = prepare.build_box(run_dir, box, mirrors[box["repo"]], repo["commit"],
                                           roster["cores"], child)
        entry["seconds"] = int(time.monotonic() - began)
        if not system and cut["at"] is not None:
            reason = "its build was ended after %d s — %s" % (
                entry["seconds"], BUILDS_OVER % roster["build_ceiling_s"])
        if not system:
            entry.update(state="failed", reason=clip(reason))
            say("%s: will not build — %s" % (name, entry["reason"]))
            why.append("%s: will not build — %s" % (name, entry["reason"]))
            continue
        entry.update(system=system, same=system == entry["prepared_system"])
        if repo["again"] == "own" and not entry["same"]:
            entry.update(state="failed", reason=(
                "part 1's own commit built another system here than run %s recorded: %s, where "
                "the update holds %s" % (rec["update"]["run"], system, entry["prepared_system"])))
            say("%s: %s" % (name, entry["reason"]))
            why.append("%s: %s" % (name, entry["reason"]))
            continue
        entry["state"] = "built"
        say("%s: built %s in %d s — %s" % (name, system, entry["seconds"],
                                           "the system part 1 built" if entry["same"]
                                           else "another system than part 1's, from a commit "
                                                "made again"))
    failed = [name for name, entry in rec["boxes"].items() if entry["state"] == "failed"]
    done = len(boxes) - len(failed)
    if failed:
        moved(walk.fail(walk.count(rec["walk"], STATION, done), STATION, time.time(),
                        "%d of %d will not build: %s" % (len(failed), len(boxes), ", ".join(failed))))
    else:
        # The band appends how long the station took, and the line holds about 27
        # characters (read off the wall twice on 2026-11-17, each time cut short).
        moved(walk.end(walk.count(rec["walk"], STATION, done), STATION, time.time(),
                       did="%d built" % done))
    return why


# ---------------------------------------------------------------- the gates

def mirror_of(state, name):
    """msa2's bare copy of a repo: where prepare.py's `read_repo` keeps it."""
    return os.path.join(state, "repos", name + ".git")


def remote_tip(repo):
    """The tip of a repo's branch at its home, read now, with the read-only pair — the door
    every read of `main` goes through. Unread, in git's own words, when the home did not
    say. A transfer that stalls is given up after half a minute, not held for ever."""
    rc, out, err = prepare.run_git(
        ["ls-remote", "--refs", repo["url"], "refs/heads/" + repo["branch"]], repo=repo,
        env={"GIT_HTTP_LOW_SPEED_LIMIT": "1000", "GIT_HTTP_LOW_SPEED_TIME": "30"})
    tip = out.split()[0] if rc == 0 and out.split() else ""
    if not prepare.COMMIT_RE.match(tip):
        raise prepare.Unread(clip(err.strip() or "its home named no %s" % repo["branch"], 200))
    return tip


def moved_mains(roster, rec):
    """Each repo whose `main` no longer stands where this run read it: {repo: its tip now}.
    Unread, with the repo's name, when a home did not say — which is no answer."""
    found = {}
    for name in sorted(roster["repos"]):
        try:
            tip = remote_tip(roster["repos"][name])
        except prepare.Unread as e:
            raise prepare.Unread("%s: %s" % (name, e))
        if tip != rec["repos"][name]["base"]:
            found[name] = tip
    return found


def push(mirror, repo, commit, branch):
    """Push one commit to the press's branch at a repo's home: with force, since the branch
    is the press's own and a round's commit does not sit on the last one's, and with the
    token that merges. git runs the helper and reads what it prints, so the token reaches
    neither a command line nor the environment (prepare.py, `credential_helper`)."""
    helper = '!f() { echo "username=%s"; echo "password=$(cat %s)"; }; f' % (
        PUSH_USER, shlex.quote(repo["merge_token_file"]))
    cmd = ["git", "-c", "credential.helper=", "-c", "credential.helper=" + helper,
           "--git-dir", mirror, "push", "--quiet", "--force", repo["url"],
           "%s:refs/heads/%s" % (commit, branch)]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", env=prepare.git_env(), timeout=PUSH_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise Ungated("its push did not end in %d s" % PUSH_TIMEOUT_S)
    if p.returncode != 0:
        raise Ungated("its push was refused — %s"
                      % clip(p.stderr.strip() or "git exited %d and said nothing" % p.returncode, 240))


def cancelled(repo, pipeline, timeout):
    """Cancel a pipeline nothing waits for any more, so that it does not hold the gate's lane
    and every landing behind it. A GitLab that will not — the pipeline ended meanwhile — is
    said and stands in nobody's way; one that does not answer is the caller's to hear."""
    try:
        gitlab.cancel(repo, pipeline, timeout)
        return True
    except gitlab.Refused as e:
        say("pipeline %d was not cancelled: %s" % (pipeline, clip(e, 160)))
        return False


def closed(repo, iid, timeout):
    """Close a merge request of the press, and first cancel its pipeline where that has not
    ended. The merge request is asked which pipeline it has now: what a run last read of a
    gate is not what the gate is, and one it never read — it ended right after its push —
    has a pipeline all the same."""
    pipe = (gitlab.request(repo, iid, timeout) or {}).get("head_pipeline")
    if (isinstance(pipe, dict) and isinstance(pipe.get("id"), int)
            and pipe.get("status") not in gitlab.ENDED):
        cancelled(repo, pipe["id"], timeout)
    gitlab.close_request(repo, iid, timeout)


def sweep(repo, branch, timeout=gitlab.TIMEOUT_S):
    """What an earlier run left at a repo's home goes before this run opens its own (the
    header, THE GATES): every open merge request from the press's branch is closed, its
    pipeline cancelled where it has not ended, and the branch is deleted. Returns the merge
    requests it closed."""
    swept = []
    for found in gitlab.open_requests(repo, branch, timeout):
        iid = found.get("iid") if isinstance(found, dict) else None
        if not isinstance(iid, int):
            continue
        closed(repo, iid, timeout)
        swept.append(iid)
    gitlab.delete_branch(repo, branch, timeout)
    return swept


def open_request(repo, branch, title, description, pause):
    """Open a repo's merge request, trying a 400 again (OPEN_TRIES): the last one is the
    refusal, since a refusal no try can change — a title GitLab will not take — reads the
    same. Any other answer is one at once: a token that is refused is refused once."""
    for attempt in range(OPEN_TRIES):
        try:
            made = gitlab.open_request(repo, branch, title, description)
        except gitlab.Refused as e:
            if e.status != 400 or attempt + 1 == OPEN_TRIES:
                raise
            time.sleep(min(2 * (attempt + 1), pause))
            continue
        if not (isinstance(made, dict) and isinstance(made.get("iid"), int)):
            raise gitlab.Away("%s opened a merge request and did not say which" % repo["api"])
        return made


def described(rec, run_id):
    """What a merge request of the press says of itself."""
    update = rec["update"]
    moves = ("" if update.get("moves") is None else ": %s%s" % (
        prepare.moves_word(update["moves"]),
        ", %d held" % update["held"] if update.get("held") else ""))
    return ("The press's part 2 opened this in its run %s on msa2, for the update that run %s "
            "prepared%s.\n\nIt is the press's to merge, never a hand's: a run that ends "
            "without a merge closes it and deletes its branch (hosts/msa2/press/README.md)."
            % (run_id, update["run"], moves))


def leave(roster, rec, timeout=gitlab.TIMEOUT_S):
    """Nothing of the press stays open on the repos (the header, THE GATES): close every
    merge request this run opened, delete its branch, and cancel a pipeline it leaves
    running. Each repo by itself — what one GitLab will not do is said in that repo's
    record (`tidied`, `tidied_reason`) and keeps no other from being tidied; the next start
    takes over what is left. Returns the repos something was left in."""
    branch, left = roster["gates"]["branch"], []
    for name in sorted(rec["repos"]):
        entry, repo = rec["repos"][name], roster["repos"][name]
        req = entry.get("request")
        if not entry.get("pushed") or entry.get("tidied"):
            continue  # nothing of this run's is there, or it is gone already
        what = "!%d and %s" % (req["iid"], branch) if req is not None else branch
        if entry.get("merged") == "asked":
            # Its merge was sent and nothing says how it ended: a merge request that may be
            # merging is not closed under its own merge. A hand reads it (the hold says so).
            entry.update(tidied=False, tidied_reason="its merge was sent and how it ended is "
                                                     "unread: nothing of it was closed")
            left.append(name)
            say("%s: %s left as it is — its merge was sent and how it ended is unread"
                % (name, what))
            continue
        merged = entry.get("merged") == "merged"
        try:
            # A merge request that is merged is closed already, and its GitLab took the
            # branch with it; a branch it left behind goes here.
            if req is not None and not merged:
                closed(repo, req["iid"], timeout)
            gitlab.delete_branch(repo, branch, timeout)
        except (gitlab.Away, gitlab.Refused) as e:
            entry.update(tidied=False, tidied_reason=clip(e, 200))
            left.append(name)
            say("%s: %s stayed — %s; the next start takes it over" % (name, what, clip(e, 200)))
            continue
        entry.update(tidied=True, tidied_reason=None)
        if not merged:
            say("%s: %s" % (name, "closed !%d and deleted %s" % (req["iid"], branch)
                            if req is not None else "deleted %s" % branch))
    return left


def turned(rec, found, where):
    """A `main` has moved under the run: say it, and write it into the record's `turned`. The
    caller takes the update again."""
    for name in sorted(found):
        entry = rec["repos"][name]
        rec["turned"].append({"round": rec["rounds"], "repo": name, "from": entry["base"],
                              "to": found[name], "where": where, "at": iso(now())})
        say("%s: main moved %s — it stands at %s, and the commit this run took sits on "
            "%s: the update is taken again" % (name, where, found[name][:12],
                                               entry["base"][:12]))


def gates(roster, state, run_id, run_dir, rec, moved, deadline):
    """The station (the header, THE GATES): hold every commit against its `main`, push it,
    open its merge request, and wait for every gate. Returns (why the update is not gated,
    a line each — nothing when it is; whether a `main` moved — then nothing else is said,
    and the caller takes the update again)."""
    conf, repos = roster["gates"], roster["repos"]
    branch, names = conf["branch"], sorted(roster["repos"])

    def flush():
        prepare.write_record(run_dir, rec)

    def green():
        return sum(1 for name in names if rec["repos"][name]["gate"] == "green")

    def bad(line, why):
        moved(walk.fail(walk.count(rec["walk"], GATES, green()), GATES, time.time(), line))
        return why, False

    def turn(found, where):
        turned(rec, found, where)
        flush()
        return [], True

    moved(walk.count(walk.begin(rec["walk"], GATES, time.time(), doing="reading each main again",
                                n=len(names)), GATES, green()))
    # Before anything is pushed: a commit is good for the tip it was taken on, and the
    # builds since then took minutes. A home that does not say is asked again, as often and
    # as far apart as a read of a repo is (prepare.py, `read_repo`): the gates' own wait has
    # not begun, and a forge that blinks must not cost a round's builds.
    failed = 0
    while True:
        try:
            found = moved_mains(roster, rec)
            break
        except prepare.Unread as e:
            failed += 1
            if failed > roster["fetch_retries"]:
                return bad("main unread", ["%s — main was not read again before the push, in %d "
                                           "tries" % (e, failed)])
            say("%s — main was not read again; once more in %d s (%d/%d)"
                % (clip(e, 200), roster["fetch_wait_s"], failed, roster["fetch_retries"]))
            time.sleep(roster["fetch_wait_s"])
    if found:
        return turn(found, "before the push")
    if time.monotonic() >= deadline:
        return bad("no time left", ["the %d s a run may wait on its gates were over before "
                                    "this round's push" % conf["ceiling_s"]])

    moved(walk.count(rec["walk"], GATES, green(), doing="pushing"))
    for name in names:
        entry, repo = rec["repos"][name], repos[name]
        if entry["request"] is not None and entry["pushed"] == entry["commit"]:
            continue  # its main stood through the last round: its merge request and verdict stand
        try:
            if entry["request"] is None:
                swept = sweep(repo, branch)
                if swept:
                    entry["swept"] = swept
                    say("%s: an earlier run had left %s open — closed, and its branch deleted"
                        % (name, ", ".join("!%d" % iid for iid in swept)))
            push(mirror_of(state, name), repo, entry["commit"], branch)
            entry.update(pushed=entry["commit"], pushed_at=int(time.time()), gate="waiting",
                         gate_reason=None, pipeline=None, gate_s=None, tidied=None,
                         tidied_reason=None)
            if entry["request"] is None:
                # Its title is the commit's subject behind the word that makes it a draft
                # (the header, THE MERGE), cut so that the two together are a title GitLab
                # takes. The subject is kept: the merge takes the word away again.
                subject = git(mirror_of(state, name), ["show", "-s", "--format=%s", entry[
                    "commit"]])[1].strip()[:prepare.SUBJECT_MAX - len(gitlab.DRAFT)]
                made = open_request(repo, branch, subject, described(rec, run_id), conf["poll_s"])
                entry["request"] = {"iid": made["iid"], "url": made.get("web_url"),
                                    "title": subject}
                entry["ready"] = False
                say("%s: pushed %s to %s and opened !%d, as a draft — %s"
                    % (name, entry["commit"][:12], branch, made["iid"], made.get("web_url")))
            else:
                say("%s: pushed %s to %s, under !%d" % (name, entry["commit"][:12], branch,
                                                       entry["request"]["iid"]))
        except (Ungated, Unmade, gitlab.Away, gitlab.Refused) as e:
            words = ("its GitLab did not answer — %s" % e if isinstance(e, gitlab.Away)
                     else refusal(e) if isinstance(e, gitlab.Refused) else str(e))
            # No gate is there to judge anything: `pending`, with why — or `unread`.
            entry.update(gate="unread" if isinstance(e, gitlab.Away) else "pending",
                         gate_reason=clip(words))
            flush()
            say("%s: not taken to its repo — %s" % (name, entry["gate_reason"]))
            # The others are not pushed for nothing: a gate that cannot count is not started.
            return bad("not pushed: %s" % name,
                       ["%s: its commit was not taken to its repo — %s" % (name, entry["gate_reason"])])
        flush()

    seen, said, quiet_from = {}, {}, time.monotonic()
    while True:
        unread, red, running, changed = {}, [], False, False
        # Whether every gate was green before this read of each `main`: only then is that
        # read one that came after the last verdict.
        all_green = green() == len(names)
        # `main` first: a gate whose commit can no longer become `main` is not read.
        try:
            found = moved_mains(roster, rec)
        except prepare.Unread as e:
            found, unread["main"] = {}, str(e)
        for name in names:
            entry, repo = rec["repos"][name], repos[name]
            if entry["gate"] == "green" or name in found:
                continue
            try:
                mr = gitlab.request(repo, entry["request"]["iid"])
                pipe = gitlab.pipeline_of(mr, entry["commit"])
                jobs = (gitlab.jobs(repo, pipe["id"])
                        if pipe is not None and pipe.get("status") != "success" else None)
            except gitlab.Away as e:
                unread[name] = str(e)
                entry.update(gate="unread", gate_reason=clip(e))
                continue
            except gitlab.Refused as e:
                entry.update(gate="unread", gate_reason=clip(refusal(e, "refused the read")))
                red.append("%s: its gate was not read — %s" % (name, clip(refusal(e), 200)))
                continue
            state_, words = gitlab.verdict(mr, jobs, entry["commit"])
            sign, runs = gitlab.trace(mr, jobs, entry["commit"])
            changed = changed or seen.get(name) != sign
            seen[name], running = sign, running or runs
            if pipe is not None:
                entry["pipeline"] = {"id": pipe["id"], "url": pipe.get("web_url"),
                                     "status": pipe.get("status")}
            took = max(0, int(time.time()) - entry["pushed_at"])
            if state_ == "green":
                entry.update(gate="green", gate_reason=words, gate_s=took)
                say("%s: its gate is green — %s, %d s after its push" % (name, words, took))
            elif state_ in ("red", "gone"):
                entry.update(gate=state_, gate_reason=words, gate_s=took)
                at = (entry["pipeline"] or {}).get("url") or entry["request"]["url"]
                red.append("%s: %s — %s%s" % (
                    name, "its gate is red" if state_ == "red" else "its gate cannot count",
                    words, " (%s)" % at if at else ""))
            else:
                entry.update(gate="waiting", gate_reason=words)
        flush()
        for key in list(said):
            if key not in unread:
                say("%s: read again" % key)
                del said[key]
        for key, words in unread.items():
            if said.get(key) != words:
                said[key] = words
                say("%s: unread — %s; waited for, and counted as nothing" % (key, clip(words, 200)))
        waiting = [name for name in names if rec["repos"][name]["gate"] != "green"]
        if red:
            for line in red:
                say(line)
            kinds = []
            for kind, word in (("red", "red"), ("gone", "closed by a hand")):
                which = sorted(name for name in names if rec["repos"][name]["gate"] == kind)
                if which:
                    kinds.append("%s: %s" % (word, ", ".join(which)))
            return bad("; ".join(kinds) or "a gate was not read", red)
        if found:
            return turn(found, "under the gates")
        if all_green and "main" not in unread:
            moved(walk.end(walk.count(rec["walk"], GATES, len(names)), GATES, time.time(),
                           did="%d green" % len(names)))
            return [], False
        doing = ("waiting for %s" % ", ".join(waiting) if waiting
                 else "every gate is green — reading each main once more")
        here = next(act for act in rec["walk"] if act["id"] == GATES)
        if here.get("k") != green() or here.get("doing") != doing:
            moved(walk.count(rec["walk"], GATES, green(), doing=doing))
        at = time.monotonic()
        if unread or changed or running:
            quiet_from = at  # what cannot be seen is never called quiet
        what = ", ".join(waiting) or "each main, which was not read"
        if at >= deadline:
            return bad("no verdict: %s" % ", ".join(waiting or ["main unread"]),
                       ["no verdict %d s after the first push — still waited for: %s%s"
                        % (conf["ceiling_s"], what,
                           "; unread: %s" % ", ".join(sorted(unread)) if unread else "")])
        if at - quiet_from >= conf["quiet_s"]:
            # Each gate's own last word says which it is: no pipeline was made for the
            # commit, or one waits for a runner that is not there.
            return bad("nothing ran: %s" % ", ".join(waiting),
                       ["nothing has run or changed in the gates of %s for %d s — %s"
                        % (what, conf["quiet_s"], "; ".join(
                            "%s: %s" % (name, rec["repos"][name]["gate_reason"]) for name in waiting))])
        if waiting or unread:
            time.sleep(conf["poll_s"])
        # …and with every gate green and nothing unread, each `main` is read once more at
        # once: a run is gated on a `main` that stood when its last verdict was in, not on one
        # read before it.


# ---------------------------------------------------------------- the merge

def order(roster):
    """The repos in the press's order: the order of their boxes, so the repo of the first box
    first, and a repo no box is in after them."""
    names = []
    for name in [box["repo"] for box in roster["boxes"]] + sorted(roster["repos"]):
        if name not in names:
            names.append(name)
    return names


def patient(what, ask, until, pause, said):
    """`ask()`, asked again for as long as nothing answers — a GitLab that is away, a repo's
    home that does not say — until the second `until`, the merge's one wait (the header,
    THE MERGE). A silence is said once per thing asked. Waited when the wait is over: nothing
    was read. What a GitLab answers with an error is no silence, and is the caller's."""
    began = time.monotonic()
    while True:
        try:
            return ask()
        except (gitlab.Away, prepare.Unread) as e:
            at = time.monotonic()
            if at >= until:
                raise Waited("%s was not read — unanswered for %d s when the merge's wait was "
                             "over: %s" % (what, at - began, clip(e, 200)))
            if what not in said:
                said.add(what)
                say("%s: unread — %s; asked again until it answers" % (what, clip(e, 200)))
            time.sleep(max(0.05, min(pause, until - at)))


def set_door(name, repo, want, until, pause, said):
    """Bring a repo's `main` to stand `closed`, or `open`, on its GitLab, by its rules
    (gitlab.py, HOW A BRANCH STANDS), from wherever it stands — a closing or an opening that
    was cut short included. Every step is read before the next is taken: a call whose answer
    was lost is never sent twice. Returns the words for how it stands. Waited when its GitLab
    went silent for good; gitlab.Refused when it will not; Odd for rules the press did not
    make, which it does not touch."""
    branch, levels = repo["branch"], repo["open"]
    cover = gitlab.cover_of(branch)
    what = "%s: the rules of its %s" % (name, branch)
    # A closing is two changes and an opening two; each is read back, and one whose answer
    # was lost is read once more before it is sent again.
    for _ in range(8):
        how, words = gitlab.door(patient(what, lambda: gitlab.rules(repo), until, pause, said),
                                 branch, levels)
        if how == "other":
            raise Odd(words)
        if how == want:
            if want == "closed":
                # The covering rule is there. That it covers this branch is GitLab's to say.
                found = patient("%s: its %s" % (name, branch), lambda: gitlab.branch(repo, branch),
                                until, pause, said)
                if found.get("protected") is not True:
                    # Never seen, and never to be left: the branch's own rule, closed.
                    gitlab.protect(repo, branch, gitlab.NO_ONE, gitlab.NO_ONE)
                    raise Odd("the press's rule `%s` is there and its GitLab does not call %s "
                              "protected: a rule of its own was put on it, closed"
                              % (cover, branch))
            return words
        try:
            if want == "closed" and how == "open":
                gitlab.protect(repo, cover, gitlab.NO_ONE, gitlab.NO_ONE)
            elif want == "closed":
                gitlab.unprotect(repo, branch)
            elif how == "closed":
                gitlab.protect(repo, branch, levels["push"], levels["merge"])
            else:
                gitlab.unprotect(repo, cover)
        except gitlab.Away as e:
            if time.monotonic() >= until:
                raise Waited("%s were not changed — its GitLab went silent under the change, "
                             "and the merge's wait is over: %s" % (what, clip(e, 200)))
            time.sleep(max(0.05, min(pause, until - time.monotonic())))
    raise Odd("its rules did not come to stand %s: they stand %s — %s" % (want, how, words))


def redraft(roster, rec, names):
    """A run that goes back to its gates leaves no merge request out of its draft (the
    header, THE MERGE). As far as each GitLab lets it: one that will not is said, and its
    merge request stays one a hand could merge until this run merges or closes it."""
    for name in names:
        entry, repo = rec["repos"][name], roster["repos"][name]
        req = entry.get("request")
        if req is None or not entry.get("ready"):
            continue
        try:
            gitlab.draft(repo, req["iid"], req["title"], LEAVE_TIMEOUT_S)
            entry["ready"] = False
        except (gitlab.Away, gitlab.Refused) as e:
            say("%s: !%d was not made a draft again — %s; until this run merges or closes it, "
                "a hand could merge it" % (name, req["iid"], clip(e, 200)))


def send_merge(name, repo, req, commit, until, pause, said):
    """Merge one repo's merge request at its commit, and say how that ended: (`merged`,
    None), or (`refused`, why) when its GitLab will not and nothing was merged. After every
    answer that is not a plain yes the merge request is READ, and only then is anything
    sent again: a merge whose answer was lost may have landed, and a GitLab that is still
    checking says no with the same number as one that never will (the old press, 2026-09).
    Waited when it went silent and never said: whether it merged is then unread.

    A GitLab that refuses that READ as well — a token it stopped taking between the checks
    and the merge — has still answered: when every merge this run sent there was refused,
    nothing merged, and the two refusals are the reason. When one of them went unanswered,
    whether it merged is unread, as after a silence."""
    what = "%s: its merge request" % name
    unanswered = False
    while True:
        no = None
        try:
            answer = gitlab.merge(repo, req["iid"], commit)
            if isinstance(answer, dict) and answer.get("state") == "merged":
                return "merged", None
        except gitlab.Refused as e:
            no = e
        except gitlab.Away as e:
            if what not in said:
                said.add(what)
                say("%s: its GitLab did not answer the merge — %s; the merge request is read "
                    "before anything is sent again" % (name, clip(e, 200)))
        # A merge that was sent and not refused: no answer, or one that names no merge.
        unanswered = unanswered or no is None
        try:
            mr = patient(what, lambda: gitlab.request(repo, req["iid"]), until, pause, said)
        except gitlab.Refused as e:
            if unanswered:
                raise Waited("%s was sent to merge, the answer did not come, and the read of it "
                             "was then refused — %s" % (what, clip(e, 200)))
            return "refused", "%s; the read of the merge request after it was refused too — %s" % (
                refusal(no, "refused the merge"), "the same" if str(e) == str(no) else clip(e, 160))
        mr = mr if isinstance(mr, dict) else {}
        state_, status = mr.get("state"), mr.get("detailed_merge_status")
        if state_ == "merged":
            return "merged", None
        if state_ not in ("opened", "locked"):
            return "refused", "its merge request is %s, not open" % (state_ or "in no state GitLab names")
        if no is not None and not (state_ == "locked" or status in gitlab.NOT_YET):
            return "refused", "%s%s" % (refusal(no, "refused the merge"),
                                        "; it calls the merge request `%s`" % status if status else "")
        if time.monotonic() >= until:
            raise Waited("%s was sent to merge and did not merge until the merge's wait was "
                         "over — its GitLab calls it `%s`%s"
                         % (what, status or state_, ": %s" % clip(no, 160) if no is not None else ""))
        # Locked: GitLab is merging it. Still checking: asked again. Open after a silence:
        # the call did not land, and is sent again.
        time.sleep(max(0.05, min(pause, until - time.monotonic())))


def merge(roster, state, run_id, run_dir, rec, moved, clock):
    """The station (the header, THE MERGE): make each repo's commit its `main`, and close
    `main` — the repos whose boxes wait for their own gate on `main` first, then, once each
    of those gates has passed, the others (Daniel, 2026-11-23). Returns (how it ended, why,
    where): (`merged`, nothing, None); (`turned`, nothing, None) for a `main` that moved
    before the first merge, which the caller takes the update for again; (`not merged`, a
    line each, None) with the repos as they were; or (`held`, a line each, what the press is
    held at — None for the merge itself, or a repo's gate on `main`) — it stopped after its
    first merge. `clock` is the run's one clock (the header, ONE CLOCK): its `until` is set
    here, at the first merge."""
    conf, repos = roster["merge"], roster["repos"]
    names, pause = order(roster), roster["gates"]["poll_s"]
    # The repos whose boxes take a merge only once the repo's own gate on `main` has passed
    # merge first, and the others only once each of those gates has: nixci, which runs the
    # gates, builds its own system after them (the header, THE MERGE).
    first = gated(roster)
    rest = [name for name in names if name not in first]
    turn = first + rest
    gate_words = " and ".join("%s's gate on %s" % (name, repos[name]["branch"]) for name in first)
    until, said = time.monotonic() + conf["away_s"], set()

    def flush():
        prepare.write_record(run_dir, rec)

    def done():
        return sum(1 for name in names if rec["repos"][name]["merged"] == "merged")

    def back(line, why):
        """It ends with nothing merged: the entry open again where this run closed it."""
        if rec["entry"] == "closed":
            feed.write_stands(state, main="open")
            rec["entry"] = "opened again"
        moved(walk.fail(walk.count(rec["walk"], MERGE, done()), MERGE, time.time(), line))
        return "not merged", why, None

    def again(found, where):
        """A `main` moved: back to `take`, with no merge request left out of its draft."""
        if rec["entry"] == "closed":
            feed.write_stands(state, main="open")
            rec["entry"] = "opened again"
        redraft(roster, rec, names)
        turned(rec, found, where)
        flush()
        return "turned", [], None

    def held(line, why, where=None):
        moved(walk.fail(walk.count(rec["walk"], MERGE, done()), MERGE, time.time(), line))
        return HELD, why, where

    def mergeable(name, until):
        """Read a repo's merge request, out of its draft, until its GitLab calls it one it
        would merge and one the token may merge: None — or what stood in the way, (`may
        not` | `not mergeable`, the wall's few words, the sentence). Asked again while
        GitLab is still checking. A `main` that moved makes a merge request one that needs
        a rebase: a caller with nothing merged reads the mains for that before it ends."""
        entry, repo = rec["repos"][name], repos[name]
        req = entry["request"]
        while True:
            mr = patient("%s: its merge request" % name,
                         lambda: gitlab.request(repo, req["iid"]), until, pause, said)
            mr = mr if isinstance(mr, dict) else {}
            status = mr.get("detailed_merge_status")
            # GitLab's word on the TOKEN, which its word on the merge request is not: it
            # calls one `mergeable` that the asking token may not merge, and answers that
            # merge 401 (both GitLabs, 2026-11-18). None where it does not say.
            may = mr["user"].get("can_merge") if isinstance(mr.get("user"), dict) else None
            entry["may_merge"] = may if isinstance(may, bool) else None
            if mr.get("state") != "opened":
                status = "%s, not open" % (mr.get("state") or "in no state GitLab names")
            elif mr.get("sha") != entry["commit"]:
                status = "at %s, not at the commit this run pushed" % str(mr.get("sha"))[:12]
            elif mr.get("draft") or mr.get("work_in_progress"):
                status = "still a draft"
            elif may is False:
                flush()
                return ("may not", "%s: its token may not merge" % name,
                        "%s: its GitLab says the token that merges may not merge !%d into %s — "
                        "it took that token for every read, and a merge with it would be refused"
                        % (name, req["iid"], repo["branch"]))
            elif status == gitlab.MERGEABLE:
                return None
            elif status in gitlab.NOT_YET and time.monotonic() < until:
                time.sleep(max(0.05, min(pause, until - time.monotonic())))
                continue
            return ("not mergeable", "%s: not mergeable" % name,
                    "%s: its GitLab would not merge !%d — it calls it `%s`" % (name, req["iid"], status))

    def pipeline_made(name, until):
        """The pipeline GitLab makes for the merged commit on a repo's `main`, waited for
        BEFORE that `main` is closed: GitLab makes it a moment after the merge, and only for
        a pusher who may still update the branch — after a closing it makes none, ever (the
        forge's log, 2026-11-23: «You do not have sufficient permission to run a pipeline on
        'main'»). Returns (`made`, the pipeline), (`none`, None) when GitLab answered with
        none until PIPELINE_WAIT_S or `until`, or (`unread`, the last words) when it never
        answered."""
        entry, repo = rec["repos"][name], repos[name]
        end = min(until, time.monotonic() + PIPELINE_WAIT_S)
        answered, last = False, None
        while True:
            try:
                found = gitlab.branch_pipelines(repo, entry["commit"])
                if found:
                    pipe = found[0]
                    return "made", {"id": pipe["id"], "url": pipe.get("web_url"),
                                    "status": pipe.get("status")}
                answered = True
            except (gitlab.Away, gitlab.Refused) as e:
                words = clip(refusal(e, "would not show it") if isinstance(e, gitlab.Refused) else e, 200)
                if last is None:
                    say("%s: its pipeline on %s for the merged commit was not read — %s; asked "
                        "again before its %s is closed" % (name, repo["branch"], words, repo["branch"]))
                last = words
            if time.monotonic() >= end:
                return ("none", None) if answered else ("unread", last)
            time.sleep(max(0.05, min(1.0, end - time.monotonic())))

    def merge_one(name, until):
        """One repo's merge, its `main` closed on its GitLab once GitLab has made the merged
        commit's pipeline there, and its tip read back: None when all of it went through —
        or the station's ending."""
        entry, repo = rec["repos"][name], repos[name]
        req, commit, first_merge = entry["request"], entry["commit"], done() == 0
        moved(walk.count(rec["walk"], MERGE, done(), doing="merging %s" % name))
        # Written before the call: a run that dies under it leaves a record that says a
        # merge was sent, never one that says nothing was.
        entry["merged"] = "asked"
        flush()
        try:
            how, why = send_merge(name, repo, req, commit, until, pause, said)
        except Waited as e:
            return held("unread: %s" % name, [
                "%s — whether %s merged is unread, and a hand reads it%s"
                % (e, name, merged_so_far(rec, turn))])
        if how != "merged":
            entry.update(merged="refused", merged_reason=clip(why))
            flush()
            say("%s: not merged — %s" % (name, entry["merged_reason"]))
            if not first_merge:
                return held("refused: %s" % name, [
                    "%s: %s%s" % (name, entry["merged_reason"], merged_so_far(rec, turn))])
            # Nothing is merged anywhere. A `main` that moved in this second is the way back
            # to `take`; anything else is the station's ending, with the repos as they were.
            try:
                found = patient("each main", lambda: moved_mains(roster, rec), until, pause, said)
            except Waited as e:
                return back("refused: %s" % name, ["%s: %s; and %s" % (name, entry["merged_reason"], e)])
            if found:
                return again(found, "at the merge")
            return back("refused: %s" % name, ["%s: %s — nothing was merged in any repo"
                                               % (name, entry["merged_reason"])])
        merged_at = iso(now())
        entry.update(merged="merged", merged_reason=None, merged_at=merged_at, tidied=None)
        if first_merge:
            # THE ONE CLOCK starts here (the header): the wait for the gates, the merges
            # after it and every box's stage all count from this second (Daniel, 2026-11-23).
            clock["until"] = time.monotonic() + roster["stage"]["ceiling_s"]
            rec["clock"] = {"from": merged_at, "ceiling_s": roster["stage"]["ceiling_s"]}
        flush()
        # GitLab makes the merged commit's pipeline on `main` only while the pusher may still
        # update the branch: the closing waits for it, as long as PIPELINE_WAIT_S.
        made, pipe = pipeline_made(name, until)
        entry["main_pipeline"] = pipe if made == "made" else None
        if made != "made":
            say("%s: %s — %s" % (
                name, "its GitLab made no pipeline for the merged commit on %s while the press "
                "waited to close it" % repo["branch"] if made == "none" else
                "its pipeline on %s for the merged commit was not read before the closing (%s)"
                % (repo["branch"], pipe),
                "no box of it is handed the update, and the press holds" if made == "none" and
                repo["gated_main"] else "its main is closed all the same"))
        flush()
        # Its main is closed on its GitLab now, and only then is its tip read at the repo's
        # home: nothing lands after the closing, so a tip read behind it is the tip a
        # box stages. One that is not the commit this run merged is a landing that got in
        # beside the merge — it stands on top of the press's commit, and a box would stage
        # the two together — or a project that did not merge fast-forward.
        try:
            words = set_door(name, repo, "closed", until, pause, said)
            entry.update(door="closed", door_reason=words)
        except (Waited, Odd, gitlab.Refused) as e:
            words = refusal(e) if isinstance(e, gitlab.Refused) else str(e)
            entry.update(door="unread" if isinstance(e, Waited) else entry["door"],
                         door_reason=clip(words))
            flush()
            return held("not closed: %s" % name, [
                "%s: !%d is merged, and its main was not closed on its GitLab — %s%s"
                % (name, req["iid"], clip(words, 300), merged_so_far(rec, turn))])
        flush()
        try:
            entry["tip"] = patient("%s: its main" % name, lambda: remote_tip(repo), until, pause, said)
        except Waited as e:
            return held("unread: %s" % name, [
                "%s — !%d is merged and its main is closed, and its tip was not read back%s"
                % (e, req["iid"], merged_so_far(rec, turn))])
        flush()
        if entry["tip"] != commit:
            return held("another tip: %s" % name, [
                "%s: !%d is merged and its main is closed, and its main stands at %s where the "
                "commit this run merged is %s — a landing got in beside the merge, or its "
                "project did not merge fast-forward%s"
                % (name, req["iid"], entry["tip"][:12], commit[:12], merged_so_far(rec, turn))])
        say("%s: merged !%d — its main is %s, the commit this run pushed, and is closed on "
            "its GitLab%s" % (name, req["iid"], commit[:12],
                              " — GitLab made pipeline %d for it there" % pipe["id"]
                              if made == "made" else ""))
        if made == "none" and repo["gated_main"]:
            # Its boxes take a merge only once its own gate on `main` has passed, and no
            # pipeline will ever be made there for this commit now that `main` is closed.
            entry.update(main_gate="wait", main_gate_reason="no pipeline: its GitLab made none "
                                                             "for the merged commit on %s" % repo["branch"])
            flush()
            return held("%s: no pipeline" % name, [
                "%s: its GitLab made no pipeline for the merged commit on %s while the press "
                "waited to close it, and makes none once it is closed — no gate passes the "
                "commit there, so no box of that repo is handed the update%s"
                % (name, repo["branch"], merged_so_far(rec, turn))],
                where="%s's gate on %s" % (name, repo["branch"]))
        return None

    def wait_for_gates():
        """Once the repos whose boxes wait for their own gate are merged: the others' merge
        requests back to draft, and each of those gates read for the merged commit, every
        `gates.poll_s`, until it has passed — on the run's one clock. None once every one has
        passed; else the station's ending, a hold at that gate: one that went red, or one
        that had not passed when the clock ran out. A gate its GitLab would not show is
        unread and asked again, never red and never green."""
        redraft(roster, rec, rest)
        flush()
        # The band counts the merges under the station (`1 of 4`); the tile says what the
        # run waits for, in place of the station's name, as it counts the boxes later.
        waits_for = "waiting for %s" % ("%s's gate" % first[0] if len(first) == 1
                                        else "%d gates" % len(first))
        rec["headline"] = waits_for
        moved(walk.count(rec["walk"], MERGE, done(), doing=waits_for))
        for name in first:
            say("%s: waiting for its own gate on %s for the merged commit, read every %s within %s "
                "of the first merge%s" % (
                    name, repos[name]["branch"], span(pause), span(roster["stage"]["ceiling_s"]),
                    "; %s %s merged once it has passed" % (", ".join(rest), "is" if len(rest) == 1 else "are")
                    if rest else ""))
        heard = set()
        while True:
            before = json.dumps([rec["repos"][name] for name in first], sort_keys=True)
            for name in first:
                entry, repo = rec["repos"][name], repos[name]
                if entry["main_gate"] == "green":
                    continue
                how, words, pipe = main_gate(repo, entry["commit"])
                entry.update(main_gate=how, main_gate_reason=words)
                if pipe is not None:
                    entry["main_pipeline"] = pipe
                if how == "green":
                    entry["main_gate_at"] = iso(now())
                    say("%s: its own gate on %s passed for the merged commit — %s"
                        % (name, repo["branch"], words))
                elif how == "red":
                    flush()
                    return held("%s's gate red" % name, [
                        "%s: its own gate on %s is red for the merged commit — %s%s — so no box of "
                        "that repo is handed the update, and no other repo is merged%s"
                        % (name, repo["branch"], words,
                           ": %s" % pipe["url"] if pipe and pipe.get("url") else "",
                           merged_so_far(rec, turn))],
                        where="%s's gate on %s" % (name, repo["branch"]))
                elif how == "unread" and name not in heard:
                    heard.add(name)
                    say("%s: its own gate on %s was not read — %s; asked again at every pass"
                        % (name, repo["branch"], words))
            if json.dumps([rec["repos"][name] for name in first], sort_keys=True) != before:
                flush()
            waiting = [name for name in first if rec["repos"][name]["main_gate"] != "green"]
            if not waiting:
                return None
            if time.monotonic() >= clock["until"]:
                name = waiting[0]
                entry, branch = rec["repos"][name], repos[name]["branch"]
                flush()
                return held("%s's gate: no verdict" % name, [
                    "%s: its own gate on %s did not pass within %s of the first merge — %s%s"
                    % (name, branch, span(roster["stage"]["ceiling_s"]),
                       ("it was not read: " if entry["main_gate"] == "unread" else "")
                       + (entry["main_gate_reason"] or "nothing was read"),
                       merged_so_far(rec, turn))],
                    where="%s's gate on %s" % (name, branch))
            time.sleep(max(0.05, min(pause, clock["until"] - time.monotonic())))

    def ready_again(until):
        """With every gate passed: the other repos' `main`s read once more, their merge
        requests out of their drafts and read once more. None when each is one its GitLab
        would merge — else the station's ending, a hold, since the first merge is behind
        it. A `main` that moved while the press waited is a hold by name: the run takes no
        repo again once it has merged (ADR-0102's amendment of 2026-11-18)."""
        moved(walk.count(rec["walk"], MERGE, done(), doing="readying the merge requests"))
        try:
            for name in rest:
                entry, repo = rec["repos"][name], repos[name]
                tip = patient("%s: its main" % name, lambda: remote_tip(repo), until, pause, said)
                if tip != entry["base"]:
                    return held("moved: %s" % name, [
                        "%s: its main moved while the press waited for %s — it stands at %s where "
                        "the run read %s, so the commit this run took there is not one its main "
                        "takes%s" % (name, gate_words, tip[:12], entry["base"][:12],
                                     merged_so_far(rec, turn))])
            for name in rest:
                entry, repo = rec["repos"][name], repos[name]
                req = entry["request"]
                patient("%s: its merge request" % name,
                        lambda: gitlab.ready(repo, req["iid"], req["title"]), until, pause, said)
                entry["ready"] = True
            flush()
            for name in rest:
                no = mergeable(name, until)
                if no is not None:
                    return held(no[1], [no[2] + merged_so_far(rec, turn)])
        except Waited as e:
            return held("unread", ["%s%s" % (e, merged_so_far(rec, turn))])
        except gitlab.Refused as e:
            return held("refused", ["a GitLab refused what the merge asked of the others — %s%s"
                                    % (clip(refusal(e), 300), merged_so_far(rec, turn))])
        return None

    moved(walk.begin(rec["walk"], MERGE, time.time(), doing="reading how each main stands",
                     n=len(names)))
    # Everything a wait cannot change, before anything is: how each project merges, and how
    # each `main` stands on its GitLab.
    try:
        for name in names:
            entry, repo = rec["repos"][name], repos[name]
            found = patient("%s: its project" % name, lambda: gitlab.project(repo), until, pause, said)
            how = found.get("merge_method")
            if how != "ff" or found.get("squash_option") == "always":
                return back("%s: not fast-forward" % name, [
                    "%s: its project merges %s, and the commit msa2 built every system from "
                    "would not be main's tip — it has to merge fast-forward, unsquashed"
                    % (name, "squashed, always" if how == "ff" else "by `%s`" % how)])
            how, words = gitlab.door(
                patient("%s: the rules of its %s" % (name, repo["branch"]),
                        lambda: gitlab.rules(repo), until, pause, said),
                repo["branch"], repo["open"])
            entry.update(door=how, door_reason=words)
            if how != "open":
                return back("%s: main is %s" % (name, "not as declared" if how == "other" else how), [
                    "%s: on its GitLab %s does not stand open as the roster declares it — %s%s"
                    % (name, repo["branch"], words,
                       "; a hand opens it on msa2: %s" % conf["lift"] if how != "other" else "")])
        flush()
        found = patient("each main", lambda: moved_mains(roster, rec), until, pause, said)
        if found:
            return again(found, "before the merge")

        # Out of their drafts, and each one its GitLab would merge — every repo's, the ones
        # that merge after the gates too: whatever is refused here is refused while nothing
        # is merged anywhere.
        moved(walk.count(rec["walk"], MERGE, 0, doing="readying the merge requests"))
        for name in names:
            entry, repo = rec["repos"][name], repos[name]
            req = entry["request"]
            patient("%s: its merge request" % name,
                    lambda: gitlab.ready(repo, req["iid"], req["title"]), until, pause, said)
            entry["ready"] = True
        flush()

        for name in names:
            no = mergeable(name, until)
            if no is None:
                continue
            kind, line, why = no
            if kind == "may not":
                return back(line, [why + "; nothing was merged in any repo"])
            # A `main` that moved makes a merge request one that needs a rebase: that is the
            # way back to `take`, and the next read of each `main` finds it.
            found = patient("each main", lambda: moved_mains(roster, rec), until, pause, said)
            if found:
                return again(found, "before the merge")
            return back(line, [why])
        found = patient("each main", lambda: moved_mains(roster, rec), until, pause, said)
        if found:
            return again(found, "before the merge")
    except Waited as e:
        return back("unread", [str(e)])
    except gitlab.Refused as e:
        return back("refused", ["a GitLab refused what the merge asked first — %s"
                                % clip(refusal(e), 300)])

    # Closed in the press's entry first, before the first merge is sent.
    try:
        feed.write_stands(state, main="closed")
    except (OSError, ValueError, feed.Unread) as e:
        return back("the entry not written", [
            "main was not closed in the press's entry, so nothing was merged: %s" % clip(e, 200)])
    rec["entry"] = "closed"
    flush()
    tell_feed(state, "running", station=True)
    say("main is closed in the press's entry; merging in the order %s%s" % (
        ", ".join(turn), " — %s once %s own gate%s on %s %s passed" % (
            ", ".join(rest), " and ".join("%s's" % name for name in first),
            "s" if len(first) > 1 else "", repos[first[0]]["branch"],
            "have" if len(first) > 1 else "has") if first and rest else ""))

    for name in first or rest:
        ending = merge_one(name, until)
        if ending is not None:
            return ending
    if first:
        try:
            ending = wait_for_gates()
        finally:
            # The tile's words for the wait go with it, however it ended.
            rec["headline"] = None
        if ending is not None:
            return ending
        if rest:
            # The merges after the wait get the merge's own wait for a GitLab that does not
            # answer, and never past the one clock.
            until = min(time.monotonic() + conf["away_s"], clock["until"])
            ending = ready_again(until)
            if ending is not None:
                return ending
            for name in rest:
                ending = merge_one(name, until)
                if ending is not None:
                    return ending

    moved(walk.end(walk.count(rec["walk"], MERGE, len(names)), MERGE, time.time(),
                   did="%d merged, main closed" % len(names)))
    return "merged", [], None


def merged_so_far(rec, names):
    """Which repos a run that stopped at the merge has merged, as the end of a sentence."""
    merged = [name for name in names if rec["repos"][name]["merged"] == "merged"]
    asked = [name for name in names if rec["repos"][name]["merged"] == "asked"]
    rest = [name for name in names if name not in merged + asked]
    return " — merged: %s%s; not merged: %s" % (
        ", ".join(merged) or "none",
        "; sent, and unread: %s" % ", ".join(asked) if asked else "",
        ", ".join(rest) or "none")


def past_the_merge(rec):
    """Whether a run has `main` closed in the press's entry: it closes it there right before
    its first merge, and opens it again only when it knows that nothing merged. For as long
    as it stands closed by this run, nothing the run leaves is "as it was" — and an ending
    that is not the station's own, a stop or a crash, is a hold too."""
    return rec["entry"] == "closed"


def write_hold(roster, state, rec, why, where=HOLD_AT):
    """The hold a run leaves in the press's entry when it stopped after its first merge
    (feed.py, WHERE THE PRESS STANDS): where — the merge, the boxes' stage, or the boxes
    that did not stage, by name — since when, why, the command that lifts it, and the run
    itself in the entry's own shape, which the wall's band draws for as long as the hold
    stands. `main` stays closed there. Written after the run's last status, so the run it
    carries is the run as it ended."""
    status = feed.read_status(feed.status_path(state, PART), what="part 2's status")
    feed.write_stands(state, main="closed", hold={
        "box": where, "at": rec["ended"], "why": clip("; ".join(why), 300),
        "lift": roster["merge"]["lift"], "run": feed.run_of(PART, status)})


# ---------------------------------------------------------------- every box's stage

def box_station(name):
    """A box's own station in part 2's walk (walk.py)."""
    return "stage-" + name


def gated(roster):
    """The repos whose boxes take a merge only once the repo's own gate has passed on its
    `main`, in the press's order."""
    return [name for name in order(roster) if roster["repos"][name]["gated_main"]]


def span(seconds):
    """A wait in a sentence."""
    seconds = int(seconds)
    if seconds >= 3600 and seconds % 3600 == 0:
        return "%d h" % (seconds // 3600)
    if seconds >= 120:
        return "%d min" % (seconds // 60)
    return "%d s" % seconds


def main_gate(repo, commit):
    """One read of a repo's own gate on its `main` for the commit this run merged there
    (gitlab.py, A BRANCH'S OWN GATE): (`green` | `red` | `wait` | `unread`, the words for
    it, the pipeline or None). A GitLab that does not answer, or will not show it, is
    unread: nothing was read, and the boxes are asked all the same."""
    try:
        found = gitlab.branch_pipelines(repo, commit)
        pipe = found[0] if found else None
        # Its jobs say a gate is red while the pipeline still runs, and name what failed.
        its_jobs = (gitlab.jobs(repo, pipe["id"])
                    if pipe is not None and pipe.get("status") != "success" else None)
        how, words = gitlab.branch_verdict(pipe, its_jobs)
    except gitlab.Away as e:
        return "unread", clip(e, 200), None
    except gitlab.Refused as e:
        return "unread", clip(refusal(e, "would not show it"), 200), None
    return how, words, ({"id": pipe["id"], "url": pipe.get("web_url"), "status": pipe.get("status")}
                        if pipe is not None else None)


def stage_boxes(roster, state, run_id, run_dir, rec, moved, clock):
    """The station (the header, EVERY BOX STAGES): read from every box that it staged the
    update this run merged. Returns (how it ended, why, where): (`staged`, nothing, None);
    or (`held`, a line each, the boxes the press is held at). Its bound is the run's one
    clock, set at the first merge (the header, ONE CLOCK); every repo's own gate that its
    boxes wait for has passed before it begins (`merge`)."""
    conf = roster["stage"]
    lanes = {box["name"]: box for box in roster["boxes"]}
    names = list(lanes)
    until = clock["until"] if clock["until"] is not None else time.monotonic() + conf["ceiling_s"]
    said = set()
    rec["stage"] = {"began": iso(now()), "ceiling_s": conf["ceiling_s"], "tries": conf["tries"],
                    "held_at": None}

    def staged():
        return [name for name in names
                if rec["boxes"][name]["stage"] in (boxes.STAGED, boxes.RUNNING)]

    def left():
        return [name for name in names if name not in staged()]

    def once(what, words):
        if what not in said:
            said.add(what)
            say(words)

    def seen():
        """What the passes have read so far, without the moment of the last ask: a pass
        that heard nothing new writes nothing, and the wall is not redrawn every pass."""
        return json.dumps([rec["repos"], {name: {key: value for key, value in entry.items()
                                                 if key != "read_at"}
                                          for name, entry in rec["boxes"].items()}], sort_keys=True)

    acts = rec["walk"]
    for name in names:
        acts = walk.begin(acts, box_station(name), time.time(), doing="waiting for the box")
    rec["headline"] = "0 of %d staged" % len(names)
    moved(acts)
    say("every repo is merged and main is closed: asking the %d boxes what they staged, every "
        "%d s, within %s of the first merge — %s left"
        % (len(names), conf["poll_s"], span(conf["ceiling_s"]),
           span(max(0, until - time.monotonic()))))

    while True:
        acts, before = rec["walk"], seen()
        # (the box, the wall's few words, the sentence), one per failure.
        failures = []
        for name in left():
            entry, box = rec["boxes"][name], lanes[name]
            repo = rec["repos"][box["repo"]]
            try:
                heard = boxes.ask(box, conf["ask_s"])
                how, brief, words = boxes.stage(heard, repo["commit"], entry["system"], conf["tries"])
            except boxes.Unread as e:
                heard, how, brief, words = None, boxes.UNREAD, "its lane is away", str(e)
            entry.update(stage=how, stage_brief=brief, stage_reason=clip(words))
            if heard is not None:
                entry.update(said={key: heard[key] for key in boxes.FACTS}, read_at=iso(now()))
            if how in (boxes.STAGED, boxes.RUNNING):
                entry["staged_at"] = iso(now())
                acts = walk.end(acts, box_station(name), time.time(), did=brief)
                say("%s: %s" % (name, words))
            elif how == boxes.FAILED:
                failures.append((name, brief, "%s: %s" % (name, words)))
            elif how == boxes.UNREAD:
                acts = walk.count(acts, box_station(name), None, doing=brief)
                once("box:" + name, "%s: unread — %s; asked again at every pass" % (name, words))
            else:
                acts = walk.count(acts, box_station(name), None, doing=brief)
                # A try that failed is waited on, and said once for each count: the box
                # tries again at its next tick, up to half an hour on, and a journal that
                # went silent for that long would not say why.
                tried = boxes.receipt(heard["failed"])
                if tried is not None and tried["commit"] == repo["commit"]:
                    once("try:%s:%s" % (name, tried["tries"]), "%s: %s" % (name, words))
        rec["headline"] = "%d of %d staged" % (len(staged()), len(names))
        if seen() != before or acts != rec["walk"]:
            moved(acts)

        over = time.monotonic() >= until
        if failures or (over and left()):
            named_ = {where: brief for where, brief, _ in failures}
            lines = [line for _, _, line in failures]
            others = []
            acts = rec["walk"]
            for name in left():
                entry = rec["boxes"][name]
                if name in named_:
                    acts = walk.fail(acts, box_station(name), time.time(), named_[name])
                elif over:
                    acts = walk.fail(acts, box_station(name), time.time(), "did not stage")
                    lines.append("%s: did not stage within %s of the first merge — %s"
                                 % (name, span(conf["ceiling_s"]),
                                    entry["stage_reason"] or "it was never read"))
                    named_[name] = "did not stage"
                else:
                    # Not this box's failure, and not read to its end: it waits again, and
                    # what it stages by itself from here on stays staged.
                    acts = walk.wait(acts, box_station(name))
                    others.append(name)
            if others:
                lines.append("not read to their end, since the press held first: %s — what a "
                             "box stages by itself from here on stays staged"
                             % ", ".join(others))
            where = ", ".join(name for name in names if name in named_)
            rec["stage"]["held_at"] = where
            moved(acts)
            return HELD, lines, where
        if not left():
            return STAGED, [], None
        time.sleep(max(0.05, min(conf["poll_s"], until - time.monotonic())))


def record_of(state, run_id):
    """The record of a run of this part, as far as a later read needs it: its repos' commits
    and its boxes' systems. prepare.Unread when it is not kept, or is no record."""
    path = os.path.join(feed.runs_path(state, PART), str(run_id), "record.json")
    try:
        with open(path) as f:
            rec = json.load(f)
    except (OSError, ValueError) as e:
        raise prepare.Unread("the record of run %s was not read: %s" % (run_id, clip(e, 160)))
    if not (isinstance(rec, dict) and isinstance(rec.get("repos"), dict)
            and isinstance(rec.get("boxes"), dict)):
        raise prepare.Unread("%s is no record of a run of part 2" % path)
    return rec


def expected(roster, rec):
    """What a run's record holds each box of today's roster to: {box: (commit, system)}.
    prepare.Unread where the record names no commit or no system for a box the press has."""
    found = {}
    for box in roster["boxes"]:
        name = box["name"]
        commit = (rec["repos"].get(box["repo"]) or {}).get("commit")
        system = (rec["boxes"].get(name) or {}).get("system")
        if not (isinstance(commit, str) and commit and isinstance(system, str) and system):
            raise prepare.Unread("the record of run %s names no commit and system for %s"
                                 % (rec.get("id"), name))
        found[name] = (commit, system)
    return found


# ---------------------------------------------------------------- the lift

def booted_boxes(roster, rec, ask_s):
    """Every box of the roster, held to the update a run's record names, as the lift reads
    them: [(box, booted | not booted | unread, the words for it)]."""
    want = expected(roster, rec)
    rows = []
    for box in roster["boxes"]:
        name = box["name"]
        try:
            how, words = boxes.boot(boxes.ask(box, ask_s), *want[name])
        except boxes.Unread as e:
            how, words = boxes.UNREAD, str(e)
        rows.append((name, how, words))
    return rows


def lift(roster, state, anyway=False):
    """`--lift` (the header, THE LIFT): open `main` again on every repo's GitLab and, once
    every one is open, in the press's entry — a hold there goes with it. With an update
    staged and no hold, every box is read first: the update is marked live when each has
    booted it, and otherwise nothing is opened — unless `anyway`, which opens `main`, takes
    the stage out of the entry and marks nothing live. Exit 0 when `main` is open
    everywhere and the entry says so; exit 1 when it is not, with what is left, and then
    the entry is as it was."""
    lock_fd, holder = feed.claim(state)
    if lock_fd is None:
        say("not lifted: %s (%s) — main is opened when no part runs"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 1
    try:
        os.ftruncate(lock_fd, 0)
        os.pwrite(lock_fd, ("part %d, the lift, pid %d\n" % (PART, os.getpid())).encode(), 0)
        return 0 if open_doors(roster, state, anyway=anyway)["ok"] else 1
    finally:
        tell_feed(state, "ended")


# Who marked an update live, as the press's entry names it: the hand's lift, or part 3's own
# last station (live.py, MAIN OPENS), which names its run.
LIFTED_BY = "the lift, by hand"


def reads_the_boxes(hold, staged):
    """Whether opening `main` reads every box first: with an update staged and no hold — or a
    hold part 3 left at its last station, `open`, where every box had booted the update and
    `main` did not open (Daniel, 2026-11-25, D3 of [[pi-consolidation]] #59: lifted, it marks
    the update live as a lift with no hold does, and part 3 is not offered it again)."""
    if staged is None:
        return False
    if hold is None:
        return True
    run = hold.get("run") if isinstance(hold, dict) else None
    return (isinstance(hold, dict) and hold.get("box") == feed.HOLD_AT_OPEN
            and isinstance(run, dict) and run.get("part") == 3)


def open_doors(roster, state, anyway=False, by=LIFTED_BY, tell=None):
    """THE LIFT's work (the header), under the press's one lock, which the caller holds: the
    hand's lift, and part 3's last station, `open` (live.py, MAIN OPENS) — one way to open
    `main`. `by` is who marks an update live; `tell` says each line, `say` where none is given.
    Returns {ok, why, staged, boxes, repos, left, live}: `ok` when `main` is open everywhere and
    the entry says so — `why` the sentence where it is not, the entry then as it was; `boxes`,
    each box as it was read — [name, booted | not booted | unread, words] — or None where none
    was; `repos`, each repo opened, with how its `main` stands; `left`, each that was not, and
    why; `live`, the update this marked live, or None."""
    tell = tell or say
    out = {"ok": False, "why": None, "staged": None, "boxes": None, "repos": {}, "left": {},
           "live": None}

    def refused(why):
        out["why"] = why
        tell("not lifted: %s" % why)
        return out

    try:
        was = feed.read_stands(feed.stands_path(state))
    except feed.Unread as e:
        return refused("%s — nothing was opened" % clip(e, 200))
    hold, staged = was.get("hold"), was.get("staged")
    out["staged"] = staged
    # An update is staged and nothing holds — or part 3 held at its own last station: the boxes
    # are read before anything opens.
    reads_boxes = reads_the_boxes(hold, staged)
    live, not_booted = None, []
    if reads_boxes:
        update = staged.get("run") or "an update it does not name"
        try:
            rows = booted_boxes(roster, record_of(state, staged.get("by")),
                                roster["stage"]["ask_s"])
        except prepare.Unread as e:
            if not anyway:
                return refused("the update of run %s is staged, and what each box was to boot was "
                               "not read — %s; nothing was opened. To open main without that read: "
                               "%s --anyway" % (update, clip(e, 200), roster["merge"]["lift"]))
            rows = None
            tell("the update of run %s is staged, and what each box was to boot was not read — %s; "
                 "main is opened all the same, and nothing is marked live" % (update, clip(e, 200)))
        if rows is not None:
            out["boxes"] = [list(row) for row in rows]
            for name, how, words in rows:
                tell("%s: %s — %s" % (name, how, words))
            not_booted = [name for name, how, _ in rows if how != boxes.BOOTED]
            if not_booted and not anyway:
                return refused("the update of run %s is staged and has not booted on %s — nothing "
                               "was opened, and main stays closed. Reboot them "
                               "(docs/runbook-reboot-round.md) and lift again, or open main all the "
                               "same: %s --anyway" % (update, ", ".join(not_booted),
                                                       roster["merge"]["lift"]))
            if not not_booted:
                live = {"at": iso(now()), "run": staged.get("run"), "by": by}
    conf, names = roster["merge"], order(roster)
    until, said = time.monotonic() + conf["away_s"], set()
    for name in names:
        repo = roster["repos"][name]
        try:
            words = set_door(name, repo, "open", until, roster["gates"]["poll_s"], said)
            out["repos"][name] = words
            tell("%s: %s is open on its GitLab — %s" % (name, repo["branch"], words))
        except (Waited, Odd, gitlab.Refused) as e:
            words = refusal(e) if isinstance(e, gitlab.Refused) else str(e)
            out["left"][name] = clip(words, 300)
            tell("%s: %s was not opened on its GitLab — %s" % (name, repo["branch"], clip(words, 300)))
    if out["left"]:
        return refused("main is not open in %s — the press's entry is left as it was, and the hold "
                       "with it" % ", ".join(out["left"]))
    changes = {"main": "open", "hold": None}
    if reads_boxes:
        changes["staged"] = None
        if live is not None:
            changes["live"] = live
    try:
        feed.write_stands(state, **changes)
    except (OSError, ValueError, feed.Unread) as e:
        return refused("main is open on each repo's GitLab, and the press's entry was not written: "
                       "%s" % clip(e, 200))
    if reads_boxes and live is not None:
        more = (", and the update of run %s is live: every box booted what it staged"
                % (staged.get("run") or "?"))
    elif reads_boxes:
        more = (", and the update of run %s is no longer staged in the entry — it was NOT "
                "marked live%s; a box that was not rebooted still boots it at its next "
                "reboot" % (staged.get("run") or "?",
                            ": not booted on %s" % ", ".join(not_booted) if not_booted else ""))
    elif isinstance(hold, dict):
        more = (", and the hold at %s is gone — what a box staged stays staged, and `%s` "
                "says what each holds" % (hold.get("box") or "the press",
                                          roster["stage"]["boxes"]))
    else:
        more = ""
    tell("lifted: main is open in %s and in the press's entry%s — a merge the press made stays "
         "merged" % (", ".join(names), more))
    out.update(ok=True, live=live)
    return out


# ---------------------------------------------------------------- what every box says

def show_boxes(roster, state):
    """`--boxes` (the header, WHAT EVERY BOX SAYS): ask every box and print a line each —
    held to the update that is staged, or to the one a hold's run was staging, where the
    press's entry names one. Read-only, and under no lock. Exit 0 when every box was read,
    1 when one was not, or when the update to hold them to was named and not read."""
    code, want, which, read = 0, None, None, True
    try:
        stands = feed.read_stands(feed.stands_path(state))
    except feed.Unread as e:
        stands, read = {}, False
        code = 1
        print("where the press stands was not read — %s; each box is shown as it is" % clip(e, 200))
    hold, staged = stands.get("hold"), stands.get("staged")
    run = None
    if isinstance(staged, dict):
        run, which = staged.get("by"), "the update of run %s, staged by run %s" % (
            staged.get("run"), staged.get("by"))
    elif isinstance(hold, dict) and isinstance(hold.get("run"), dict) and hold["run"].get("part") == PART:
        run, which = hold["run"].get("id"), ("the update run %s was staging when the press "
                                             "was held at %s" % (hold["run"].get("id"), hold.get("box")))
    elif not isinstance(hold, dict) and stands.get("main") == "closed":
        # Closed, with neither a hold nor a stage: a run of this part closed `main` for its
        # merge and the entry does not say how that ended. The run is still walking — the
        # boxes are read beside it — or it ended on a roster that stops at the merge, or it
        # died there. Its status names it, and its record what each box is to stage.
        try:
            newest = feed.read_status(feed.status_path(state, PART), what="part 2's status")["newest"]
        except feed.Unread as e:
            code = 1
            print("main is closed by the press, its entry names neither a hold nor a stage, and "
                  "which run closed it was not read — %s; each box is shown as it is" % clip(e, 200))
        else:
            run = newest["id"]
            which = ("the update of run %s, which closed main for its merge and %s — the press's "
                     "entry names neither a hold nor a stage, and `%s` opens main once no part "
                     "runs" % (run, "has not ended, or died there" if newest["outcome"] == "running"
                               else "ended `%s`" % newest["outcome"], roster["merge"]["lift"]))
    if run is not None:
        try:
            want = expected(roster, record_of(state, run))
        except prepare.Unread as e:
            code = 1
            print("%s — and what each box was to stage was not read: %s; each box is shown as "
                  "it is" % (which, clip(e, 200)))
    if want is not None:
        print("held to %s:" % which)
    elif run is None and isinstance(hold, dict):
        # A hold that names no run of this part: there is no update to hold the boxes to.
        print("the press is held at %s, and that hold names no run of part %d to hold the boxes "
              "to — each box as it is:" % (hold.get("box") or "a place it does not name", PART))
    elif run is None and read and stands.get("main") != "closed":
        print("nothing is staged by the press and nothing holds it — each box as it is:")
    for box in roster["boxes"]:
        name = box["name"]
        try:
            heard = boxes.ask(box, roster["stage"]["ask_s"])
        except boxes.Unread as e:
            code = 1
            print("%-9s unread — %s" % (name, e))
            continue
        if want is None:
            print("%-9s %s" % (name, boxes.stands(heard)))
            continue
        commit, system = want[name]
        how, words = boxes.boot(heard, commit, system)
        if how != boxes.BOOTED:
            how, _brief, words = boxes.stage(heard, commit, system, roster["stage"]["tries"])
        if how == boxes.UNREAD:
            code = 1
        print("%-9s %s — %s" % (name, how, words))
    return code


# ---------------------------------------------------------------- a run

def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def refusal(e, what="refused"):
    """A `gitlab.Refused` in a run's words: what its GitLab said — or, where nothing was asked
    of it because this box holds no token to ask with, only that."""
    return "its GitLab %s — %s" % (what, e) if e.status else str(e)


def gates_word(n):
    return "1 gate" if n == 1 else "%d gates" % n


def times(n):
    return "once" if n == 1 else "twice" if n == 2 else "%d times" % n


def run(roster, state, lock_fd, asked, prepared):
    runs_dir = feed.runs_path(state, PART)
    os.makedirs(runs_dir, exist_ok=True)
    os.makedirs(os.path.join(state, "repos"), exist_ok=True)
    # A run is named by the second it started in, as part 1's are (prepare.py, `run`).
    while True:
        started = now()
        run_id = started.strftime(prepare.ID_FMT)
        run_dir = os.path.join(runs_dir, run_id)
        if not os.path.lexists(run_dir):
            break
        time.sleep(0.1)
    os.ftruncate(lock_fd, 0)
    os.pwrite(lock_fd, ("part %d, run %s, pid %d\n" % (PART, run_id, os.getpid())).encode(), 0)
    prepare.sweep_dead(runs_dir)
    os.makedirs(os.path.join(run_dir, "systems"))
    os.makedirs(os.path.join(run_dir, "logs"))
    moves, held = count(prepared.get("moves")), count((prepared.get("counts") or {}).get("held"))
    rec = {
        "schema": SCHEMA, "id": run_id, "started": iso(started), "ended": None,
        "outcome": "running", "why": [],
        # Whether each station made what the next one takes: None until `take` has ended,
        # for `gated` in a run that never reached the gates, for `merged` and `closed` in
        # one that never reached the merge, and for `staged` in one that never reached the
        # boxes.
        "taken": None,
        "gated": None,
        "merged": None,
        "closed": None,
        "staged": None,
        # The run's one clock, from its first merge (`merge`), and the wait for the boxes,
        # once it has begun (`stage_boxes`).
        "clock": None,
        "stage": None,
        # How far this roster lets a run walk, and what the run did to `main` in the
        # press's entry: None, `closed`, or `opened again` when nothing was merged.
        "through": roster["through"],
        "entry": None,
        # How often the update was taken, and each `main` that moved under the run.
        "rounds": 0,
        "turned": [],
        "update": {"run": prepared["id"], "asked": asked, "prepared": prepared.get("ended"),
                   "moves": moves, "held": held},
        "build_lock": None,
        "repos": {name: {"url": repo["url"], "branch": repo["branch"], "read": "pending",
                         "reason": None,
                         "prepared": {"base": prepared["repos"][name]["base"],
                                      "commit": prepared["repos"][name]["commit"]},
                         "base": None, "moved": None, "commit": None, "again": "pending",
                         "again_reason": None, "clash": None, "changed": None,
                         "pushed": None, "pushed_at": None, "request": None,
                         "pipeline": None, "gate": "pending", "gate_reason": None,
                         "gate_s": None, "swept": None, "tidied": None, "tidied_reason": None,
                         "ready": None, "may_merge": None, "merged": "pending",
                         "merged_reason": None,
                         "merged_at": None, "tip": None, "door": None, "door_reason": None,
                         # Its own gate on main, where its boxes wait for it (`gated_main`).
                         "main_gate": "pending" if repo["gated_main"] else None,
                         "main_gate_reason": None, "main_pipeline": None, "main_gate_at": None}
                  for name, repo in roster["repos"].items()},
        "boxes": {box["name"]: {"repo": box["repo"], "attr": box["attr"], "state": "pending",
                                "system": None,
                                "prepared_system": prepared["boxes"][box["name"]]["system"],
                                "same": None, "seconds": None, "reason": None,
                                "log": "logs/%s.log" % box["name"],
                                # How it stands to the update, as its lane last said.
                                "stage": "pending", "stage_brief": None, "stage_reason": None,
                                "said": None, "read_at": None, "staged_at": None}
                  for box in roster["boxes"]},
        # Which update, by the name a hand starts it with. When it was prepared is the
        # band's own to say, from `update.prepared` in the status.
        "detail": "the update of run %s%s" % (
            prepared["id"],
            ": %s%s" % (prepare.moves_word(moves), ", %d held" % held if held else "")
            if moves is not None else ""),
        # The few words the wall says in place of a station's name while the boxes stage.
        "headline": None,
        "walk": walk.usual(walk.stations(PART, roster["boxes"]), earlier_walks(runs_dir)),
    }
    child = {"proc": None}
    code = 0
    # msa2's build lock while this run holds it: had for a round's builds and given back for
    # its gates, which build nothing on this box (the header, THE GATES).
    lock, reached = {"fd": None}, False
    at = {"merge": False, "boxes": False, "how": None, "where": None}
    # THE BUILDS' BOUND. A run's unit lives for as long as its waits add up to, the wait
    # for the boxes among them, and msa2's build lock must not be held that long: the cache
    # builder waits for it, and gives up on a run it takes for one that hangs
    # (hosts/msa2/press.nix holds the numbers in order). So the run ends its own builds at
    # `build_ceiling_s` from its start — the build in flight is ended, none is started
    # after it, and the update is then not taken, by name. A timer, since a build is one
    # blocking read of nix.
    cut = {"at": None}
    # THE ONE CLOCK (the header): set at the first merge, it bounds the wait for the gates
    # the others wait for, the merges after it and every box's stage.
    clock = {"until": None}

    def builds_over():
        cut["at"] = time.monotonic()
        prepare.end_child(child)

    bound = threading.Timer(roster["build_ceiling_s"], builds_over)
    bound.daemon = True
    bound.start()

    def moved(acts):
        told(state, run_dir, rec, acts)

    def how_far(why):
        """`taken`, `gated`, `merged` and `closed`, read off the walk and the record however
        the run ended — by itself, stopped or crashed: whether `take` stands done; once the
        gates were reached, whether they do; and once the merge was, whether every repo's
        commit is its `main`'s tip and `main` is closed everywhere."""
        acts = {act["id"]: act for act in rec["walk"]}
        rec["taken"] = acts[STATION]["st"] == walk.DONE
        rec["gated"] = ((rec["taken"] and acts[GATES]["st"] == walk.DONE) if at["merge"]
                        else (rec["taken"] and not why)) if reached else None
        if at["merge"]:
            repos = rec["repos"].values()
            rec["merged"] = all(entry["merged"] == "merged" and entry["tip"] == entry["commit"]
                                for entry in repos)
            rec["closed"] = rec["entry"] == "closed" and all(entry["door"] == "closed"
                                                             for entry in repos)
        if at["boxes"]:
            rec["staged"] = all(entry["stage"] in (boxes.STAGED, boxes.RUNNING)
                                for entry in rec["boxes"].values())

    def held_at():
        """What a hold of this run names: the boxes, or the gate, a failure named; else the
        station the run stood at."""
        return at["where"] or (HOLD_AT_BOXES if at["boxes"] else HOLD_AT)

    def hold_it(why):
        """Leave the hold a run past its first merge owes (`write_hold`), as far as the
        entry lets it be written: one that could not be is said, and `main` stays closed
        there all the same, by the write before the first merge."""
        try:
            write_status(state)
            write_hold(roster, state, rec, why, held_at())
            say("the press is held at %s — %s; lifted by hand on msa2: %s"
                % (held_at(), clip("; ".join(why), 300), roster["merge"]["lift"]))
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands, and says the same
            say("the hold was not written into the press's entry (%s) — main is closed there "
                "all the same, and this run's record says why"
                % clip("%s: %s" % (type(e).__name__, e), 200))

    def turn_at_the_lock(wait_s):
        lock["fd"], no_turn = prepare.take_turn(dict(roster, build_wait_s=wait_s), run_id, rec,
                                                moved, who="the press's part 2")
        return no_turn

    def hurried():
        """Tidy the repos behind a run that was stopped or crashed, in the seconds it has."""
        try:
            leave(roster, rec, LEAVE_TIMEOUT_S)
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — a second stop, or the fault that ended the run
            say("the repos were not tidied behind this run (%s) — the next start takes over "
                "what it left" % clip("%s: %s" % (type(e).__name__, e), 200))

    def cut_short(word):
        """A run that was stopped or crashed: how far it had come, its walk, its sentence,
        and the repos tidied behind it. One that had closed `main` for its merge leaves a
        hold (written after its last status, below): what it merged stays merged, and
        `main` stays closed."""
        how_far(rec["why"])
        rec["walk"] = walk.stop(rec["walk"], time.time(), word)
        rec["detail"] += " — %s" % (rec["why"][0] if word == "stopped"
                                    else "crashed: %s" % rec["why"][0])
        if past_the_merge(rec):
            rec["why"].append("it had closed main for its merge%s: main stays closed, and a "
                              "hand lifts it on msa2: %s" % (merged_so_far(rec, order(roster)),
                                                             roster["merge"]["lift"]))
            if at["boxes"]:
                got = [name for name, entry in rec["boxes"].items()
                       if entry["stage"] in (boxes.STAGED, boxes.RUNNING)]
                rec["why"].append("it was reading the boxes' stage: %s — the others were not "
                                  "read to their end, and what a box stages by itself stays "
                                  "staged" % ("%s had staged" % ", ".join(got) if got
                                              else "none had staged yet"))
        hurried()

    try:
        prepare.write_record(run_dir, rec)
        write_status(state, prepare.process_of(os.getpid()))
        tell_feed(state, "running")
        say("run %s: started — taking %s%s, kept in %s" % (
            run_id, rec["detail"],
            ", prepared at %s" % prepared["ended"] if prepared.get("ended") else "", run_dir))
        conf, deadline = roster["gates"], None
        no_turn = turn_at_the_lock(roster["build_wait_s"])
        why = [no_turn] if no_turn else []
        while not why:
            # One round: the update taken on each `main` as it stands, then its gates.
            rec["rounds"] += 1
            why = take(roster, state, run_id, run_dir, rec, child, moved, cut)
            if why:
                break
            os.close(lock["fd"])
            lock["fd"] = None
            if deadline is None:
                # One wait for all of a run's gates, counted from its first push.
                deadline = time.monotonic() + conf["ceiling_s"]
            reached = True
            why, turned_ = gates(roster, state, run_id, run_dir, rec, moved, deadline)
            if not why and not turned_ and roster["through"] in (MERGE, STAGE):
                # Every gate is green on a main that stood, and this roster lets the run go
                # on: the merge (the header, HOW FAR A RUN WALKS).
                at["merge"] = True
                at["how"], why, at["where"] = merge(roster, state, run_id, run_dir, rec, moved,
                                                    clock)
                turned_ = at["how"] == "turned"
                if at["how"] == "merged" and roster["through"] == STAGE:
                    # Merged everywhere, main closed: every box stages by itself, and the
                    # run reads that it did (the header, EVERY BOX STAGES).
                    at["boxes"] = True
                    at["how"], why, at["where"] = stage_boxes(roster, state, run_id, run_dir,
                                                              rec, moved, clock)
            if why or not turned_:
                break
            if rec["rounds"] >= conf["rounds"]:
                where = ", ".join(sorted({turn["repo"] for turn in rec["turned"]}))
                why = ["main moved under the run %d times, in %s: the update was taken %d times "
                       "and is not taken again — start it once main stands"
                       % (len(rec["turned"]), where, rec["rounds"])]
                moved(walk.fail(rec["walk"], MERGE if at["merge"] else GATES, time.time(),
                                "main kept moving"))
                break
            # Back to `take`: the gates wait again — and the merge, where it was reached —
            # and the builds have msa2's lock again, for no longer than the run has left for
            # its gates.
            if at["merge"]:
                moved(walk.wait(rec["walk"], MERGE))
                at["merge"], at["how"], at["where"] = False, None, None
            moved(walk.wait(rec["walk"], GATES))
            no_turn = turn_at_the_lock(
                max(0, min(roster["build_wait_s"], int(deadline - time.monotonic()))))
            if no_turn:
                why = [no_turn]
        how_far(why)
        # Nothing of the press stays open on the repos: what is not merged is closed.
        left = ["%s: what this run opened there was not closed — %s; the next start takes "
                "it over" % (name, rec["repos"][name]["tidied_reason"])
                for name in leave(roster, rec)]
        held = at["how"] == HELD
        if at["how"] == STAGED:
            # Every box is staged: the press's entry says which update, since when and by
            # which run — what part 3, the lift and a later start read. An entry that would
            # not take it is a hold: the estate is staged and nothing says so.
            try:
                feed.write_stands(state, staged={"run": rec["update"]["run"], "at": iso(now()),
                                                 "by": run_id})
            except (OSError, ValueError, feed.Unread) as e:
                held, at["where"] = True, HOLD_AT_BOXES
                why = ["every box staged the update, and the press's entry was not told: %s — "
                       "main stays closed, and a hand lifts it" % clip(e, 200)]
        staged_ = at["how"] == STAGED and not held
        rec["why"] = [] if staged_ else (
            why or [MERGED_STOPS_HERE % roster["merge"]["lift"] if rec["merged"]
                    else STOPS_HERE]) + left
        rec["outcome"] = STAGED if staged_ else HELD if held else NOT_STAGED
        if held:
            code = 1
        # How it ended goes into the run's sentence: the wall says that in place of `why`.
        made = sorted(name for name, entry in rec["repos"].items() if entry["again"] == "made")
        again = ", made again on today's main in %s" % ", ".join(made) if made else ""
        under = (", main having moved under the run %s" % times(len(rec["turned"]))
                 if rec["turned"] else "")
        if staged_:
            runs_it = sorted(name for name, entry in rec["boxes"].items()
                             if entry["stage"] == boxes.RUNNING)
            rec["detail"] += " — merged in %d repos%s%s and staged on all %d boxes%s; main is closed until every box has booted it" % (
                len(rec["repos"]), again, under, len(rec["boxes"]),
                " (%s %s it already)" % (", ".join(runs_it), "runs" if len(runs_it) == 1 else "run")
                if runs_it else "")
        elif held:
            rec["detail"] += " — held at %s, main closed: %s" % (held_at(), " · ".join(why + left))
        elif rec["merged"]:
            rec["detail"] += " — merged in %d repos%s%s, and main closed; the boxes' stage is not read%s" % (
                len(rec["repos"]), again, under, "".join(" · " + line for line in left))
        elif at["merge"]:
            rec["detail"] += " — gated%s, not merged: %s" % (again, " · ".join(why + left))
        elif rec["gated"]:
            rec["detail"] += " — gated: %s green%s%s%s" % (
                gates_word(len(rec["repos"])), again, under,
                "".join(" · " + line for line in left))
        elif rec["taken"]:
            rec["detail"] += " — taken%s, not gated: %s" % (again, " · ".join(why + left))
        else:
            rec["detail"] += " — not taken: %s" % " · ".join(why + left)
    except prepare.Stopped as e:
        prepare.end_child(child)
        rec["outcome"], rec["why"], code = "stopped", ["stopped by %s" % e], 1
        cut_short("stopped")
    except Exception as e:  # noqa: BLE001 — whatever it was, the record says the run ended on it
        prepare.end_child(child)
        traceback.print_exc()
        rec["outcome"], rec["why"], code = "crashed", [clip("%s: %s" % (type(e).__name__, e))], 1
        cut_short("crashed")
    rec["ended"] = iso(now())
    prepare.write_record(run_dir, rec)
    bound.cancel()
    say("run %s: %s, the update %s — %s" % (
        run_id, rec["outcome"],
        "merged, main closed, and staged on every box" if rec["staged"]
        else "merged, and main closed" if rec["merged"] and rec["closed"]
        else "taken and gated" if rec["gated"] else "taken, not gated" if rec["taken"]
        else "not taken",
        "; ".join(rec["why"]) or "part 3, or a reboot of every box by hand, takes it live"))
    # A stop that comes while these are written comes after the record: it is said here like
    # any fault (prepare.py's rule).
    try:
        write_status(state)
    except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
        traceback.print_exc()
        say("part 2's status was not written, and still names this run as running: %s"
            % clip("%s: %s" % (type(e).__name__, e)))
        return 1
    if rec["outcome"] == HELD or (code != 0 and past_the_merge(rec)):
        hold_it(rec["why"])
    if code == 0:
        try:
            prepare.prune(state, roster["keep_days"], run_id, started,
                          runs=os.path.basename(runs_dir), refs=REFS, product=feed.PRODUCT[PART])
        except (Exception, prepare.Stopped) as e:  # noqa: BLE001 — the run's record stands; the unit says the rest
            traceback.print_exc()
            say("the old runs were not all deleted: %s" % clip("%s: %s" % (type(e).__name__, e)))
            return 1
    return code


def main(argv):
    try:
        roster_path, what, asked = parse_args(argv)
        roster = prepare.load_roster(roster_path)
    except (Refusal, prepare.Refusal) as e:
        print("%s refused: %s — nothing touched\n%s" % (TAG, e, USAGE), file=sys.stderr)
        return 2
    state = roster["state_dir"]
    if what == "boxes":
        # Read-only: no lock, no state folder made, nothing written.
        return show_boxes(roster, state)
    os.makedirs(state, exist_ok=True)
    if what == "lift":
        return lift(roster, state, anyway=asked)
    # The press's one lock (feed.py): the kernel's, gone with this process however it ends.
    lock_fd, holder = feed.claim(state)
    if lock_fd is None:
        say("refused: %s (%s) — this start did nothing"
            % (feed.running_words(feed.part_of(holder)), holder or "it has not said which"))
        return 0
    # The part's own check, then the one that needs the roster: a refusal writes no record.
    why, prepared = feed.stage_check(state, asked)
    if why is None:
        why = fits(roster, prepared)
    if why is not None:
        if why == feed.CLOSED:
            # The check reads no roster, and the command that opens main is the module's.
            why += "; main is opened by hand on msa2: %s" % roster["merge"]["lift"]
        say("refused: %s — this start did nothing" % why)
        return 0
    try:
        return run(roster, state, lock_fd, asked, prepared)
    finally:
        # Last, and however the run ended: the entry says again what would start. A run that
        # was killed never gets here; its unit's ExecStopPost starts the reporter, which
        # writes the entry in its place.
        tell_feed(state, "ended")


if __name__ == "__main__":
    # The stop's handler, its alarm and Python's hook are part 1's (prepare.py, A STOP
    # REACHES THE RUN WHEREVER IT LANDS): one way for both parts to hear a stop.
    prepare.listen_for_stops()
    sys.exit(main(sys.argv[1:]))
