# The press — how the estate takes an update

The press is the estate's way of updating itself: msa2 works out what an update moves and
builds every box's system from it, every box then stages that system, and at the end each
box is backed up and rebooted onto it. It was built again, in three parts, for the
boxes the estate has now ([ADR-0102](../../../docs/adr/0102-the-press-in-three-parts.md)),
and this folder is its home. It holds part 1: a run, started by hand — no timer
starts it since 2026-11-30 («The schedule») — that decides what an update moves — every flake input once, and every pin by the
press's rules ([`rules.py`](rules.py)) — and writes it into each repo as a commit of its own, on msa2 only,
builds all seven boxes' systems from those commits — probepi's, a Pi 3's, under emulation
— reads what each of the other five x86 boxes would build and fetch itself (probepi builds
nothing and takes msa2's whole, `ready-built`), fetches what msa2 lacked of that, and keeps a record of it all — a
Gatus row that says when a run left no prepared update, the press's entry on the hub's
feed, which says where the press stands, whether each part would start and which station a
run is at, and the wall's menu, which draws that entry and starts a run. And it holds the
four stations of part 2: a run, started by hand, that takes a prepared update, puts its
moves onto each repo's `main` as it stands that hour and builds the seven systems once more
— then pushes each repo's commit, opens a merge request in each of the five repos and
waits for their gates. There a run stopped, with nothing merged, between the part's first
real runs; since the first run (2026-11-29) msa2's walks on. The two stations
after it — the merge, which makes each commit its repo's `main` and closes `main`, and the
read of every box, which ends the run `staged` once each of the six has staged the system
msa2 built — are built and proven on two drill projects, and stay behind one line of the
roster, which the wall's second row follows: it starts the part, on the update it shows,
only where that line lets a run walk the part whole. And it holds part 3, built
whole: a run, started from the wall's third row or by hand, that stops msa2's services through
the estate's one stop, takes the snapshots, reboots every box in the roster's order — msa2
itself through its safe stop, the run carrying itself on after msa2's boot — each read back on
what it staged, and opens `main`, marking a staged update live. The press ran whole from the
wall for the first time on 2026-11-27, on an update that moves nothing («Proven on msa2
(2026-11-27): part 3's first real run, from the wall»), and its first run, in ADR-0102's
decision 10's steps, was whole on 2026-11-29 with GitLab's hop («Proven on msa2 (2026-11-29):
the first run's last step — GitLab's hop»).

**The old press is gone** — no press was to run until all three parts were built (Daniel,
2026-11-10). It could not land forgebee or wallbee; its units and its command left msa2 on
2026-11-15, and its file and its module on 2026-11-28, when the rules that decide what an update
moves took a file of their own in this folder, [`rules.py`](rules.py), with their checks and
every rule as it was ([[press-rules-own-file]]). What its module still declared for this press —
the two older merge tokens, the lane's key, kopia's and nixci's host keys — is
[`../press.nix`](../press.nix)'s. Nothing else of it is here.

## What is built

| Part | What it does | State |
|---|---|---|
| 1 · Download and build | msa2 reads the four repos, decides what moves, builds each box's system and keeps the run as a prepared update | decides every flake input once and every pin by the press's rules, and writes both into each repo as one commit per repo on msa2 («What moves: the locks» and «What moves: the pins», below; [[press-one-revision-per-input]], [[press-download-and-build]]), builds every box's system from those commits and reads each box's own view ([[press-builds-every-box]], [[press-box-view]]), started by hand — on msa2 or from the first row of the wall's menu, no timer since 2026-11-30 («The schedule», below) — with a Gatus row of its own and the press's entry on the hub's feed ([[press-on-its-timer]]), which carries the run's walk, station by station («The walk», below), drawn by the wall's band and chip ([[press-on-the-wall]]). A hand can hold the whole update, or GitLab, by a line of the roster with its reason («What a hand holds back», below; [[press-holds-by-hand]]). |
| 2 · Stage | the prepared update is merged and every box stages it | all four stations are built. The part was built along its walk, a session a station (ADR-0102's amendments of 2026-11-17), and a run is a hand's: `take` takes a prepared update, makes it again on today's `main` and builds it ([[press-takes-prepared]]); `gates` pushes each repo's commit, opens a merge request in each of the four repos and waits for their gates ([[press-opens-and-gates]]); `merge` makes each commit its repo's `main`, unsquashed, and closes `main` — in the press's entry and on both GitLabs — until a hand lifts it ([[press-merges-and-closes]]); and the last asks every box, through the press's lane, whether it staged the system msa2 built, and holds the press at one that does not ([[press-reads-every-box]]). A hold is paged once, by name and with its lift («A hold's page»; [[press-hold-page]]). **A run on msa2 walks the part whole since the first run**, where it stopped after `gates` between the part's earlier real runs: the roster says how far a run walks («How far a run walks», below). The wall's second row starts the part on the update it shows, and only where the roster lets a run walk the part whole, `stage` («From the wall»); msa2's has said `stage` since the first run took what moved during the wait, and stays so (Daniel, D3 of [[pi-consolidation]] #13), where it said `gates` between the part's earlier real runs (D3 of #17). Its first real run went through on 2026-11-21, from the wall: an update that moves nothing, merged in four repos, staged on six boxes, booted by hand and lifted live («Proven on msa2 (2026-11-21): part 2's first real run»; [[press-stage]]). |
| 3 · Back up and reboot | every box is backed up and rebooted onto it, in order | built whole since 2026-11-25: a run stops msa2's services through the estate's one stop, takes the snapshots, reboots nas and then kopia through their safe stop, each read back on a new boot, its system and its pool, then msa2 itself through its safe stop — msa2's shutdown ends the run, and once msa2 is back a trigger at its boot starts the unit again, which carries the same run on, reads msa2 back, waits for every Gatus row to turn green, reboots nixci, wallbee — after a beat that lets the wall say it goes dark — and forgebee, each read back as the others, and opens `main` by the lift's own work, which marks a staged update live ([[press-boxes-after-msa2]]). Since 2026-11-25 a run asks every box before anything stops, and a box that does not come back as it was to, or an estate that does not turn green, holds the press by name until a hand lifts it; part 3 then walks again from its start on the same update ([[press-holds-at-a-box]]). Since 2026-11-29 the estate's green waits too for the landing bar of every recipe the update moves, a row that must go through again after msa2's boot ([[press-landing-bar-unread]]). Its unit's stop step starts the services again where a run ended before msa2's reboot, once no snapshot runs and every box it sent a reboot is back; after msa2's reboot its boot has started them ([[press-stops-the-services]], [[press-takes-its-snapshots]], [[press-reboots-nas-and-kopia]], [[press-carries-on-after-msa2]], [[forgebee-in-the-press]]; «A run of part 3», below). The wall's third row starts it on an update every box has staged, and says why not otherwise; its first real run went through from the wall on 2026-11-27, on an update that moves nothing — every box booted what it staged, the run marked the update live and opened `main` («Proven on msa2 (2026-11-27): part 3's first real run, from the wall»; [[press-backup-and-reboot]]). |

## A run of part 1

    systemctl start manamesh-press-prepare        # on msa2, as root; waits for the run
    journalctl -u manamesh-press-prepare -f       # what it is doing

A hand starts it — no timer does since 2026-11-30 («The schedule», below) — and so do two
taps on the first row of the wall's menu («From the wall», below). The hub's
feed carries where it stands («The entry on the hub's feed», below). The unit is a
oneshot, so while a run is in flight systemd calls it `activating`, never `active`: a
watcher that asks `systemctl is-active --quiet` takes a running run for one that ended
(a drill started with `systemd-run` is `active`). A run:

1. **takes msa2's build lock**, waiting for the cache builder when that is building
   («msa2's build lock», below);
2. **reads each repo's `main`** into a bare copy of its own on msa2, with a token that
   cannot write. A forge that does not answer is waited for, 16 tries 30 seconds apart —
   the bound the hosts' own pulls wait
   ([`forge-retry.sh`](../../../modules/deploy-pull/forge-retry.sh));
3. **decides what moves**: every flake input the repos' locks name, once per source and
   branch, at its branch's tip, written into each repo's lock («What moves: the locks»,
   below); then every pin, by the press's rules, which a program of its own runs over
   each repo's files («What moves: the pins»). Both go into one commit per repo on top of
   that `main`, kept on msa2 and pushed nowhere;
4. **builds each box's system** at exactly that commit, one `nix build` per box, in the
   press's order: nas, kopia, msa2, nixci, probepi, wallbee, forgebee — probepi's aarch64
   system under msa2's emulation, as its cache builder builds it, and the very system probepi
   takes ([[probepi-in-the-press]]);
5. **reads each box's own view** — what that box would build and fetch itself — fetches
   what msa2's store lacked of it and keeps the list from the weekly cleanup
   («Each box's own view», below), and keeps what each flake is evaluated from
   («What each flake is evaluated from», below);
6. **writes its record** after every step, and at the end deletes the runs older than
   seven days;
7. **writes the press's entry on the hub's feed** when it starts, at every station of its
   walk and when it ends («The walk», below).

It touches no other box and writes to no repo: its four tokens are `read_repository`
deploy tokens, and each of the two minted for it was proven to be refused a push.

A repo it cannot read, an input it cannot decide, pins that could not be decided, a lock
it cannot write, a commit it cannot make, a box that will not build, a view that is not
whole and a flake's inputs that could not be kept are each named in the record. Whatever can still be done is done, and the unit still
ends clean: nothing is broken on msa2 that day, and a failed unit would page through
`hosts_msa2`. A pin the rules hold where it stands is none of these: it is named in the
record too, and the update is prepared without it («What moves: the pins»). A run that never had the build lock reads and
builds nothing, and says that by name the same way. What says that a run left no prepared update is its Gatus row, within
seconds of the run's end («The row», below).

How long a run takes is what moved since the last one that built it. The first, on
2026-11-14, built what the boxes already ran and took 1 min 51 s («Proven on msa2», below);
a run whose inputs have moved downloads and builds everything that moved, once — the first
that moved the locks, on 2026-11-16, took 28 min 58 s, nineteen of them msa2's own system
(«Proven on msa2 (2026-11-16): the locks», below). The next run, with the same `main` and
the same revisions, makes the same commits and finds the same systems built: 14 s that
evening. The five views add seconds: a run with nothing to build and nothing to fetch took
12 s on 2026-11-15. Since a run decides the pins too, it also downloads every image that
moved — once: the morning it moves, and not again while the newest prepared update holds
it («What moves: the pins», *a run fetches an image once*). Until 2026-11-17 it downloaded
them all at every run: 4 min 15 s on the evening of 2026-11-16 with nothing to build, 237 s
of it the pins' walk, and 5 min 43 s the next morning with 1.86 GB received («Proven on
msa2 (2026-11-16): the pins»). The first run that remembered took 59 s, 43 of them the
walk, and received 21 MB («Proven on msa2 (2026-11-17): a run fetches an image once»).

## A run of part 2, as far as it is built

    systemctl start manamesh-press-stage@newest             # on msa2, as root: the newest prepared update
    systemctl start manamesh-press-stage@20261117T064500Z   # the update that run prepared
    journalctl -u 'manamesh-press-stage@*' -f               # what it is doing
    manamesh-press boxes                                    # what every box booted, staged and applied («What every box says»)
    manamesh-press lift                                     # open main again, and lift a hold («The lift»)

Part 2 lands a prepared update. Its four stations are built ([`stage.py`](stage.py)):
`take`, which happens on msa2 alone; `gates`, which takes what `take` made to the four
repos and has each repo's own gate judge it; `merge`, which makes each commit its repo's
`main` and closes `main`; and the read of every box, which ends the run `staged` once each
of the six has staged the system msa2 built. The unit is a template and its instance names
the update: the run that prepared it, or `newest`. A hand starts it, and so does the wall's
second row, on the update the row showed, where the roster says `stage` («From the wall»).
No timer runs it.

### How far a run walks

**On msa2 a run walks the part whole, since the first run** (Daniel, D3 of
[[pi-consolidation]] #13: *"A"*). One line of the roster says the station a run stops
after — `through` in [`roster.nix`](roster.nix): `gates`, `merge`, or `stage`, the part
whole. msa2's said `gates` between the part's real runs (Daniel, 2026-11-18 and
2026-11-21), each of which landed with the line moved to `stage` and the landing after it
moved it back — #16's, #17's and probepi's first — so that no tap staged a morning's update
with moves before the first run took what moved during the wait (D3 of #17); it says
`stage` from that run on, and stays so. From the merge on every box stages, and a stage
ends only in a reboot; so the merge and the read of the boxes were first proven on two
drill projects, one on each GitLab, with a roster of the drill's own that says `merge` or
`stage` and lanes of the drill's own («Firing its sad paths», *part 2's merge* and *part
2's boxes*). The program refuses a word that is no station it is built to stop after,
where msa2's system is built. **The wall follows this line** (Daniel, 2026-11-21): its
second row starts part 2 only where the line says `stage`, the part whole, and says `the
roster stops part 2 at its gates, so the wall does not start it` otherwise — a run that
stops halfway is a hand's, never a tap's (the press ran whole from the wall on 2026-11-27). Every program of the press is handed the line's word by the
module, as `PRESS_THROUGH`. What the unit on msa2 is held to, read on the box:

    jq -r .through "$(systemctl show manamesh-press-prepare -p ExecStart --value \
      | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)"

**A run that stops at its gates opens four merge requests on the real repos, and closes them
again** — msa2's did, between the part's first real runs. Nothing is merged, so no box is
touched (ADR-0102's amendments of 2026-11-17). What a run costs while
it runs: every landing through `tools/merge-watch.sh` waits behind it, for as long as
manamesh's gate takes — 4 to 88 minutes for the old press's updates, 78 for this
station's first — and a start of part 1 meanwhile is told `part 2 is running`.

**It decides nothing** (Daniel, 2026-11-14: *"We explicitly use what part 1 delivered and
not more"*). It asks no source for a newer revision and walks no rule. What it takes is the
commit part 1 made for each repo, kept in msa2's bare copy. A run:

1. **is refused at its start, or starts** («What a start is refused for», below);
2. **takes msa2's build lock**, as part 1 does («msa2's build lock»);
3. **reads each repo's `main`** as it stands now, with part 1's tokens, which cannot write;
4. **takes each repo's commit.** Where `main` stands where the update was prepared, that
   is part 1's own commit, hash for hash. Where `main` has moved, the same moves go onto
   the new tip («The same moves on today's `main`», below);
5. **builds each box's system once more**, at exactly that commit, in the press's order;
6. **gives the build lock back and reads each `main` again.** One that moved while the
   systems were built sends the run back to step 2;
7. **pushes each repo's commit** to the press's own branch there, `press/update`, and
   **opens a merge request** from it into `main` («The merge requests and their gates»,
   below);
8. **waits for the four gates**, reading each gate and each `main` every twenty seconds.
   A red gate ends the run. A `main` that moved sends it back to step 2, three rounds at
   most;
9. **closes its merge requests and deletes its branches**;
10. **writes its record** after every step and keeps it seven days, and writes the walk to
    the wall as part 1 does («The walk»);
11. **stops.** Nothing is merged and no box is touched.

On a roster that says `merge`, steps 9 and 11 are other steps: with every gate green the
run merges each repo's commit and closes `main` («The merge, and how `main` is closed»,
below), and stops there with `main` closed until a hand lifts it. On one that says
`stage` it goes on from the merge to ask every box what it staged («Every box's stage»),
and ends `staged`, or held at the box that did not.

An update is taken whole or not at all. Every repo is read, and every clash named, before
the first build, so nothing is built from a part of an update. And it is gated whole or not
at all: one repo whose commit could not be pushed, or whose gate is red, leaves the update
not gated.

### The same moves on today's `main`

A prepared update was made on the `main` of the morning, and `main` moves many times a
day. git puts the update onto the new tip (Daniel, 2026-11-17: *"lets keep it as simple as
possible - git sounds good"*): a three-way merge of the prepared commit onto today's tip,
with the commit the update was prepared on as their common ancestor. It runs in msa2's
bare copy, with no checkout (`git merge-tree --write-tree --merge-base`). The result is a
commit of its own on today's tip. It carries part 1's message byte for byte, the stage
marker in it, the press's committer and the date of the tip it sits on, so the same update
on the same `main` is the same commit whoever makes it and whenever.

- **A landing that changed the very lines the update moves refuses that prepared update**
  (Daniel, 2026-11-14). git says so as a conflict and names the file. The run ends with the
  update not taken, and a new one has to be prepared: a run of part 1, by hand or the next
  morning's.
- **A merge that went through is still held to the lines.** What the new commit changes on
  today's `main` must be, file by file and line by line, what the prepared commit changed
  on its own `main`. A landing that made one of the update's changes itself — the same pin
  moved by hand to the same value — is therefore a clash too: git merges two sides that
  made the same change without a word, and the update would no longer move what its
  record says. The record's `again_reason` says which of the two it was.
- **A merged `flake.lock` is read back by what it means.** git put that file together as
  text; Nix did not write it. So every input the update moves must stand in it where the
  update moves it, and every other input where today's `main` has it — the whole of what
  the lock says of an input: its revision, its content's hash, when it was changed. Each
  system is then built with `--no-update-lock-file`.
  - That flag is the second net, not the first. Measured with nix 2.34.9 on 2026-11-17,
    on a flake of two inputs: under it Nix refuses a lock that lacks an input the flake
    names, one that names an input the flake does not, and one that asks for an input at
    another branch than the flake. It takes a node nothing names. And it takes a revision
    whose content hash is another revision's without a word, for as long as its store
    holds that content: it built the newer content under the older revision's name.
  - What lands in a lock by hand is one input. The fifteen landings that touched
    manamesh's `flake.lock` in the three weeks to 2026-11-17 each moved estate-lib's pin
    and nothing else. Such a landing after the morning's run merges clean when the update
    leaves estate-lib alone in that repo, and is a clash when the update moves it too.
- **A commit without the stage marker is never taken.** That line makes a box stage a
  landing and not switch to it, so its absence would send the merge live on every box at
  once. It is asked for on every commit, whether `main` moved or not.
- **A `main` whose history was rewritten is refused**, by name: the commit the update was
  prepared on must still be in it.

### The merge requests and their gates

A gate runs for a merge request and for nothing else, in all four repos (`rules` in
`ci/forge-gate.yml` and in each box repo's `.gitlab-ci.yml`), so a pushed branch alone
starts none. Part 2 therefore opens a merge request in each repo and reads its gate there
([`gitlab.py`](gitlab.py) is what it says to a GitLab).

- **One branch per repo, one merge request per run.** The commit `take` took is pushed to
  `press/update` in that repo — the roster's `gates.branch`, pushed with force, with the
  repo's token that merges («The roster») — and one merge request is opened from it into
  `main`: titled as the commit is, unsquashed, its branch to go with its merge. An update
  that moves nothing in a repo is an empty commit there, and gets its merge request like
  any other.
- **It is a draft for as long as its gate runs** (Daniel, 2026-11-18). Its title begins
  with `Draft: `, and GitLab merges no draft: both GitLabs answered a merge of one `405`,
  for a project's token and for its Owner alike (2026-11-18). So a hand cannot land the
  press's commit while a run waits — squashed, by the projects' default, which would be
  another commit than msa2 built from. Its gate runs all the same. A run that stops at
  its gates closes it as the draft it was.
- **A verdict counts for the commit the run pushed, and for no other.** Right after a push
  a GitLab still shows the pipeline of the branch's old head, so a gate is read only when
  the merge request's head and its pipeline are both at the pushed commit. Green is a
  pipeline that passed. Red is one that ended any other way — or a job of it that has
  failed while the others still run: the run does not wait for a pipeline whose verdict
  is in. A job that may fail does not count, nor one the runner lost, which GitLab runs
  again.
- **One red gate ends the run,** by name, with its pipeline's address. Nothing is merged.
  The gates that had not ended are not waited for, and their pipelines are cancelled.
- **A `main` that moves sends the same run back to `take`** (Daniel, 2026-11-17). Each
  `main` is read before the push and at every read of the gates. A commit is good for the
  tip it was taken on, so when a `main` has moved the update is taken again — the same
  moves on the new tip, every system built again, under msa2's build lock again — and
  pushed and gated again, by the run itself. A repo whose `main` stood keeps its commit,
  its merge request and its verdict. The one that moved is pushed under the same merge
  request, and its old head's pipeline is not read again: a gate whose repo's `main` has
  moved is for a commit that can no longer land. Three rounds at most (`gates.rounds`);
  then the run ends by name, to be started once `main` stands.
- **A run is gated on a `main` that stood when its last verdict was in.** With every gate
  green each `main` is read once more, and only then is the update gated.
- **A GitLab that does not answer is unread and waited for, never red and never green.**
  So is a `main` that could not be read. Each is said once in the journal, and once more
  when it is read again. What a GitLab answers with an error — a token it does not take,
  a merge request it will not open — ends the run by name, in the GitLab's own words, one
  line of them. A create that is answered 400 is tried four times: GitLab can answer one
  that arrives a few hundred milliseconds after its branch's push that way.
- **Two numbers bound every wait** (`gatesQuietS` and `gatesCeilingS` in
  [`../press.nix`](../press.nix), the old press's): thirty minutes with nothing running
  and nothing changing in any of the run's gates — no pipeline was made for a commit, or
  no runner took its jobs — and three hours from the run's first push, across every
  round. Past either the run ends by name, with each waiting gate's last word. A job that
  runs is progress for as long as it runs: its gate's own `timeout:` bounds it.
- **Between runs nothing of the press is open on the repos** (Daniel, 2026-11-17). A run
  that ends without a merge — every run, until the merge is built — closes its merge
  requests, deletes its branches and cancels a pipeline it leaves running, which would
  hold the gate's lane and every landing behind it. It asks each merge request for its
  pipeline as it closes it, so one it never read is cancelled too. A run that is stopped or crashes does
  the same in the seconds it has. A run that was killed cannot: the next start closes
  what it finds on the press's branch before it opens its own, so every run's merge
  request is its own and no other run's verdict is read. What a run could not close is
  in its record, `tidied: false`, and in its last line. A gate stays readable at its
  pipeline's address after its merge request is closed.
- **msa2's build lock is given back while a run waits on gates,** which build nothing on
  this box: the cache builder does not wait an hour behind a run that is waiting.

### The merge, and how `main` is closed

With every gate green on a `main` that stood — and on a roster that lets a run go on («How
far a run walks») — each repo's commit becomes its `main`, and `main` is closed until a
hand lifts it (ADR-0102's decision 4, and its amendment of 2026-11-18). From the merge on a
box stages whatever its repo's `main` holds, so nothing else may land.

1. **Everything a wait cannot change is read first, in every repo, before anything is
   merged.** Each project merges fast-forward; each `main` stands on its GitLab as the
   roster declares it for an open `main` («The roster», `open`); and each `main` still
   stands where the run read it. One that does not ends the run by name, nothing merged —
   or, for a `main` that moved, sends it back to `take`, as under the gates.
2. **The merge requests are taken out of their drafts**, and each must then be one its
   GitLab would merge. GitLab's own word is asked for it, and a GitLab that is still
   checking is asked again. A run that has to go back to its gates makes them drafts
   again first.
   - **And one the token that merges may merge.** That is a second word of GitLab's
     (`user.can_merge` in its read of a merge request): it calls a merge request
     `mergeable` whoever asks, and then answers the merge of a token without that right
     `401` — seen on both GitLabs, 2026-11-18. A token that may not merge ends the run
     here, by name, in whichever repo it is, with nothing merged anywhere. A GitLab that
     does not say is taken for no answer: the run goes on, and the merge itself decides.
3. **`main` is closed in the press's entry**, before the first merge is sent
   (`stands.json`, «Where the press stands»). `tools/estate-sync.sh` reads it, and
   `tools/merge-watch.sh` holds a landing behind it.
4. **The repos merge in the press's order** — the order of their boxes, so the estate's
   own repo first (Daniel, 2026-11-18). Its `main` moves most, and a merge its GitLab
   refuses there is refused while nothing is merged anywhere. Each merge is pinned to the
   commit the run pushed, unsquashed.
5. **Each repo's `main` is closed on its GitLab right after its own merge — once GitLab has
   made the merged commit's pipeline there**, and then its tip is read at the repo's home.
   GitLab makes that pipeline a moment after the merge, and only for a pusher who may still
   update the branch: a closing that came first left the commit with no pipeline on `main`,
   ever (wallbee's merge of 2026-11-21; the drill of 2026-11-23, its forge's log: *"You do
   not have sufficient permission to run a pipeline on 'main'"*). So the press waits for it,
   a minute at most. Where the repo's boxes wait for that gate, a commit GitLab made none
   for holds the press at once, at `manamesh's gate on main`; for a box repo it is said,
   and the run goes on. In a project that merges fast-forward the tip is the
   commit the run pushed, under its own hash — the commit msa2 built every system from.
6. **The other repos wait for the estate's own gate on `main`** (Daniel, 2026-11-23,
   [[pi-consolidation]] #50; ADR-0102's amendment of that day). That gate runs on nixci,
   whose 16 GB its `nix flake check` would otherwise share with nixci's own build of its
   system. So a repo whose boxes take a merge only once its own gate has passed
   (`gated_main`, «The roster»: the estate's own) merges first, wherever its boxes stand
   in the order, and nixci's, wallbee's and forgebee's repos merge only once that gate
   has passed for the merged commit — then each of those boxes builds its own system.
   - **While it waits**, the others' merge requests are drafts again, so that no hand
     merges one squashed — which drops the stage marker, and the box switches live — and
     the gate is read every 20 s (`gates.poll_s`). On the wall the band's merge station
     counts `1 of 4` and the update tile says `waiting for manamesh's gate`. Then the
     merge requests are readied and read again, as in 2, and merged as in 4 and 5.
   - **A gate that went red holds the press at that gate** (`manamesh's gate on main`),
     with no other repo merged: their merge requests closed by the run's ending, their
     `main`s as they were. So does one that has not passed when the run's one clock runs
     out — five hours from the first merge, for the gate, the merges after it and every
     box's stage («Every box stages»). The lift opens the one repo that merged.
   - **A gate its GitLab will not show is unread** and asked again, never red and never
     green; nothing is merged past it.
   - **A `main` of the others that moved while the press waited is a hold by name**: a run
     takes no repo again once it has merged.
7. **On a roster that says `merge` the run stops**, `not staged` with `merged` and `closed`
   true; on one that says `stage` it reads every box («Every box stages»). Either way
   `main` stays closed, and the next start is refused until the lift.

**How `main` is closed on a GitLab** is by the rules that protect branches there
([`gitlab.py`](gitlab.py), HOW A BRANCH STANDS). The press adds a covering rule — the
branch's name with `*` behind it, `main*`, with push and merge at `No one` — and only then
removes the rule named `main`. To open, it puts the rule named `main` back, with the
levels the roster declares, and only then removes the covering rule.

- **`main` is never unprotected.** GitLab lets the most permissive of the rules that
  cover a branch decide, so with both rules there `main` is open, and with the covering
  rule alone it is closed. A closing or an opening that is cut short leaves both rules,
  or the covering one: the next closing, or the lift, goes on from there.
- **Closed means closed for every account that was tried.** With the covering rule alone,
  a merge was answered `401` for a project's own token and for the project's Owner, and
  the Owner's push to `main` was refused by GitLab's own hook — on both GitLabs,
  2026-11-18. An administrator of the instance was not tried: no session holds such an
  account.
- **A project's own token does all of it**: `update-press`, Maintainer, `api`, as the
  four real ones are. It adds and removes a rule, takes a merge request out of its
  draft, and merges.
- **The covering rule covers more than `main`.** Any branch whose name begins with
  `main` takes no push for as long as the closing stands. No repo of the press has one.
- **The press changes no rule it did not make.** A `main` whose own rule has other levels
  than the roster's, a third rule that covers it, an entry that names a person, or no
  rule at all, is `other`: a merge is refused beforehand, and a lift leaves that repo as
  it is, by name.
- **Two other ways were weighed and not taken.** Removing `main`'s only rule and adding
  another leaves `main` open to every Developer in between — and for good when the second
  call is lost, which a line that drops for a few minutes makes of it. Changing a rule in
  place is one call, and GitLab's page for 19.x marks it as needing a licence: it went
  through on the forge on 2026-11-18 all the same, which the press does not build on.
  Whether either GitLab holds a licence is unread: both answer that question `403` to
  Daniel's account.

**The first merge is the point of no return.** Up to it every ending leaves the repos as
they were: `main` open again in the entry, the merge requests closed. From it on a box
stages, and whatever stands in the way is a **hold**:

| What happened after the first merge | What is left |
|---|---|
| a later repo's merge was refused | the earlier repos merged and closed on their GitLab; that repo and the ones after it as they were, their merge requests closed |
| a GitLab went silent for the whole wait under a merge | whether that repo merged is unread: its merge request is left alone, `merged: asked` in the record |
| a `main` would not close on its GitLab | that repo merged, its `main` as open as it was |
| a tip that is not the merged commit | a landing got in beside the merge: that repo merged and closed, with the landing on top of the press's commit |
| the run was stopped, or crashed, with `main` closed in the entry | whatever it had merged by then, said in the hold |

- **A run that holds ends `held`, and its unit fails.** The hold is in the press's entry
  — `hold` in `stands.json`: where (`the merge`), since when, why, the command that lifts
  it, and the run that stopped — and `main` stays closed there. The wall's chip turns red
  and the band draws that run until the hold is gone. `hosts_msa2` is red for as long as
  the unit stands failed, and pages once as for any failed unit; the reporter, which the
  unit's end starts, pages the hold itself, once, by name and with the lift («A hold's
  page»).
- **A GitLab that does not answer is waited for, fifteen minutes in all across the
  station** (`mergeAwayS` in [`../press.nix`](../press.nix); Daniel, 2026-11-18: the
  home's line drops for a few minutes at night). After every silence the merge request,
  or the rules, are read before anything is sent again: a merge whose answer was lost may
  have landed. A GitLab that says `405` while it is still checking is asked again; any
  other refusal is one at once.
- **A token a GitLab stops taking under the merge is a refusal by name.** The checks
  before the first merge are made with the token that merges, so a token its GitLab
  refuses at a merge was taken seconds before; the read of the merge request after that
  merge is then refused as well. Nothing merged there, and the two refusals are the
  reason — the station's ending before the first merge, a hold after it. What that token
  cannot close stays, said by name: its merge request, out of its draft, and the press's
  branch. When the refused read follows a merge that nothing answered, whether it merged
  is unread, and that is a hold.
- **The hosts' quiet hours are not refused** (Daniel, 2026-11-18, against ADR-0102's
  decision 1: they go — [[quiet-hours-removed]]). Until they have gone, a merge whose poke
  reaches a box between 03:00 and 06:00 UTC is staged there when the box's timer comes
  round at 06:00, with `main` closed over it.

### Every box's stage

After the merge each box learns of it by itself — a poke, or its timer — builds its own
system and sets it for its next boot. The press starts none of that; on a roster that says
`stage`, it reads it (Daniel's calls of 2026-11-17, 2026-11-20 and 2026-11-21; ADR-0102's
amendment of 2026-11-21).

- **Every box is asked through the press's lane, and only so** ([`boxes.py`](boxes.py)).
  The six boxes msa2 reaches answer over ssh, as the lane's one user, whose key can say
  `status` and `reboot` and nothing else (estate-lib's `reboot-lane.nix`, on all six —
  probepi's since 2026-11-28, [[probepi-in-the-press]]). msa2 asks itself with that same
  status script, with no login. So all seven answer in one
  format, every thirty seconds, and the program names no box, no address and no key: the
  roster hands each box its command («The roster»).
- **A box is held to two things the run's record names**: its repo's commit — `main`'s tip
  since the merge — and the system msa2 built for it from that commit. It counts as staged
  when it names the commit as staged, with msa2's system as what it staged and as its
  next boot. It counts too when it names the commit as applied and booted that system
  already: an update that changes nothing on msa2, nas or kopia is never staged on a box
  that still runs what it booted ([`modules/deploy-pull.nix`](../../../modules/deploy-pull.nix)),
  and that box has the update all the same. The record says which: `staged`, or `running`.
- **A failure with a name ends the wait at once**, and holds the press:

  | What the box says | The wall's word |
  |---|---|
  | it quarantined the commit (msa2, nas, kopia, after three builds that failed) | `quarantined` |
  | it staged the commit as another system than msa2 built | `another system` |
  | it staged msa2's system and boots another one next | `boots another system` |
  | it names the commit as applied and booted another system: it took the update live | `took it live` |
  | its receipt counts two failed tries of the commit (nixci, forgebee, wallbee) | `failed twice` |

  Every failure a pass found is named, not the first alone. A box that was not read to its
  end when the press held waits again on the wall, and what it stages by itself from then
  on stays staged.
- **One failed try is waited on, the second holds** (Daniel, 2026-11-20). nixci, forgebee
  and wallbee try a commit again at every tick and leave a receipt; a download that broke
  fails one tick and passes the next. The second try is fifteen minutes behind the first
  on nixci and up to thirty on the Beelinks. The number is the roster's (`stage.tries`).
  A failed try that is waited on is said once in the journal, with how the box's unit
  ended, and the wall says `a try failed` under the box.
- **The estate's own gate on `main` has passed before the boxes are read.** msa2, nas and
  kopia take `deploy`, which the forge gate's last job moves to `main` after every green
  pipeline there; the merge waited for that pipeline before it merged the other repos
  («The merge, and how `main` is closed», 6), and a red one held the press there.
- **A box that could not be asked is unread, and asked again** — never failed, and never
  staged: a lane that is away, an answer short of a line, a state file the box itself
  could not read. Each is said once in the journal, however long it lasts.
- **One clock bounds the wait: five hours from the first merge** (`stageCeilingS` in
  [`../press.nix`](../press.nix); Daniel, 2026-11-23). It is the same clock the wait for
  the estate's own gate counts on, so part 2's unit keeps its eleven hours. Past it every
  box that has not staged is where the press holds, each with the last thing it said. A
  box that never learned of the merge says nothing new, and is found here. Five and not
  three, because main's own gate takes up to an hour and a half for an update, and until
  the hosts' quiet hours are gone a box that dropped its poke stages at 06:00 UTC
  ([[quiet-hours-removed]]).
- **Every ending but one is a hold**, as after the first merge: the run ends `held`, the
  unit fails, `main` stays closed, the entry names the boxes and the lift, and the
  reporter pages it («A hold's page»). A run that is stopped or crashes while it reads the boxes leaves a hold at `the
  boxes' stage`, and says which boxes had staged.
- **With every box staged the run ends `staged`.** The press's entry then names the
  update that is staged, since when, and the run that staged it (`staged` in
  `stands.json`: `run`, `at`, `by`). `main` stays closed: a start of part 2 is refused
  with `an update is staged already`, and only part 3 — or, until it is built, a reboot
  of every box by hand and the lift — takes the update live.
- **A run ends its own builds six hours after its start.** Part 2's unit now lives for
  eleven hours, the wait for the boxes among them, and msa2's build lock must not be held
  that long («msa2's build lock»): the build in flight is ended, none is started after
  it, and the update is not taken, by name.

### What every box says

    manamesh-press boxes       # on msa2, as root

One line per box, in the press's order, and nothing is changed: no lock is taken, so it
can be asked beside a run, and nothing is written. It ends 0 when every box was read and
1 when one was not — a box that could not be asked is never shown as fine.

- **With nothing staged and nothing held, each box is shown as it is**: the system it
  booted, the commit it runs, what it has staged or quarantined, and a receipt of a failed
  apply. A box whose next boot is another system than it booted is one of two things, and
  the line says which. `staged <commit> as <system>: a reboot takes it live` is a stage.
  `switched live to <system> since` is a box that runs that system already and waits for
  nothing: every landing without the press's marker leaves a box so, and on the morning
  of 2026-11-21 five of the six stood so.
- **The first line says why no box is held to an update**: nothing is staged and nothing
  holds the press, or a hold stands that names no run of part 2.
- **With an update staged, each box is held to it**: `booted`, once it has booted what it
  staged; else `staged`, `running`, `failed`, `waiting` or `unread`, in the station's own
  words.
- **After a hold at the boxes, each box is held to the update that run was staging**, so
  the line says which box is where the press stopped and what the others did since.
- **With `main` closed and neither a hold nor a stage named, each box is held to the
  update of the run that closed it** — part 2's newest. That is a run still waiting for
  its boxes, which is when this command is asked most; or one that ended on a roster that
  stops at the merge; or one that died after its merge. The first line says which the
  part's status says — `has not ended, or died there`, or `ended <outcome>` — and names
  the lift.

By hand, without the press, the same question of one box — the answer is `key=value`
lines:

    ssh -i /run/secrets/reboot_trigger_key reboottrigger@<address> status

### The lift

    manamesh-press lift             # on msa2, as root
    manamesh-press lift --anyway    # with an update staged: open main although a box has not booted it

A hand opens `main` again. It opens `main` on every repo's GitLab — the rule named `main`
back as the roster declares it, then the covering rule off — and, once every one is open,
in the press's entry. Part 3's last station, `open`, does the same work under its own run's
lock (`open_doors` in [`stage.py`](stage.py)): one way to open `main`, which names who marked an
update live — `the lift, by hand`, or `part 3, run <id>`. It prints what it did and ends 0 when `main` is open everywhere;
what it says is in the journal too (`journalctl -t manamesh-press`). What it finds decides
what it does (Daniel, 2026-11-20 and 2026-11-21):

| The press's entry says | The lift |
|---|---|
| a hold — part 2's, or part 3's since 2026-11-25 | opens `main` and takes the hold away. It reads no box and leaves a stage, so after part 3's hold part 3 walks again from its start on the same update («Where a run of part 3 holds») — but part 3's hold at `open`, which it lifts as the row below, the boxes read first (Daniel, 2026-11-25, D3 of #59) |
| an update staged, and no hold | reads the six boxes first. When each has booted what it staged, it marks the update live — `live` in the entry names it, `staged` is gone — and opens `main`. Otherwise it names the boxes and opens nothing |
| the same, with `--anyway` | opens `main` and takes the stage out of the entry, names the boxes that had not booted it, and does **not** mark the update live: the chip's days since the estate last took an update go on counting. With every box booted it marks it live, as without the word |
| neither | opens every `main` that stands closed, and leaves one that is open |

- **A box has booted the update** when the system it booted is the one msa2 built and it
  names the commit — as applied, or still as staged, for the minutes between its reboot
  and its next tick. A box that cannot be asked has not: the lift then opens nothing,
  unless told `--anyway`.
- **It undoes no merge and no stage.** After a hold the repos that merged stay merged and
  the boxes that staged stay staged; a box that was not rebooted still boots the update
  at its next reboot. Which repos merged is in the record of the run that stopped: `jq
  '.repos | map_values({merged, tip, door})' <run>/record.json`; what each box holds is
  `manamesh-press boxes`.
- **One repo it cannot open leaves nothing lifted.** A repo whose GitLab stays silent, or
  whose rules the press did not make, is said by name, the others are opened, and the
  entry stays as it was — `main` closed, the hold standing. It is run again once that
  repo is put right.
- **It is not run beside a part**: it takes the press's one lock, and is turned away
  while a part holds it.
- **A lift that went through clears part 2's and part 3's failed units**, and with them the red
  on `hosts_msa2` that a hold leaves.
- **A staged update whose run's record is gone is not lifted.** The lift holds each box to
  the commit and the system in the record of the run that staged the update
  (`runs-2/<run>/record.json`, kept for as long as the update is staged). When that
  cannot be read, nothing opens unless told `--anyway`, and then nothing is marked live.
- **By hand in a GitLab's own pages, when msa2 cannot run it:** Settings → Repository →
  Protected branches: protect `main` with the levels of the roster's `open` for that
  repo, then unprotect `main*`. In that order. `stands.json` on msa2 then still says
  `closed`, and the lift puts that right when msa2 is back.

### Where a run of part 2 is kept, and how to read it

    /var/lib/manamesh-press/
      runs-2/<run>/record.json        the run's record, a `press-stage/v5`
      runs-2/<run>/systems/<box>      the system built for that box — a link into the store
      runs-2/<run>/logs/<box>.log     what nix said while it built
      status-2.json                   where part 2 stands, in part 1's shape

Part 2's runs are beside part 1's, in a folder of their own, and neither program lists the
other's. In each repo's bare copy, `refs/taken/<run>` keeps the commit a run took for as
long as the run is kept.

    cd /var/lib/manamesh-press/runs-2
    jq '{id, outcome, through, taken, gated, merged, closed, staged, entry, rounds, why, update}' "$(ls | tail -1)"/record.json   # the newest run
    jq -r '.boxes | to_entries[] | "\(.key)\t\(.value.stage)\t\(.value.stage_reason // "")"' <run>/record.json   # how each box stood to the update
    jq '.boxes | map_values(.said)' <run>/record.json                         # each lane's own lines, as last answered
    jq '{clock, stage, main: (.repos | map_values({main_gate, main_gate_reason, main_pipeline, main_gate_at, merged_at}))}' <run>/record.json
    jq '.repos | map_values({ready, merged, merged_reason, tip, door, door_reason})' <run>/record.json
    jq '.repos | map_values({moved, again, again_reason, clash, commit, base})' <run>/record.json
    jq '.repos | map_values({gate, gate_reason, gate_s, request, pipeline, tidied})' <run>/record.json
    jq '.turned' <run>/record.json                                           # each main that moved under it
    jq -r '.boxes | to_entries[] | "\(.key)\t\(.value.state)\t\(.value.same)\t\(.value.system)"' <run>/record.json
    jq -r '.walk[] | "\(.id)\t\(.st)\t\(.took_s // "-") s\t\(.failed // .did // "")"' <run>/record.json

| In the record | What it holds |
|---|---|
| `update` | the update that was taken: `run`, the run that prepared it; `asked`, the name the start was handed, a run's or `newest`; when it was `prepared`; its `moves` and `held` as part 1 counted them |
| `repos.<repo>` | `prepared`, the `base` and `commit` of part 1's record; `base`, the tip of `main` as this run last read it; `moved`, whether that is another commit; `commit`, the commit this run took and pushed; `again` and its `again_reason`; `clash`, the files of a clash; `changed`, every file the commit changes |
| `repos.<repo>.again` | `own`: `main` stood, and the commit is part 1's. `made`: `main` had moved, and the same moves are on its tip. `clash`: a landing changed what the update moves. `unmade`: the commit could not be made again, or what was made is not the update |
| `boxes.<box>` | `system`, what this run built; `prepared_system`, what part 1 built; `same`, whether they are one path |
| `repos.<repo>`, its gate | `pushed`, the commit on the press's branch there, and `pushed_at`, the second it was pushed; `request`, its merge request — `iid`, `url`; `pipeline`, the one that judges the commit — `id`, `url`, `status`; `gate` and its `gate_reason`; `gate_s`, how long the verdict took from the push; `swept`, the merge requests of an earlier run it closed first; `tidied`, whether the run closed its merge request and deleted its branch when it ended, with `tidied_reason` where it could not |
| `repos.<repo>.gate` | `pending`: no gate is there — nothing was pushed, or a push or a merge request was refused, with why in `gate_reason`. `waiting`: its gate has not said. `green`, `red`. `gone`: another hand closed or merged its merge request. `unread`: its GitLab did not answer, or refused the read |
| `repos.<repo>`, its merge | `ready`, whether its merge request is out of its draft; `may_merge`, GitLab's word on whether the token that merges may merge it — `null` where it was not asked or did not say; `merged` and its `merged_reason`, with `merged_at`; `tip`, its `main` at its home as read back after its closing; `door` and its `door_reason`, how its `main` stands on its GitLab as the run last read it |
| `repos.<repo>.merged` | `pending`: not reached. `asked`: the merge was sent, or was about to be, and nothing says how it ended. `merged`. `refused`: its GitLab would not, and nothing was merged there |
| `repos.<repo>.door` | `open`: the rule named `main`, with the roster's levels. `closed`: the press's covering rule alone. `between`: both, so it is open. `other`: rules the press did not make. `unread`: its GitLab did not say |
| `repos.<repo>`, its own gate on `main` | where its boxes wait for it (`gated_main`): `main_gate` — `pending`, `wait`, `green`, `red`, `unread` — with `main_gate_reason`, and `main_gate_at`, when the run read it green, before it merged any other repo; `null` for a repo whose boxes take `main` itself. And for every repo `main_pipeline`, the pipeline GitLab made for the merged commit on `main` — `id`, `url`, `status` — which its closing waited for; `null` where GitLab made none |
| `boxes.<box>`, its stage | `stage` — `pending`: not asked. `waiting`: it has not got that far. `staged`. `running`: it runs the update already. `failed`: by name. `unread`: its lane did not answer, or a state file could not be read on the box — with `stage_brief`, the wall's few words, and `stage_reason`; `said`, the lane's lines as the box last answered them, and `read_at`; `staged_at`, when it first counted as staged |
| `through` | the station the roster had the run stop after: `gates`, `merge`, or `stage` |
| `taken` | whether `take` made what the next station takes: every repo's commit, and every box's system built from it. A run that was stopped or crashed says it too |
| `gated` | whether `gates` did: every repo's commit pushed and its gate green, on a `main` that stood through it. `null` for a run that never reached the gates; `false` for one that was stopped or crashed at them |
| `merged` | whether `merge` did: every repo's commit its `main`'s tip. `null` for a run that never reached the merge — every run on a roster that stops at `gates` |
| `closed` | whether `main` is closed, in the press's entry and on every repo's GitLab. `null` as for `merged` |
| `staged` | whether every box staged the update, or runs it already. `null` for a run that never reached the boxes — every run on a roster that stops before `stage` |
| `clock` | the run's one clock: `from`, the second of its first merge, and its `ceiling_s` — the bound of the wait for the estate's own gate, the merges after it and every box's stage. `null` for a run that merged nothing |
| `stage` | the wait for the boxes: when it `began`, the one clock's `ceiling_s`, the `tries` a box is held at, and `held_at`: the boxes the press was held at |
| `headline` | the few words the wall says in place of a station's name: while the merge waits for the estate's own gate, `waiting for manamesh's gate`; while the boxes stage, `3 of 6 staged` |
| `entry` | what the run did to `main` in the press's entry: `null`, `closed`, or `opened again` when nothing was merged after all |
| `rounds`, `turned` | how often the update was taken — 1 when no `main` moved under the run — and each time one did: the `round`, the `repo`, the tip the run had read (`from`), the one it found (`to`), and `where`: `before the push`, or `under the gates` |
| `detail` | the run's sentence, which the wall says under the walk: which update it carries and, once it has ended, how — staged on every box, and which of them ran it already; held at a box, at a gate or at the merge, and why; merged, and `main` closed; gated and not merged, and why; gated, and in which repos the commit was made again; taken and not gated, and why; not taken, and why; stopped; crashed |

- **From part 1's own commit a box's system must be part 1's.** The same commit gives the
  same system (measured 2026-11-14). A box that builds another is `failed`, by name: its
  system depends on something the commit does not hold.
- **From a commit made again the systems differ** wherever a system holds something a
  landing changed, and always on nixci, wallbee and forgebee, which stamp their commit
  into their system.

How a run ends is the record's `outcome`:

| `outcome` | What happened | The unit |
|---|---|---|
| `staged` | every repo merged, `main` closed, and every box read as staged on the system msa2 built: part 2's product. The press's entry names the staged update | ends clean |
| `not staged` | the ending of a run that ended by itself with the repos as they were — or, on a roster that stops there, with the update merged whole and `main` closed. `taken`, `gated` and `merged` say how far it came. `why` names what stood in the way. Of the take: a repo that was not read, a clash, a commit that could not be made again, a box that will not build, a build the run's six hours ended, or msa2's build lock not had. Of the gates: a push or a merge request that was refused, a red gate, a merge request another hand closed, a wait that ran out, a `main` that moved in every round. Of the merge, before its first: a project that does not merge fast-forward, a `main` that does not stand open as declared, a merge request its GitLab would not merge, a token that may not merge, a first merge it refused, a GitLab that stayed silent. When the run made everything its roster let it make, `why` says where it stops — and names what it could not close behind it | ends clean |
| `held` | it stopped after its first merge with something in the way: at the merge («The merge, and how `main` is closed»), or at a box that did not stage («Every box's stage»). A hold is in the press's entry, `main` stays closed, and a hand lifts it | fails |
| `crashed` | the program met something it has no name for. It closes what it opened, as far as it gets. `taken`, `gated` and `merged` say how far it had come. With `main` closed in the entry for its merge, it leaves a hold | fails |
| `stopped` | it was told to stop, or the unit's eleven hours ran out — wherever the stop lands, as for part 1 (*Where a run is kept, and how to read it*, below). It closes what it opened, as far as it gets in its two minutes. `taken`, `gated` and `merged` say how far it had come. With `main` closed in the entry for its merge, it leaves a hold | fails |
| `died` | it ended without a word. The **next** start of part 2 writes this | — |

**Part 2 has no Gatus row** (Daniel, 2026-08-18, which ADR-0102 left as it is for parts 2
and 3). What says how a run ended is its last line in the journal, its record, and the
wall: the band draws a run of part 2 at once, and any run that did not end `staged` in red
for three minutes. On msa2 every run ends so, a gated one too, for as long as its roster
has a run stop at its gates. A red gate pages nobody: the run ends clean. A unit that
failed — a crash, a stop, a hold — pages through `hosts_msa2`, as part 1's does, and a
hold pages by name besides («A hold's page»).

### What a start is refused for

A refusal writes no record, starts no run and ends the unit clean, and it is the same for
a hand, a timer and the wall's button (ADR-0102's amendment of 2026-11-14). The check is one
function, `stage_check` in [`feed.py`](feed.py); the wall's row says one thing more, after
it: `the roster stops part 2 at its <station>, so the wall does not start it`, where the
roster's `through` is not `stage` («How far a run walks»):

| The start says | When |
|---|---|
| `part 1 is running`, `part 2 is running` | a part holds the press's one lock |
| `… names no update` | the instance is neither a run's name nor `newest` |
| `the press is held at <box> — <why>` | a hold stands, with what lifts it |
| `an update is staged already` | part 2 has landed one, and part 3 takes it live |
| `the update run <run> prepared went live at <when> — part 1 prepares the next` | the update a start would take — named, or the newest — is the one `live` names («Where the press stands»). `newest` does not fall back to an older update |
| `main is closed by the press and no update is staged` | a run of part 2 ended after its merge, or died under it. The start names the lift |
| `no prepared update is kept on msa2` | part 1 has left none |
| `run <run> is not kept on msa2` | it never ran, or it was older than the days kept |
| `run <run> is no prepared update` | it did not end prepared, or its record names no commit for each repo and no system for each box |
| `run <run> prepared its update for other repos or boxes than the press has today` | the roster changed since. This one is `stage.py`'s own, since it needs the roster |

- **What can be taken is what msa2 keeps:** seven days of runs, and the newest prepared
  one whatever its age («What is kept»). Part 2 has no rule of its own for an update's age.
- **An update that is live already is refused** (Daniel, 2026-11-15: *"2 should go disabled
  once the press completed"*; [[press-refuses-live-update]]). After part 2's first real run
  went live, the wall's row offered the same update again, and one that moves nothing would
  have been made again as another empty commit, merged and staged. Only the update `live`
  names is refused: one prepared before it, named by hand, is taken, and its moves that are
  on `main` already are refused at `take` («The same moves on today's `main`»). An update a
  `lift --anyway` took out of the stage without marking it live is not live, and can be
  taken again.
- **The hosts' quiet hours are not refused**, at a start or at the merge (Daniel,
  2026-11-18: they go — [[quiet-hours-removed]]; «The merge, and how `main` is closed»
  says what that costs until they have).
- **While part 2 runs, a start of part 1 is told `part 2 is running`,** the timer's too.
  The press's lock says which part holds it: part 2 begins its line there with `part 2`.

## A run of part 3

    systemctl start --no-block manamesh-press-live   # on msa2, as root: the run reboots msa2 under the shell
    journalctl -u manamesh-press-live -f             # what it is doing — the run, then its stop step
    jq . /run/manamesh-stop-pods.json                # the stop's own receipt, as it goes and after
    journalctl -u 'kopia-backup-*' -b                # each snapshot job, in its own words
    manamesh-press boxes                             # what each box booted, and boots next
    jq . /var/lib/manamesh-press/carry-on.json       # a run that waits to be carried on after msa2's reboot
    journalctl -b -u manamesh-press-carry-on         # after msa2's boot: what its trigger found and started
    journalctl -b -u manamesh-press-live             # …and the run it carried on

Part 3 takes a staged update live: msa2's services stop, the snapshots are taken, every box
reboots in the roster's order and `main` opens ([`live.py`](live.py); ADR-0102's amendments
of 2026-11-22 to 2026-11-25). It was built along its walk, a session a station, and **is built
whole since 2026-11-25**: the stop since 2026-11-23 ([[press-stops-the-services]]), the
snapshots since the same evening ([[press-takes-its-snapshots]]), the reboots of the boxes the
roster has before msa2 — nas, then kopia — since 2026-11-24 ([[press-reboots-nas-and-kopia]]),
since the same night msa2's own reboot, the run carried on after msa2's boot, and the estate
turning green ([[press-carries-on-after-msa2]]), since 2026-11-25 every box asked before
anything stops and a hold where one does not come back as it was to («Where a run of part 3
holds», below; [[press-holds-at-a-box]]), and since that evening the boxes after msa2 — nixci,
wallbee, forgebee, the last through its own unit ([[forgebee-in-the-press]]) — and `main`'s
opening ([[press-boxes-after-msa2]]); and since 2026-11-26 it asks whether the estate is green
before it touches anything, waiting for a red and ending with nothing touched if it stays
([[press-refuses-on-red]]). No timer starts it; the wall's third row does, on an
update every box has staged («What part 3's start is refused for», below), and a hand does —
with `--no-block`, for the run takes down the box the shell is on.

**A run walks every station** (Daniel, 2026-11-23: no knob says where a run stops): it asks
whether the estate is green, then every box and the backup box, stops msa2's services, takes every snapshot the nightly jobs take
but the forge's, reboots nas and then kopia, then msa2 through its safe stop — msa2's shutdown
ends it there, waiting to be carried on — and once msa2 is back, carried on in the same unit,
it reads msa2 back, waits for the estate to turn green, reboots nixci, probepi, wallbee and
forgebee in turn, opens `main` and ends `live`. probepi's `reboot` starts its own unit, which
boots the system its profile names: the staged trial once, through U-Boot's one-shot flag, or
the committed generation plainly when nothing is staged (probepi `modules/press-lane.nix`); a
trial that falls back comes back on its committed system and is read as `booted another
system`. `feed.py` holds how far the part is built (`LIVE_BUILT`,
None — whole — since #59), and the program refuses a start that would walk a station it has no
code for, or reboot a box the roster hands no `reboot` command for.

**It needs no update staged** (Daniel, 2026-11-22, D2 of [[pi-consolidation]] #52). With
nothing staged a run by hand walks all the same — each box rebooted onto what it runs, its own
next boot — and its record says it carried nothing; it ends `live` with `main` found open and
nothing marked live (Daniel, 2026-11-25, D4 of #59). With an update staged it carries that
one, by the run that prepared it. There is never a second for a start to name, so the unit
is a plain one, not a template like part 2's.

A run:

1. **is refused at its start, or starts** («What part 3's start is refused for», below);
2. **asks whether the estate is green, then every box it will reboot, then the backup box, and
   ends with nothing stopped when one is not.** The estate first (Daniel, 2026-11-26, D1–D7 of
   [[pi-consolidation]] #62 — [[press-refuses-on-red]]): every Gatus row's newest result, read by
   [`estate.py`](estate.py), the one place that knows how, with two kinds excused — the reboot
   debt of every box the run reboots, which its reboots clear, and part 1's own row,
   `services_press-prepare`, which says nothing about the estate (D5). A NetBird outage and a full
   disk on msa2 are red rows there: `mesh_netbird-msa2`, `-nas` and `-kopia` ask NetBird's
   management every five minutes, `mesh_handshake-canary` its signal, and `hosts_msa2` reds at
   90 % of msa2's root disk (D3: Gatus alone, where the old press also asked NetBird and the disk
   itself — an outage younger than one read, or a disk at 85 to 89 %, gets through); the flake's
   check `press-estate-rows` fails the gate when Gatus's config drops one of those rows. A red,
   or a Gatus that is not read, is asked again every 30 s, the stop's station saying the rows,
   for up to **30 minutes** (D4, the old press's bound), and the run goes on the moment it is
   green; still red at the bound, it ends `not live` with nothing touched, by name — `the estate:
   still red 30 min after the run began to ask: hosts_nixci — nothing was stopped` — holds
   nothing, pages nothing and leaves the unit clean. The wait is `PRESS_ESTATE_FIRST_S`, handed as
   a default that a drill's runtime drop-in shortens. The carry-on after msa2's boot does not ask:
   its station `green` does. Part 2 asks nothing of the kind (D2), and the wall's row does not read
   the estate (D6): a tap on a red estate starts a run that waits on the band. Then every box
   first (Daniel, 2026-11-25, D3 of [[pi-consolidation]] #57): what
   that box's own station asks right before its send — its boot id, the system it boots next,
   held to the staged update where one is, and its pool — up to eight times, 15 s apart. One that
   cannot be read, does not stand on the staged update, or whose pool is not ONLINE ends the run
   `not live`, by name — `the boxes: nas does not stand on the staged update — …; nothing was
   stopped` — and holds nothing, for nothing is broken. A box off the staged update is what a
   landing after a hold's lift leaves («Where a run of part 3 holds», below), and the run says
   what takes the stale stage out: `manamesh-press lift --anyway`. Each station still asks its
   box again right before its send: a box can change in the minutes the stop and the snapshots
   take. Then **the backup box, whether it answers** — the jobs' own pre-flight question,
   `kopia-mesh repository status`, as patient as theirs: four minutes, asked again every ten
   seconds — and **ends with nothing stopped when it does not** (Daniel, 2026-11-23, D1 of
   [[pi-consolidation]] #54). A nightly job asks with its service still up; part 3 takes its
   snapshots with the services down already, so a box that cannot take them would cost an
   outage for nothing. The stop's station says `asking the boxes`, then `asking the backup
   box`, and `nas: not staged` or `backup box silent` where one ended the run. With an update
   staged the system each box is held to is kept in the record (`want`), for the boxes the run
   reboots after msa2's boot, and so is the landing bar of every recipe the update moves
   (`bars`), read from the record of the run of part 1 that prepared it before the estate is
   asked (Daniel, 2026-11-29, D1 of [[pi-consolidation]] #65 — [[press-landing-bar-unread]]): a
   record that cannot be read or names no pins, a bar that is no Gatus row's key, or the bar of
   a recipe in a repo with a box rebooted after msa2 — read at msa2's boot, it would pass on that
   box's version of before — ends the run `not live` there, `the staged update: … — nothing was
   stopped`;
3. **stops msa2's services through the estate's one stop**, `manamesh-stop-pods`
   ([`modules/stop-pods.nix`](../../../modules/stop-pods.nix)), which keeps the hub and the
   pager up: it starts the stop with `systemctl start --wait`, counts it on the band from the
   stop's progress file, and judges it from that file — its receipt — once the stop has
   ended, taking it only where it began after the station did, so an earlier stop's is never
   this run's. The station is done when every unit the stop set out to stop stopped, none was
   left running, failed or unread, and each unit it keeps up is active, by the receipt's word
   and by the run's own read; it then says `<n> stopped`. A unit docker had to force is named
   beside that and is no fault here: hosts_msa2 reds `container-force-killed` for it. Anything
   else is bad by name — `1 left running: gitlab`, `receipt unread`, `1 kept up, down: hub` —
   and so is a stop that has not ended within its bound, the stop unit's own start timeout and
   thirty seconds (`liveStopWaitS` in [`../press.nix`](../press.nix)): that stop goes on in
   systemd, and what it did is not known;
4. **takes the snapshots**, by the estate's nightly backup jobs as they are
   ([`../backups.nix`](../backups.nix), from the one table,
   [`modules/backup-jobs.nix`](../../../modules/backup-jobs.nix)). Each snapshots its
   service's sources and starts again only what was running when it began, so after the stop
   it takes them cold and starts nothing; ntfy's, whose service the stop keeps up, stops and
   starts the pager itself, and goes first and alone (`ntfy's own window` on the band), so
   pages flow for the rest. The others start one every 20 s (Daniel's number for the old
   press, 2026-08-22, kept by D2 of #54) and run side by side; the station waits for every
   one, up to 90 minutes from its start, the old press's bound. **The forge's job is not
   taken**: forgebee's own reboot unit, `forgebee-press-reboot`, takes the forge's three
   sources right before that box goes down, and leaves the box up where one was not taken
   (ADR-0102, decisions 5 and 6; [[forgebee-in-the-press]], built 2026-11-25) — the lane's
   `reboot` starts it once part 3 walks forgebee's turn ([[press-boxes-after-msa2]]); until
   then a run of part 3 takes no snapshot of the forge, and the nightly one still does. It
   writes no stamp on msa2: the forge's stamp stays the nightly job's. A job is taken
   when its start, `systemctl start --wait`, returns 0 — it returns when the job has ended,
   the night's own included where it was running already — and its stamp, which the job
   writes only when every source of it went through, is newer than that start. Then the
   station reads from the other side: every unit of the stop's list is still down — one a job
   or a hand brought back would run through the reboots — and each unit the stop keeps up is
   up. It then says `<n> taken`. Anything else is bad by name — `1 failed: craig`, `1
   unstamped: gitlab`, `no end in 5400 s: nextcloud`, `1 came back: gitlab`, `1 kept up, down:
   ntfy` — and **a failed backup is a red light for the press** (Daniel, 2026-11-23, D3 of
   #54): the run ends there, before any reboot. The job's own unit stays failed, which reds
   hosts_msa2 and pages, and `backups_nightly` at 07:10 UTC; a job still running at the
   bound goes on in systemd;
5. **reboots each box the roster has before msa2, in its order — nas, then kopia** — through
   the press's lane ([[press-reboots-nas-and-kopia]]; ADR-0102's amendment of 2026-11-24).
   msa2 holds nas's storage as a hard mount, so nas goes only once msa2's services are off,
   and the walk puts every reboot after the stop and the snapshots. A box is first asked
   through its lane: its boot id, the system it boots next, its pool — up to eight times, 15 s
   apart, for a blip of the mesh. It is held to **the system it is to boot**: with an update
   staged, the one msa2 built for it and part 2 read as staged — from that run of part 2's
   record, read before anything stops, so that a record naming no system ends the run with
   nothing stopped; with nothing staged, its own next boot. A box that cannot be read, would
   boot another system, or whose pool is not ONLINE is **not rebooted**. Then it is sent
   `reboot` through its lane, which starts the box's own way down without waiting — on nas and
   kopia the estate's one stop, `manamesh-safe-reboot.service`, which sudo allows the lane's
   user there and no plain reboot (`rebootUnit` in each host's `configuration.nix`, held by
   `checks.safe-stop-invariants`; [[reboot-trigger-safe-stop]]) — and **asked every 15 s, up
   to 20 minutes from the send** (Daniel, 2026-11-24, D2 of #55: *"20m is ok"*; the old press's
   numbers), until it answers from a new boot: on the system it was to boot, with its pool
   ONLINE where it was before. Daniel's rule at #52 holds it to those three and nothing more.
   **While the box's own reboot unit is at work, part 3 waits for it**, up to three hours from
   the send, and the 20 minutes then count from the last ask that found it at work; a run of it
   newer than the send that failed, the box not going down, is named at once, in the unit's own
   words (Daniel, 2026-11-26, D1 and D2 of #64; «A box's own way down», below). The station
   says `asking it before its reboot`, `safe stop and reboot`, `its own reboot at work`, `going
   down`, `away — waiting for its boot`, and is done with `back in <n> s`; else it is bad by
   name — `reboot refused`, `its own reboot failed`, `its own reboot past 3 h`, `never went
   down`, `not back in 20 min`, `booted another system`, `pool DEGRADED`, `pool not there`, or,
   before the send, `unread — not rebooted`, `not staged`, `boots another system`, `its own
   reboot at work`, `its own reboot not-found`, `going down already` (D4 of #55) — and the run
   ends there, the boxes after it waiting. A box that comes back on
   another system, or with its pool degraded, is named at once: neither mends by waiting.
   **Once its reboot went out, a bad ending holds the press** — every word above from `never
   went down` on; before the send, and a send refused, the run ends `not live` («Where a run of
   part 3 holds», below);
6. **reboots msa2, the box it runs on, through its safe stop** ([[press-carries-on-after-msa2]];
   ADR-0102's amendment of 2026-11-24, #56). msa2 is asked and held as any box — through its
   lane, the lane's status script on msa2 itself — and then the run starts
   `manamesh-safe-reboot.service` without waiting: the services are off already, so its stop
   has the hub and the pager left, the flush and the verb (`ownRebootUnit` in
   [`../press.nix`](../press.nix), held by `checks.safe-stop-invariants`). **Right before the
   send it writes `carry-on.json`** in the state folder — the run, msa2, the boot it sends
   from, the send and the 20 minutes any box is given to come back — and its record says
   `parked`: from then on, for those 20 minutes, the press counts the run as in flight though
   msa2's reboot takes its process and its lock (`feed.py`, A RUN THAT CARRIES ON). Every
   other start is refused with `part 3 is running`, part 1's timer catching up after the boot
   among them, and the wall draws the run at msa2's station — `safe stop and reboot`, then its
   own calm line, `the msa2 reboot — the wall is blind until it is back` — never as one that
   died. The run stays alive until msa2 is going down, and its shutdown's stop ends it, its
   record written as it stands, still `running`, and its unit clean. A send systemd refuses is
   `reboot refused`; a box not going down its safe stop's own bound and a minute after the
   send, `never went down`: either way the file goes and the stop step starts the services
   again — the refused send ends the run `not live`, the box that never went down holds the
   press;
7. **is carried on after msa2's boot.** Thirty seconds after the boot
   `manamesh-press-carry-on.timer` — on `OnActiveSec`, never `OnBootSec`, which a switch long
   after the boot would fire inside the switch — asks whether a run waits to be carried on and
   msa2 answers from another boot than the one it was sent from, and if so starts
   `manamesh-press-live` again; anywhere else it does nothing. Any start of part 3 that finds
   such a run carries it on in the unit — the same run, record, lock and stop step — and starts
   no other: it reads msa2 back as any box, on a new boot id, the system it was to boot and its
   pool where it had one — `back in <n> s`, counted from the send — or names it: `booted
   another system`, and `not back in 20 min` for a box first read back past its time, which is
   not carried on; either holds the press at msa2. A start in the boot the run was sent from does nothing — the run's own stop
   step decides — unless the 20 minutes have passed, when the run is written `died`, msa2
   never having gone down. msa2's boot started its services, and **part 3 starts none after
   it**, the units its stop stopped included (Daniel, 2026-11-24, D5 of #56: *"A boot always
   starts the same services, regardless of what was on."*): what runs after it is what msa2's
   boot starts — its own units included, such as `foundryvtt-smoke-start`, which started the
   pirates world at the first proof's boot though it was down before the run;
8. **waits for the estate to turn green** (`green`): every row's newest result on the
   watch-tower's Gatus, asked of [`estate.py`](estate.py) — the one place that knows how, so
   that the day Gatus is replaced only that file changes (Daniel, 2026-11-14) — every 30 s, up
   to **50 minutes** (D3 of #56): msa2's GitLab is away from the stop until msa2's boot, and
   forgebee's half-hourly update that fails inside the absence keeps `hosts_forgebee` red until
   its next tick, 27 minutes on 2026-11-23. The reboot debt of the boxes after msa2 —
   `reboot_nixci`, which only nixci's own reboot clears — is not waited on (D2 of #56). The
   station says what is red, `2 rows red — hosts_forgebee, hosts_nixci`, or `Gatus unread — …`,
   and is done with `green in <n> s`; at the bound it is bad, `still red at 50 min — <rows>` or
   `Gatus unread`, and the run ends there, holding the press at `green` (D4 of #56; «Where a
   run of part 3 holds», below). **With an update that moves a recipe naming a landing bar** —
   Authentik's flow walk, `services_authentik-sign-in`, and SilverBullet's look,
   `services_silverbullet-spaces` (update-guide.md, the vendor recipes) — green also waits for
   each bar's row to have a result stamped after msa2 booted into the update that went through
   (Daniel, 2026-11-29, D1–D3 of [[pi-consolidation]] #65; ADR-0065's amendment of that day),
   from the same read: the band says `landing bar not yet — <row>` while the rows are green and
   a bar is not, and the station is done with `green in <n> s, 2 landing bars met`. A bar's own
   red holds the press at once, `landing bar red — <row>`, the row's words in the reason; one with
   no green at the bound holds it there, `landing bar not met at 50 min — <row>`. Gatus's own red
   for a silent push row — `heartbeat: no update received within 16m0s`, which SilverBullet's look
   can draw while part 3 has its pod stopped — is a red row as any, and no verdict on the bar: it
   is waited past (D2). Results count from `/proc/stat`'s `btime` in the boot the run is carried
   on in — else from the carry-on's start, which can hold a good update but never pass one — and
   the record keeps each bar's answer (`green.bars`) and that moment (`green.since`);
9. **reboots the boxes after msa2, in the roster's order — nixci, then wallbee, then
   forgebee** (Daniel, 2026-11-20 and 2026-11-21; [[press-boxes-after-msa2]]), each exactly as
   nas and kopia (step 5): asked, held to the system the record keeps for it, sent `reboot`
   through its lane and read back from a new boot on that system, up to 20 minutes from the
   send; nothing is started after them, msa2's boot having started its services. What a box
   does on its way down is its own — nixci's press reboot waits out a tick and lets a CI job
   finish first, wallbee's is plain, forgebee's own unit waits out a tick and the nightly
   snapshot, then stops the forge and takes its snapshot (#58) — and its lane says what that
   unit is doing: the station says `reboot sent`, then `its own reboot at work` while it waits
   for it, up to three hours, and `going down`; a snapshot that failed, a refusal, is named at
   once and holds the press («A box's own way down», below; until #64 every box had 20
   minutes from the send, Daniel's D1 of #59). **wallbee first waits its beat**: it is the
   `wall` box, and its reboot takes the page on the wall the instant it goes out, so its station
   says `goes dark in a moment` and waits thirty seconds (`wallBeatS` in
   [`../press.nix`](../press.nix)), long enough for the page on the wall to draw its calm line —
   `the wallbee reboot — this wall goes dark and comes back by itself in about a minute` — and
   on Daniel's two stations a Gatus that cannot be reached reads as expected while wallbee's
   station runs (Daniel, 2026-11-25, D2 of #59; [`app/hub/README.md`](../../../app/hub/README.md)).
   The kiosk comes back by itself and draws the run where it stands;
10. **opens `main`** (`open`; Daniel, 2026-11-25, D3 and D4 of #59) by the lift's own work
    («The lift»), under the lock the run holds: with an update staged it reads every box, and
    once each has booted what it staged it marks the update live — by `part 3, run <id>` —
    and opens `main` on every repo's GitLab, waiting for one that does not answer as the lift
    does, fifteen minutes (the roster's `merge.away_s`): the forge's GitLab serves again some
    four minutes after forgebee is back. With nothing staged `main` stood open, as a run by
    hand left it, and nothing is marked live. The station says `main opening`, then `main open —
    live` or `main stood open — nothing staged`; a box not booted, a GitLab still silent, rules
    the press did not make or an entry that could not be written are `main not opened: <repo> —
    <why>`, and hold the press at `open`;
11. **writes its record** after every step, and its walk to the wall as the other parts do;
12. **ends** `live`, its unit clean — or `not live` where a box or the backup box was not
    ready or a station went bad before a box's reboot went out, or `held`, its unit failed,
    where a box did not come back as it was to, the estate did not turn green, or `main` did
    not open.

**Its unit's stop step starts the services again** (Daniel, 2026-11-23, D3 of #53) — not a
line at the program's end. The unit's ExecStopPost, `press-live --start-back`, runs however
the unit ends: a run that ended well, was stopped, crashed or was killed. It starts exactly
the units the receipt says the stop set out to stop — the runbook's `systemctl start` on
whatever was up — so a game pod or a Foundry world that was down before stays down. It waits
first for a stop that is still going (a run stopped or killed under it), up to the stop's
bound; then **for every snapshot job that still runs or waits to start** — one a run left in
its snapshots, or the night's own — up to the snapshots' bound, so that no snapshot reads a
service while it starts (Daniel, 2026-11-23, D4 of #54: it waits, it does not cut them
short); a start queued and not yet begun counts as running (`Job=` in `systemctl show`);
then **for every box the run sent a reboot that was not refused**, until it answers from a new
boot with its pool there where it had one — up to the reboots' 20 minutes from that box's send,
or one asking where they have passed. **msa2's services stay dark while one is not back**
(Daniel, 2026-11-24, D1 of #55: *"Services on msa2 stay dark if nas is down."*): they would
start against storage that is not there. A box that still answers from its boot of before at
the end never went down, and is up — unless its own reboot unit is still at work, when it may
yet go down and is not; one whose own reboot failed, and that is not going down, is up at once
(«A box's own way down»). With no record to read, what the run asked of the boxes is
not known, and every box the roster has before msa2 must answer. Then it starts the units,
reads each back, and writes what it did into the run's record and sentence: `· started again:
<n> of <n> back in <s> s`. Its order with the reporter's poke is
the point — measured on msa2's systemd 260.5, 2026-11-23, a failing ExecStopPost line fails
the unit and skips every line after it — so the poke comes first and the start-back last,
without a `-`:

- **A unit that does not come back, a receipt it cannot read, or a record it cannot read
  fails the unit**, which reds hosts_msa2 and pages, with the units named in the journal and,
  where it could write, in the record. It never guesses what was stopped: with no receipt to
  read it starts nothing, and says that a hand starts what the stop stopped
  (`journalctl -u manamesh-stop-pods`).
- **A snapshot still running at the bound, or one it cannot ask about, fails the unit too**,
  and it starts nothing: the services stay down, the jobs are named, and a hand starts what
  the stop stopped once they have ended (`· not started again: 1 snapshot job still running
  5400 s on, the snapshots' bound: kopia-backup-nextcloud.service`). A nas-side snapshot is
  waited for through its job on msa2, whose client holds the forced command until nas's own
  unit ends.
- **A box it sent a reboot that is not back fails the unit too**, and it starts nothing: the
  services stay dark, the box is named, and a hand starts what the stop stopped once it is
  back (`· not started again: nas not back`; in the journal, `nas not back 1205 s on — msa2's
  services stay dark while nas: it does not answer: …`). A run whose reboot of nas or kopia
  went wrong never reaches msa2's, so the services come back over msa2's hard NFS mount, whose
  server rebooted beneath it. msa2 itself is not a box it waits for.
- **A run that waits to be carried on is left so** (`parked` in its record). While msa2 goes
  down — the shutdown's own stop of the unit — it starts nothing, and it does not write the run
  `died`: `rebooted msa2, which is going down — its boot starts the services`. Where msa2
  answers from another boot already, nothing either. In the boot the run sent the reboot from —
  the run killed between the send and msa2's way down — it waits for msa2 to go down, up to its
  safe stop's bound and a minute from the send; a box that never does is written so, the file
  goes, and the services are started again as after any run that ends before msa2's reboot.
- **After a run that msa2 rebooted under, it starts nothing** (`carried`): msa2's boot started
  its services (D5 of #56) — `rebooted under it, and its boot started its services — nothing is
  started`. A carry-on killed in its green wait is written `died` there, and nothing started.
- **It starts nothing** for a run that never reached its stop, or whose stop did not run; for
  a run whose services it started already; while a run of part 3 is in flight — a hand that
  types it then is told so; and while the box goes down, whose boot starts every service
  anyway.
- **A run that was killed, with no word of its own,** is recorded `died` there, with how its
  unit ended (`killed by SIGKILL — signal`). Where no stop step ran — a power cut — the next
  start writes it, as the other parts' starts do.

**A run starts only inside its own unit.** Its stop step is what brings the services back, so
the program refuses a run whose process is not in `manamesh-press-live.service`'s cgroup
(`PRESS_LIVE_UNIT`, which the module hands it): `press-live` typed at a shell, or a
`systemd-run` of it, stops nothing. Its suite empties that variable, as a drill by hand may.

### A box's own way down

A box's lane may name a unit its `reboot` starts, which takes the box down its own way: nas's
and kopia's safe stop, nixci's press reboot — it waits out a self-update tick, up to 45 minutes,
and lets a CI job finish, up to 130 — and forgebee's, which waits out a tick and the nightly
snapshot, up to 45 minutes, and takes the forge's snapshot inside its 90. wallbee reboots
plainly. The lane says what that unit is doing (estate-lib's `reboot-lane.nix`, since
[[press-reads-reboot-unit]]): `reboot_unit`, its name or `none`; `reboot_unit_state`, systemd's
word for it — `activating` while it works, `deactivating` while its stop step runs, `failed`,
`inactive` — or the load state of a name systemd does not know (`not-found`), or `unread`;
`reboot_unit_result`; `reboot_unit_run`, its run's id — empty where it has not run in this boot,
and after a clean end, when systemd unloads the unit at once; `reboot_unit_said`, the newest
line that run's own process wrote, never a child's or its stop step's; and `system_state`,
`stopping` on a box on its way down. Daniel, 2026-11-26, D1 and D2 of [[pi-consolidation]]
#64: *"A"*, *"as recommended"*.

- **Before the send**, a box whose lane says nothing of its unit — a lane older than this — or
  whose unit is at work already, would not run, or whose system is on its way down, is not
  rebooted, by name — and every box is asked so before anything stops (`ready` in the run's
  record, below).
- **After the send**, while the box answers from its boot of before, a run of its unit is the
  send's when its id differs from the one the box showed before its reboot:
  - at work: the station says `its own reboot at work` and waits for it — up to **three hours
    from the send** (`rebootUnitBoundS` in `../press.nix`; nixci's tick and drain are 175
    minutes) — past which it is `its own reboot past 3 h`, and holds;
  - failed, or ended unclean, the box not on its way down: **named at once** — `its own reboot
    failed`, the unit's own line in the reason, so in the record and in the hold's page — and
    the run holds there. The stop step takes such a box for up: it never went down, and will not;
  - on its way down, or its run ended clean: `going down`. A safe stop whose own stop fails
    still reaches its verb (`modules/safe-stop.nix`), so a box on its way down is never a
    failure, whatever its unit says;
  - no run newer than the send — not started yet, or ended clean and already unloaded, which
    reads the same: the box has its 20 minutes.
  The box's **20 minutes to answer from a new boot** count from the send, or from the last ask
  that found its unit at work.
- **The record** keeps, under the box's reboot, `unit`: the lines as last read on its old boot,
  what part 3 took them for (`seen`), and `worked_s`, how long after the send it last found the
  unit at work; `before` keeps the unit's name and run as they stood before the send.
- **The stop step** keeps msa2's services dark while a box whose unit is still at work answers
  from its old boot at the end of its wait: it may yet go down (D1 of #55).

### Where a run of part 3 holds

A box that does not come back as it was to, once its reboot went out and was not refused, an
estate that does not turn green after msa2, and `main` that does not open **hold the press**
(Daniel, 2026-11-25, D1 and D2 of [[pi-consolidation]] #57 and D3 of #59; ADR-0102, decision 7;
[[press-holds-at-a-box]], [[press-boxes-after-msa2]]):

| Where | What the station says | Holds |
|---|---|---|
| nas, kopia, msa2 read back after its boot, and nixci, probepi, wallbee and forgebee after the green | `not back in 20 min`, `booted another system`, `pool DEGRADED` — any state but ONLINE — `pool not there`, `unread on the box`, `never went down`, `its own reboot failed`, `its own reboot past 3 h` | yes |
| `green` | `still red at 50 min — <rows>`, `Gatus unread`, `landing bar not met at 50 min — <row>`, and at once `landing bar red — <row>` | yes |
| `open` | `main not opened: <repo> — <why>`, `main not opened: <box> not booted`: a GitLab still silent at the end of the lift's wait, rules the press did not make, a box not booted, or an entry that could not be written | yes — and the lift reads the boxes there (below) |
| a box, before its send — after msa2 too | `unread — not rebooted`, `not staged`, `boots another system`, its pool not ONLINE, `its own reboot at work`, `its own reboot not-found`, `going down already` | no: the run ends `not live` |
| a box's send | `reboot refused` | no: nothing went out |
| before any reboot | the staged update's record or its landing bars not read, the estate asked first (`still red at 30 min — <rows>`, `Gatus unread`), the boxes asked first, the backup box, the stop, the snapshots | no: the third row offers part 3 again once mended (D3 of #54) |

- **The run ends `held` and its unit fails**, so `hosts_msa2` reds — the page that still goes
  when ntfy is what is down, as for part 2's holds — and the reporter pages the hold once, by
  name, in #51's words: `press held at kopia`, `the press is held at kopia — <why>`, `lift on
  msa2: manamesh-press lift`, `part 3, run <id>, since <hh:mm> UTC` («A hold's page»).
- **The hold** in `stands.json` names the box, or `green`; since when; why, in the station's own
  sentence; the command that lifts it; and the run as it ended, which the wall's band draws red
  at that station for as long as the hold stands, the chip saying `held · kopia`. A box before
  msa2 that is not back says so in its why: `— msa2's services stay dark until it is back, and a
  hand starts them`.
- **`main` is left as it stands**: closed where an update is staged, open after a run by hand,
  which never closed it. Part 2's hold writes it closed.
- **The services do as they would without a hold**: the stop step starts them where every box it
  rebooted answers from a new boot — one on another system, or with its pool degraded, is up —
  keeps them dark while one is away, and after msa2's reboot starts nothing.
- **The lift takes it away** as it takes part 2's («The lift»): `main` opens, the hold goes, no
  box is read and the stage stays, so part 3 then walks again from its start on the same update,
  a second whole outage (Daniel, 2026-11-22, D3 of #52). The lift clears part 3's failed unit with
  it. **A hold at `open` is lifted with the boxes read** (Daniel, 2026-11-25, D3 of #59): every box
  was back as it was to there, so the lift reads them as with no hold, marks the update live and
  opens `main`, and part 3 is not offered the update again; a box that has not booted it keeps the
  hold, by name, unless `--anyway`. A landing after the lift stages on top of the update: the next run's first ask of every box
  finds it and ends with nothing stopped, and `manamesh-press lift --anyway` takes the stale
  stage out.
- **What holds nothing**: a run stopped, crashed or killed fails its unit as before. A hold whose
  entry could not be written is said in the journal, and the run's record and its failed unit say
  the rest. An msa2 that never comes back writes nothing, for nothing of the press runs («What it
  cannot see»).
- **No fall-back of the estate's own**: 26.11's boot counting brings one, and the press only
  reacts to it (Daniel, 2026-11-22). Until then a box comes back on another system only where a
  hand pointed its loader there, which is how that path is fired («Firing its sad paths»).

### Where a run of part 3 is kept, and how to read it

    /var/lib/manamesh-press/
      runs-3/<run>/record.json        the run's record, a `press-live/v1`
      status-3.json                   where part 3 stands, in part 1's shape

    cd /var/lib/manamesh-press/runs-3
    jq '{id, outcome, why, built, update, detail}' "$(ls | tail -1)"/record.json   # the newest run
    jq '.stop | {began, ended, took_s, exit, ok, reason, keep_up}' <run>/record.json
    jq '.stop.receipt | {total, stopped, already_down, absent, survivors, failed, unread, forced, keep_up_down, wall_s}' <run>/record.json
    jq '.backup | {box, began, ended, took_s, left, after, ok, reason}' <run>/record.json
    jq '.backup.jobs | map_values({ok, exit, took_s, stamp, reason})' <run>/record.json
    jq '.reboots | map_values({ok, reason, exit, taken, took_s, before, after})' <run>/record.json
    jq '.start_back' <run>/record.json                                          # what its stop step started again

| In the record | What it holds |
|---|---|
| `built` | the last station the run walked: how far the part was built |
| `update` | the update it carried — `run`, the run that prepared it; `staged`, when; `by`, the run of part 2 that staged it; `prepared`, when part 1 made it — or `null`, for a run by hand with nothing staged |
| `ready` | each box the run will reboot, asked before anything stops, by name: `ok`; `brief` and `words`, what its station would say; `said`, what it answered — `boot_id`, `booted`, `profile`, `pool`, `reboot_unit`, `reboot_unit_run` — `null` where it was not read. `null` until asked |
| `stop` | the station: `began`, `ended`, `took_s`; `exit`, the stop client's exit — advisory, as the stop's own header says; `said`, its words; `receipt`, the stop's receipt as the run read it at the end; `keep_up`, each kept-up unit's state by the run's own read; `ok`, and `reason` where it is not |
| `backup` | the backup box and the station: `box` — `asked`, `answered`, `tries`, `took_s`, `said`, kopia's last words; `began`, `ended`, `took_s`; `spacing_s`, `bound_s`; `left`, the jobs left to their own box's turn; `jobs`, per job its `unit`, `started`, `ended`, `took_s`, `exit` (its start's), `said`, `stamp`, `ok` and `reason`; `after` — `came_back`, the stop's units up again, and `keep_up`, each kept-up unit's state — `null` where unread; `ok`, and `reason` where it is not |
| `want` | with an update staged, what each box the run reboots is held to — `[commit, system]` by name, from the run of part 2 that staged it, read before anything stops — the boxes after msa2 included; `null` with nothing staged |
| `reboots` | each box the run began to reboot, by name: `before`, what it said before its reboot — `boot_id`, `booted`, `profile`, `pool`, `reboot_unit`, `reboot_unit_run`; `want`, the system it was to boot; `beat_s`, the wall's box's beat before its send, `null` for every other; `asked`, when its reboot was sent, written before the send; `exit` and `said`, how the send ended, and `taken` — true, false where refused, `null` where only its boot could tell (ssh's 255); `away`, when it first did not answer — for msa2, `own: true`, when the run saw it going down; `unit`, what its own reboot unit's lines said as last read on its old boot, with `seen`, what part 3 took them for, and `worked_s`, how long after the send it last found the unit at work — `null` until then («A box's own way down»); `back`, when it answered from its new boot, and `took_s` from the send; `after`, what it said last — `boot_id`, `booted`, `pool`; `ok`, and `reason` where it is not |
| `parked` | while the run waits to be carried on after msa2's reboot, what `carry-on.json` says: `run`, `box`, `boot_id` — the boot it sent from — `since`, the send, and `until`, the send and the reboots' 20 minutes; `null` otherwise |
| `carried` | once a start carried the run on: `at`, `boot_id` — the boot it was carried on in — `since` and `until` as they were parked; `null` otherwise |
| `green` | the estate turning green: `began`, `ended`, `took_s`; `asks`; `verdict` — `green`, `red`, `unread` — of the last ask, with `reds`, the red rows by key, and `why`, where Gatus was not read; `excused`, the rows not waited on; `bound_s`; `ok`, and `reason` where it is not. `null` until the station has begun |
| `open` | `main`'s opening, once its station has begun: `began`, `ended`, `took_s`; `staged`, whether an update was; `boxes`, each box as the lift's work read it — `[name, booted \| not booted \| unread, words]` — `null` with nothing staged; `repos`, each repo opened and how its `main` stands; `left`, each that was not, and why; `live`, the update marked live — `run`, `at`, `by` — or `null`; `ok`, and `reason` where it is not. `null` until the station has begun |
| `start_back` | what the unit's stop step did: `asked`, the units it started; `back`, how many are active again; `not_back`, by name — `null` where their states were not read; `took_s`; `waited_s`, for a stop still going; `snapshots_waited_s`, for the snapshot jobs, and `snapshots_running`, those still running at the bound — `null` where unread; `boxes_waited_s`, for the boxes it sent a reboot, and `boxes_away`, those not back; `said`, systemctl's words; `how` the unit ended; `reason`, where it started nothing. `null` until the stop step has run |
| `detail` | the run's sentence, which the band says under the walk: what it carried, how the stop went, and what its stop step started again |

| `outcome` | What happened | The unit |
|---|---|---|
| `live` | it walked every station and `main` is open: with an update staged every box booted it and the update is marked live in the press's entry; with nothing staged — a run by hand — `main` stood open and nothing is marked live (Daniel, 2026-11-25, D4 of #59) | ends clean |
| `not live` | a box or the backup box was not ready, or the staged update's record named no system for a box, or a station went bad before a box's reboot went out — a box not rebooted, or its send refused, among them — `why` says which | ends clean |
| `held` | a box did not come back as it was to once its reboot went out, the estate did not turn green by its bound, or `main` did not open — the hold stands where the press stands («Where a run of part 3 holds») | fails |
| `running`, `parked` set | msa2's own reboot ended its process, and it waits to be carried on after msa2's boot | ended clean, by the shutdown's stop |
| `stopped` | it was told to stop, or its unit's time ran out | fails |
| `crashed` | it met something it has no name for | fails |
| `died` | it ended without a word — written by its unit's stop step, with how the unit ended, or, where none ran, by the next start | fails |

**Part 3 has no Gatus row**, as part 2 has none (Daniel, 2026-08-18; ADR-0102 left it so for
both). What says how a run ended is its journal, its record and the wall: the band draws any
ending but `live` red for three minutes, and `live` green, and a unit that failed, its stop
step included, pages through `hosts_msa2`, and
keeps it red until a hand clears it, once it has read the record — `systemctl reset-failed
manamesh-press-live` — or the next run ends clean; a lift that went through clears it too («The
lift»). A
snapshot job that failed is its own failed unit, paged the same way and cleared by its next
good run or `systemctl reset-failed kopia-backup-<job>`.

### What part 3's start is refused for

A refusal writes no record, starts no run and ends the unit clean; its stop step then finds
nothing of its own to start. The check is one function, `live_check` in [`feed.py`](feed.py),
and a start by hand is held to it alone:

| The start says | When |
|---|---|
| `part 1 is running`, `part 2 is running` | a part holds the press's one lock |
| *(none: the start carries the run on)* | a run of part 3 waits to be carried on after msa2's reboot — every other part's start says `part 3 is running` then (`feed.py`, A RUN THAT CARRIES ON) |
| `the press is held at <box> — <why>; lifted by hand on msa2: manamesh-press lift` | a hold stands |
| `main is closed by the press and no update is staged — …` | a run of part 2 ended after its merge, and a hand looks first |

- **After a hold's lift it starts again, from its start, on the same update** (Daniel,
  2026-11-22, D3 of #52): the lift opens `main` and leaves the stage, which is all the check reads.
- **Not near the hosts' quiet hours** (Daniel, 2026-11-23, D6 of #53: *"no quiet hours. The
  quiet hours will leave globally once we build the press."* — [[quiet-hours-removed]]).
- **The wall is held to one thing more** (`live_answer`; Daniel's D4 of #53): `no update is
  staged — part 2 stages one`. Until the part was built whole it said how far it was built and
  took no tap; since #59 it starts the part on an update every box has staged. Nothing is staged
  until a hand moves the roster's `through` to `stage` for a real run of part 2, so between the
  real runs the row says that line — until the first run takes what moved during the wait (Daniel,
  D3 of [[pi-consolidation]] #17).
- **A box it would reboot with no `reboot` command in the roster** is refused before
  anything is touched, exit 2, as what the module hands over is.
- **Not for a red estate**: that run starts, waits up to 30 minutes for green and ends `not live`
  if it stays red («A run», step 2) — the check reads the press's own state alone, and so does the
  wall's row (Daniel, 2026-11-26, D6 of #62).

## From the wall

One tap on the hub's *update everything* chip opens the press's menu, on the wall and on
Daniel's two stations: a row per part, each drawn from the press's entry on the hub's feed.
Two taps on a row that would start, start that part — the first arms the row for five
seconds ([`app/hub/README.md`](../../../app/hub/README.md), «the press's menu», for the
page's side).

    journalctl -u update-control -n 20      # on msa2: every tap that reached it, and what it was told

- **A tap asks the part itself.** The page posts `/api/press/<part>/start` to the hub, whose
  nginx hands it, with its bearer, to `update-control` on msa2
  ([`../update-control.nix`](../update-control.nix)). That daemon runs `press-feed
  --answer <part>` — the check the part's own start runs — and then `systemctl start
  --no-block` on the part's unit. It is handed both by this folder's module
  ([`../press.nix`](../press.nix), `answerCommand` and `partUnits`), so a part that is
  built later is one more line there.
- **A part that would not start is not started,** and the row says the part's own reason:
  `part 1 is running`, `part 2 is running`, part 2's own refusals («What a start is refused
  for») and the roster's word on it, and part 3's — its check, then `no update is staged —
  part 2 stages one` («What part 3's start is refused for»). The daemon keeps no rule of its own, so a tap,
  the timer and a hand on msa2 are told the same thing by the same check.
- **Part 3 is started as a plain unit**, `manamesh-press-live`, once its row would start:
  part 3 takes the one update that is staged, so a tap names none, and nginx takes a run's
  name after part 2 alone. Since #59 the part is built whole and its row takes a tap on a staged
  update.
- **Part 2 is started on the update its row showed** (Daniel, 2026-11-15; ADR-0102's
  amendment of that day). Its row names the update it would stage, by the run that
  prepared it — `the update run 20261122T001500Z prepared` — and the first tap arms the row
  with that name. The second posts `/api/press/2/start/<run>`; nginx takes a run's name
  after part 2 alone, update-control asks `press-feed --answer 2 <run>` and, when that says
  it would start that very update, starts `manamesh-press-stage@<run>`. A run of part 1
  between the look and the tap cannot change what is staged: the part takes the update the
  row showed, or refuses it in its own words.
- **A check that could not be had is never a start.** The daemon answers 500 with what the
  check said, and the row shows it as a fault.
- **A row says what the entry said when it was last written**, and a merge of the roster
  writes no entry: a change of `through` reaches the wall at the next run, or at the
  reporter's write every thirty minutes. `systemctl start manamesh-press-report` on msa2
  writes it at once, as after each landing of 2026-11-21.
- **A run that begins between the answer and the start** — the timer's, say — is joined:
  `systemctl start` finds the unit starting, and the wall is told a run of that part is
  starting, which is true.

## Where a run is kept, and how to read it

    /var/lib/manamesh-press/
      runs/<run>/record.json          the run's record
      runs/<run>/systems/<box>        the system built for that box — a link into the store
      runs/<run>/needs/<box>          what that box would fetch, which msa2 holds for it —
                                      a link to one store file that lists the paths
      runs/<run>/inputs/<repo>        what that repo's flake is evaluated from, which msa2
                                      holds — a link to one store file that lists the paths
      runs/<run>/logs/moves.log       what nix said while the inputs were decided and the locks written
      runs/<run>/logs/pins.log        what the pins' program said while it walked
      runs/<run>/logs/<box>.log       what nix said while it built
      runs/<run>/logs/<box>.view.log  what nix said while the box's view was read
      runs/<run>/logs/inputs.log      what nix said while the flakes' inputs were fetched and kept
      repos/<repo>.git                msa2's bare copy of that repo
      runs-2/<run>/…                  a run of part 2 («A run of part 2, as far as it is built»)
      status.json                     where part 1 stands, in one file («Where part 1 stands»)
      status-2.json                   where part 2 stands, in the same shape
      stands.json                     where the press stands beyond what is prepared («Where the press stands»)
      feed.json                       the press's entry on the hub's feed («The entry on the hub's feed»)
      lock                            the press's one lock: held by the part that runs
      feed.lock                       held for the instant the entry is written

A run is named by its start in UTC, `20261115T064500Z`, since a day can hold several.

    cd /var/lib/manamesh-press/runs
    jq '{id, outcome, why}' "$(ls | tail -1)"/record.json              # the newest run
    jq -r '.boxes | to_entries[] | "\(.key)\t\(.value.state)\t\(.value.system)"' <run>/record.json
    jq '.repos | map_values({base, commit, read, lock, moved})' <run>/record.json
    jq '.repos | map_values(.kept_inputs | {state, paths, kept, reason})' <run>/record.json   # each flake's inputs, kept
    jq -r '.decided[] | "\(.state)\t\(.moves)\t\(.rev[0:12])\t\(.source) \(.ref // "")\t\([.named_by[].repo] | join(","))"' <run>/record.json   # each input, once
    jq -r '.pins.subjects[] | [.outcome, .kind, .repo, .name, (.from // "-"), (.to // "-"), (.reason // "")] | @tsv' <run>/record.json   # each pin, once
    jq '{moves, counts, pins: (.pins | {state, reason, seconds, asked})}' <run>/record.json   # what moves, counted
    jq '.boxes | map_values(.view | {state, would_build, would_fetch, from_msa2, from_internet, fetched_now, left})' <run>/record.json
    jq -r '.walk[] | "\(.id)\t\(.st)\t\(.took_s // "-") s\t\(.failed // .did // "")"' <run>/record.json   # its stations
    jq '.build_lock' <run>/record.json                                  # whether it waited for msa2's build lock, how long, for whom

Every kept run in one table — how it ended, how many inputs moved, how long it took and
each station's seconds — and what each run cost msa2 in systemd's own count, CPU, memory
at its peak, bytes received and written:

    for r in */record.json; do jq -r '[.id, .outcome, (.moves // "-" | tostring), ((.ended // .started | fromdateiso8601) - (.started | fromdateiso8601) | tostring) + " s", ([.walk[]? | select(.took_s != null) | "\(.id)=\(.took_s)"] | join(" "))] | @tsv' "$r"; done
    TZ=UTC journalctl -u manamesh-press-prepare -o short-iso --no-pager | grep Consumed

`jq` is on msa2 for these since 2026-11-15; before that day it was not, and the lines
above could only be run from a station.

A record whose `outcome` is `prepared` is a **prepared update**: one commit per repo, one
system path per box and each box's view, which is what the later parts take.

- `base` is the tip of `main` as the run read it, and `commit` is what it built: the run's
  own commit on top of `base`, which moves the repo's lock and its pins — or nothing, where
  nothing moved — kept on msa2 and pushed nowhere («What moves: the locks» and «What moves:
  the pins», below). `changed` is every file that commit changes.
- **A commit and its system paths hold for that `base` alone.** A repo's `main` moves many
  times a day, and part 2 then puts the same moves onto the new tip, which gives another
  commit and other paths. A prepared update is therefore known by its run and by what it
  moves, never by a commit (Daniel, 2026-11-14).
- `inputs` is what the commit's `flake.lock` holds each of the repo's own inputs at: the
  revision, the branch the flake asks for, where it comes from. `moved` is what the commit
  changed of that, and the record's `decided` is the same from the other side: each input
  once, with every repo that names it.
- `pins` is what the pins' walk found: every subject once — a recipe, a group of image
  lines, a source pin, GitLab, the sidecar, nixci's runner — as `moved`, `current` or
  `held` with its reason. `moves` counts what moves, inputs and pins together, and `counts`
  says the two apart and how many pins are held.
- The same commit gives the same system path on msa2 and on the box, so a box's own
  system can be held against the record: `readlink -f /run/current-system` on a box that
  runs its repo's `main`.

How a run ends is the record's `outcome`:

| `outcome` | What happened | The unit |
|---|---|---|
| `prepared` | every repo read, every system built, every view read with msa2 holding all a box would fetch, and each list kept | ends clean |
| `not prepared` | a repo was not read, an input or the pins were not decided, a lock was not read or written, a commit was not made, a system did not build, or a view is `short`, `unkept` or `unread`; `why` names each. Or the run never had msa2's build lock, and then nothing was read or built | ends clean |
| `crashed` | the program met something it has no name for; `why` holds it | fails |
| `stopped` | it was told to stop — `systemctl stop`, or the unit's six hours ran out | fails |
| `died` | it ended without a word: killed, or msa2 went down under it. The **next** start writes this, when it finds the record still `running` | — |
| `running` | it is running now — or it died and no run has started since | — |

A stop ends a run `stopped` wherever it lands. The stop's handler raises in whatever the
run is doing, which cuts a sleep or a child's wait short. Python drops an exception raised
while it runs a finalizer — Popen's, after every git and nix call, lost one on 2026-11-21
([[press-stop-lost-in-finalizer]]) — and the program then says the stop again a tenth of a
second later, outside it; the journal says `the stop (SIGTERM) landed in a finalizer, where
Python drops it — it is said again in 0.1 s`. And a stop is no `Exception`, so nothing that
handles a fault and goes on takes it for one. Part 2 hears stops the same way
([`prepare.py`](prepare.py), *A STOP REACHES THE RUN WHEREVER IT LANDS*).

A start while a part is running is refused by name, writes nothing and ends clean. Its
words are the ones the entry on the hub's feed shows beforehand: `part 1 is running`.

## Where part 1 stands

`/var/lib/manamesh-press/status.json` says it in one file, so that a reader does not list
the runs. A run writes it when it starts, at every station and when it ends:

    jq . /var/lib/manamesh-press/status.json

| Field | What it is |
|---|---|
| `newest` | the run that started last: its `id`, `started`, `ended`, `outcome` and `why` |
| `finished` | the newest run that has ended, however it ended: what is still true while a run is in flight |
| `prepared` | the newest run that is prepared: the update a later part would take |
| `process` | while `newest` is `running`, the name of its process: the boot it runs in, its pid and the tick the kernel started it at; `null` once the run has ended |
| `walk` | the walk of `newest`, under that run's own name: `run`, the station it stands at (`point`) and its stations (`acts`); `null` for a run whose record has none («The walk») |
| `written` | when the file was written |

A run that was killed, or whose box went down under it, leaves `newest` as `running`, as it
leaves its record, until the next start writes `died`. The file cannot say that its writer
is gone, so a reader asks whether `process` is still that process: the same boot, the same
pid, started at the same tick, which is a name no later process can take. The program
answers it, `alive()` in [`prepare.py`](prepare.py), and a reader uses that answer.

A record that cannot be read is in the file as `unread`, with the reason, and counts as the
newest run and as one that ended: a run nobody could look at is never passed over for the
one before it.

## The entry on the hub's feed

`/var/lib/manamesh-press/feed.json` is what the hub is told of the press: msa2's hoststats
relays it whole as `press` on the hub's feed, the wall draws it, and nothing that reads it
judges it — what a row of the menu, the band and the chip say is written here, by the
press ([`feed.py`](feed.py); ADR-0102's amendments of 2026-11-15 on what the wall shows).

    curl -s https://hub.manamesh.org/api/host | jq .press      # from a station: what the hub has
    jq . /var/lib/manamesh-press/feed.json                     # on msa2: what the press wrote
    press-feed --state /var/lib/manamesh-press --answer 1      # on msa2: would part 1 start now?
    press-feed --state /var/lib/manamesh-press --write         # on msa2: write the entry anew

| In the entry | What it holds |
|---|---|
| `stands` | where the press stands between the parts. `prepared` is the newest prepared update: its run, when it was made, `moves`, how many subjects it moves — inputs and pins together, each counted once however many repos name it — and `held`, how many pins a rule held where they stand; each `null` for a run from before runs counted it — and `by_hand`, the reason a hand held that whole update back with, `null` when no hand did («What a hand holds back»). `staged`, `live`, `main` and `hold` are what `stands.json` says («Where the press stands») |
| `run` | the part in flight, or the last that ended: which part, its run, its start, its end, how it ended and why — and its walk: `acts`, its stations; `point`, the one it stands at; `update`, when each of the three products of the update it carries was made («The walk»). `ok` is whether it ended with its part's product — `prepared`, `staged`, `live` — and `null` while it runs, so no reader has to know the words a part can end with. `headline` and `detail` are the part's own few words and its sentence on where the run stands, where it gives them. A run whose status still says `running` while it does not hold the press's lock is told as `died`, at once, the stations it left running as bad, and what it last said of itself is dropped |
| `parts` | one answer per part, in order: `live`, whether it would start now; `why`, the reason when it would not; `does`, what the part does; `acts_on`, what a start would act on; `last`, when it last ran and how that ended |
| `unread` | `null`, or why something the entry is made from could not be read — a part's status, or where the press stands. What could not be read is then empty because nothing was read, never because nothing is prepared, and a `main` that could not be read is `null`, never `open` |
| `written` | when the entry was written |

- **Each part's answer is the check its start runs.** Part 1 starts whenever no part is
  running (Daniel, 2026-11-15), so its answer is the press's lock, `lock` in the state
  folder: the kernel's, held by a run for as long as its process lives and gone with it
  however it ends. A run that died therefore holds nothing, and the lock, not a record,
  says whether a part is running — and which: the holder's own line in that file names
  its part, so a start that is turned away is told `part 2 is running` while part 2 runs.
  Part 2's answer is its own check («What a start is refused for») and, after it, the
  roster's `through` («How far a run walks»): a live answer names the update a start would
  take, `update`, by its run, and `acts_on` says it in words. Part 3's answer is its own
  check and, after it, an update every box has staged and the part built whole («What part
  3's start is refused for»).
- **Asking keeps nothing.** `press-feed --answer` and every writer of the entry ask the
  lock with a shared hold of an instant, and a start tries for a second before it says a
  part is running, so a question asked in the instant of a start never turns it away.
- **It is made from files the parts write,** so a part that is built later is one more
  writer: a status per part — `status.json`, part 1's; `status-2.json`, which a run of
  part 2 writes since 2026-11-17; and `status-3.json` once part 3 exists —
  each in part 1's shape, a file that is not there being a part that has never run — and
  `stands.json`. Of the runs the statuses name, the entry's `run` is the one in flight,
  or with none in flight the one that ended last.
- **Three writers, and every write is made from what is true then.** A run writes the
  entry when it starts, at every station and when it ends. The row's reporter writes it at
  every pass:
  after every ending of the run's unit, however it ended, and every thirty minutes. Each
  takes `feed.lock` first and reads the status and the press's lock only then, so a run
  that starts between another writer's read and its write is never painted over.
- **A run that was killed writes no ending.** Its entry says `part 1 is running` until the
  reporter's pass, which the unit starts as it ends: seconds. After a power cut the unit
  ends nothing, and the entry is put right at the reporter's first pass once msa2 is back,
  at most thirty minutes later. A start is not held up meanwhile: it asks the lock.
- **An entry that could not be written** is said in the journal by the run that could not
  write it, which goes on, and turns part 1's row red at the reporter's next pass («The
  row»). hoststats says an entry it could not read, and one older than 45 minutes, in the
  feed's `degraded`, and relays `press` as `null` for the first.
- **What a prepared update moves is in it as two counts alone,** `stands.prepared.moves`
  and `stands.prepared.held` (Daniel, 2026-11-16: one count of inputs and pins together,
  the holds beside it). Which ones, from where to where, and why a pin is held, is the
  run's record. The wall's chip says the first — `12 moves`, `nothing to move` — and the
  menu's line under its title both: `the update prepared today 07:45 · 12 moves, 2 held`
  (`app/hub/README.md`, «update everything»).
- **An update a hand holds whole says so, with the hand's reason,** as
  `stands.prepared.by_hand`: its `moves` is 0 because a hand said so, and the wall reads
  `held by hand` on the chip and `· moves nothing, held by hand` in the menu's line, where
  `nothing to move` would say that nothing waits. A run's status carries the word from its
  record's `holds.update`, and the entry takes it from there.
- **What the wall draws of it** is in the hub's front door (`app/hub/README.md`): the chip
  says where the press stands («update everything»), the menu shows each part's answer
  («the press's menu»), and the band draws a run's walk («the press band») — a part 2 or 3
  at once, part 1 once it has run a minute or when it did not end prepared, and the run a
  hold carries for as long as the hold stands.

## The walk

A run walks a row of stations, and the wall's band draws that row without a list of its
own ([ADR-0081](../../../docs/adr/0081-estate-job-contract.md)'s amendments of 2026-10-31
and 2026-11-15). [`walk.py`](walk.py) is the one home of the stations of all three parts —
their order, the span each stands in, and the words the wall says of each — and of the few
functions that move a walk. The boxes are handed to it in the roster's order; it spells
none.

    curl -s https://hub.manamesh.org/api/host | jq -c '.press.run | {part, outcome, point}, (.acts[] | [.id, .st, .took_s // .doing // ""])'
    jq '.walk' /var/lib/manamesh-press/status.json     # on msa2: the newest run's walk

| Part | Its stations | Whose list |
|---|---|---|
| 1 | `repos` · `moves` · a station per box, `build-<box>` · `views` | part 1 walks it at every run |
| 2 | `take` · `gates` · `merge` · a station per box, `stage-<box>`, side by side | `take` and `gates` are walked by a run of part 2 since 2026-11-17, and the run ends there with the others still waiting. Those are provisional: the stations the design's stills drew, until [[press-stage]] builds the part |
| 3 | `stop` · `backup` · a station per box, `reboot-<box>`, with `green` after the press's own box · `open` | `stop` is walked by a run of part 3 since 2026-11-23, and the run ends there with the others still waiting ([[press-stops-the-services]]); the rest is the design's stills, the part's own to change as each station is built |

- **A station is an act of the estate's job contract** and what the band needs beside:
  its state (`wait`, `on`, `done`, `bad`, `skip`), the second it began as a number
  (`since`), how long it took (`took_s`), a count where it counts something (`k` of `n`),
  its usual length where one is known (`typical_s`), whether it is a box, what it is doing
  while it runs, what it did, and why it is bad. `walk.py`'s header has every key.
- **What a station takes away is the station's own word:** `down` where it keeps the
  services off while it runs, `blind` where it takes the hub with it, and `will`, in
  words, for a station still ahead. Nothing of part 1 takes anything away. Part 3's list
  keeps the services off from `stop` until the press's own box is back and `green` is
  done, and marks that box's reboot `blind` — the feed is relayed from it.
- **A usual length is a median:** of what the station took in the kept runs that ended
  prepared, where at least three of them have it. Fewer, and the station has none — the
  wall then says nothing of when, which is true.
- **A run that goes on past a fault leaves the station bad and walks the next:** a repo
  that was not read (`repos`, with which ones), an input or the pins that were not
  decided, a lock that was not written or a commit that was not made (`moves`, with which
  ones), a box that will not build, a view that is not whole (`views`, with how many), a
  flake's inputs that could not be kept (`views`, with whose).
- **`take` is one station for all part 2 does on msa2.** It says what it is doing as it
  goes — reading the repos, putting the update onto today's `main`, building each box by
  name — counts the systems built, and says what it did when it is done: `6 built`. The
  band's one line under a station is what it did and how long it took, about 27
  characters in all (`app/hub/site/app.js`, `pressFact`), so a station says little there,
  and when it is bad the kind or the count first and the names after: `a clash in
  wallbee`, `not made again: manamesh`, `1 of 4 repos unread: nixci`, `1 of 6 will not
  build: nas`.
- **`gates` is one station for the four repos' merge requests.** It says what it is doing
  — reading each `main` again, pushing, `waiting for manamesh, nixci` — counts the gates
  that are green, and says `4 green` when it is done. When it is bad: `red: manamesh`,
  `not pushed: wallbee`, `closed by a hand: nixci`, `nothing ran: forgebee`, `no verdict:
  manamesh`, `main unread`, `main kept moving`. A `main` that moves sends the run back:
  `gates` waits again as it did before the run reached it (`walk.wait`), and `take` begins
  anew.
- **How a run of part 2 ended is in its sentence,** `detail`, which the band says under
  the walk: while it runs, which update it carries; once it has ended, that and `gated: 4
  gates green`, with `made again on today's main in manamesh` and `main having moved under
  the run once` where they are true; or `taken, not gated:` or `not taken:` with every
  reason; or that it was stopped or crashed. The band shows a part's sentence in place of
  a run's reasons (`app.js`, `words`), so a run that gives a sentence has to put its
  reasons into it.
- **`moves` says what it is doing as it goes** — deciding the inputs, writing the locks,
  deciding the pins, writing the commits — and what it did when it is done: `12 moves, 2
  held`. A box whose repo was not read, or has no commit
  of the run's, is `skip`. A run that
  is stopped or crashes leaves the station it stood at bad, and so does a run that died —
  told to the wall at once, and written into its record by the next start.
- **One run's stations are never drawn under another's.** A status carries its walk under
  the run's own name, and the entry takes it only when that name is the run's.
- **A station the list does not have is an error in the program,** never a move that
  changes nothing: [`test_walk.py`](test_walk.py) and the program's own suite fire it.
- **What the wall cannot be told while a write fails** is said once in the run's journal,
  and again only when the reason is another; the run goes on.

## What a later part writes for the wall

Parts 2 and 3 land as writers: the wall draws all three parts already, from entries
`feed.py` composes out of files in the state folder, and the hub's own check draws its
scenes through `walk.py` and `feed.py` ([[press-stage]], [[press-backup-and-reboot]]). A run
of part 2 writes the first five rows of this table since 2026-11-17 — its status,
its walk, a sentence, the update it carries, and its outcome — and since 2026-11-18, on a
roster that lets it merge, the two rows on `stands.json`: `main`, and a hold with the run
that stopped. Since 2026-11-21, on a roster that lets it walk to its last station, it
writes all of them as the part whole: each box's own station, a headline that counts them
(`3 of 6 staged`), `staged` as its product's word and in `stands.json`, and a hold that
names the box. A run of part 3 writes the first five rows since 2026-11-23 — its status,
its walk, a sentence, the update it carries (none, for a run by hand with nothing staged)
and its outcome — and its unit's stop step writes the sentence again once it has started
the services. What each part leaves there, and what the wall does with it:

| The part writes | Where | What the wall does with it |
|---|---|---|
| its status, in part 1's shape | `status-2.json`, `status-3.json` — `feed.status_path` | the entry's `run` is the run in flight, or the one that ended last |
| its walk, under its run's own name, moved by `walk.py` | `walk` in that status: `run`, `point`, `acts` | the band's stations. Its list in `walk.py` is provisional and the part's own to change: the page keeps no copy |
| a headline and a sentence, where it has them | `headline` and `detail` in that `walk` | the band's head and the chip say the headline in place of a station's name (`3 of 6 staged`); the sentence stands under the walk |
| the update its run carries | `update` in the status's `newest`: when it was `prepared`, `staged`, `live` | the band's three teeth and their times |
| its product's word as the run's `outcome` when it ends well | `feed.PRODUCT`: `staged`, `live` | `run.ok`. Any other word is a run that did not make its product: the band draws it red |
| where the press stands | `stands.json`: `staged`, `live`, `main`, `hold` | the chip, and `tools/estate-sync.sh` for a closed `main` |
| a hold, with the run that stopped | `hold` in `stands.json`: `box`, `at`, `why`, `lift`, and `run` in the entry's own shape — `feed.run_of(part, status)` | the chip turns red and names the box; the band draws that run's walk until the hold is gone. The reporter pages it once, in those words («A hold's page») |
| what a station takes away | `down`, `blind` and `will` on the station, in `walk.py` | while a `down` station runs, the wall explains the estate's reds as the press's own; at a `blind` one it keeps a calm line while the hub is gone, bounded at ten minutes |
| the entry itself, at every ending of its unit | `feed.write`, as part 1's unit and its reporter do («The entry on the hub's feed»). A part's unit is in `partUnits` and takes `reporterPoke` as its ExecStopPost, or msa2's build fails ([`../press.nix`](../press.nix)) | a part that died is told as ended. Until it is, the wall goes on explaining reds for a station that is no longer running, and a hold it left is not paged |

## Where the press stands

`/var/lib/manamesh-press/stands.json` holds what lies beyond "an update is prepared",
which parts 2 and 3 will write: what is staged, when the estate last went live on an
update, whether `main` is open or closed, and a hold with the run that stopped. The entry
relays it as `stands`; a key that is missing is the quiet answer, and a file that is not
there is all four quiet.

    jq . /var/lib/manamesh-press/stands.json

Four things write it, each under the press's one lock and through one function
(`write_stands` in [`feed.py`](feed.py)): **part 3**, which leaves a `hold` — and `main` as it
stands — where a box did not come back as it was to or the estate did not turn green («Where a
run of part 3 holds»); **part 2's merge**, which sets `main` to `closed`
before its first merge and leaves a `hold` when it stops after it; **part 2's last
station**, which names the `staged` update once every box has staged it — its `run`, the
run that prepared it; `at`; and `by`, the run of part 2 that staged it — and leaves a
`hold` with the boxes named when one does not; and **the lift**, which sets `main` to
`open`, takes a hold away and, with an update staged, takes `staged` away and names the
update `live` once every box has booted it («The merge, and how `main` is closed», «Every
box's stage», «The lift»). A write changes the keys it names and leaves the others, and a
file that could not be read is never written over. Beside the entry and part 2's check,
the reporter reads it at every pass and pages a hold it finds («A hold's page»). On msa2
part 2's first real run wrote it on 2026-11-21 and the lift took that update live
(«Proven on msa2 (2026-11-21): part 2's first real run»); a run there walks the part whole
since the first run («How far a run walks»).

**When the estate last went live** was seeded once by msa2's module with the old press's
last run, which ended green on 2026-11-09 at 00:27:50 UTC ([`../press.nix`](../press.nix),
`standsSeed`) — tmpfiles copies the seed only where no file is, so a later part's write is
never touched — with `run` `null`, since no update of the rebuilt press had gone live. The
first one went live on 2026-11-21, and `live` names the newest since
(`jq .live /var/lib/manamesh-press/stands.json`). Part 2 does not take the update `live`
names again («What a start is refused for»).

## The schedule

**Part 1 has none: since 2026-11-30 it runs only when a hand starts it** — two taps on the
first row of the wall's menu, or `systemctl start manamesh-press-prepare` on msa2. Daniel:
*"Part 1 will NOT run automatically at all for now. If i dont go through with the update its
just wasted download and disk."* (ADR-0102's amendment of that day). It ran daily at 06:45
UTC from 2026-11-15 while the press was built («Proven on msa2 (2026-11-23): the first
week»). The press starting itself, part 1 and the parts after it, waits for boot counting,
with his inputs for it: [[press-starts-itself]], in [[press-refinements]].

The schedule is still one line, `schedule.prepare` in [`roster.nix`](roster.nix), `null`
today. A calendar there gives part 1 its timer again and the row its lateness («The row»),
and nothing else is edited: the cadence is meant to be easily changed (Daniel,
2026-11-15). **To set one, change that line in a merge request.** What follows holds for a
line that names a calendar.

    systemd-analyze calendar --iterations=3 'Fri *-*-* 09:30:00 UTC'   # what a line means, before merging it
    systemctl list-timers manamesh-press-prepare.timer                  # on msa2: when it runs next — no timer while the line is null

- **The line is in systemd's calendar words and ends in UTC**
  (`man systemd.time`, «Calendar Events»; examples beside the line). The build refuses a
  line without it: systemd reads a calendar with no zone in the box's own, Europe/Berlin
  on msa2, which is an hour from what the row's reporter would take it for. A line
  systemd cannot parse fails the build too.
- **A time that passed while msa2 was off is caught up** when the box is back.
- **A changed line runs at once only when the new schedule had a time since the last
  run.** From weekly to daily on a Wednesday it runs at once; from daily to weekly it
  waits for its day.
- **A start while a run is in flight starts nothing.** The run in flight was that time's
  run, and the row counts it so.
- **Why it was 06:45 UTC:** after the hosts' quiet hours (03:00–06:00) and the backups
  (03:05–03:55), before the day, and inside Gatus's nightly mute (03:00–07:00), which
  delays a page and not the row («The row»).

Kestra was weighed as the trigger, on Daniel's question, and not taken: a flow's cron
changes by the same merge as this line, its alarm would have been a second number kept
beside it by hand, and the press's clock would have sat in a pod the press itself updates
(ADR-0102's amendment of 2026-11-15).

## The row

`services_press-prepare` on Gatus says whether part 1 left a prepared update. msa2's
`manamesh-press-report` reads [`status.json`](#where-part-1-stands) and pushes after
every run and every thirty minutes ([`report.py`](report.py)).

    curl -s https://status.manamesh.org/api/v1/endpoints/services_press-prepare/statuses | jq '.results[-1]'
    journalctl -u manamesh-press-report -n 5      # on msa2: what it pushed, and why
    systemctl start manamesh-press-report         # on msa2: push now

It is red for one of six things, and its error says which:

| The error begins | What happened | What turns it green |
|---|---|---|
| `run <id> not prepared:`, `crashed:`, `stopped:`, `died:` or `unread:` | the newest run that ended did not end prepared; its own `why` follows | the next run that ends prepared |
| `run <id> ended without a word` | the status says `running` and that run's process is gone: it was killed, or msa2 went down under it | the next run, which records the dead one as `died` |
| `no run started at its time` | only where the roster names a schedule — none since 2026-11-30: the schedule's first time after the newest run ended has passed by more than an hour, and no run has started since | a run: the timer's next, or one by hand |
| `the press's status …` or `the schedule … was not read` | the reporter could not read the file or the schedule; it never pushes that as fine | whatever the words name |
| `the press's entry on the hub's feed was not written` | the reporter could not write `feed.json`, so the wall's menu shows an older picture; the error it met follows, and stands beside any of the faults above | the next pass that writes it |
| `the hold at <where> was not paged`, `where the press stands was not read … so a hold would page nobody`, `which hold was paged last was not read`, `the hold's page met something` | a hold of the press may have paged nobody («A hold's page»): ntfy did not take the page, or the reporter could not see whether a hold stands. These stand beside any fault of part 1's: the row is the reporter's, and says how its page went, not how a part ended | the pass that sends the page, or sees where the press stands again; a hold lifted first |

- **Nothing on the estate is broken by a red here.** No box takes part 1's work until a
  later part is started, and that part takes the newest run that is prepared. The row
  pages by mail and ntfy at its first red, as `services_nixcache-build` does.
- **A red stays until a run ends prepared.** With no timer, a run that did not end
  prepared keeps the row red until a hand starts one that does — days, if nobody presses.
- **While a run is in flight the row keeps what the last ended run left,** and no run is
  overdue.
- **The lateness is not a number.** The reporter asks systemd for the schedule's first
  time after the newest run, with the line the timer runs on, so a change of the cadence
  moves both. "After the newest run" is after its end: a run that was in flight when the
  time came was that time's run. The grace is an hour. With the line null there is no
  lateness, and systemd is asked nothing: only a hand starts part 1, and a hand that starts
  none is no fault ([`report.py`](report.py), A SCHEDULE THAT IS NULL).
- **A page inside Gatus's nightly mute comes after 07:00 UTC.** Gatus records a push inside
  its mute (03:00–07:00) and pages nothing until the mute ends, so a run in those hours that
  is not prepared is red on the row at once and pages at the reporter's first push after
  07:00 — about 07:07 UTC. The backups' verdict is pushed at 07:10 UTC for the same reason
  (ADR-0033).
- **A reporter that is gone is the row's heartbeat:** two hours without a push turn it
  red by Gatus itself.

## A hold's page

When the press holds — a run of part 2 stopped past its merge with something in the way, or
part 3 at a box that did not come back as it was to or at `green`, and a hand must look («Where
a run of part 3 holds») — the reporter pages it on ntfy, once,
by name and with what lifts it (Daniel, 2026-11-22; [[press-hold-page]]; ADR-0102's
amendment of that day). The address is the roster's `pages`,
`https://ntfy.manamesh.org/manamesh-update`, one of the phone's two topics, which
`checks.ntfy-door` holds to a door that takes a page.

    title    press held at nas
    message  the press is held at nas — <why, as the hold has it>
             lift on msa2: manamesh-press lift
             part 2, run 20261122T070100Z, since 07:02 UTC

    curl -s 'https://ntfy.manamesh.org/manamesh-update/json?poll=1&since=12h' | jq -c '{time, title, priority, message}'
    cat /var/lib/manamesh-press/hold-page.json      # on msa2: which hold was paged, and when
    journalctl -u manamesh-press-report -g hold     # on msa2: what each pass did with it

- **The reporter sends it, not the part** (Daniel's D1, A). Every part's unit starts the
  reporter when it ends, however it ended — msa2's build refuses a unit in `partUnits`
  without `reporterPoke` as its ExecStopPost ([`../press.nix`](../press.nix)) — and its
  timer comes round at :07 and :37. So the page goes seconds after the hold is written, a
  hold a run left as it was stopped or crashed pages too, and part 3 pages its holds by
  being a part.
- **Once per hold** (D2). Which hold was paged is kept in `hold-page.json` — the hold's
  time, its run and where — so the passes after it, and a boot, page nothing more, and the
  next hold pages again. Nothing says a second time that a hold still stands: the wall's
  chip and `hosts_msa2` stay red while it does.
- **In Daniel's words, at priority 4, whatever the hour** (D3). The message's first line is
  the sentence a refused start says (`HELD` in [`feed.py`](feed.py)). Priority 4 is Gatus's
  own for its alerts, and the phone's Do Not Disturb decides what it does at night; Gatus's
  nightly mute does not hold it back.
- **A page counts once ntfy answers with the message it took**, whose id the journal
  says. An answer of any other shape — a page a redirect turned into a read — is no page.
- **A page that did not go reds the reporter's row** (D4), by name, beside whatever part
  1's run left: ntfy refused it or was not reached, or `stands.json` could not be read, so
  a hold would not be seen («The row»). The next pass sends it. A memory that cannot be
  read pages the hold again and says so — twice is better than never — and a hold lifted
  before its page went pages nobody.
- **So a hold pages twice**: once as a failed unit on msa2, from Gatus by mail and ntfy, and
  once by name from the press. The first is the backstop, and it arrives by mail when ntfy
  is what is down.
- **A hand's hold is not a hold here.** The roster's `holds` are decisions, not faults, and
  page nobody («What a hand holds back»).

## What moves: the locks

The first thing an update moves is each repo's `flake.lock`: which revision of NixOS and
of every other input a box builds from. The old press ran `nix flake update` in each repo
by itself, at its own moment, and nothing held the repos to one revision. A run of part 1
decides **every input once** and writes that revision into every lock that names it (Daniel,
2026-11-14: one revision per input, per release line).

    cd /var/lib/manamesh-press/runs
    jq -r '.decided[] | "\(.state)\t\(.moves)\t\(.rev[0:12])\t\(.source) \(.ref // "")\t\([.named_by[].repo] | join(","))"' <run>/record.json
    jq '.repos | map_values({lock, commit, moved})' <run>/record.json
    git --git-dir ../repos/wallbee.git show --stat refs/prepared/<run>     # the commit itself: its message, and flake.lock alone
    less <run>/logs/moves.log                                              # every question asked of nix, and its answer

- **Once per source and branch asked for.** The run gathers every input the four locks name
  and decides each at the tip of the branch the flakes ask for, read at one moment (`nix
  flake prefetch --refresh`). Repos that ask for the same branch get one revision. Repos
  that ask for different branches of one source — `nixos-26.05` and `nixos-26.11`, while
  26.11 moves repo by repo — sit on two release lines and get a revision each. Two inputs
  of one repo on one branch are one input too: manamesh's `nixpkgs` and `nixpkgs-images`,
  the images' own package set, read `nixpkgs/nixpkgs-images (nixos-26.11)` in a record —
  apart only between the hosts' move onto a new release and the one change by hand that
  takes the images after them ([[images-own-pin]], [[images-follow-release]]).
- **An input read from two places is one input** (`copies` in [`roster.nix`](roster.nix)):
  estate-lib lives on the forge, and msa2's GitLab keeps a read-only copy for the repos
  that live there. It is decided at its home, and a copy must hold that commit **with the
  same content** before a lock that reads the copy is written. A copy trails its home for
  the moments after a change lands there: it is asked again every twenty seconds for ten
  minutes.
- **An input its flake pins to one commit is not moved,** and not asked: its `state` is
  `pinned`. An input that only follows another's moves when that one does.
- **Each repo's lock is written by Nix** (`nix flake lock --override-input …`), in a folder
  that holds the repo's `flake.nix` and `flake.lock` and nothing else — a lock is made from
  those two alone, so no checkout of the repo exists. The run then reads the file back:
  every input at the commit that was decided, each still asking for the branch it asked
  for. A lock that holds anything else is not committed.
- **The commit** sits on top of the `main` the run read and changes `flake.lock` and the
  files the pins' walk rewrote («What moves: the pins»), or nothing where nothing moved —
  an empty commit, so that every press takes one way through its later parts (Daniel,
  2026-11-14). Its message names what it moves in that repo, from where to where, and
  carries the stage marker, `Manamesh-Press: stage-only`, as a line of its own: what makes
  a box stage a landing and not switch to it. The run's ref, `refs/prepared/<run>`, keeps
  it; no token of the press can push it.
- **The same `main` and the same moves are the same commit.** Nothing of the run or the
  hour is in a commit: its author is the roster's `committer` and its date is the date of
  the commit it sits on. So a morning with nothing new makes the commits of the morning
  before — and, since nixci, forgebee and wallbee stamp their commit into their system,
  the same six systems, already built.
- **One input that cannot be decided leaves the whole update undecided** (Daniel,
  2026-11-16): the run ends `not prepared`, the input named in Nix's own words, and no lock
  is written and nothing is built — not for the repos that never name that input either.
  An update with one input left behind is not prepared. The same goes for a copy that does
  not hold the commit after its ten minutes, a copy whose content is another, and a source
  of a kind this program cannot write an address for.
- **A repo whose own lock cannot be read or written gets no commit,** and its boxes are
  passed over by name; the other repos and their boxes are still done. The run is `not
  prepared` all the same.
- **A repo's commit is the record's word, not the ref's.** A repo that got no commit of the
  run's — `commit` is `null` in the record — still has the run's ref, on the `main` the run
  read.
- **`moves` counts subjects, not files:** nixpkgs moving in four repos is one move, and
  so is the sidecar in two. It counts inputs and pins together and is in the record, the
  status and the press's entry («The entry on the hub's feed»); the record's `counts` says
  the two apart.

What a run decides is what it finds at its hour: tomorrow's run decides again, and a
prepared update keeps its own revisions for as long as it is kept. Putting a kept update's
moves onto a `main` that has moved since is part 2's ([[press-takes-prepared]]).

## What moves: the pins

The second thing an update moves is its **pins**: versions typed into a file of a repo and
not held by its lock. An image recipe's tag, digest and hash. An image line in a CI file,
the runner's config or a Kestra flow. A build's upstream source at a commit. GitLab's own
version, which moves along its upgrade path. The NetBird sidecar, which follows the host's
agent. nixci's runner. The rules that decide them are the old press's, in a file of their own
since 2026-11-28 with their checks, every rule as it was ([`rules.py`](rules.py), which
[`update-guide.md`](../../../update-guide.md) says in words; [[press-rules-own-file]]) but one:
since 2026-12-01 a tag shape's version is its whole run of numbers, a fixed major in it, so a
pin held to a major by its shape is named by its whole version and a newer major is warned
([[press-shape-literal-runs]]).
`press-pins` ([`pins.py`](pins.py)) runs those rules as they are, over trees it is handed,
and says what they found. A run of part 1 starts it once, after the locks are written
(since 2026-11-16, [[press-download-and-build]]); a hand may walk it too.

    cd /var/lib/manamesh-press/runs
    jq -r '.pins.subjects[] | [.outcome, .kind, .repo, .name, (.from // "-"), (.to // "-"), (.reason // "")] | @tsv' <run>/record.json
    jq '.repos | map_values({commit, changed, pins})' <run>/record.json
    jq -r '.pins.images[] | [.how, .name, .tag, (.run // "-"), (.why // "")] | @tsv' <run>/record.json   # each image's hash: known, or fetched
    jq '.pins.memory, [.pins.downloads[].what]' <run>/record.json                # what was remembered, and what was downloaded
    git --git-dir ../repos/manamesh.git show --stat refs/prepared/<run>      # the commit: its message, and every file it changes
    less <run>/logs/pins.log                                                 # what the walk said, the rules' own lines among it
    press-pins --plan FILE --out FILE     # by hand, on msa2, as root; the wrapper hands it the rules' file

- **What a run hands it** is one tree per repo whose lock stands: the repo's files at the
  `main` the run read, laid out of msa2's bare copy into a folder made anew, with the lock
  the run just wrote. The sidecar follows the host's agent, whose version is read out of
  that lock, which is why the pins come after the locks. Beside each tree goes the lock as
  `main` had it: the rules name the kernels a moved nixpkgs brings from the two, in
  manamesh's commit subject — `kernels: latest 7.3 → 7.4.1 (new line)`.
- **The commit is made from what the tree then holds, and held against what was said.**
  Git itself says which files differ from `main`, and each must be the lock or a path the
  walk named. A file that differs and that no rule accounts for leaves that repo without a
  commit, by name, and its boxes are passed over; so does a file the walk left that the
  repo ignores, which a commit would silently leave out.
- **A held subject leaves the run prepared** (Daniel, 2026-11-16): it is in the record by
  name, in the entry as a count, and it reds nothing and pages nobody. The old press paged
  when its stall rule stopped a download; here that is a line in the walk's output and that
  subject's hold.
- **A walk that did not happen is not a walk that found nothing.** A program that could
  not be started, crashed, was refused its plan or left a result the run cannot read has
  decided nothing: the update is then undecided as a whole — no commit in any repo,
  nothing built, the run `not prepared` in the program's own words. What a walk that broke
  left in its trees is never committed.
- **The same `main` and the same moves are still the same commit.** A commit's message
  carries what moved and nothing a registry merely warned of; the warnings are in the
  record's `notes`.

The program itself:

- **It is a program of its own, never part of a run's process.** The rules are thousands
  of lines written for another program, with a state of their own. Whatever they do
  — raise, exit, hang on a download — ends in this program, and a run reads an exit code
  and a file.
- **The rules run as the old press ran them.** `pins.py` loads their file and puts itself in
  the place of five things the file assumes of its surroundings: the tree it walks, a
  rule's line as it goes, the stall rule's page, the old press's exit, and one read of
  `git` that a plain tree cannot answer (`pins.py`'s header names each; [`rules.py`](rules.py)'s
  says what each is there) — and, only while a hand holds GitLab, of a sixth, the
  rules' picker for GitLab («What a hand holds back», below). It refuses a rules file that
  lacks anything it uses, so a rule that was renamed is never read as a rule that found
  nothing.
- **Every subject is in the result once**, as `moved`, `current` or `held` with its
  reason: GitLab, nixci's runner, the sidecar, every recipe that declares a tracked tag,
  every tracked image line, every source pin. **A subject that cannot be read is held by
  name and the rest go on** — the rules' own way, unchanged (ADR-0102, decision 11).
- **GitLab is decided once for both instances** (since 2026-11-29,
  [[press-reads-forge-pin]]). The rules read msa2's version in manamesh's tree and the
  forge's in forgebee's, pick one legal hop from the lower of the two, and write each
  instance's recipe in its own repo. The forge's half is the very image msa2's is, x86_64
  both, so it is downloaded once. GitLab stays one subject, in manamesh, counted once
  whichever instance moves; manamesh's commit says msa2's move, forgebee's commit the
  forge's, and the forge's file is among forgebee's paths. A walk with no tree of forgebee,
  or a forge recipe that breaks the contract, holds GitLab whole by name, as any input the
  rules cannot read does. Before a hop they ask the forge's API for nixci's runner's
  running version, the floor the hop is held to, with a read-only token of its own:
  `msa2-press-runner-read`, `read_api`, the file the wrapper's `PRESS_RUNNER_TOKEN_FILE`
  names, expiring 2027-11-29. A token that cannot be had, or that the forge refuses, holds
  GitLab by name and says which. From 2026-11-13 until then the rules held GitLab by
  themselves, the forge's pin read nowhere. forgebee's own guard is the forge's door
  since 2026-11-29 ([[forge-gitlab-door]]; ADR-0102, decision 6): at forgebee's stage it
  asks the running forge for its unfinished batched background migrations, as msa2's
  preflight asks msa2's GitLab, and lets the move through on none. Some, or a forge it
  cannot ask, refuse the stage by name in forgebee's journal — the tick fails, the next
  asks again — and part 2 holds at forgebee's stage at its second failed try, the hold
  naming the box's receipt; a move outside a press is refused as before. A hand's hold of
  GitLab is a line of the roster and stays until a merge takes it out («What a hand holds
  back», below).
  **A hand holds GitLab since 2026-11-21** (Daniel: landed and left standing): the record
  says of `gitlab` and `runner` `held by hand — GitLab's hop is a step of its own in the
  rebuilt press's first run (ADR-0102, decision 10)`, the picker is not asked, and the
  hold stands until the first run's GitLab step takes the roster's line out
  ([[press-after-the-pis]]).
- **One pin in two repos is one pin** — `same` in the plan, this program's one rule of
  its own (Daniel, 2026-11-16: one sidecar pin estate-wide). wallbee's Gatus pod runs the
  sidecar manamesh's pods run, as a recipe in wallbee's repo that nothing moved. After the
  rules have walked, that recipe is given the three pin lines of the recipe it follows, as
  that file then stands. It is never moved backwards, and a recipe that names another
  image is held by name. The two count as one move.
- **The tools a walk calls** are on the wrapper's PATH: the rules' own list of them, held
  to this program's where msa2's system is built. A walk that lacks one is refused before
  anything is touched.
- **What it asked of whom** is in the result, counted by host (`asked`). A walk's source
  pins asked GitHub's API twenty times on 2026-11-16, without a login, and a walk GitHub
  turns away holds its source pins by name («What it cannot see», GitHub's patience).
- **A run fetches an image once** (Daniel, 2026-11-16: a run remembers what the newest
  prepared update already fetched; [[press-fetches-once]]). The rules learn an image's hash
  by downloading the image, and an image that moved stays moved, morning after morning,
  until a later part merges it. The newest prepared update has it already: its commit
  holds the recipe with the hash, and msa2's store the archive, kept with that run's
  systems. So a run lays out each repo's commit of the newest kept run that ended
  `prepared` beside the trees it hands the walk, and the walk reads every recipe in them
  with the rules' own parser. When the rules then ask for the hash of an image that is the
  same in the five things its hash is made of — the image, its digest, its arch, its final
  name and its final tag — and the store still holds the archive, the hash is answered
  from there and nothing is downloaded. Nothing else changes: what moves, each commit and
  its message, the holds and the count are what a walk that downloaded would give.
  - **The store is asked by the archive's own path, and nixpkgs names it** (Daniel,
    2026-11-17: *"eval it is."*). `pins.py` hands nixpkgs' own `pullImage` every
    remembered recipe in one read-only evaluation ([`image-paths.nix`](image-paths.nix)),
    with the nixpkgs the walk's own tree locks — the one the update is built from — and
    asks msa2's store for each path with `nix-store --check-validity`, which asks nobody
    else. It evaluates at most once per walk, on the first remembered image the rules ask
    about: a walk in which no remembered image moved pays nothing. Nothing of nixpkgs is
    restated, so an archive that nixpkgs comes to name differently is followed.
  - **Whatever is not a plain yes is a download, as before,** under the stall rule: an
    image nothing is remembered of, an archive that could not be named, a store that does
    not hold it or could not be asked. The record says of every image the rules asked for
    how its hash was had — `known`, with the run it is remembered from, or `fetched`, with
    the reason when it was remembered and downloaded all the same — and what the memory
    was made of, with everything of it that could not be read, by name (`.pins.images`,
    `.pins.memory`).
  - **What it does not spare:** the first run after an image moved; a tag whose digest
    moves again, which is another image — kestra-exec's base, `quay.io/podman/stable`,
    did so between the evening of 2026-11-16 and the next morning, 264 MB; the source pins,
    whose rule needs the tree it downloads and not a hash alone (three of them, 16 MB and
    five seconds a walk on 2026-11-16); and nixci's runner, once the rules no longer hold
    it. The store keeps one copy of an archive however often it is asked for.

**A walk by hand** takes the four repos' trees out of the press's own copies, into a
folder of its own. With `dry` true it decides and writes nothing and downloads nothing:

    mkdir -p /run/press-drill/pins && cd /run/press-drill/pins
    for r in manamesh nixci wallbee forgebee; do mkdir $r && git --git-dir /var/lib/manamesh-press/repos/$r.git archive refs/heads/main | tar -x -C $r; done
    jq -n --arg d "$PWD" '{schema: "press-pins-plan/v3", dry: true, known: null, holds: {gitlab: null},
        trees: (["manamesh", "nixci", "wallbee", "forgebee"] | map({key: ., value: {tree: ($d + "/" + .), lock_before: null}}) | from_entries),
        same: [{repo: "wallbee", path: "app/gatus/sidecar-image.nix", as: {repo: "manamesh", path: "modules/netbird-sidecar-image.nix"}}]}' > plan.json
    systemd-run --wait --collect --pipe --unit=press-drill-pins --setenv=HOME=/root \
      press-pins --plan "$PWD/plan.json" --out "$PWD/out.json"
    jq -r '.subjects[] | [.outcome, .kind, .repo, .name, (.from // "-"), (.to // "-"), (.reason // "")] | @tsv' out.json
    jq '{moved, held, current, would_move, asked}' out.json

With `dry` false the same walk downloads what moved, into msa2's store, and rewrites the
files in the trees: `diff -r` against a second archive is what an update's commits would
carry beside their locks. It runs in a unit of its own because the stall rule reads the
bytes its unit received. Delete `/run/press-drill` afterwards.

With `known` null a walk remembers nothing and downloads every image that moved. To have
it remember what a run does, lay the newest prepared update's commits out beside the trees
and name them:

    run=$(jq -r .prepared.id /var/lib/manamesh-press/status.json)
    for r in manamesh nixci wallbee forgebee; do mkdir -p known/$r && git --git-dir /var/lib/manamesh-press/repos/$r.git archive refs/prepared/$run | tar -x -C known/$r; done
    jq --arg d "$PWD/known" --arg run "$run" '.dry = false | .known = {run: $run, lacking: {},
        trees: (["manamesh", "nixci", "wallbee", "forgebee"] | map({key: ., value: ($d + "/" + .)}) | from_entries)}' plan.json > p && mv p plan.json

A recipe in `known/` whose `hash` line is changed by hand is an image the store does not
hold; one whose `imageDigest` line is changed is an image nothing is remembered of. Each
is then downloaded, and the result says which: the drill for those two answers
(«Firing its sad paths»).

## What a hand holds back

Part 1 moves whatever it finds. Two things a hand can hold back, each by **one line of
[`roster.nix`](roster.nix), `holds`, that is `null` or the reason in a few words**
(ADR-0102, decisions 10 and 11; Daniel, 2026-11-21):

    holds = {
      update = null;   # or "why nothing moves"
      gitlab = null;   # or "why GitLab stays where it is" — it held one from 2026-11-21 to the first run's last step, 2026-11-29
    };

A merge of the line is the whole change, as the schedule's is. msa2 renders the roster
into its own system, so a hold stands from the first run after msa2 has taken that merge
— `tools/merge-watch.sh` ends on it — until a merge takes the line out again; every run in
between reads it. A hold without a reason fails the build, by the program's own loader:
an empty line is never read as no hold.

- **`update` — the whole update: an update that moves nothing.** The run asks nobody — no
  input's tip, no registry, no GitHub — writes no lock and starts no walk of the pins.
  Each repo gets its commit all the same: the empty one, `press: nothing moved in this
  repo`, with the stage marker — the very commit a morning with nothing new makes, so the
  hold is in the record and never in a commit. The six systems are built from those
  commits, the views are read, and the run ends `prepared`. This is the empty landing
  the rebuilt press's first runs are proven on (decision 10; [[press-stage]]): part 2
  takes it as it takes any prepared update. **Part 3 refuses it since 2026-11-29**, `not
  live` with nothing touched — `its landing bars were not read: run <run>'s record names no
  pins`: it reads the landing bars from part 1's record («A run of part 3», step 2), and a
  held update decided no pin ([[press-part3-held-update]]; met 2026-12-05). Until that is
  mended, `manamesh-press lift --anyway` takes the staged update out without marking it live,
  and part 3 started by hand with nothing staged reboots each box onto the system it staged.
- **A release made by hand can ride it**, as msa2's, nas's and kopia's move to NixOS 26.11
  did ([[release-2611-triangle]]): the hold lands first and alone — msa2 has to run it before
  part 1 reads it, and msa2 stages a release's merge rather than switching to it — then the
  release, then parts 1–3 on an update that moves nothing, part 3 as the paragraph above says.
  **A box repo's release cannot:** a box in a repo of its own switches to a merge at its next tick,
  and stages only a landing that carries the press's marker (estate-lib's `self-update.nix`), so the
  hold holds nothing there and part 3 would reboot the whole estate for one box. nixci's went by hand
  and its own one try at the kernel, at Daniel's word ([[release-2611-nixci]]).
- **`gitlab` — GitLab whole.** Both instances, msa2's runner image and nixci's runner stay
  where they are, and everything else moves as on any day. The rules decide GitLab's
  version and the runners' as a pair — msa2's runner image moves with msa2's GitLab,
  nixci's runner follows the minor GitLab stands on — and their picker has no line a hand
  could set, as a recipe has its `trackedTag` and an image line its `# held:`. So the hold
  is said to `pins.py`, which does not call the picker and leaves the rules the two words
  their own hold leaves: GitLab held, and no version for nixci's runner to pair with
  (Daniel, 2026-11-21: the runner stays put too, against its still taking the patches of
  the minor GitLab stands on). Nothing is asked for GitLab — not its upgrade path, no
  registry, no runner.
- **Neither reds a row nor pages anyone,** as a subject a rule holds does not (Daniel,
  2026-11-16): a hold is a decision. GitLab's is on the wall as it is today, in the count
  of held pins. **A held update is said on the wall** in place of `nothing to move`: the
  chip reads `held by hand` and the menu's line `the update prepared today 07:45 · moves
  nothing, held by hand`, in no hue (Daniel, 2026-11-21; `app/hub/README.md`, «update
  everything»). The reason is not on the wall: it is the roster's and the record's.
- **A held update is no memory for the images** («What moves: the pins», *a run fetches
  an image once*): it decided no pin, so its commits hold `main`'s recipes. The run after
  the hold is taken out remembers the newest prepared update whose pins were decided, for
  as long as that run is kept — seven days — and downloads what it cannot answer from
  there.
- **An input has no hold of its own** (Daniel, 2026-11-16), and a recipe and an image
  line keep theirs ([`update-guide.md`](../../../update-guide.md)).

What a run made of a hold is in its record, a `press-prepared/v8`:

    cd /var/lib/manamesh-press/runs
    jq '.holds' <run>/record.json                                  # what the roster said when the run started
    jq '{outcome, moves, counts, pins: .pins | {state, reason}}' <run>/record.json
    jq -r '.decided[] | [.state, .source, (.ref // ""), (.reason // "")] | @tsv' <run>/record.json     # a held update: every input `held`
    jq -r '.pins.subjects[] | select(.kind == "gitlab" or .kind == "runner") | [.outcome, .kind, .repo, (.reason // "")] | @tsv' <run>/record.json   # GitLab held: both `held`, by hand

and what a hand holds today is the roster's own answer, in the repo and on the box:

    nix eval --json -f hosts/msa2/press/roster.nix holds           # in a checkout
    jq .holds "$(systemctl show manamesh-press-prepare -p ExecStart --value | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)"   # what msa2 runs with

## msa2's build lock

Two units build on msa2 under the same memory caps: a run of part 1 and the cache builder
([`../nixcache.nix`](../nixcache.nix)), each up to 48 GiB of the box's 91 and sixteen
compilers wide. The caps are sized for one build, and two at once can stall each other at
full CPU with nothing red. So they take turns (Daniel, 2026-11-16): whichever starts second
waits for the first.

    cat /run/lock/msa2-build.lock                      # on msa2: who last took it — true only while it is held
    flock --nonblock /run/lock/msa2-build.lock true && echo free || echo held
    jq '.build_lock' /var/lib/manamesh-press/runs/<run>/record.json

- **The lock is the kernel's**, on one file, `/run/lock/msa2-build.lock`, whose path msa2's
  cache module resolves once and hands to both. It is held for as long as the holder's
  process lives and is gone with it however it ends, so a build that died never holds the
  next one off. The holder writes one line into the file saying who it is; the line is true
  only while the lock is held.
- **A run takes it before it reads or builds anything** and keeps it until its process
  ends. A run that finds it held waits at its first station — the wall reads `waiting for
  msa2's build lock` — and says in its journal whom it waits for. Once it has the lock the
  station begins anew, so the wait is not counted into what the station usually takes.
- **A run waits two hours, then ends `not prepared` by name**, with nothing read or built
  and its unit clean: `msa2's build lock was not free after 7200 s — held by nixcache-build,
  pid …`. The row turns red with that line, like any morning without a prepared update. A
  lock that could not be asked ends the run the same way: a run never builds beside another
  build because it could not find out.
- **The cache builder waits seven hours**, longer than a run can hold the lock — a run of
  part 1 is ended by its unit after six — so the builder never gives up on a run that is
  healthy. If its wait does run out, every target is marked failed by name and nothing is
  built ([`docs/runbook-nixcache.md`](../../../docs/runbook-nixcache.md), «The build lock»).
- **A run of part 2 ends its own builds at those six hours**, counted from its start, and
  starts none after them. Its unit lives for eleven — the wait for the boxes is in it —
  so the unit no longer bounds what the lock is held for; the program does, with a timer
  ([`stage.py`](stage.py), THE BUILDS' BOUND). The update is then not taken, by name.
- **The three numbers are held in order by the build**: a run's wait, the six hours, the
  builder's wait ([`../press.nix`](../press.nix), `runCeilingS`).
- **A drill takes the same lock**: the roster it is handed names it.

## Each box's own view

That msa2 built a box's system does not show that msa2 holds what the box needs. A box
trusts cache.nixos.org's key alone, so it passes over whatever msa2 built and builds that
part — its glue: its units, its configuration, its initrd, the system that ties them
together — itself. To build it, the box needs tools that are in no finished system: a
compiler, a vendored source. A view is the list of all of that, for one box, and the run
makes msa2 hold it.

**How it is asked.** For every box but msa2:

1. **Nix says what the box would do** from an empty store with msa2 away: a dry run in a
   scratch store that holds the system's derivations and nothing else, asked of
   cache.nixos.org alone under cache.nixos.org's key. It answers with two lists: what the
   box would build, and what it would fetch.
2. **msa2's own store is asked about each path**, with Nix's own checks: does it hold the
   path, and in a form a box accepts — signed by cache.nixos.org, or named by its own
   content? Some of what Nix lists as a build is a fetch at an origin — an image, a
   vendored source — which no cache signs and which a box takes from msa2 by content;
   those count as fetched.
3. **msa2 fetches what it lacked**: a cache's path from the cache, an origin's by running
   its fetch. It fetches for a view and never builds for one: a fetch that would have msa2
   build anything beside the fetch itself is not run, and is named. With cache.nixos.org
   away, Nix would otherwise build the fetch's own tools from source — 930 derivations for
   one box's Go modules, asked on 2026-11-15.
4. **One link keeps the list**: `needs/<box>` leads to a store file that lists every path
   and so has them as its references, which the weekly cleanup follows.

**msa2's cache is not named in that first question, on purpose.** Nix plans a dry run
without checking a signature. msa2's cache offers every box's glue, signed by msa2 alone;
a box refuses it, and the dry run counts it as something the box would fetch. Asked that
way on 2026-11-15, wallbee would build 307 derivations; in truth Nix lists 408 for it —
406 builds and two fetches at an origin, which is what its record says — and its one real
compile, `sops-install-secrets`, was among the 101 the dry run had hidden.

**msa2 has no view.** It is the store: it takes nothing from itself, and what its own
system needed it fetched when it built that system here. Its entry says `own store`.

**Nor has probepi** (since 2026-11-28, [[probepi-in-the-press]]). A Pi 3 builds nothing: it
takes the system msa2 built for its commit whole, which harmonia serves under msa2's key
(ADR-0078; estate-lib's self-update, THE SYSTEM, READY-BUILT) — so what it needs is the very
system the run built and keeps. Its entry says `ready-built`, and the views' station counts the
boxes that build their own.

**What a view says**, per box, under `.boxes.<box>.view`:

| Field | What it is |
|---|---|
| `would_build` | derivations the box would build itself, from an empty store |
| `would_fetch` | paths it would fetch: from a cache, or at an origin by content |
| `from_msa2`, `from_internet` | how that split **before** this run fetched anything |
| `fetched_now` | what this run fetched onto msa2 |
| `left`, `left_named` | what stays with the internet after the run, the first twenty named with why |
| `kept`, `kept_paths` | the link that keeps the list, and how many paths it keeps |
| `nix_said` | Nix's own word for the size of the cache's part: download, unpacked |

All of it is from an empty store, so it is an upper bound: a box that updates holds most
of it already and builds only the glue that changed.

    readlink -f <run>/needs/wallbee                    # the one file that keeps the list
    cat <run>/needs/wallbee                            # the list itself
    less <run>/logs/wallbee.view.log                   # nix's two lists, and what was fetched

**How a view ends** is its `state`:

| `state` | What happened | The run |
|---|---|---|
| `read` | the view was read, and msa2 holds everything the box would fetch but what `left_named` names | can be prepared |
| `short` | the view was read, and msa2 could not fetch some of it; `left_named` has each path | `not prepared` |
| `unkept` | the list could not be kept from the cleanup | `not prepared` |
| `unread` | the view could not be read; `reason` holds Nix's own words | `not prepared` |
| `own store` | the box is msa2 | — |
| `ready-built` | the box takes msa2's build whole (`prebuilt` in the roster): probepi, which builds nothing and takes the system this run built here, under msa2's key — ADR-0078 | — |
| `skipped` | the box's system was not built, so there is nothing to read | `not prepared` already |

That a view which is not whole makes the run `not prepared` is Daniel's call of
2026-11-15. **The numbers never fail a run**: they have no bound until a week of runs
gives a baseline (Daniel, 2026-11-14).

One thing can be `left` without failing a run: a path msa2 holds only as its own build
while cache.nixos.org holds it too. A box refuses msa2's copy and takes cache.nixos.org's.
msa2 cannot fetch over a path it holds, so the run names it and goes on. None existed on
2026-11-15; if the list ever fills, `nix store copy-sigs` is the tool that closes it.

**A cache that cannot be asked is `unread`, never a number.** Nix passes a cache it cannot
reach over with a warning and still ends well, and then plans to build everything from
source. So anything Nix says beside its two lists ends the read, and so does a plan with
nothing to fetch. One line is let through: Nix saying it asks again.

## What each flake is evaluated from

A box evaluates its flake before it builds anything, and for that it needs the flake's
inputs: the nixpkgs trees, sops-nix, disko and estate-lib. A view starts where Nix plans the
build, after the evaluation, so no view lists them. Each is a source named by its own
content, which a box takes from msa2's cache with no key, as it takes a vendored source.
Until 2026-11-29 nothing kept them on msa2 but a system's own closure, which holds the
nixpkgs tree that system was built from and nothing else. Read that morning, msa2 held every
input of the five repos, and `sops-nix`, `disko`, `estate-lib` and manamesh's
`nixpkgs-unstable` (207 MiB) had no root at all. Every box collects at the same hour as msa2
(Monday night, `estate-gc`, estate-lib's `estate-gc.nix`), so a box that evaluated after
it fetched those from GitHub, cache.nixos.org and the forge again
([[press-keeps-flake-inputs]]).

So after the views a run keeps, for every repo with a box that evaluates its flake from
msa2's store, every input its lock holds — at the `main` it read, which the boxes evaluate
today, and at its own commit, which they evaluate once the update lands. `nix flake archive`
fetches any msa2 lacked and names them all, and one link per repo keeps the list,
`inputs/<repo>`, made as a view's is; it goes with the run's folder. The flake's own source
is not kept: a box reads that from its own checkout. A repo whose boxes are all msa2 or take
their system ready-built — probepi's — has none kept, and says why. On the walk this is the
views' station, which still counts the boxes; while it keeps a repo's inputs, the wall says
whose.

**What it says**, per repo, under `.repos.<repo>.kept_inputs`:

| `state` | What happened | The run |
|---|---|---|
| `kept` | every input at both commits is held and kept: `kept` is the link, `paths` how many, `at` the commits | can be prepared |
| `unkept` | Nix could not fetch them, said what is no tree of inputs, or the list could not be kept; `reason` says which, in Nix's own words where Nix said it | `not prepared` |
| `none` | no box of the repo evaluates its flake from msa2's store; `reason` says why | — |
| `skipped` | the repo was not read | `not prepared` already |

That inputs which could not be kept make the run `not prepared` is Daniel's call of
2026-11-29, as a view that is not whole does.

    readlink -f <run>/inputs/manamesh                 # the one file that keeps the list
    cat <run>/inputs/manamesh                         # the list itself
    less <run>/logs/inputs.log                        # what nix said

## What is kept

A run is kept seven days; then its folder goes, and with it the links that kept its six
systems from msa2's weekly collection (`estate-gc`, estate-lib's `estate-gc.nix`, Monday
night). Two runs stay whatever their age: the one that just ended, and the newest one that
is prepared — so msa2's store never loses the last set of systems that built. Whether a
later part may still take a run older than seven days is that part's rule. The newest
prepared run is also what the next run remembers its images from («What moves: the pins»):
its commits, kept in the bare copies by `refs/prepared/<run>`, and the archives its systems
hold.

A run of part 2 is kept by the same rule, in its own folder, `runs-2`: seven days, then
its folder goes with the links that kept its six systems, and with `refs/taken/<run>` in
each bare copy. Two stay whatever their age, as with part 1: the run that just ended, and
the newest that ended `staged` — which no run can yet, the part's last station not
being built. Neither part's cleanup touches the other's runs or refs.

Nothing keeps the run of part 1 that a merged update was taken from, past its seven days,
and nothing needs it: what part 2 merged is its own commit, kept by `refs/taken/<run>`,
and the six systems it built from it, kept by its own links. Part 1's record is then only
where the update's moves are listed, subject by subject. (The agent's answer to a question
[[press-takes-prepared]] left open, 2026-11-18; not asked of Daniel.)

What a box would fetch — its packages and the tools it needs only to build its own
glue — is kept by the run's `needs/<box>` links, one per box, and what each flake is
evaluated from by its `inputs/<repo>` links, one per repo whose boxes evaluate it here
(«What each flake is evaluated from»); both go with the run's folder like the systems.
msa2's own build tools are not kept: msa2 fetches them again when a build of its own needs
them.

What the kept runs hold in msa2's store is counted from their links, by Nix's own size of
each path — on msa2, as root. It deletes no store path, but it is not a pure read: Nix's
search for roots, run as root, also removes the root links whose target is gone — those of
run folders the press has pruned since the last collection — and the temporary-root files of
processes that have ended, as every collection does first (2026-11-23: 128 links into the
twelve run folders of 2026-11-15, and 19 files):

    cd /var/lib/manamesh-press/runs && t=$(mktemp -d)
    size() { nix path-info --stdin --json --json-format 1 < "$1" | jq -r '[.[] | .narSize] | "\(length) paths, \(add // 0) bytes"'; }
    nix-store -qR */systems/* */needs/* */inputs/* | sort -u > $t/kept
    nix-store --gc --print-roots | awk -v p="$PWD/" '{gsub(/"/, "", $1)} index($1, p) != 1 && $NF ~ /^\/nix\/store\// {print $NF}' \
      | sort -u | comm -12 - <(nix path-info --all | sort -u) | xargs -r nix-store -qR | sort -u > $t/other
    comm -23 $t/kept $t/other > $t/alone
    size $t/kept      # every path the kept runs reach
    size $t/alone     # those no other root on msa2 reaches: what a cleanup would free if the press kept nothing
    : > $t/seen       # then, run by run: what each reaches that no kept run before it did
    for r in */; do find "$r" -mindepth 2 -maxdepth 2 -type l | xargs -r nix-store -qR | sort -u > $t/this
      comm -23 $t/this $t/seen > $t/new; echo "$r $(size $t/new)"; sort -u -o $t/seen $t/seen $t/this; done
    rm -rf $t

Read while no run is in flight: a build's own temporary roots count as another root's. The
numbers of the first update that moved anything are under «Proven on msa2 (2026-11-16): the
locks».

## The roster

[`roster.nix`](roster.nix) is the one list of the press's repos and boxes, in the press's
order. The program is handed it as a file and names none of them; the later parts read the
same list. The module adds two things as it renders that file
([`../press.nix`](../press.nix)): the cache a view is asked of, with the key estate-lib
hands every box, and which box is the store itself — the one whose host name the roster
is rendered on. A box that joins is an entry there, with its repo's entry and that repo's
read-only token when the repo is new — a file of its own under `secrets/hosts/`, so adding
it is a plain encrypt ([`.sops.yaml`](../../../.sops.yaml)).

| Repo | Read with | Where the token lives |
|---|---|---|
| `architecture/manamesh` (the forge) | `msa2-deploy-pull`, msa2's own pull pair | `secrets/hosts/msa2-forge.yaml` |
| `manamesh/nixci` (msa2's GitLab) | `msa2-nixcache-pull`, the pair the cache builder read it with until nixci left its targets on 2026-11-15 | `secrets/hosts/msa2-nixcache-nixci.yaml` |
| `manamesh/forgebee` (msa2's GitLab) | `msa2-press-read`, deploy token 8 | `secrets/hosts/msa2-press-forgebee.yaml` |
| `architecture/wallbee` (the forge) | `msa2-press-read`, deploy token 18 | `secrets/hosts/msa2-press-wallbee.yaml` |
| `architecture/probepi` (the forge) | `msa2-nixcache-pull`, the cache builder's pair | `secrets/hosts/msa2-nixcache-probepi.yaml` |

**The tokens that merge** are a second set, which the roster names beside the first
(`merge_token`): part 2 pushes its branch and opens its merge request with them, reads its
gates with them, and merges with them once the merge is built. Each is `update-press`, a
project access token, Maintainer, `api`. Part 2 reads them at every call it makes; part 1
is handed the same roster and reads none.

| Repo | Token | Where it lives |
|---|---|---|
| `architecture/manamesh` (the forge) | `update-press`, token 32, the old press's | `secrets/hosts/msa2-forge-update.yaml` |
| `manamesh/nixci` (msa2's GitLab) | `update-press`, token 46, the old press's | `secrets/hosts/msa2-gitlab-update.yaml` |
| `architecture/wallbee` (the forge) | `update-press`, token 41, minted 2026-11-17 | `secrets/hosts/msa2-press-merge-wallbee.yaml` |
| `manamesh/forgebee` (msa2's GitLab) | `update-press`, token 59, minted 2026-11-17 | `secrets/hosts/msa2-press-merge-forgebee.yaml` |
| `architecture/probepi` (the forge) | `update-press`, token 48, minted 2026-11-27 | `secrets/hosts/msa2-press-merge-probepi.yaml` |

- **Each can merge into the `main` its boxes apply by themselves,** so each is a file msa2
  alone opens unattended ([`.sops.yaml`](../../../.sops.yaml)).
- **A repo's GitLab is read off its address.** `https://<host>/<group>/<project>.git` is
  asked at `https://<host>/api/v4` about `<group>/<project>`: the module writes both into
  the roster it renders (`gitlabOf` in [`../press.nix`](../press.nix)), and the build
  refuses an address of another shape. The estate has two GitLabs, and no program of the
  press spells either.
- **The gates' five settings are in the roster too** (`gates`): the press's branch and how
  often an update is taken, which `roster.nix` says, and the three numbers of the wait,
  which the module says with their reasons.
- **How far a run of part 2 walks is one line** (`through` in `roster.nix`): `gates` on
  msa2, until the part has run whole («How far a run walks»).
- **Each box has a lane, and the module makes its command** (`laneOf` in `../press.nix`):
  ssh onto the lane's user with the lane's key — `reboot_trigger_key`, which
  `../press.nix` declares — at the address msa2 pins that box's host key for
  (`programs.ssh.knownHosts.<box>-mesh`), asking `status`; for msa2 itself, the lane's own
  status script. Beside it each box but msa2 has `reboot`, the same ssh saying `reboot`, which
  part 3 sends; msa2's is `null`, its reboot being part 3's own (`rebootOf`; the roster is a
  `press-roster/v10` since it took the key). No address is typed for it, and the build refuses a box whose key msa2
  does not pin under exactly one address. **A box that joins the press needs that pin**,
  the lane in its own repo (estate-lib's `reboot-lane.nix`) and the mesh's door for
  msa2 → box:22 (`netbird/policies.tf`, `srv_acc_<box>_ssh_tcp`). The command as msa2
  runs it, read off the roster on the box:

      jq -r '.boxes[] | "\(.name)\t\(.lane | join(" "))"' "$(systemctl show manamesh-press-prepare \
        -p ExecStart --value | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)"

- **Each box says what its reboot takes away from the wall** (`roster.nix`, FOR THE WALL; a
  `press-roster/v11` since #59): `away`, the band's few words under its station while it is
  ahead — `ci away`, `this wall, gatus`, `the forge`, the stills' words of 2026-11-15, taken by
  Daniel on 2026-11-25 — and two flags, `wall` for the box the wall's kiosk runs on and `watch`
  for the box Gatus runs on, wallbee both. At most one box carries each, never msa2; the loader
  refuses anything else. Part 3 waits its beat before it reboots the `wall` box («A run of part
  3», step 9), and the page reads a Gatus it cannot reach as expected while the `watch` box
  reboots ([`app/hub/README.md`](../../../app/hub/README.md)). A box that moves the wall or Gatus
  moves its flag with it.
- **A repo says whether its boxes wait for its own gate on `main`** (`gated_main` in
  `roster.nix`): true of `architecture/manamesh` alone, whose boxes read `deploy`. Such a
  repo merges first, and the others once its gate has passed («The merge, and how `main`
  is closed», 6).
- **What a hand holds back is two lines of it** (`holds` in `roster.nix`): the whole
  update, and GitLab, each `null` or its reason («What a hand holds back»).
- **The read of the boxes has five settings, the module's** (`stage`): how often each box
  is asked, how long one ask may take, how long from the first merge the wait for the
  estate's own gate and every box's stage may take (the one clock),
  at which failed try a box holds the press, and the command a hand asks every box with
  («Every box's stage»).
- **Each repo says how its `main` stands while it is open** (`open` in `roster.nix`): who
  may push to it and who may merge into it, in GitLab's levels — 0 no one, 30 Developers,
  40 Maintainers. The four are as each GitLab had them on 2026-11-18: `architecture/manamesh`
  takes no push and a Maintainer's merge; nixci's, forgebee's and wallbee's take both from
  Maintainers. The lift puts back exactly this, and a merge is refused beforehand where a
  `main` stands any other way. A line changed here changes nothing on a GitLab by itself:
  the rule there is changed to match, by hand, in the same sitting.
- **The merge's two settings are the module's** (`merge`): how long, in all, the station
  waits for a GitLab that does not answer, and the command that lifts — the name the
  module gives the lift on root's PATH, so that what a hold says and what a hand types
  are one text.
- **The roster msa2 renders is loaded where the system is built,** by the program's own
  loader (`press-roster-loads` in `../press.nix`). The suites walk rosters of their own,
  so without it a key the module writes and the loader does not know would pass the gate
  and stop the next morning's run of part 1 at its first line.
- **A repo that joins gets one of its own, with no YubiKey touch.** It is minted over the
  API from an admin station — `POST projects/<project>/access_tokens` with
  `{"name": "update-press", "scopes": ["api"], "access_level": 40, "expires_at": "2999-12-31"}`;
  both GitLabs refuse one without a date — and the answer is piped through `jq` into
  `sops encrypt --filename-override secrets/hosts/msa2-press-merge-<repo>.yaml … /dev/stdin`.
  The token then reaches no file in plaintext, no command line and no screen. A new file is
  a plain encrypt; what that leaves unproven is that a YubiKey opens it, which nothing
  needs: a token is minted again in a minute.

## What it cannot see

- **Whether probepi's trial committed.** Part 3 counts probepi back once it has booted the staged
  system, which on that box is a trial: it becomes the committed generation only when its health
  passes, and a trial whose health fails reverts by itself ten minutes after its boot — after part 3
  has moved on, perhaps to `live`. On 2026-11-28 the commit came 47 s before part 3's read. Until part 3
  reads the commit ([[press-reads-trial-commit]]), the hub's facts say it (`pis.probepi.commit_pending`,
  `committed_system`), and so does `hosts_probepi` when a revert follows.
- **A hold that was forgotten.** A hand's hold has no alarm of its own: it is in every
  run's record, and a held update is one that moves nothing morning after morning, which
  the wall's chip turns yellow for after seven days without an update, as it does for any
  other reason. The standing answer is the roster's («What a hand holds back» has the
  command).
- **What a held update holds back.** A run under `update` asks nobody, so its record names
  every input and no pin: what would have moved is the first run's to say once the hold is
  out.
- **What a box really fetches when it updates.** A view starts from an empty store; a box
  holds most of the list already. The view says what msa2 must hold, not what will cross
  the wire.
- **Whether a box takes it.** The view asks msa2's own store what a box would accept; it
  does not ask the box. A box was asked once, kopia («Proven on msa2 (2026-11-15)»).
- **Where a box takes its flake's inputs from.** Since 2026-11-29 a run keeps them on msa2
  («What each flake is evaluated from»), but nothing reads where a box takes them: a box's
  apply prints no line of what it fetched while it evaluates — nas's first apply after the
  cleanup of 2026-11-23 took 52 MB in and named no path — and msa2's cache logs no request.
  Only the box's own Nix, asked by hand at `-vv`, shows it: nas was asked once, after both
  cleanups, and took all four of the sources it lacked from msa2 («Proven on msa2 (2026-11-29):
  what each flake is evaluated from», with the command).
- **A fetch at an origin whose derivation says so in a way this program does not read.**
  It tells a fetch by `outputHash`, as a binding or inside structured attributes. A fetch
  it does not recognise is counted as a build, and msa2 does not fetch it.
- **A build that is slow.** Nothing watches the build but six hours — part 1's unit, and
  for part 2 the run's own bound for its builds. The
  estate's download watchdog, [`manamesh-follow`](../../../modules/follow/follow.py), calls
  a unit stalled when it received under 1 MiB in ten minutes, which is every compile — it
  would stop a healthy build, so the build runs without it. A download from a cache that
  dies is ended by Nix itself after five minutes, five times over; an image that a build
  fetches and that only trickles has no signal of its own.
- **A cleanup between a walk's question and the build.** A walk asks the store whether it
  holds a remembered archive and the build wants it minutes later. The archives a prepared
  run's systems hold are kept with that run; one that no system holds, deleted in
  between, is fetched by the build itself, with no stall rule over it. The weekly cleanup
  runs in the night to Monday (`systemctl list-timers estate-gc.timer`), and a run whenever
  a hand starts one.
- **A memory that fails at every run.** When the remembered archives cannot be named, or
  the store cannot be asked, a walk downloads every image as it did before 2026-11-17 and
  the run is prepared: the reason is in the record (`.pins.memory.reason`, and each
  image's `why`) and in the walk's own lines, and nothing reds or pages. The minutes and
  the bytes are what would show it, in a run's `.pins.seconds` and `.pins.downloads`.
- **A pin no rule names.** The walk moves what the old press's rules move: a recipe that
  declares a tracked tag, an image line that wears `# tracked:`, a source pin that
  declares its ref, GitLab, the sidecar, nixci's runner. A recipe with no tracked tag —
  minecraft, the two card engines, Kestra's engine — moves by hand, by decision
  ([`update-guide.md`](../../../update-guide.md)), and is in no record.
- **What a GitLab runs.** The rules read each instance's version in its recipe, in the tree
  of the repo that carries it, and not what the instance runs: a box that has not taken
  its repo's `main` is read as if it had. nixci's runner alone is read as it runs, through
  the forge's API.
- **A hold that never ends.** A held subject reds nothing, so one that is held every
  morning for the same reason is seen only by whoever reads the count on the wall or the
  record. Nothing compares a morning's holds with the morning before.
- **Whether what it decided is good.** A run takes each branch's tip as it finds it. That
  the six systems build from it is the run's own proof; that they work is not something
  part 1 can know.
- **An input no lock names.** The run decides what the locks hold. An input a `flake.nix`
  asks for and its lock on `main` does not hold would be Nix's to pick while it writes the
  lock; the run refuses that lock by name instead of committing a revision nobody decided.
- **An input of an input.** Every repo has its inputs' own inputs follow its own (`follows`),
  so there are none today. One that did not follow would be locked by Nix from that input's
  own lock, and is in no `decided`.
- **GitHub's patience.** GitHub answers sixty questions an hour that come without a
  login, and a run asks one per input per branch, four today, and twenty more in its
  pins' walk for the source pins (`jq .pins.asked <run>/record.json`). GitHub keeps that
  count per site of its own, and the name `api.github.com` moves between its sites: on
  2026-11-16 one run's questions were counted at three of them, and a read of the count
  said what the site that answered had counted, which is why two reads a minute apart
  disagreed. So two runs fit into any hour and a third may or may not — nothing here
  knows which site will be asked. A run GitHub turned away at an input is `not prepared`
  in GitHub's own words; turned away at a source pin, that pin is held by name
  ([[github-api-budget]]). Three walks inside eight minutes did run it out on
  2026-11-17: the third was turned away at two source pins, `HTTP 403 rate limit exceeded`,
  and the house had no questions left for an hour («Proven on msa2 (2026-11-17)»).
- **What a box would fetch for a commit made again.** Part 2 builds each system once
  more and does not read the boxes' views again: those are part 1's, of part 1's commit.
  Where a landing since brought something msa2's store lacks and a box needs only to
  build its own glue, that box takes it from cache.nixos.org when it stages.
- **A clash that is none.** A merge that went through is held to the lines, and git may
  write the update's change in other lines where a landing changed the same file close
  by — among lines that repeat, say. That update is then refused although nothing
  clashed, and a new one is prepared. It errs to the refusal on purpose.
- **A schedule's start that meets part 2.** Where the roster names a schedule — none since
  2026-11-30 — a run of part 2 that is in flight at part 1's hour turns the timer's start
  away, `part 2 is running`, and no run is started that day: part 1's row turns red an hour
  later and pages («The row»). A run of part 2 waits for manamesh's gate, which took the old
  press's updates 4 to 88 minutes.
- **A `main` that moves after the gates.** Where a run stops at its gates, as msa2's did
  before the first run, nothing holds `main` still once it has ended: a gated update is merged by nothing there yet. The
  merge is the one that cannot be raced: pinned to the gated commit, and refused by GitLab
  when `main` has moved.
- **Six real boxes after a real merge.** The read of the boxes is proven on the drill
  projects with lanes of the drill's own, and by asking the six real boxes as they stand —
  two of which, wallbee and forgebee, staged a landing by hand and were rebooted through
  the lane («Proven on msa2 (2026-11-21)»). A real update that msa2 merges and the six
  boxes then stage by themselves is the part's first real run ([[press-stage]]).
- **A marker that a hand's merge squashes away.** Every repo here squashes by default,
  and a squash commit carries the merge request's title alone, so a marker in a commit's
  message reaches `main` only in a merge that is not squashed. The press's own merge
  requests are unsquashed by the press. A landing by hand that is to stage a box turns
  its merge request's squash off first, reads that back, and reads `main`'s tip back as
  the commit itself (2026-11-21: wallbee's first such landing lost its marker and
  switched live, nineteen seconds after its merge).
- **Why a box has not staged yet.** The lane says what a box holds, not what it is doing:
  a box that is building its system and one that never heard of the merge both say the
  commit they ran before. The wall says `not there yet` of both, until the box stages,
  fails by name or the five hours are over. The box's own journal says which
  (`journalctl -u manamesh-deploy-pull` on msa2, nas and kopia; `<box>-self-update` on
  the others).
- **A box that fails and says nothing.** msa2, nas and kopia quarantine a commit they
  cannot build or switch to, and nixci, forgebee and wallbee leave a receipt of an apply
  that failed. A box whose tick dies before any apply — its repo's home away — leaves
  neither, and is found only at the five hours.
- **A quarantine of msa2, nas or kopia that came from a deferral.** A box's hook that
  defers a landing (`deferred` in its state folder) leaves it not staged with nothing
  quarantined: the lane prints no line for it, so it reads as not there yet.
- **The lane's own reboot of nixci, wallbee and forgebee.** Part 3 sends `reboot` to the
  boxes before msa2, nas and kopia, since 2026-11-24 ([[press-reboots-nas-and-kopia]]); the
  boxes after it are [[press-boxes-after-msa2]]'s (#59). Until then a hand sends it, as for
  wallbee and forgebee on 2026-11-21, or reboots by the runbook
  ([`docs/runbook-reboot-round.md`](../../../docs/runbook-reboot-round.md)).
- **What a box's safe stop did.** Part 3 reads a box back by its boot id, its system and its
  pool, not by the receipt its safe stop leaves in the boot before: the lane has no word for
  it. A hand reads it on the box — `journalctl -b -1 -u manamesh-safe-reboot`, ending
  `prepared in 0.1s — clean. Handing over to reboot.` on nas and kopia.
- **What msa2's own safe stop did.** The run that sent it is gone before it ends; a hand
  reads it on msa2 — `journalctl -b -1 -u manamesh-safe-reboot` — as for nas and kopia.
- **A run killed between msa2's send and its way down, whose stop step did not run either.**
  Then nothing waits for msa2 to go down: its services stay down, and part 3's next start in
  that boot does nothing until the 20 minutes have passed, then writes the run `died`, msa2 never
  having gone down. A hand starts what the stop stopped.
- **An msa2 that does not come back.** Nothing of the press runs: Gatus, on wallbee, pages
  msa2's rows, the wall turns its calm line to an alarm after ten minutes, and the run's file
  stops counting after its 20 minutes — a start once msa2 is back writes it `not back in 20 min`,
  and holds the press at msa2.
- **A trigger that does not run.** Where `manamesh-press-carry-on` does not start after msa2's
  boot, a hand carries the run on within its 20 minutes — `systemctl start --no-block
  manamesh-press-live`; past them the wall shows it as one that died, and a start writes it
  `not back in 20 min`.
- **A row the press's own absence turned red.** msa2's GitLab is away from the stop until
  msa2's boot, and nixci and forgebee take their repos from it: a tick inside the absence fails,
  reds the box's row until its next tick, and `green` waits it out — up to its 50 minutes. The
  press writes no note of its absence for them (estate-lib's `press-note.nix`), which would
  keep those reds away ([[press-note-from-the-stop]]). The forge is away the same way at forgebee's
  turn, and the boxes the part rebooted just before it, wallbee and probepi, wait for it in their
  first 15 minutes after their boot since 2026-12-02 (`press-note.nix`, «THE BOX'S OWN START»), where
  until then wallbee's first tick met the forge away and reddened its row
  ([[self-update-gives-up-at-estate-start]]); a tick of theirs past those minutes still reds.
- **A check that runs while the services are off.** msa2's hourly check of obsidianai's agent
  box fired inside a run's outage on 2026-11-25 (12:37:03Z, #57's first run) and failed its two
  self-test boxes against the stopped gateway. A failed unit keeps `hosts_msa2` red after a run
  that ends before msa2's reboot, until a hand resets it once it has read why; msa2's reboot clears
  it otherwise. Nothing tells such a red from a real one ([[press-outage-failed-checks]]).
- **A login that ends inside msa2's boot.** A session of `estate-off`, the estate's off button's
  user, ended at 13:38:26Z on 2026-11-25, inside msa2's boot (#57's third run), before systemd
  could attach it: `session-3.scope` failed (`resources`). A failed scope keeps `hosts_msa2` red —
  and so `green` — until a hand resets it, so a real run could hold at `green` for it
  ([[boot-login-failed-scope]]).
- **A box's own reboot unit that hangs.** Part 3 waits while a box's own reboot unit is at
  work, up to three hours from the send (Daniel, 2026-11-26, D1 of [[pi-consolidation]] #64):
  one that hangs at work without failing is named only then, `its own reboot past 3 h`, with
  `main` closed meanwhile. nixci's has no start timeout of its own, so the three hours are
  what bound it; its waits are 45 and 130 minutes. The hand that starts part 3 can still
  shorten it: the forge's running jobs are on the wall.
- **A pool the lane cannot tell from none.** The lane prints `pool=none` for a box with no
  pool and for one whose pool `zpool` did not list: a box is held to the pool it showed before
  its reboot, and one that showed `none` there — nas or kopia with their pool already gone —
  has its pool unasked.
- **The four real tokens closing the four real `main`s.** The merge and the closing are
  proven on the two drill projects, each with a token of the drill's own — the same kind,
  on the same two GitLabs. The estate's own four have opened and read merge requests,
  and read their projects' rules for a lift that found every `main` open (2026-11-18);
  they have never merged, nor changed a rule: that is the first real run's to show
  ([[press-stage]]).
- **The forge's push mirror while `main` is closed.** The forge mirrors
  `architecture/manamesh` to msa2's GitLab, protected branches only (ADR-0070). Closed,
  `main` is protected by the covering rule and by no rule of its own name; no drill
  project has a mirror, so that the mirror still carries `main` then is not seen. Its
  failure signal exists: msa2's `gitlab-mirror-watch` fails when the copy stays behind,
  and `hosts_msa2` reds.
- **An administrator.** `No one` held for a project's own token and for its Owner. An
  administrator of a GitLab was not tried, and can change the rules in any case.
- **A landing between a repo's merge and its closing.** Seconds apart, and nothing holds
  `main` in them but the estate's own landing tool. The tip is read after the closing, so
  such a landing is found and is a hold; it is not prevented.
- **A hold that stands on.** A hold pages once — `hosts_msa2` for the failed unit and the
  reporter by name («A hold's page») — and nothing says a second time that it still
  stands (Daniel, 2026-11-22: once); the wall's chip and `hosts_msa2` stay red while it does.
- **A run that died after its merge.** A run that is killed outright, or that msa2 goes down
  under, writes no hold, so its `main` stays closed with nothing paged by name; after a boot
  no failed unit is left for `hosts_msa2` either. Part 2's next start says `main is closed by
  the press and no update is staged`, and the wall draws the run as one that died. Read in the
  code on 2026-11-22, not fired; [[press-died-after-merge]].
- **A landing that asks nobody.** While part 2 runs, `tools/merge-watch.sh` holds every
  landing in manamesh behind it. A merge by hand, a landing with `--anyway` and a landing
  in a box repo ask nobody: that is the `main` that moves under a gate.
- **Why a gate is red.** A run names the gate, its pipeline's address and the jobs that
  failed. It reads no job's log, and it does not tell a gate that is red for the update
  from one that is red for its runner: a job the runner lost is the one failure it waits
  out.
- **A merge request that a hand takes out of its draft and merges while a run waits.**
  The press's merge requests are drafts, which GitLab does not merge, so this takes two
  acts on purpose. The run sees it at its next read — `gone`, and it ends — and by then
  the commit is `main`, squashed unless the hand unticked it.
- **Two runs' gates on one lane.** nixci's gate lane is serial, and the four gates of a
  run take their turns on it with every other pipeline of the two GitLabs. A gate that
  waits behind another pipeline of the same run is not quiet, since something runs; one
  that waits thirty minutes behind a pipeline that is not the press's, with nothing of
  the press's running, ends the run as quiet although its runner is there.
- **A build on msa2 that takes no lock.** The build lock keeps a run and the cache
  builder apart and nothing else: msa2's own landings build their system in the deploy
  loop's unit, under no cap of these and with no lock, as they always have beside the
  cache builder. A run and a landing can still build at once.

## Firing its sad paths

The program's suite ([`test_prepare.py`](test_prepare.py)) fires every ending above once,
with real git and a stand-in for `nix`. It runs where msa2's system is built, so a broken
ending fails the forge's gate. The entry's suite ([`test_feed.py`](test_feed.py)) runs
there too: the press's lock held and free, a question asked in the instant of a start,
each part's answer, and every picture the entry can hold — at rest, in flight, a run that
died, a status and a lock that could not be read, a writer that had to wait. And so does
the rules' own checks — `python3 rules.py --self-test`, the file's one command: every rule
against stubbed registries, GitHub, prefetchers and scratch trees, and the downloads' wait
under the real `manamesh-follow`, on the PATH a walk has and with the keyring a run is
handed — and the pins' program's ([`test_pins.py`](test_pins.py)), in two halves: the
rules' file, loaded as it is and walking trees made there, with the registries, GitHub, `nix`,
`nix-store` and `manamesh-follow` as stand-ins — every way a remembered image can be
answered or downloaded among them; and the command itself, handed a small rules file, for
what the real rules cannot be made to do on purpose — a rule that raises, that calls the
old press's exit, that ends the process. That suite runs on the PATH a walk has, and holds
the tools a walk calls to the rules' own list. What it cannot run is the evaluation that
names an archive's path, since a build has no nixpkgs to evaluate: the text nixpkgs is
asked with is evaluated once where msa2's system is, over a pin that is no image
([`../press.nix`](../press.nix), `imagePathsSample`), so a nixpkgs whose `pullImage` no
longer takes it fails the gate and not a morning's walk.

A stop that lands in a finalizer is fired in both parts' suites. A run is started through a
small wrapper (`IN_A_FINALIZER` in `test_prepare.py`) whose Popen finalizer sends it SIGTERM
once the test says so, so the handler's raise is dropped as it was on 2026-11-21. In part 1
the stop arrives in the finalizer of its first git call, and the run is held at its inputs,
so nothing can be built before the stop is said again. In part 2 it arrives at the gates,
the moment of 2026-11-21. Each run ends `stopped`, and part 2 closes what it opened. On the code before the change, part 1 went on past the test's thirty seconds,
and part 2 ended by itself, `no verdict 20 s after the first push`, exit 0. The hook, its
alarm and a stop that comes while the hook runs are fired in part 1's suite. So is each place
that is still to catch a stop after a run's record, and each that is not to take one for a
fault. Part 2's suite fires the same places in part 2, its tidying under a second stop and
its hold among them.

What a hand holds back is fired in both. Part 1's suite holds an update whose inputs and
pins would all move: nobody is asked, the commits are the ones a `main` with nothing new
gives, and the same things move once the hold is out; a pinned input stays pinned; a
broken lock is still not prepared; both holds together; and a held update is no memory,
the one before it still is. The pins' suite holds GitLab under the real rules — neither
its upgrade path nor a registry is asked, its recipes and nixci's pin are untouched, and
every other subject ends as in the walk without the hold — and under a picker made to
hop, which moves GitLab when asked and is not asked under the hold. Each refusal of a
hold without a reason is fired at the roster and at the plan.

Part 2's suite ([`test_stage.py`](test_stage.py)) runs there as well. It makes no
prepared update up: each test first runs part 1 itself over the rig of part 1's suite,
then moves `main` by real commits in the repos' homes — or does not — and starts part 2.
So every ending of `take` is fired once over a record and a commit as part 1
leaves them: a `main` that stands, one that moved beside the update, a landing on the
very lines, a landing that made the update's change itself, a rewritten history, a
commit without the stage marker, a repo that cannot be read, a box that will not build,
part 1's own commit building another system, each refusal of a start, a stop, and a run
that died. What it cannot run is a real lock under a real `nix build`: that is msa2's to
show, in a drill (*part 2's station*, below; «Proven on msa2 (2026-11-17): part 2 takes a
prepared update»).

The gates are fired in the same suite, against a stand-in for a GitLab's API on the
build's loopback (`FakeGitlab` in `test_stage.py`). The program's own `git push` goes to
the repos' homes, which are folders there, and the stand-in reads the press's branch out
of them — so a merge request is at the commit that was really pushed, and a branch it is
told to delete is really gone. Each test scripts what a gate says and when: every gate
green; an update that moves nothing; a red pipeline, and a job that failed while its
pipeline still runs, beside one that may fail and one the runner lost; a `main` that
moves under a gate, one that moved while the systems were built, one that cannot be read,
one that keeps moving, and a gate whose `main` has moved; a round that does not get the
build lock again; a push a home refuses; a token a GitLab does not take, and one that is
not on the box; a create answered 400, twice and for good; a GitLab that answers 502 for
a while, one that stays away, and one nothing answers for; gates in which nothing runs,
and a job that runs past the quiet bound; a merge request another hand merged; what a
killed run left; a stop at the gates; and a merge request a GitLab will not close. Each
rule of the station was broken once on purpose and seen to turn one of them red. What no
stand-in can show is a GitLab itself: that it opens a merge request for an empty commit
and makes a pipeline for it, and takes these calls from a project's own token. That is
the drill project's to show (*part 2's gates*, below; «Proven on msa2 (2026-11-17): part 2
opens its merge requests and reads their gates»).

The merge is fired in the same suite, and there the stand-in merges for real: a merge it
takes moves `main` in the repo's home, fast-forward, and takes the press's branch with
it; it refuses a draft, a head that is not the commit named, a branch that fell behind
and a `main` no rule lets a Maintainer into, each with the number a GitLab answers; and it
keeps each project's rules, which the program reads, adds and removes. Each test scripts
one thing: every commit merged and `main` closed twice, in the order of the boxes; a
roster that stops at the gates; a project that does not merge fast-forward; a `main` that
does not stand open as declared, seven ways; a merge request its GitLab would not merge,
and one it is still checking; a token that may not merge, and a GitLab that does not say
who may; a GitLab that blinks, and one that stays silent; a `main`
that moves before the merge, after the merge requests were readied, and in the second of
the first merge; a first merge refused with every `main` standing; and after the first
merge, each way into a hold — a later merge refused, a landing beside a merge, a `main`
that would not close, a covering rule that does not cover, a GitLab gone silent under a
merge, a stop, a crash — beside a merge whose answer was lost and had landed; and a token
its GitLab stops taking under the first merge and under a later one, beside a merge
nothing answered whose read is then refused. The lift is
fired there too: after a merge, after a hold, on a closing cut short, beside a part,
against rules of another hand's and against a GitLab that is away. Fifty-four rules of the
station were each broken once on purpose and seen to turn one of these red. What no
stand-in can show is what GitLab does with two rules that cover one branch, that `No one`
holds for an Owner, that a commit merged fast-forward keeps its hash, and what it says of
a token that may not merge: read off both GitLabs on 2026-11-18, and the drill projects'
to show again (*part 2's merge*, below).

**Every walk that is not dry asks GitHub's API about twenty times**, a drill's and a walk by
hand's like a run's, out of the sixty an hour the whole house has: three of them in one
hour run it out, the last holds its source pins on a 403, and every station's `nix flake
update` is turned away with it until the hour is over. Read what is left first — the
question itself is not counted — and space a real run after the drills:

    curl -s https://api.github.com/rate_limit | jq '.resources.core | {remaining, reset: (.reset | todate)}'

On msa2 a drill is the program itself, handed a doctored copy of its roster with a state
folder of its own, so nothing it does lands among the real runs. The roster the unit
reads is the file its `ExecStart` names (`systemctl show manamesh-press-prepare -p
ExecStart --value`). In a copy of it, with `jq`:

- `state_dir` becomes a scratch folder, `/var/lib/manamesh-press-drill`;
- `fetch_retries` becomes 1 and `fetch_wait_s` 5, so a read that is refused is over in
  seconds and has signed in wrongly twice, not seventeen times;
- for **a repo it cannot read**, one repo's `token_file` names a file that holds a wrong
  token;
- for **a box that will not build**, one more box names an attribute its flake does not
  have, `nixosConfigurations.nobox.config.system.build.toplevel`, and `own_store` false
  like every box but msa2 — its view is then `skipped`. A box also names a lane, which
  part 1 never asks: a copy of another box's does (`.boxes += [.boxes[0] | .name = "nobox"
  | .attr = "…"]`);
- for **a view that cannot be read**, `upstream.url` names an address nothing serves,
  `http://127.0.0.1:9`: every view is then `unread`, in Nix's words;
- for **pins that cannot be decided**, `pins.command` names a program that is not there,
  `["/run/press-drill/no-pins"]`: the run says so by name, makes no commit in any repo
  and builds nothing. (A subject that is *held* needs no drill: GitLab is held at every
  run, in every record.)
- for **an update a hand holds**, `holds.update` is a reason (`.holds.update = "a drill"`):
  the run asks nobody — its record's `pins.asked` is null, and the question above about
  GitHub's allowance gives the same number before and after — makes its four empty commits,
  builds the six systems and ends `prepared` with `moves` 0. On a state folder of the
  drill's own it leaves the real runs' newest prepared update as it is;
- for **GitLab held by a hand**, `holds.gitlab` is a reason: the walk is a real one —
  count its twenty questions of GitHub — and the record's subjects `gitlab` and `runner`
  are `held` with `held by hand — <the reason>`, where a run without it holds them for
  the forge's pin.

For **a run that waits for the build lock**, and one whose wait runs out, another shell
holds the lock while the drill starts — `build_wait_s` 5 in the copy for the second, so
that it gives up in seconds. The cache builder waits behind the same hold, which is the
other half of the proof:

    ( exec 8>>/run/lock/msa2-build.lock; flock 8; echo "a drill, pid $$" > /run/lock/msa2-build.lock; sleep 60 ) &

**What moves** is drilled with a repo of the drill's own: a folder on msa2's disk, named
in the copy of the roster as one more repo — its `url` the folder, its two token files any
file, since a folder asks for no login — with no box of its own, so the drill builds only
the six real systems, which a run of that morning has built already. In the folder: `git
init`, a `flake.nix` and a `flake.lock` taken out of a real repo's copy on msa2 and changed
as the drill needs, committed on `main`.

    cd /run/press-drill && git init -q -b main same && cd same
    git --git-dir /var/lib/manamesh-press/repos/wallbee.git show refs/prepared/<run>:flake.nix > flake.nix
    git --git-dir /var/lib/manamesh-press/repos/wallbee.git show refs/prepared/<run>:flake.lock > flake.lock
    git add -A && git -c user.name=drill -c user.email=drill@msa2 commit -qm "a drill"
    jq '.repos.same = (.repos.wallbee | .url = "/run/press-drill/same")' roster.json > r && mv r roster.json

- for **a repo where nothing moves**, the two files as a run's own commit has them
  (`refs/prepared/<run>`, as above): its lock stands at every tip already, and the repo gets
  the empty commit with the marker;
- for **two release lines**, the same with `nixos-26.05` changed to another branch
  nixpkgs has, in `flake.nix` and in the lock's `original`: the folder's nixpkgs is decided
  by itself, beside the real repos';
- for **an input that cannot be decided**, the lock's estate-lib given an address nothing
  serves, in `original` and in `locked`: the run names it in Nix's words, writes no lock in
  any repo and builds nothing.

**What a run remembers** is drilled with a walk by hand over the four repos' `main`, handed
the newest prepared update's commits as `known` («What moves: the pins», *a walk by
hand*), with two of the remembered recipes changed in `known/` first: one `hash` line
given another hash of the right shape — an image the store does not hold — and one
`imageDigest` line given another digest — an image nothing is remembered of. The walk then
downloads those two under the stall rule and answers every other moved image from the
memory, and `jq -r '.images[] | [.how, .name, (.why // "")] | @tsv' out.json` says which
was which. A whole run that remembers nothing is a drill in a state folder of its own
(below): its first run has no prepared run before it and downloads everything, and its
second downloads no image.

A view that is **short** needs msa2 to lack something a box would fetch, so it can be
fired only then — after a weekly cleanup, or before the first run that fetches. The drill
is the same command with msa2's own fetching cut off, which the view's question does not
use: `--setenv=NIX_CONFIG='substituters ='` beside `--setenv=HOME=/root`.

Then, as root, with the copy under `/run/press-drill/`:

    systemd-run --wait --collect --pipe --unit=press-drill \
      -p CPUWeight=20 -p IOSchedulingClass=idle -p MemoryHigh=32G -p MemoryMax=48G \
      --setenv=HOME=/root press-prepare --roster /run/press-drill/roster.json
    jq '{outcome, why}' /var/lib/manamesh-press-drill/runs/*/record.json

`--collect` matters: without it a transient unit that fails stays failed, and
`hosts_msa2` counts it. A second such start while the first runs is the refusal. Delete
the scratch folder and `/run/press-drill` afterwards: the folder's links hold systems in
the store.

**Part 3's suite** ([`test_live.py`](test_live.py)) runs on part 1's rig — its roster, its
state folder, its PATH — with a stand-in for systemd whose stop runs apart from the client
that started it, as systemd runs a unit, so that a run stopped or killed under the stop
leaves it going, writing its receipt as the stop's own program writes one. It fires a run by
hand and one carrying a staged update; each refusal of a start; every way the stop can go
wrong by name — a unit left running, failed or unread, a kept-up unit down by the receipt's
word and by the run's own read, a verdict that names nothing, a receipt missing, an earlier
stop's, of another schema or still in flight, a stop systemd would not start, one that did
not end within its bound, and a stop whose unit failed with a green receipt, judged by the
receipt; a run stopped and one killed under the stop; a crash; and the stop step on each of
its paths — exactly the units the receipt names started again, a second pass that starts
nothing, a unit that does not come back, a start that did not return in its bound, states
that cannot be read, a receipt and a record it cannot read, a run that never reached its
stop and a stop that never ran, a run in flight, a box going down, and a killed run recorded
`died` by it, or by the next start where no stop step ran. Also a run outside its own unit,
what the module hands over, a start that would walk a station the program has no code for,
and the prune, which asks no repo. Every box asked before anything stops — one unread, one
that does not stand on the staged update, which names the lift with `--anyway`, its pool
degraded or unread — each ending the run with nothing stopped. Each ending that holds — a box that
never goes down, is not back, comes back on another system or degraded, or whose pool never
comes; msa2 that never goes down, comes back on another system or past its time; the estate red,
or Gatus unread, at the bound — with its hold, `main` as it stood and a start refused under it,
and none for an ending before a send; a hold whose entry cannot be written; and part 3 walking
again from its start on the same update after a hold's lift. The reboots run on part 1's stand-in lane, which answers
from a box's next boot once it took a reboot: a box rebooted and read back; one that cannot be
read before, would boot another system, is not staged, or has its pool degraded or unread —
none of them rebooted; a reboot the lane or sudo refuses; one whose send drops and is read
back by the box's boot; a box that never goes down, one that does not come back, one back on
another system, one back with its pool degraded, and one whose pool is not there at first and
then is, or never is; a run killed, and one told to stop, while a box is away, and one killed
as its reboot is sent, the box still on its boot of before; a staged update
whose record names no system; a box with no `reboot` command; and the stop step waiting for
every box it sent a reboot, starting nothing while one is away, its record unread included.
Since #59 a whole run walks to `live` with nothing staged — box c, the rig's box after its own,
the wall's and the watch-tower's, rebooted after the green once its beat is waited, `main` found
open and nothing marked live — and with an update staged, every box read booted, the update
marked live by the run and `main` opened on the stand-in GitLab (test_stage.py's); the beat seen
on the band while the box waits it, with its flags, and no beat for any other box; box c not
back once its reboot went out, a hold with no dark-services words, and not ready at its own
station, `not live` with nothing sent; a record that holds it to no system, not rebooted;
`main` that does not open while its GitLab answers 502, a hold at `open`, which the hand's lift
then takes with the boxes read and the update marked live; and a GitLab that answers 502 a
while and then serves, waited for. test_stage.py fires the lift on a hold at `open` — a box not
booted keeps it — and the rule that reads the boxes there and nowhere else.
What no stand-in can show — the real stop under the real unit, a box's real safe stop and boot,
and its stop step on msa2's systemd — is proven on msa2 («Proven on msa2 (2026-11-23): part 3's
start and its stop»).

**Part 2's station** is drilled on a copy of the press's own state folder, so that it
has a prepared update to take without a run of part 1, which would ask GitHub. Part 2
itself asks no source for anything. The copy is the drill's state folder; the roster is
the unit's own with that folder in it:

    mkdir -p /run/press-drill && cp -a /var/lib/manamesh-press /var/lib/manamesh-press-drill
    jq '.state_dir = "/var/lib/manamesh-press-drill" | .fetch_retries = 1 | .fetch_wait_s = 5' \
      "$(systemctl show manamesh-press-prepare -p ExecStart --value \
           | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)" > /run/press-drill/roster.json

`main` moves in a home of the drill's own: a bare folder cloned from msa2's copy of a
repo, named in the roster as that repo's `url`, with a landing committed into it.

    cd /run/press-drill && git clone -q --bare /var/lib/manamesh-press-drill/repos/wallbee.git wallbee.git
    git clone -q wallbee.git wallbee && cd wallbee
    # … change what the drill needs, then:
    git -c user.name=drill -c user.email=drill@msa2 commit -qam "a drill's landing" && git push -q origin HEAD:main
    jq '.repos.wallbee.url = "/run/press-drill/wallbee.git"' ../roster.json > ../r && mv ../r ../roster.json

- for **a `main` that stands**, no landing at all: every repo is `own`, and every system
  is the path part 1 built. A repo whose real `main` has moved since the newest prepared
  run is given a home of the drill's own, as cloned: msa2's copy still holds the `main`
  the update was prepared on, until part 1 or part 2 reads that repo again;
- for **a `main` that moved beside the update**, a landing that changes a file the update
  does not, a line of the README: that repo is `made`, the others `own`. A box that
  stamps its commit into its system then builds another system than part 1's;
- for **a landing on the very lines**, one that changes a line the update moves — in
  `flake.lock`, the `rev` under an input the update moves, given forty other hex digits:
  the run ends not taken, `flake.lock` named, and nothing is built;
- for **a lock git merged**, a landing that moves an input the update leaves alone to
  another revision of its own history — the whole node, taken out of an older
  `flake.lock` of the repo with `jq`, so that the file keeps Nix's own layout. The merge
  goes through, the lock is read back, and the real `nix build` takes it;
- for **a repo it cannot read**, one repo's `token_file` names a file that holds a wrong
  token, as for part 1;
- for **a box that will not build**, one box's `attr` names an attribute its flake does
  not have. (One more box, as part 1's drill adds, is refused here before anything is
  read: the update was prepared for the boxes the press had.)
- for **a start that is refused**, the drill folder's `stands.json` given a hold with
  `jq '.hold = {box: "kopia", why: "a drill"}'`, or `live` naming the update a start would
  take, `jq --arg run <its run> '.live = {at: "2026-11-22T00:00:00Z", run: $run, by: "a drill"}'`,
  or the update named by a run that is not kept, or by one that did not end prepared.

Then, as root:

    systemd-run --wait --collect --pipe --unit=press-drill \
      -p CPUWeight=20 -p IOSchedulingClass=idle -p MemoryHigh=32G -p MemoryMax=48G \
      --setenv=HOME=/root press-stage --roster /run/press-drill/roster.json --update newest
    jq '{outcome, taken, why}' "$(ls -d /var/lib/manamesh-press-drill/runs-2/* | tail -1)"/record.json

The drill builds under msa2's real build lock and takes turns with the cache builder and
a run of part 1; the press's own lock is the copy's, so the real press is not held. The
wall sees nothing of it. Delete `/var/lib/manamesh-press-drill` and `/run/press-drill`
afterwards: the folder's links hold systems in the store.

**Part 2's gates** are drilled on a project of the drill's own, `architecture/press-drill`
on the forge: private, nothing deploys from it and no box reads it. It is a flake with no
inputs whose one output builds in a second, and a gate that files on its `main` decide:
`gate.txt` says `green` or `red`, `sleep.txt` how many seconds the gate takes, and a file
`after.txt` gives a merge request's gate a second job that runs that many seconds once
the first has ended, red or green. The drill's roster holds that one repo and one box, so
a run pushes, opens and closes there alone and the four real repos see nothing of it.

The drill mints a token of its own and revokes it afterwards — `update-press`, Maintainer,
`api`, as the real ones are. It goes from the API's answer through a pipe into a file
that is root's alone on msa2, and reaches no command line and no screen:

    printf '%s' '{"name":"update-press","scopes":["api"],"access_level":40,"expires_at":"<a week on>"}' \
      | glab api -X POST projects/architecture%2Fpress-drill/access_tokens -H 'Content-Type: application/json' --input - \
      | jq -r .token | ssh root@msa2 'umask 077; mkdir -p /run/press-drill; cat > /run/press-drill/token; echo update-press > /run/press-drill/user'

The roster is the unit's own, with the drill's repo and box in place of the estate's and
shorter waits:

    jq '.state_dir = "/var/lib/manamesh-press-drill" | .fetch_retries = 1 | .fetch_wait_s = 5
        | .repos = {drill: {url: "https://forge.manamesh.org/architecture/press-drill.git", branch: "main",
            token_user_file: "/run/press-drill/user", token_file: "/run/press-drill/token",
            api: "https://forge.manamesh.org/api/v4", project: "architecture/press-drill",
            merge_token_file: "/run/press-drill/token", open: {push: 40, merge: 40}, gated_main: false}}
        | .boxes = [{name: "drill", repo: "drill", attr: "packages.x86_64-linux.default", own_store: true,
                     lane: ["/run/press-drill/lane", "drill"]}]
        | .pins.same = [] | .copies = {}
        | .gates.poll_s = 5 | .gates.quiet_s = 300 | .gates.ceiling_s = 900' \
      "$(systemctl show manamesh-press-prepare -p ExecStart --value \
           | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)" > /run/press-drill/roster.json

Part 1 runs once on that roster first (`press-prepare --roster …`, as above) and prepares
an update that moves nothing: the repo's empty commit with the marker. That walk asks
GitHub nothing — the rules' own repo has no tree in it, so every subject of theirs is
held. Then part 2, `press-stage --roster /run/press-drill/roster.json --update newest`,
once for each:

- for **a green gate on an empty commit**, the project as it stands;
- for **a red gate**, `red` in `gate.txt`, committed on the project's `main`. Every commit
  there moves `main`, so the run makes the empty commit again on the new tip;
- for **a job that failed while its pipeline still runs**, `red` and an `after.txt` of 90:
  the run ends at the failed job and cancels the pipeline;
- for **a `main` that moves under a gate**, `sleep.txt` at 60, and a commit pushed to the
  project's `main` once the run's record names its gate's pipeline: the run takes the
  update again and its merge request gets the new commit;
- for **a run that was killed**, `systemctl kill -s KILL press-drill` while its gate runs,
  and then the next start, which closes what it left;
- for **a stop**, `systemctl stop press-drill` while its gate runs;
- for **a token the GitLab does not take**, and **one that is not on the box**, a copy of
  the roster whose `merge_token_file` names a file with other words in it, or no file.

What each left is read from the forge's own side as well:

    glab api "projects/architecture%2Fpress-drill/merge_requests?state=all&per_page=5" | jq -c '.[] | {iid, state, sha}'
    glab api "projects/architecture%2Fpress-drill/pipelines?per_page=5" | jq -c '.[] | {id, status, source, ref}'
    git ls-remote --heads https://forge.manamesh.org/architecture/press-drill.git

The branches are asked of git and not of the API's list of them, which answered `main`
alone five seconds after a branch had been pushed again (2026-11-17); the branch asked
by name was there. Afterwards the two folders are deleted and the token revoked:
`glab api -X DELETE projects/architecture%2Fpress-drill/access_tokens/<id>`.

**Part 2's merge** is drilled on both drill projects at once, one on each GitLab:
`architecture/press-drill` on the forge and its twin of the same path on msa2's GitLab
(`gitlab.manamesh.org`), which holds the same files and is gated by nixci's runner there.
The drill's roster holds the two as two repos, each with one box, and says `merge`, so a
run merges in both and closes both — and the four real repos see nothing of it.

Each project gets a token of the drill's own, as for the gates, the forge's as above and
the twin's with `--hostname gitlab.manamesh.org` into `/run/press-drill/token-msa2`. The
twin gets a second one that may not merge — the same call with `"access_level":30`, a
Developer's, into `/run/press-drill/token-msa2-dev`: it reads the project and its rules,
pushes the press's branch and opens and closes a merge request, and its merge would be
answered `401`. The roster is the unit's own with the two repos in place of the estate's:

    jq '.state_dir = "/var/lib/manamesh-press-drill" | .fetch_retries = 1 | .fetch_wait_s = 5
        | .through = "merge" | .merge.away_s = 120
        | .repos = {
            forge: {url: "https://forge.manamesh.org/architecture/press-drill.git", branch: "main",
              token_user_file: "/run/press-drill/user", token_file: "/run/press-drill/token",
              api: "https://forge.manamesh.org/api/v4", project: "architecture/press-drill",
              merge_token_file: "/run/press-drill/token", open: {push: 40, merge: 40}, gated_main: false},
            twin: {url: "https://gitlab.manamesh.org/architecture/press-drill.git", branch: "main",
              token_user_file: "/run/press-drill/user", token_file: "/run/press-drill/token-msa2",
              api: "https://gitlab.manamesh.org/api/v4", project: "architecture/press-drill",
              merge_token_file: "/run/press-drill/token-msa2", open: {push: 40, merge: 40}, gated_main: false}}
        | .boxes = [{name: "forge", repo: "forge", attr: "packages.x86_64-linux.default", own_store: true,
                     lane: ["/run/press-drill/lane", "forge"]},
                    {name: "twin", repo: "twin", attr: "packages.x86_64-linux.default", own_store: true,
                     lane: ["/run/press-drill/lane", "twin"]}]
        | .pins.same = [] | .copies = {}
        | .gates.poll_s = 5 | .gates.quiet_s = 300 | .gates.ceiling_s = 900' \
      "$(systemctl show manamesh-press-prepare -p ExecStart --value \
           | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)" > /run/press-drill/roster.json

Each box names a lane, a path that a run to `gates` or `merge` never starts («part 2's
boxes», below, writes that file). Both boxes say `own_store`: a box that does not is asked
for a view of its own, the
drill's package fetches nothing, and part 1 ends `not prepared` on a view it could not
read. Part 1 prepares on that roster first, as for the gates, then part 2,
`press-stage --roster /run/press-drill/roster.json --update newest`, and after every run
that closed `main`, the lift: `press-stage --roster /run/press-drill/roster.json --lift`.
One prepared update serves every drill: a run after a merge finds `main` moved and makes
the empty commit again on its tip. The drill's own `stands.json` is the copy's, so the
wall and `tools/estate-sync.sh` see nothing of it. A drill that ends `held` fails its own
unit, `press-drill`, which `--collect` takes away again.

- for **the merge and the closing**, the two projects as they stand. Read from each
  GitLab's side afterwards: `main`'s tip is the commit the run pushed, the merge request
  is `merged`, and the rules are the covering one alone. Then, with Daniel's own login, a
  merge and a push that must be refused — that is the other side of the closing:

      glab api --hostname <host> projects/architecture%2Fpress-drill/protected_branches \
        | jq -c '.[] | {name, push: [.push_access_levels[].access_level], merge: [.merge_access_levels[].access_level]}'
      git push https://<host>/architecture/press-drill.git <any commit>:main     # refused

- for **the lift**, the command above: each project's rules are again the one rule named
  `main`, at Maintainers for both;
- for **a token that may not merge**, a copy of the roster in which the twin's
  `token_file` and `merge_token_file` name that token: the gates are green, the twin's
  GitLab says of its merge request that this token may not merge it, and the run ends
  there by name with nothing merged in either project — whichever box comes first;
- for **a hold**, which is also **a token its GitLab stops taking under the merge**: a
  copy of the roster whose `merge_token_file` for `twin` names a copy of the twin's
  token, and beside the run a loop on msa2 that reads the drill's newest record ten
  times a second and puts other words into that copy the moment the record says
  `"entry": "closed"` — written after every check and before the first merge is sent.
  The forge's project merges on its own token and is closed; the twin's merge and the
  read after it are refused. The run ends `held`, a start is then refused with the
  hold's reason, and the lift opens the forge's project again and takes the hold away.
  The twin's merge request and branch stay until the next start, which closes them;

      cd /var/lib/manamesh-press-drill/runs-2 && before=$(ls | tail -1)
      cp /run/press-drill/token-msa2 /run/press-drill/token-msa2-swap
      ( for _ in $(seq 9000); do sleep 0.1; r=$(ls | tail -1)
          [ "$r" != "$before" ] && [ "$(jq -r .entry "$r/record.json" 2>/dev/null)" = closed ] \
            && { echo wrong > /run/press-drill/token-msa2-swap; break; }; done ) &

- for **a `main` that does not stand open as declared**, a rule added by hand before the
  run, with Daniel's login: `m*` at Maintainers on one project, which the run names and
  leaves — it is removed by hand afterwards — or `main*` at `No one` beside the rule
  `main`, which is a closing cut short: the run names the lift, and the lift finishes it;
- for **a project that does not merge fast-forward**, the twin's `merge_method` set to
  `merge` by hand, and set back afterwards.

Afterwards both projects' rules are read back as the one rule named `main`, the two
folders are deleted and the three tokens revoked.

**Part 2's wait for the estate's own gate** is drilled on the same two projects, with the
merge's roster and tokens and one line more: the forge's project is the one whose boxes
wait for its own gate on `main`, as the estate's own repo is, so the twin merges only once
the forge's gate on `main` has passed for the merged commit (Daniel, 2026-11-23). No box
is asked: the roster still says `merge`, and the wait is the merge's own.

    jq '.repos.forge.gated_main = true | .stage.ceiling_s = 600' \
      /run/press-drill/roster.json > /run/press-drill/roster-wait.json

Part 1 prepares on it first, as for the merge, then part 2,
`press-stage --roster /run/press-drill/roster-wait.json --update newest`, and the lift
after every run:

- for **the wait, and the gate that passes**, `sleep.txt` at 90 on the forge's project:
  the forge merges and is closed; the twin's merge request is a draft again and its `main`
  stands while that gate runs, and the drill's record counts `1 of 2` at its merge
  station with `waiting for forge's gate` as its headline. Once it has passed the twin is readied, read again and
  merged: its `merged_at` comes after the forge's `main_gate_at` in the record, as on both
  GitLabs;
- for **a red gate on `main`**, a commit on the forge's project that adds `main.txt` with
  `red`: its gate fails for a push to `main` and passes for a merge request, so the run's
  gates are green, the forge merges, and the pipeline GitLab makes for the merged commit
  on `main` is red. The run ends `held` at `forge's gate on main` with that pipeline's
  address and the twin never merged — its merge request closed, its `main` where it was,
  its rules the one rule named `main` — and the lift opens the forge's project alone. The
  file is taken out again afterwards;
- for **a gate slower than the clock**, `.stage.ceiling_s = 60` and `sleep.txt` at 300
  (the merge requests' gates take as long, inside `gates.ceiling_s`): a minute after the
  forge's merge the run ends `held` at `forge's gate on main`, `did not pass within 60 s
  of the first merge`, the twin never merged.

**Part 2's boxes** are drilled on the same two projects, with the merge's roster and
tokens, and a lane of the drill's own for each of its two boxes: no real box is asked. The
roster says `stage`, the lane each box names prints a file, and the forge's project is the
one whose boxes wait for its own gate on `main`, as the estate's own repo is:

    cat > /run/press-drill/lane <<'LANE'
    #!/bin/sh
    # A drill's lane: what the drill wrote for this box, or — with no file — a box that is away.
    [ -e "/run/press-drill/lanes/$1" ] || { echo "ssh: connect to host drill port 22: Connection timed out" >&2; exit 255; }
    cat "/run/press-drill/lanes/$1"
    LANE
    chmod +x /run/press-drill/lane && mkdir -p /run/press-drill/lanes
    jq '.through = "stage" | .stage.poll_s = 5 | .stage.ceiling_s = 600
        | .repos.forge.gated_main = true' \
      /run/press-drill/roster.json > /run/press-drill/roster-stage.json

A box "stages" when the drill writes its file. What the file must name is in the run's
record once the update is merged — each repo's commit, and the system msa2 built for each
box — so a loop beside the run writes it then, as the hold's drill swaps its token. It
waits for every repo to say `merged`: the run's own `merged` is written when a run ends.

    says() {  # says <box> [key=value…] — the lane's lines for a box, with these said otherwise
      box=$1; shift
      for line in booted=/nix/store/before profile=/nix/store/before boot_id=1 staged= staged_top= \
          applied=0000000000000000000000000000000000000000 quarantined= failed= pool=none; do
        for over in "$@"; do [ "${over%%=*}" = "${line%%=*}" ] && line=$over; done
        echo "$line"
      done > "/run/press-drill/lanes/$box.new" \
        && mv "/run/press-drill/lanes/$box.new" "/run/press-drill/lanes/$box"
    }
    mkdir -p /var/lib/manamesh-press-drill/runs-2 && cd /var/lib/manamesh-press-drill/runs-2
    before=$(ls | tail -1)
    ( for _ in $(seq 9000); do sleep 0.2; r=$(ls | tail -1); [ "$r" != "$before" ] || continue
        [ "$(jq -r '[.repos[].merged] | length > 0 and all(. == "merged")' "$r/record.json" \
             2>/dev/null)" = true ] || continue
        for box in forge twin; do
          c=$(jq -r ".repos.$box.commit" "$r/record.json"); t=$(jq -r ".boxes.$box.system" "$r/record.json")
          says $box "staged=$c" "staged_top=$t" "profile=$t"
        done; break; done ) &

Then part 2 on that roster, as for the merge.

- for **every box staged**, the loop as above: the run ends `staged`, the drill's
  `stands.json` names the staged update and the run that staged it, both projects' rules
  are the covering one alone, and a second start is refused with `an update is staged
  already`. `press-stage --roster /run/press-drill/roster-stage.json --boxes` then holds
  each box to that update. A box whose file says `applied=<its commit>` and `booted` and
  `profile` as its system counts as well, as `runs it already`;
- for **the lift with an update staged**, `--lift` on that roster while the lanes still
  say `staged`: nothing opens, and both boxes are named. Then each lane's file is given
  `booted=<its system>`, `applied=<its commit>` and an empty `staged`, and the lift marks
  the update live and opens both projects. `--lift --anyway` in place of the second step
  opens them and marks nothing live;
- for **a failure with a name**, the loop writes one box's file with
  `quarantined=<its commit>` in place of the three staged lines — or `staged_top` and
  `profile` naming another path, or `applied=<its commit>` alone, or
  `failed=<its commit> stage 2 2026-01-01T00:00:00Z exit-code/exited/1`: the run ends
  `held` at that box within one pass, the other box's station is done or waits again, and
  the lift takes the hold away;
- for **one failed try, then the second**, the same `failed=` line with `1` first — the
  run goes on asking — and with `2` a minute later;
- for **a box that does not stage**, no file for one box and `.stage.ceiling_s = 60`: the
  box is unread at every pass, said once, and at the minute the run ends `held` at it
  with `did not stage`. A box whose file never changes ends the same way, with what it
  last said;
- for **a red gate on `main`**, as under «Part 2's wait for the estate's own gate»: the
  run holds at the merge, before any box is asked, and the twin is never merged;
- for **a run stopped while it reads the boxes**, `systemctl stop press-drill` once one
  box's file says `staged`: the run ends `stopped` with a hold at `the boxes' stage` that
  names the boxes that had staged, and a box whose file is written afterwards shows as
  staged in `--boxes`;
- for **a run killed there**, `systemctl kill -s KILL press-drill`: its record stays
  `running`, the entry says `main` closed with neither a hold nor a stage, `--boxes` holds
  each box to that run's update and says the run has not ended or died there, the next
  start is refused with `main is closed by the press and no update is staged`, and the
  lift opens both projects.

Afterwards both projects' rules are read back as the one rule named `main`, the folders
are deleted and the tokens revoked, as for the merge.

**The row, fired for real.** A drill on a state folder of its own never reaches the row,
which reads the real one. To turn the row red and green again, the roster keeps its
`state_dir` and one repo gets a wrong token: the run then lands among the real runs, not
prepared, and is kept its seven days like any other. **It pages**, by mail and ntfy, once
red and once resolved, so say so first.

    mkdir -p /run/press-drill && echo wrong > /run/press-drill/token
    jq '.fetch_retries = 1 | .fetch_wait_s = 5 | .repos.wallbee.token_file = "/run/press-drill/token"' \
      "$(systemctl show manamesh-press-prepare -p ExecStart --value \
           | grep -o '/nix/store/[^ ;]*-press-roster.json' | head -1)" > /run/press-drill/roster.json
    systemd-run --wait --collect --pipe --unit=press-drill \
      -p CPUWeight=20 -p IOSchedulingClass=idle -p MemoryHigh=32G -p MemoryMax=48G \
      --setenv=HOME=/root press-prepare --roster /run/press-drill/roster.json
    systemctl start manamesh-press-report     # the drill's unit has no reporter behind it
    systemctl start manamesh-press-prepare    # the real run: prepared, and the row is green
    rm -rf /run/press-drill

The reporter's other verdicts are fired in its suite ([`test_report.py`](test_report.py)),
which asks the real `systemd-analyze` and pushes to a real server on the build's loopback.

**A hold's page, fired for real.** Every way a page can go is fired in the same suite,
against a stand-in ntfy on the build's loopback. To page the phone itself without holding
the press, the reporter is handed a state folder of the drill's own, holding a hold that
says it is a drill, and a push address nothing listens on, so the real row is left alone.
**It pages**, once, so say so first:

    mkdir -p /run/press-drill /var/lib/manamesh-press-drill
    cp -a /var/lib/manamesh-press/status.json /var/lib/manamesh-press-drill/
    start=$(systemctl show manamesh-press-report -p ExecStart --value)
    report=$(echo "$start" | grep -o '/nix/store/[^ ;]*/bin/press-report' | head -1)
    jq '.state_dir = "/var/lib/manamesh-press-drill" | .push_url = "http://127.0.0.1:9/external"' \
      "$(echo "$start" | grep -o '/nix/store/[^ ;]*-press-report.json' | head -1)" > /run/press-drill/report.json
    jq '.main = "closed" | .hold = {box: "nas", at: (now | todate), lift: "manamesh-press lift",
          why: "a drill of the press'"'"'s page for a hold: nothing is held, and nothing waits for a lift",
          run: {part: 2, id: "drill"}}' \
      /var/lib/manamesh-press/stands.json > /var/lib/manamesh-press-drill/stands.json
    # A door that takes no page answers 413, and the pass says so:
    jq '.pages_url = "https://ntfy.manamesh.org/press-drill"' /run/press-drill/report.json > /run/press-drill/refused.json
    "$report" --config /run/press-drill/refused.json
    "$report" --config /run/press-drill/report.json      # pages, and says the id ntfy gave it
    "$report" --config /run/press-drill/report.json      # pages nothing: the hold was paged
    rm -rf /run/press-drill /var/lib/manamesh-press-drill

Read it back on the topic (the first command of «A hold's page») and on the phone.

**Part 3's holds, fired for real** ([[press-holds-at-a-box]]). Each is a run by hand with
nothing staged, so `main` stays open, and each pages as a press does. A hold that stands makes
`tools/estate-sync.sh` say WARN, which holds every other landing, so it is lifted once read back
(`manamesh-press lift`). Nothing of the estate's own fakes a box: its own loader does it, by
systemd-boot's one-shot variables, which the boot that reads them consumes — `bootctl status`
says whether a box's loader has them (`One-shot entry control`, `One-shot menu timeout control`).

- **A box that comes back on another system**: its loader pointed once at the generation before
  its current one, read first — `bootctl list` for the entries, `nix store diff-closures
  /nix/var/nix/profiles/system-<N-1>-link /run/current-system` for what differs — then, on nas,
  `old=$(entry <N-1>) && bootctl set-oneshot "$old"`, the entry found by its contents as
  `docs/runbook-reboot-round.md`, «One try at a new kernel», finds it (26.11 names an entry by a
  hash of what it holds; 26.05 named it `nixos-generation-<N-1>.conf`). The run holds at nas, `booted another
  system`, and its stop step starts msa2's services; nas runs that generation until part 3's next
  run, after the lift, reboots it onto its own default.
- **A box that does not come back**: its loader told to wait at its menu longer than the reboots'
  20 minutes — on kopia, `bootctl set-timeout-oneshot 1380` — once a plain safe-stop reboot with a
  short wait has shown, timed, that it counts down. The run holds at kopia, `not back in 20 min`;
  its stop step keeps msa2's services dark and fails; kopia boots by itself when the wait is over,
  and a hand starts what the stop stopped:
  `systemctl start -- $(jq -r '.units | keys[]' /run/manamesh-stop-pods.json)`.
- **An estate that does not turn green**: the hello pod, the estate's clean red
  ([`../services.nix`](../services.nix)), stopped right after msa2's boot, while the estate is
  still far from green, and started again once the run has held at `green`, 50 minutes on — the
  mesh's handshake canary read green first, for hello is a pod with a mesh identity of its own and
  its start needs a new connection brokered. Reds the outage itself left — a check that ran while
  the services were off, a failed unit from msa2's boot («What it cannot see») — are read and
  cleared first, so that the hold names the red that was planted.

## Proven on msa2 (2026-11-14)

- **The first run** read the four repos in under ten seconds and ended `prepared` after
  1 min 51 s: 34 paths fetched, all from cache.nixos.org, 350 MB on the wire, 452 small
  derivations built, 2.9 GiB of memory at its peak.

  | Box | Fetched | Built | Took | The system's closure |
  |---|---|---|---|---|
  | nas | 5 | 157 | 14 s | 1.7 GiB |
  | kopia | 4 | 55 | 7 s | 1.7 GiB |
  | msa2 | 0 | 0 | 0 s | 122.2 GiB |
  | nixci | 0 | 28 | 7 s | 3.4 GiB |
  | wallbee | 24 | 116 | 61 s | 5.3 GiB |
  | forgebee | 1 | 96 | 10 s | 7.7 GiB |

- **A second run** fourteen minutes after the first, with nothing moved but msa2's own
  system, ended `prepared` in 11 s. Both runs are kept side by side, and msa2's copy of
  a repo keeps the first run's commit although `main` has moved on.
- **Each of the six system paths is the path that box was running**, in both runs, read
  on the six boxes right after: every box sat on its repo's `main` that evening. msa2 builds from a
  bare copy of the repo at the commit's hash, a box from its own checkout, and they
  arrive at the same system.
- **The sad paths, in one drill**: wallbee's repo handed a wrong token was `unread` after
  two tries, with the forge's own words (`HTTP Basic: Access denied`), and its box
  `skipped`; a box named `nobox` was `failed`, with Nix's (`does not provide attribute`);
  forgebee beside them was read and built, at the path of the real run; the run ended
  `not prepared` and its unit clean. A second start during it was refused by the first
  run's name and wrote nothing.
- **Not fired on the box**, only in the suite: a stop — under systemd the build is
  signalled together with the program, where the suite signals the program alone — a
  crash, a run that died, and the deleting of runs older than seven days, which has
  nothing to delete until a week of runs exists.

## Proven on msa2 (2026-11-15): each box's own view

- **The first run with the views**, `20261115T010810Z`, ended `prepared` in 43 s.

  | Box | Would build | Would fetch | Of that, msa2 held | Fetched in this run | Kept, with its closure |
  |---|---|---|---|---|---|
  | nas | 389 | 490 | 487 | 3 | 2.1 GiB |
  | kopia | 348 | 489 | 489 | 0 | 2.0 GiB |
  | nixci | 373 | 703 | 703 | 0 | 3.6 GiB |
  | wallbee | 406 | 885 | 885 | 0 | 5.8 GiB |
  | forgebee | 387 | 536 | 536 | 0 | 8.0 GiB |

  The three paths were go 1.26.10 and systemd-boot, fetched from cache.nixos.org
  (59.3 MiB), and the Go modules of `sops-install-secrets`, fetched at their origin: the
  fetch was asked first what it would build, answered itself alone, and ran. Every box
  lacked the same three, read by hand an hour earlier. nas is first in the order and met
  them, so the four boxes after it found them on msa2. msa2's own entry says `own store`.
- **A second run** three minutes later ended `prepared` in 12 s: every view read, all of
  it from msa2, nothing fetched, and the same list gave the same store file.
- **Each of the six system paths is still the path that box runs**, read on the six boxes
  after the second run.
- **From the other side, on kopia.** kopia's whole list, 489 paths, was fetched for real
  into an empty scratch store on kopia, with kopia's own Nix settings: 507 paths with
  their closure, 2.0 GiB in 8 s, every one `from 'http://100.94.12.253:5000'` and none
  from cache.nixos.org — the Go modules among them, which no key signs. The same command
  on the same seat, asked for one path msa2 had built itself, answered `ignoring substitute
  … as it's not signed by any of the keys in 'trusted-public-keys'` and took that path
  from cache.nixos.org. kopia's own store lacked 17 of the 489.
- **The weekly cleanup, asked and not run.** `nix-store --gc --print-dead` on msa2 says
  what a cleanup would delete and deletes nothing; it takes about a minute. Before the
  run it named 2,418 paths. After the run it named none of the 1,102 paths the five links
  keep — and 89 of those, 157 MiB of build tools (binutils, a gcc wrapper, gnumake,
  patchelf), had been on its list before the run. `nix-store --query --roots` names the
  five links as the only thing that keeps go on msa2.
- **The sad paths, fired on msa2** with the landed program, two boxes and a state folder
  of its own:
  - *short* — msa2's own fetching cut off, before any run had fetched: both views
    `short` with three paths left each — go and systemd-boot `msa2 could not fetch it`,
    the Go modules `fetching it would have msa2 build 752 derivations beside the fetch`
    — the run `not prepared`, its unit clean, nothing fetched, and what msa2 did hold
    kept all the same.
  - *unread* — the cache an address nothing serves: both views `unread` in Nix's own
    words, no number recorded, the run `not prepared`, its unit clean. The view's log
    holds what Nix made of it: exit 0, and "these 5069 derivations will be built".
- **Not fired on the box**, only in the suite: a list that cannot be kept, a path msa2
  holds only as its own build, a stop while a view is read, and a fetch whose hash sits in
  structured attributes.
- **A real cleanup, started by hand** — Daniel did not wait for Monday's: `systemctl
  start estate-gc.service` on msa2, 2026-11-15 10:29:41Z, the unit the timer starts. In
  104 s it deleted 101 system generations and 5,606 store paths, 24.3 GiB, and ended
  clean.
  - Asked just before, the collector named 2,335 paths, none of them among the 1,102 the
    ten links kept. After it all 2,335 were gone and all 1,102 were held, every link whole.
  - A gcc wrapper, a gnumake, a stdenv and a binutils wrapper that no list kept were
    deleted; a gcc wrapper, a gnumake, a stdenv and a binutils wrapper that a list kept
    were not. go, systemd-boot and the Go modules stayed, kept by the links and by nothing
    else.
  - A run of part 1 right after it, `20261115T103212Z`, was `prepared` in 32 s with every
    view all from msa2 and nothing to fetch.
  - That run's first build did fetch one path from cache.nixos.org, 207 MiB: a nixpkgs
    tree manamesh's flake is evaluated from, which the cleanup had deleted. It is msa2's
    own need and on no box's list («What it cannot see»).

  To read any later cleanup the same way:

      cd /var/lib/manamesh-press/runs
      for link in */needs/*; do
        nix-store --check-validity $(nix-store --query --references "$link") || echo "LOST: $link"
      done
      jq '{finished_at, nix: (.nix | {status, store_paths_deleted, freed_mib})}' /var/lib/estate-gc/receipt.json

  The loop names nothing while every list is whole.

## Proven on msa2 (2026-11-15): the status, the schedule and the row

- **The status, in flight and after.** A run started by hand at 12:04:58Z was read a second
  later: `newest` was that run, `running`; `finished` and `prepared` were the run of
  10:32Z; `process` named a boot, a pid and a start tick, and `alive()` said yes. The run
  ended `prepared` 27 s after its start, and the file then named it three times, with no
  process.
- **The timer.** After the landing, `manamesh-press-prepare.timer` was loaded and waiting
  for Mon 2026-11-16 06:45:00 UTC. The landing itself started no run: a timer that is new
  waits for its first time.
- **The row's first push.** Gatus took the config with the row at 13:00:58Z — 42 push rows
  where it had 41 — and answered `endpoint not found` for it until the reporter, started
  by hand, pushed green at 13:01:16Z.
- **Red, in a run's own words.** A run in the real state folder with wallbee's token made
  wrong («Firing its sad paths») ended `not prepared` in 26 s with its unit clean. The
  status kept the earlier run as `prepared`. The reporter pushed red at 13:01:58Z with the
  forge's own answer, `HTTP Basic: Access denied`, and Gatus paged in the same second, by
  mail and by ntfy.
- **Red, for a run that ended without a word.** A second run in the real state folder was
  killed three seconds in, with `systemctl kill -s KILL` on its unit. The status went on
  saying `running` and naming its process. The reporter pushed `run 20261115T130213Z ended
  without a word` at 13:02:16Z. Gatus sent nothing for it: the row was red already.
- **Green again, with no hand on the reporter.** `systemctl start manamesh-press-prepare` at
  13:02:43Z recorded the killed run as `died` and ended `prepared` in 18 s. The run's unit
  poked the reporter itself, which pushed green at 13:03:02Z, and Gatus sent its resolve by
  mail and ntfy. One page and one resolve in all.
- **Overdue, on the box and pushed to nowhere,** so the row was not touched: the reporter
  with the unit's own config, a schedule of every ten seconds and no grace said `no run
  started at its time — one was due 2026-11-15T13:03:10Z`, of a run that had ended at
  13:03:01Z; with the hour's grace it said green. Handed a line with no zone it refused,
  exit 2.
- **Found by it:** a run that was both not prepared and overdue said only the first on the
  live row, the forge's long answer having filled the line. The reporter now cuts a reason
  in someone else's words to the room the other faults leave.
- **Not fired on the box:** the timer's own first run, due the morning after; a time caught
  up after a boot; a changed schedule line on the live timer; the heartbeat's own red after
  two hours of silence; and a red pushed inside Gatus's nightly mute, which by Gatus's
  rule and the backups' precedent pages at the first push after 07:00 UTC. That one is
  read from Gatus's config and ADR-0033, never yet seen on this row.

## Proven on msa2 (2026-11-15): the entry, the menu and the old press's units

- **The entry, before any writer had run.** After the landing the feed said `press` was null,
  with `press entry not read (No such file or directory)` in its `degraded`. The reporter,
  started by hand at 18:31:02Z, wrote the entry, and the hub's feed carried it six seconds
  later with nothing in `degraded`.
- **The entry across a run.** A run started by hand at 18:31:24Z was on the hub's feed as
  `running`, row 1 `part 1 is running`, at the feed's 18:31:29Z collection; at 18:31:59Z it
  was `prepared`, part 1 would start again, and the prepared update was that run. Read from
  NixMain off the hub, with no login on msa2.
- **A second start while a run is in flight.** During a run begun at 18:32:55Z, `press-feed
  --answer 1` said `part 1 is running`, and the unit's own command line, run by hand with
  the unit's roster, said `refused: part 1 is running (run 20261115T183255Z, pid 641518) —
  this start did nothing` and exited 0: twelve runs kept before it and twelve after. The run
  ended prepared at 18:33:13Z, and in that second the reporter pushed green and wrote the
  entry anew.
- **The daemon, after its landing.** `update-control` came back three seconds after it was
  stopped, with its self-test's 10 of 10. `/healthz` 200; the retired `/v1/press` 404; the
  verb with no bearer 401. Through the hub from NixMain: the old route 404, a GET on the new
  one 405, a POST with no `Origin` 403, a part 4 that does not exist 404.
- **At the wall.** The wall had reloaded onto the new page by itself. One tap on the chip
  opened the menu with this folder's real entry in it. Two taps on row 1, at 19:01:47.7Z and
  19:01:49.3Z: the row said `started ✓`, the daemon's journal said `part 1 —
  manamesh-press-prepare.service started` at 19:01:49Z, and run `20261115T190149Z` began in
  that second. Ten seconds on the row read `part 1 is running`, `not now`. The taps were the
  agent's, through wallbee's kiosk session (`wlrctl`), read back with `grim`.
- **Each answer of the live daemon, once,** asked on msa2 with the bearer the hub adds:
  part 1 with nothing running, 202, and run `20261115T190226Z`, prepared at 19:02:43Z; part 1
  again two seconds on, 409 `part 1 is running`, and no second run — fourteen kept where
  thirteen had been; parts 2 and 3, 409 `not built yet`.
- **The old press, after its landing.** On msa2 at 19:17:29Z systemd knew neither
  `manamesh-update.service` nor `manamesh-update-resume.service` — `LoadState=not-found`,
  and `systemctl cat` found no file — and `update-press` was on no PATH. Its three
  credentials were still rendered, root's alone, and kopia's and nixci's host keys still
  pinned; `/var/lib/manamesh-update/` was as its last run had left it. No unit had failed
  and `hosts_msa2` was green. The hub's feed named four watched units where it had named
  six, with the old press's last record beside them still.

      systemctl show manamesh-update.service -p LoadState --value    # on msa2: not-found

- **The menu's times, on the wall's clock.** Read on the wall after the menu had landed:
  it said `the update prepared today 18:33` under a clock at 20:00 — the browser's zone,
  on a box that runs in UTC. After the fix and the wall's own reload, at 19:22:59Z, it said
  `the update prepared today 20:02` and `last ran today 20:02 · prepared` for the run that
  ended 19:02:43Z, under a clock at 20:22.
- **Not fired on the box:** a run that is killed, whose row would have paged — the suites
  kill a real run and a real pass of the reporter writes `died`; an entry the reporter
  cannot write; a power cut under a run, after which the entry is behind until the
  reporter's first pass; and the menu's faults — a daemon that cannot have its check — which
  `check.py` and the daemon's suite fire. The timer's own first run is still to come.

## Proven on msa2 (2026-11-15): the walk

After the landing that had a run write its walk (!1692, `e0efa2dd`; msa2 applied by
22:07:09Z):

- **Where the press stands was seeded once.** `/var/lib/manamesh-press/stands.json` was
  there after the switch with when the estate last went live — 2026-11-09T00:27:50Z, no
  run. The reporter's next pass, at 22:07:12Z, put it on the entry as `stands.live`, and
  the hub's feed carried it eight seconds later.
- **A real run walked its eight stations,** started by hand at 22:07:34Z and read in the
  entry on msa2 five times a second: `repos`, then `build-nas`, `build-kopia`,
  `build-msa2`, `build-nixci`, `build-wallbee`, `build-forgebee`, each running and then
  done, then `views`, and `prepared` at 22:08:00.7 — twenty-six seconds. Its record
  carries the walk: `repos` took 2 s and read `4 of 4`, the boxes 4, 2 and 1 s and three
  under a second, `views` 16 s and `5 of 5`. No station has a usual length yet: it was the
  first run that walked, and three are needed.
- **The hub was told as it went.** Asked once a second from a station, `/api/host` showed
  the run at `repos`, at `build-kopia`, at `views` and prepared with all eight done — four
  of the run's eleven writes, since hoststats collects every five or six seconds.
- **A run from before runs walked has no stations,** and none of another run's: the
  entry's `run.acts` was `null` for it until the new run started.
- `services_press-prepare` was green at 22:08:00Z through the unit's own poke of the
  reporter; `update-control` restarted with the landing, two seconds between its stop and
  its start; no unit failed.

What was not seen that hour is in the section below, after the first of them: a run that
goes on past a repo it could not read.

## Proven on msa2 (2026-11-15): a run that did not end prepared, on the wall

The drill of «The row, fired for real», after the landing that built the wall's band
(!1699, `23d87f84`; msa2 applied by 22:55:55Z) — with Daniel's leave for the one page it
costs, and said to him before it was fired:

- **A run went on past a repo it could not read.** Started at 22:59:02Z with wallbee's
  token made wrong, on the real state folder. `repos` went bad after two tries, with the
  forge's own words and `1 of 4 unread: wallbee`; nas, kopia, msa2 and nixci were built,
  wallbee was passed over, forgebee was built, and the views were read, `4 of 5`. It ended
  `not prepared` at 22:59:37Z, thirty-five seconds, and its record keeps the walk. The
  hub's feed showed `repos` bad while the run was still building kopia.
- **The entry said that the run had not ended well** — `run.ok` false — and the hub had
  it three seconds after the run's end.
- **The wall's chip, then its band.** While the run ran, under a minute, the band stayed
  shut and the chip read `part 1 · views`. Fourteen seconds after the run's end the band
  was opening, and at 23:00:02Z it stood whole: `not prepared` in red at its head, the
  first tooth red and taller, `repos` red with its reason, wallbee slashed and `passed
  over`, the other boxes ticked with their seconds, and the run's reason under the walk.
  It was in every picture from 22:59:51Z to 23:02:35Z, taken eleven seconds apart, and
  gone at 23:02:46Z: three minutes from the run's end, then folded with nothing left
  behind.
- **The row was red for 3 min 57 s.** The reporter's pass, started by hand as the drill
  has it, pushed the run's reason at 22:59:39.9Z, and the wall's spine read `1 down ·
  press-prepare`. Gatus's own log has one alert by mail at 22:59:39Z and one by ntfy at
  22:59:40Z. The real unit's run, started at 23:03:19Z, ended `prepared` at 23:03:36Z;
  its own poke of the reporter turned the row green at 23:03:37.2Z, and Gatus sent one
  resolve on each channel that second.
- `update-control` had restarted with the landing, four seconds between its stop and its
  start, its self-test 10/10. No unit failed, and `/run/press-drill` is gone.

Not seen on msa2, and fired in the suites alone: a box that will not build, a run that is
stopped, one that crashes and one that dies, and a write for the wall that fails at a
station. Not seen yet: the timer's own first run, which will be the first to walk
unattended; and a station with a usual length — two runs that ended prepared have walked,
and three are needed.

## Proven on msa2 (2026-11-16): the build lock

After the landing that gave the two units their lock (!1705, `a6a6a2a2`; msa2 applied by
19:33:02Z):

- **A run waited for a holder, and said so on the wall.** A shell held the lock from
  19:33:48Z. The real unit, started at 19:33:49Z, stood at `repos` with `waiting for msa2's
  build lock` — in its status, and in the entry on the hub's feed read from NixMain in that
  second — and its journal named the holder: `msa2's build lock is held by a drill of the
  lock by hand, pid 681112 — waiting up to 7200 s`.
- **The cache builder waited behind the same hold.** Started at 19:34:05Z, `nixcache-build`
  said the same of itself, `waiting up to 25200 s`. When the shell let go at 19:34:38Z the
  builder took the lock (`was free after 33 s`), found both its targets current and was
  done two seconds later.
- **The run then took it from the builder** at 19:34:41Z — `was free after 52 s` — read the
  four repos in one second and ended `prepared` at 19:35:07Z. Its record: `build_lock`
  `{"waited_s": 52, "held_by": "nixcache-build, pid 681689", "had": true}`, the holder it
  last saw; `repos` took 1 s, the wait not in it. The row was green a second later.
- **A wait that runs out**, as a drill on a state folder of its own with the wait cut to
  five seconds and the lock held by hand: `not prepared` after five seconds — `msa2's build
  lock was not free after 5 s — held by a drill of the lock by hand, pid 698154; nothing
  was read or built` — no repo copied, no box touched, its unit clean.
- **The builder waited behind a run that was really building** — the first that moved the
  locks, below. Started at 20:20:45Z, twenty-nine seconds into that run, it said `msa2's
  build lock is held by the press's part 1, run 20261116T202016Z, pid 832508 — waiting up
  to 25200 s`, and when the run ended at 20:49:14Z: `was free after 1709 s`. It found both
  its targets current and was done a second later. That run had waited for nobody:
  `{"waited_s": 0, "held_by": null, "had": true}`.
- In neither hour did a unit fail or anything page, and the builder left no `.failed`
  marker.
- **Not fired on the box:** the builder's own seven hours running out and a lock it cannot
  open — both run off the box, on the unit's script as msa2's system renders it, against a
  scratch folder: exit 0, both targets marked failed with the holder's name, nothing cloned.

## Proven on msa2 (2026-11-16): the locks

The timer's own first run, which the sections above still wait for, came that morning at
06:45:01Z and ended `prepared` in 32 s, its walk unwatched. That evening, after the landing
that had a run decide the locks (!1706, `9faad032`; msa2 applied by 20:20:03Z):

- **The first run that moved anything**, started by hand at 20:20:16Z (Daniel: the first
  real run right after the locks land, whatever the hour). It read the four repos in 2 s
  and decided five inputs in 16 s with six questions of Nix: estate-lib at the forge, then
  its copy on msa2's GitLab at that commit, which held it at the first asking; sops-nix;
  nixpkgs at `nixos-26.05` and at `nixpkgs-unstable`; disko. All five moved:

  | Input | From | To | In the lock of |
  |---|---|---|---|
  | nixpkgs, `nixos-26.05` | `c56a87d8` | `b349185b` | all four |
  | nixpkgs, `nixpkgs-unstable` | `4fe25e12` | `5d2b81a7` | manamesh |
  | sops-nix | `89a234ce` | `11e5885d` | all four |
  | disko | `cedd626e` | `1dd30c29` | all four |
  | estate-lib, `main` | `0f7b8365` | `a4a53a1c` | nixci, forgebee, wallbee — manamesh held it already |

- **Four commits, on msa2 alone:** manamesh `3cb05f16`, nixci `a00261cd`, wallbee
  `e50dea7b`, forgebee `0bfc7c28`. Each sits on the `main` the run read, is by `manamesh
  press`, carries that `main`'s date, changes `flake.lock` alone — twelve lines in
  manamesh, thirteen in each of the others — and has `Manamesh-Press: stage-only` as one
  whole line. Asked from NixMain after the evening's runs and drills, each repo's `main`
  at its home stood where the run had read it, and no remote held a `refs/prepared/` ref.
- **Six systems built from those commits**, the run `prepared` at 20:49:14Z, 28 min 58 s
  after its start. nas took 8 min 14 s (397 derivations built, 488 paths fetched), kopia
  10 s, msa2 18 min 55 s (2,093 built, 1,340 fetched, a 5.3 GiB download), nixci 26 s,
  wallbee 31 s, forgebee 10 s; the five views 8 s, with nothing left to fetch. The unit's
  own count: `39min 51.702s CPU time over 28min 57.188s wall clock time, 28.3G memory
  peak, 6.9G read from disk, 39.4G written to disk, 9.3G incoming IP traffic`. msa2's disk
  held 28.5 GiB more after the run than before it, 668 GiB still free.
- **The same system from another box.** wallbee's commit, fetched out of msa2's bare copy
  onto NixMain while the run was still building, evaluated there to
  `6x1nr426…-nixos-system-wallbee-26.05.20261115.b349185` — the path msa2 then built.
- **The record, the row and the entry.** A `press-prepared/v5`: `moves` 5, each repo's
  lock `moved` with what moved from where to where. The walk had nine stations, `moves`
  among them with `5 of 5 move`. The row was green in the second the run ended, nothing
  paged, and the hub's entry, read from NixMain ten seconds on, said where the press
  stands: `prepared`, by that run, `moves` 5.
- **The second run made the same commits.** Started by hand at 20:49:51Z, the tips where
  they had been: `prepared` at 20:50:05Z, fourteen seconds, three of them deciding — the
  same four commit hashes, the same six system paths, nothing built.
- **Two release lines and an empty commit**, by the drill of «Firing its sad paths» in a
  state folder of its own, with two repos of the drill's own made from wallbee's prepared
  commit: one as it stands, one asking for nixpkgs at `nixos-25.11`. Six inputs were
  decided, nixpkgs three times — `nixos-26.05` at `b349185b` for five repos,
  `nixpkgs-unstable` for manamesh, and `nixos-25.11` at `b6018f87` for the one repo, whose
  commit moves nixpkgs alone, its lock still asking for `nixos-25.11`, its other inputs
  as they were. The repo where nothing moved got its empty commit: its parent's tree,
  `press: nothing moved in this repo`, and the marker. The four real repos, cloned afresh
  into the drill's folder, got the four hashes of the real runs a third time, and the six
  systems were found built: `prepared` within 35 s.
- **An input that cannot be read**, the same drill with a third repo whose estate-lib has
  an address nothing serves: `not prepared` within ten seconds — `estate-lib (main): unread —
  error: Failed to fetch git repository 'https://forge.manamesh.org/architecture/no-such-repo'`.
  The six other inputs were decided, and no lock was written in any of the seven repos —
  each `undecided`, `the update was not decided: estate-lib (main) unread` — every box
  was passed over by name, `moves` went bad on the walk with `1 of 7 unread`, and the
  unit ended clean.
- The drills touched neither the real state nor the row: the status still named the
  second run, the row's last word was that run's, no unit failed, and
  `/var/lib/manamesh-press-drill` and `/run/press-drill` are gone.
- **What the kept runs held afterwards** («What is kept»; 21 runs, read at 20:52Z): 6,916
  store paths of 143.9 GiB by Nix's count, 3,906 of them and 21.0 GiB kept by the press
  alone. The first run that moved reached 3,393 paths, 3,204 of them — 19.0 GiB — new
  against every kept run before it; the second run added none.

Not seen on msa2, and fired in part 1's suite alone: a copy that trails its home or holds
other content, a lock Nix would not write or wrote otherwise, a source no address is
written for, and a stop while the run decides. Seen nowhere real: two release lines in the
estate's own repos — `nixos-26.11` is no branch on GitHub yet — and what a week of
mornings fetches and keeps ([[press-first-week-read]]).

## Proven on msa2 (2026-11-16): the pins

After the landing that put the pins' program on msa2 (!1709, `86dcdc32`; msa2 applied by
21:59:26Z), and before any run started it:

- **The walk by hand, for real**, started at 22:00:15Z in a unit and a folder of its own
  («What moves: the pins») over the four repos' `main` as the evening's last run had read
  them: 16 subjects moved, 15 were current and 2 were held — GitLab in the rules' own
  words, `the forge's GitLab pin is not read — it lives in forgebee's repo`, and nixci's
  runner with nothing to pair with. wallbee's sidecar stood where manamesh's stands.
  Thirteen downloads, each under the stall rule and each read as done: 4 min 4 s in all,
  1.7 GiB received, 5.4 GiB of memory at its peak, msa2's disk 4.7 GiB fuller.
- **The files that then differed from `main` were exactly the files the walk named**, 23
  of them, by `diff -rq` against a second archive: what a run's check of its commits
  rests on.
- **Git's plumbing over the press's own copies**, with the git the unit runs (2.54.0):
  each of the four repos, laid out of its bare copy and read back, gave no file that
  differed, none the repo ignores, and the tree `main` has.

After the landing that had a run take the pins (!1710, `d8d38627`; msa2 applied by
22:23:24Z):

- **A drill of a whole run first**, in a state folder of its own, where nothing can reach
  the row: started at 22:37:55Z, `prepared` at 22:44:59Z. It cloned the four repos afresh,
  decided five inputs, walked the pins in 241 s and built the six systems — nas in 41 s,
  msa2 in 94 s, the other four in under ten seconds each. The three source pins that had
  moved built: `bpmnlint-12.1.1`, `bpmn-js-18.33.0` and `quartz-5.0.0-unstable-2026-11-10`
  are among the build inputs of the system it built for msa2, each with its output in the
  store. Its unit: `7min 43.621s CPU time over 7min 3.939s wall clock time, 10.8G memory
  peak, 10.4G written to disk, 1.9G incoming IP traffic`; msa2's disk 3.9 GiB fuller.
- **The first real run that moves pins**, started by hand at 22:48:08Z (Daniel: the first
  real run right after the landing, whatever the hour): `prepared` at 22:52:23Z, 4 min
  15 s, of which the pins' walk took 237 s and the six builds four seconds, the drill
  having built them. A `press-prepared/v6`: `moves` 21, `counts` five inputs, sixteen pins
  and two held; the walk's `moves` station ended with `21 moves, 2 held`.

  | What moved | From | To |
  |---|---|---|
  | nixpkgs, `nixos-26.05` | `c56a87d8` | `b349185b` |
  | nixpkgs, `nixpkgs-unstable` | `4fe25e12` | `5d2b81a7` |
  | sops-nix | `89a234ce` | `7c637afd` |
  | disko | `cedd626e` | `1dd30c29` |
  | estate-lib, `main` | `0f7b8365` | `a4a53a1c` |
  | kestra-exec | 5.8.9 | 6.1.3 |
  | manyfold-solo | 0.154.1 | 0.154.2 |
  | lk-jwt-service | v0.9.0 | v0.10.0 |
  | synapse | v1.164.2 | v1.165.0 |
  | mautrix-whatsapp | v0.2610.0 | v0.2611.0 |
  | nextcloud-base | 35.0.2-fpm | 35.0.3-fpm |
  | postgres, postgres-alpine | 18.6 | 18.7 |
  | nginx `1.31.8-alpine`, redis-alpine `8.10.3-alpine` | the tag's digest | its new digest |
  | three groups of image lines: `moby/buildkit:rootless`, `postgres:18-alpine`, `python:3.12-alpine` | the tag's digest | its new digest, in eight lines of four files |
  | bpmnlint | v12.0.0 | v12.1.1 |
  | bpmn-js | v18.31.1 | v18.33.0 |
  | quartz, branch `v5` | its commit of 2026-11-08 | of 2026-11-10 |

  Held, in the record by name and in the entry as a count: GitLab and nixci's runner.
  Current: nine recipes, the sidecar in manamesh and in wallbee, and four source pins.
- **Four commits, on msa2 alone:** manamesh `04f49b1d`, nixci `761e9b29`, wallbee
  `236b39b0`, forgebee `a9a8735b`. Read with git out of the bare copies: each sits on the
  `main` the run read, has that one parent, is by `manamesh press`, carries that `main`'s
  date and has `Manamesh-Press: stage-only` as one whole line. manamesh's changes 24 files
  — `flake.lock` and the 23 paths the walk named — and git's own list of them is the
  record's `changed`; the other three change `flake.lock` alone. Its subject, the lists
  counted because their names ran past 255 characters: `press: flake.lock — disko, nixpkgs,
  nixpkgs-unstable, sops-nix; kernels: latest 7.3.1 → 7.3.4, default 6.18.60 → 6.18.63;
  recipes: 10 moved; images: 3 moved; sources: 3 moved`, and one line per move beneath
  it. The rules word a source pin on a tag line by the line's own numbers, so bpmnlint's
  line reads `0.0 → 1.1`. Asked from NixMain a minute after the run, each repo's `main` at
  its home stood where the run had read it, and no home held a `refs/prepared/` ref.
- **The same `main` and the same moves were the same commit**: the drill, cloning afresh
  ten minutes earlier, and the real run made the same four hashes, the same list of
  changed files, the same six system paths and the same 33 subjects.
- **The systems are built from those commits.** The system the run built for msa2 holds
  the ten moved recipes' image archives where the system msa2 runs holds the ten they
  replace — 26 archives in each — and kernel 7.3.4 for 7.3.1. manamesh's commit, fetched
  out of msa2's bare copy onto NixMain and evaluated there, gave
  `a8jlqiww…-nixos-system-msa2-26.05.20261115.b349185`, the path msa2 built.
- **The row and the entry.** The row was green at 22:52:23Z, the second the run ended,
  and none of its fifty kept results, back to 00:37Z that day, is red; nothing paged. The
  hub's entry, read from NixMain while the run walked, said `moves` on with `deciding the
  pins`; read after it, `stands.prepared` named the run with `moves` 21 and `held` 2.
- **The wall**, after the landing that has the page draw the counts (!1711, `94c699bc`;
  msa2 applied by 22:59:45Z): the live page was that landing's file byte for byte, and
  the wall took it by itself within five minutes. Read off the wall's own screen: the
  tile said `tap for the menu · 21 moves`, and the menu, opened with one tap, `the update
  prepared yesterday 23:52 · 21 moves, 2 held` — it was six minutes past midnight there.
  The menu closed by itself after its thirty seconds and no run was started.
- **What a walk costs every time.** The real run's walk downloaded the thirteen again —
  `1.7G incoming IP traffic`, 237 s — although the drill had fetched them ten minutes
  before: the rules learn an image's hash by fetching it. So every run downloads every
  image that moved and is not on `main` yet, until a part 2 merges it
  ([[press-first-week-read]]).
- **What it asked of whom**, the same in each of the evening's four walks: 133 requests,
  20 of them GitHub's API. Docker Hub, asked at 22:47Z, told the house a hundred pulls an
  hour with 78 left, five minutes after the drill's walk. GitHub's count turned out to be
  kept per site of GitHub's own («What it cannot see»).
- **What the kept runs held afterwards** («What is kept»; 22 runs, read at 22:54Z with the
  drill's folders gone): 7,098 store paths of 152.1 GiB by Nix's count, 4,088 of them and
  29.2 GiB kept by the press alone. The run reached 3,401 paths, 182 of them — 8.2 GiB —
  new against every kept run before it.
- The drill touched neither the real state nor the row, no unit failed, and
  `/var/lib/manamesh-press-drill` and `/run/press-drill` are gone.

Not seen on msa2, and fired in the two suites alone: a walk that did not happen — a
program that cannot be started, crashes, is refused its plan or leaves a result the run
cannot read — a file that differs and that no rule named, a file the repo ignores, a
subject the stall rule held, a follower that would move backwards or names another image,
and a stop while the pins are walked. Seen nowhere real: a pin that moves in nixci,
wallbee or forgebee — GitLab and the runner are held, and the sidecar stood where the
host's agent stands — and so a sidecar that moves in two repos as one.

## Proven on msa2 (2026-11-17): a run fetches an image once

Before the build, reading only: the morning's run, `20261117T064500Z`, the first the timer
started with pins to decide, was prepared in 5 min 43 s — its walk 229 s, thirteen
downloads, 1,855,202,812 bytes. Twelve were the evening's again; the thirteenth had moved
overnight, kestra-exec's base. Each of the 26 recipes of that run's manamesh commit, named
by nixpkgs' own `pullImage` in 0.47 s, was a path msa2's store held.

After the landing (!1714, `b6a6b049`; msa2 applied by 09:09:49Z):

- **A walk by hand, with a doctored memory**, started at 09:10:10Z in a unit and a folder of
  its own («Firing its sad paths»): the four repos as the morning's run had read them, with
  the lock it wrote, and that run's commits as `known` — two recipes changed first, the
  `hash` line of lk-jwt-service and the `imageDigest` line of nginx. It ended in 52 s:
  `remembered from the update run 20261117T064500Z prepared: 26 recipes`, the archives
  named, eight images answered from the memory and two downloaded. lk-jwt-service, in the
  walk's words, was `known from the update run … prepared, and downloaded all the same:
  the store does not hold its archive`; nginx was downloaded with no run named, being
  another image than the one remembered. Five downloads in all, those two and the three
  sources, 53 MB. 16 moved, 2 held and 15 current, as in the morning — and the four trees
  it left were, file for file, what the morning's downloading walk had written (`diff -rq`
  against that run's commits: no line).
- **A whole run twice, in a state folder of its own.** The first, 09:11:19Z, had no
  prepared run before it: `memory.run` null, ten images `fetched`, thirteen downloads of
  1,854,829,998 bytes, its walk 229 s, prepared in 6 min 3 s with 1.7 G received. The
  second, 09:17:24Z, remembered the first: 26 recipes, the archives named, ten images
  `known`, its walk 35 s, prepared in 1 min 10 s with 4.4 M received. Both are a
  `press-prepared/v7`.
- **GitHub turned that second run away at two source pins.** It was the third walk in
  eight minutes, and the three had used the house's sixty questions: bpmn-js and quartz
  were held in GitHub's words, `HTTP 403 rate limit exceeded`, so that run counted 19 moves
  and 4 held, and its manamesh commit and msa2's system were not the first run's; the
  other three repos' commits and five systems were. Read from msa2 and from NixMain at
  09:19Z: 60 used, none left, back at 10:10:48Z. The real run waited for that, so that the
  estate's newest prepared update would not be one with two pins held by a drill.
- **The real run**, started by hand at 10:12:10Z with all sixty questions back:
  `20261117T101210Z`, `prepared` at 10:13:09Z, 59 s. It remembered the morning's run — 26
  recipes, the archives named — and every one of the ten moved images was `known`; it
  downloaded the three sources, 16 MB in 6.6 s, and nothing else. Its walk took 43 s for
  the morning's 229. systemd's count of the unit: `Consumed 22.467s CPU time over 59.112s
  wall clock time, 812.8M memory peak, 786.8M written to disk, 21.2M incoming IP traffic`,
  for the morning's 2 min 33 s of CPU, 4.3 G, 2.5 G and 1.7 G. 21 moves and 2 held; the
  same 33 subjects as the morning, outcome for outcome.
- **Known or downloaded, the same commit.** manamesh's commit of that run, `cdf2a913`, is
  the one the drill's first run had made an hour earlier on the same `main` by
  downloading all ten, and the system built for msa2 is that run's path, `00w8sy3b…`. It
  holds the 26 image archives the morning's system holds, path for path. nixci's,
  wallbee's and forgebee's commits are the morning's, `761e9b29`, `236b39b0` and
  `a9a8735b`. Against the morning's commit, manamesh's differs in the thirteen files the
  landing itself changed and in no recipe.
- **The row and the entry.** The row was green at 10:13:09Z, the second the run ended, and
  none of its fifty kept results is red; nothing paged. The press's entry names the run
  under `stands.prepared` with 21 moves and 2 held. GitHub counted 24 questions for the
  run: four for the inputs and twenty for the walk.
- The drill's two folders were deleted at 09:19Z, no unit failed, and the real state held
  the morning's run as its newest until the real run.

Not seen on msa2, and fired in the two suites alone: archives that cannot be named, a
store that cannot be asked, a repo whose commit cannot be laid out, a remembered recipe
that cannot be read, one image under two hashes. Seen nowhere yet: a cleanup between a
walk's question and the build; and the timer's own first run with a memory, Wed 2026-11-18
06:45 UTC — an image that moves that night will be the one `fetched` among the `known`,
which the first week's read has in its table ([[press-first-week-read]]).

## Proven on msa2 (2026-11-17): part 2 takes a prepared update

The station landed as `b494fcd4` (!1717; merged 18:22:57Z, applied on msa2 by 18:27:15Z).
The unit's package on msa2 is the store path NixMain had built before the landing, so its
six suites had run in three builds: NixMain's, the gate's and msa2's own. The update in
every run below is the morning's, run `20261117T101210Z`: 21 moves, 2 held. All times UTC.

**Drilled first, on a copy of the state folder** («Firing its sad paths», *part 2's
station*): eight drills between 18:27:46Z and 18:30:06Z. Seven left a run, each unit
ending clean; the refusals leave none.

| The drill | What the run did |
|---|---|
| every `main` where the update was prepared | four repos `own`, part 1's commits hash for hash; six systems, each the path part 1 built; 3 s |
| a landing beside the update: a line in wallbee's README | wallbee `made` — a commit on the landing's, by `manamesh press`, dated as that tip, its message part 1's byte for byte, changing `flake.lock` alone as part 1's does. wallbee's system another path, built in 7 s; the other five part 1's; 9 s in all |
| a landing on the very lines: nixpkgs' `rev` in wallbee's lock | not taken: `a landing changed the lines the update moves in flake.lock`; nothing built; 1 s |
| a lock git merged: a landing set estate-lib's pin in manamesh back one revision, four lines, where the update moves disko, nixpkgs, nixpkgs-unstable and sops-nix | the merge went through. The lock made again holds estate-lib where the landing put it and the four others where the update moves them, and the commit changes the same 24 files as part 1's. The real `nix build` took it: nas in 8 s, kopia in 7 s, msa2 in 18 s, other systems than part 1's; 35 s in all |
| a landing that made the update's change itself: wallbee's lock as part 1's commit has it | not taken: `on today's main the update would no longer change what it changed when it was prepared, in flake.lock` |
| a repo it cannot read: nixci, a wrong token | not taken after two tries, in GitLab's own words; no commit taken, nothing built; 6 s |
| a box that will not build: nas, an attribute its flake does not have | not taken, nas named in Nix's words; the other five built |
| a start that is refused, seven ways | each in its own words, exit 0, no record written: a name that is no update's, a run that is not kept, a run that did not end prepared, a hold, an update staged, `main` closed with nothing staged, an update prepared for other boxes than the roster's. Arguments it does not understand: exit 2 |

While the second of them ran, part 1's answer asked of the drill's own lock was `part 2
is running`, and the lock's line `part 2, run 20261117T182804Z, pid 628042`. GitHub's
count stood at 60 before the drills and after them: part 2 asks GitHub nothing.

**Then the real run, by hand:** `systemctl start manamesh-press-stage@newest` at 18:30:40Z.
Run `20261117T183041Z` ended at 18:33:00Z, `not staged`, the update taken.

- **manamesh's `main` had moved** three landings since the morning, the station's own
  among them, from `b6a6b049` to `b494fcd4`. The update was made again there as
  `49998556`: the same 24 files, part 1's message byte for byte, the press's committer,
  the date of the tip. nixci's, forgebee's and wallbee's `main` stood, and their commits
  are part 1's own.
- **The six systems:** nas and kopia are the paths part 1 built, in 3 s and 2 s, although
  their repo's commit was made again — nothing those landings changed is in their
  systems. msa2 is another system, built in 131 s: the press's own programs are in it,
  and their suites ran once more under the update's nixpkgs. nixci, wallbee and forgebee
  are part 1's.
- **The unit ended clean:** 139 s, 1 min 41 s of CPU, 3.6 G of memory at its peak and
  149 kB received — nothing was downloaded. No unit failed. All 81 Gatus rows were green
  on the wall at 18:34:34Z and on the status page at 18:36:20Z.
- **Nothing was pushed.** Each repo's `main` at its home, read with the roster's tokens
  ten seconds before the start and twenty-five after the end, was the same commit:
  manamesh `b494fcd4`, nixci `8d73e581`, forgebee `ddf7af54`, wallbee `9d48bb46`.
- **The hub's feed** carried the walk while it ran — part 2 at `take`, two of six built,
  `building msa2` — with row 1 saying `part 2 is running`; and `tools/estate-sync.sh`
  answered `WARN: the press's part 2 is running — one change in flight is the press`, and
  `OK` again after.
- **The wall's own screen**, read at 18:34:34Z, inside the three minutes: the band red,
  `press · part 2 of 3 · stage · not staged · 2m`, the first tooth `prepared today 11:13`,
  the second red, `take` ticked and the eight stations after it waiting, the update's
  sentence under the walk and `next: nothing — the run stopped here`. The line under
  `take` was cut short there, `6 built, 1 of 4 repos made …`.
- **A second run on the same `main`**, at 18:34:59Z, took 3 s and made the same commit,
  `49998556`, and the same six systems. Part 1's row was pushed within a second of its
  end, by the unit's own poke of the reporter.

**What the wall then had the station say** took two more landings and a run after each,
every one `not staged` with the update taken, in 140 s, msa2's system built anew in 131 s
of them:

| The run | Its `main`, and manamesh's commit made again | The wall's own screen |
|---|---|---|
| 18:55:48Z, after the records' landing (!1718) had shortened the line | `9cd8e71c`, as `ca5b75ec` | at 18:58:19Z, `6 built, 1 made again · 2m …`: the page appends how long a station took, and the line was cut again |
| 19:15:06Z, after !1719 | `6ca5b51c`, as `32eec5ca` | at 19:17:35Z, `6 built · 2m 20s`, whole; under the walk `the update of run 20261117T101210Z: 21 moves, 2 held — taken: made again on today's main in manamesh` |

Between the two the page's code was read (`app/hub/site/app.js`): the line under a
station is what it did and how long it took, and the line under the walk is a part's own
sentence wherever it gives one — a run's reasons only where it gives none. As first
landed, an update refused for a clash would therefore have shown no reason on the wall.
Since !1719 the run's sentence ends with how the run ended («The walk»). So `main` moved
between runs of the real unit after all, three times, and each time the same update was
made again on the new tip.

Not fired on msa2: a stop or a kill of the real unit, which would fail it and page; a
wait for msa2's build lock; a run that died; and a run that did not take the update, on
the real wall — its sentence is fired in the suite, and was seen in the drills' records
alone. Not seen: part 1's timer meeting a run of part 2.

## Proven on msa2 (2026-11-17): part 2 opens its merge requests and reads their gates

Four landings. The two tokens first, as `788daca5` (!1721; applied on msa2 by 20:29:27Z):
read back there at 20:30:14Z, the four that merge are root's alone and each answered its
own project's API as that project's bot, at Maintainer. Then the station, as `73505f63`
(!1722; merged 21:40:01Z, applied on msa2 by 21:45:21Z): read back at 21:45:40Z with no
run started — both units name one roster, a `press-roster/v6` with each repo's API, project
and token that merges. Then three things the drills had shown to be said wrongly, as
`3f5d5891` (!1724; applied on msa2 by 23:40:24Z), and the records. All times UTC.

**The drill project** («Firing its sad paths», *part 2's gates*) was made at 21:51:45Z:
`architecture/press-drill`, private, project 10 on the forge. Its first gate on `main`
ran on the forge's own gate runner and was green in 33 s. Part 1, run once on the drill's
roster at 21:53:29Z, ended `prepared` in a second: no move, six subjects held, the repo's
empty commit with the marker, its one system built. GitHub's count stood at 44 before and
after.

**Then part 2, nine times, between 21:53:39Z and 22:02:25Z,** each run read from the
forge's side as well:

| The drill | What the run did, and what the forge showed |
|---|---|
| a green gate on an empty commit | pushed the empty commit — no line changed — and opened !1; the forge made a merge-request pipeline at that commit; green 36 s after the push. The run closed !1 as its project's bot and deleted its branch: `not staged`, taken and gated, 38 s |
| a red gate | `main` had moved by the drill's own commit, so the empty commit was made again on it. Not gated: `its gate is red — pipeline 5137 failed — gate`, with the pipeline's address; !2 closed, its branch deleted; the unit ended clean |
| a job that failed while its pipeline still runs | the job `gate` failed after 23 s and a second job ran on. The run ended at its next read, `gate failed in pipeline 5139, which still runs`, cancelled the pipeline and closed !3 |
| a `main` that moved under a gate | a commit landed on the project's `main` while the gate of !4 ran; the run found it three seconds later, took the update again on the new tip, built its system again — the real `nix build` replaced the run's link — and pushed under !4. The forge cancelled the old head's pipeline itself; the new one was green 93 s after its push. `rounds` 2, one entry in `turned`, `under the gates`; gated; 1 min 51 s |
| a run that was killed | killed eleven seconds in, with !5 open and its pipeline running: its record still said `running`, and the drill's lock was free. The next start recorded it as `died`, closed !5, whose pipeline the forge then showed `canceled`, deleted the branch and pushed the same commit again as !6 — which got a pipeline of its own, green in 70 s. `swept` names !5 |
| a stop | stopped with the gate of !7 running. Within a second !7 was closed, its pipeline cancelling and its branch gone; `stopped`, `tidied` true, the unit failed as a stopped unit does |
| a token the forge does not take | `its GitLab refused — 401: 401 Unauthorized`, asked once, nothing pushed |
| a token that is not on the box | not taken to its repo, by name; the forge was asked nothing |

Seven merge requests in all, each opened and closed by the project's own bot, and after
each run `git ls-remote` showed `main` alone. Four merge requests in a row were at one
and the same commit, and each had a pipeline of its own: a later run reads no earlier
run's verdict.

**What the drills showed to be said wrongly,** mended in a landing of their own (!1724),
each with a test that the fault turns red:

- A run stopped at its gates ended its journal with `the update not taken`, and its
  record said `taken: null`, of an update it had pushed. A stopped or crashed run now
  says how far it had come.
- A token that is not on the box was called a refusal of the GitLab, which had been
  asked nothing.
- A run with one repo said `1 gates green`.

Read back on msa2 once that had landed, with three more runs on the drill project
between 23:40:39Z and 23:41:49Z: a green gate, whose sentence ends `gated: 1 gate green`;
a stop at the gates, ending `stopped, the update taken, not gated`, with `taken: true`
and `gated: false` in its record and its merge request closed; and the missing token,
said as `the token that merges was not read on this box`, with no refusal of a GitLab's.

**Read before the real run, from msa2,** at 22:03:04Z: the station's own first call —
the open merge requests from `press/update` — made by the unit's package and Python
against each of the four real repos with its token that merges. Each GitLab answered,
none had one open, and each token stood at Maintainer.

**Then the real run, by hand:** `systemctl start manamesh-press-stage@newest` at 22:03:39Z,
the estate in sync and nothing else in flight. Run `20261117T220339Z` took the morning's
update — run `20261117T101210Z`: 21 moves, 2 held — and ended at 23:25:44Z, `not staged`:
the update taken and not gated, for a fault of the update's own.

- **`take`, 3 min 19 s.** manamesh's `main` had moved since the morning, to `73505f63`,
  and the update was made again there as `1d2bee50`. nixci's, forgebee's and wallbee's
  stood, and their commits are part 1's. Five systems are the paths part 1 built; msa2's
  is another, built in 191 s — the press's own programs are in it, and their suites ran
  once more under the update's nixpkgs.
- **Four merge requests, pushed and opened between 22:07:00Z and 22:07:06Z,** each by its
  project's own bot, unsquashed, titled as its commit: forgebee's !17, manamesh's !1723,
  nixci's !81, wallbee's !25. msa2's build lock was free from then on.
- **Three gates green.** nixci's verdict was read 49 s after its push, forgebee's after
  95 s, wallbee's after 161 s — its pipeline had waited 65 s for the forge's runner
  behind manamesh's jobs, and ran 70 s.
- **manamesh's gate red, 78 min 40 s after its push.** Fifteen of its sixteen jobs were
  green within twelve minutes. `flake-check` ran the whole time: the checks are built
  where the gate runs, and under the update's nixpkgs that was 78 minutes of building and
  testing, `ctranslate2` compiled among it. It failed at `checks.quartz-fixture`. The
  update moves Quartz to its source of 2026-11-10, which opens a note named like its
  folder from a bare link, and the gate's declarations for obsidianai's links still call
  that Obsidian's alone. The queue held this since 2026-11-14 ([[quartz-51-nested-links]]:
  *"the next press that moves Quartz reds at checks.quartz-fixture"*). It is the update's
  own fault, and was not mended here.
- **The run ended by name fourteen seconds after the pipeline did:** `manamesh: its gate
  is red — pipeline 5147 failed — flake-check`, with the pipeline's address, in its last
  line, its record and its sentence. It closed the four merge requests between 23:25:41Z
  and 23:25:43Z and deleted the four branches. The unit ended clean after 1 h 22 min:
  2 min 42 s of CPU, 3.6 G of memory at its peak. No unit failed and nobody was paged.
- **Nothing was merged.** Each `main`, read at 22:03:04Z and at 23:27:25Z: manamesh
  `73505f63`, nixci `8d73e581`, forgebee `ddf7af54`, wallbee `9d48bb46`. No `press/update`
  on any of the four, no merge request open, the estate in sync, all 81 Gatus rows green.
- **While it ran,** `tools/estate-sync.sh` answered `WARN: the press's part 2 is running —
  one change in flight is the press`, and `OK` again after. No landing was in flight to
  be held behind it.
- **The wall's own screen at 22:07:18Z:** the band at `gates`, `3m · here 20s`; `take`
  ticked, `6 built · 3m 19s`; `0 of 4` under `gates`; the update's sentence; `next: the
  merge, nas staging, then kopia staging`. The forge tile said `1 MR`, and *waiting on
  you* counted it.
- **And at 23:26:02Z, eighteen seconds after the end:** the band red, `not staged · 82m`;
  `gates` crossed, `red: manamesh` under it; the run's whole sentence with the pipeline's
  address; `next: nothing — the run stopped here`. In flight, the forge's failed pipeline
  of !1723 was held red beside it.

**Afterwards** the drill's token was revoked, at 23:42:02Z — asked of its project once
more, it was answered 401 — and the drill's two folders on msa2 were deleted. The drill
project stays, its `main` a green gate of thirty seconds.

Not fired on the real repos, each being the drill project's: a `main` that moved under
the gates, a kill, a stop. Not seen: a landing held behind a run, and part 1's timer
meeting a run of part 2.

## Proven on msa2 (2026-11-18): part 2 merges and closes main

Four landings. The station, as `7b450b34` (!1731; merged 20:53:06Z, applied on msa2 by
20:59:33Z): read back there at 20:59:48Z with no run started — both units name one roster,
a `press-roster/v7` that says `through: gates`, with the merge's wait, the lift's command
and each repo's `open`; `manamesh-press` is on root's PATH and answers a wrong word, and
none, with its usage and exit 2. Then what a reading had shown, as `417b2dba` (!1732;
merged 21:24:33Z, applied on msa2 by 21:31:49Z); what the hold's drill had shown, as
`fd3f92bf` (!1733; merged 21:53:49Z, applied on msa2 by 22:00:07Z); and the records. Each
program was drilled once it was on msa2. All times UTC. Nothing was merged on the four
real repos, and no rule of theirs was changed.

**Before any of it, by hand, on both drill projects** — the task's first question, whether
a token can close `main` at all: `architecture/press-drill` on the forge and its twin of
the same path on msa2's GitLab, project 31, made that day, its first gate green on nixci's
runner there. Each GitLab is a `19.5.3-ee`. With a throwaway `update-press` token
(Maintainer, `api`) a rule was added (`201`) and removed (`204`); with the covering rule
alone a merge was `401` for the token and for Daniel's account, the project's Owner, and
his push was refused; with the rule `main` back the token's merge was `200` and `main`'s
tip the pushed commit under its own hash; a draft's merge was `405` for both. That merge
went through with both rules standing: the most permissive rule decides.

**The proof Quartz had left open,** on the four real repos with the program of 2026-11-17,
which merges nothing: part 1 by hand, run `20261118T193036Z`, prepared 20 moves with 2
held and Quartz current; part 2, run `20261118T193334Z`, ended gated at 19:50:32Z —
manamesh's gate green 1005 s after its push, nixci's after 49 s, forgebee's after 49 s,
wallbee's after 47 s. Its four merge requests were closed (!1729, !26, !82, !18) and each
`main` stood where it was.

**The lift on the four real repos, with nothing closed,** at 21:00:12Z: `manamesh-press
lift` on msa2. Each of the four real tokens read its project's rules, and each `main` read
`open` as the roster declares it — manamesh's push by no one and merge by Maintainers, the
three others' Maintainers for both. It ended `lifted`, exit 0, in a second, and changed no
rule: each project held the one rule `main` before and after, read with Daniel's login.
The press's entry has said `main: open` in so many words since.

**The drills** («Firing its sad paths», *part 2's merge*): a roster of the two drill
projects that says `merge`, part 1 once on it at 21:00:44Z — no move, each repo's empty
commit with the marker — and then part 2, each run read from its GitLab's side with
Daniel's login:

| The drill | What the run did, and what the GitLabs showed |
|---|---|
| the merge and the closing, 21:00:51Z | both gates green 41 and 40 s after their push; `main` closed in the drill's entry; the forge's !11 and the twin's !2 merged, the station done in 6 s. Each `main`'s tip is the commit the run pushed — `a69638ed`, `60090e2b`, part 1's own — with no merge commit, merged by the project's own bot; the press's branch gone; each project's rules the one rule `main*` at `No one`. `not staged`, `merged` and `closed` true; a second start was refused and named the lift |
| the other side of that closing | a merge request of Daniel's own into each closed `main`, its gate green: GitLab called it `mergeable` and said `can_merge: false`. His merge was `401`, his push refused — *"You are not allowed to push code to protected branches on this project."* — and each `main` stood |
| the lift, 21:03:48Z | each project again the one rule `main` at Maintainers, in six seconds; the merges stayed; the entry open |
| a hold, 21:04:02Z: the twin on a token that may not merge | each `main` had moved by the first drill's merge, and both commits were made again on it. The forge's !13 merged and closed. The twin's merge was `401`, while its GitLab called the merge request `mergeable`: `held`, the unit failed, the hold in the drill's entry with its reason, the lift's command and the run. The twin's !4 was closed, its `main` unmoved and open as declared. A start was refused with the hold's reason; the lift opened the forge's project and took the hold away |
| a first merge refused, 21:05:14Z: the same, the twin first | the twin's merge `401` with nothing merged anywhere: both merge requests closed, both branches gone, `main` open again in the entry, `not staged`, the unit clean |
| a rule of another hand's, 21:06:14Z | `m*` at Maintainers on the forge's project: `a rule the press did not make covers main: m*`, before anything was readied or merged. The rule stood untouched until a hand removed it |
| a closing cut short, 21:07:09Z | `main*` put beside the rule `main` on the twin: the run named both rules and the lift, and merged nothing. The lift took the covering rule away |
| a project that does not merge fast-forward, 21:08:01Z | the twin set to merge commits: `its project merges by merge`, refused before anything was readied |

**What these drills showed wrong was the recipe, and a reading the program.** The twin's
box had said `own_store: false`: part 1 asked it for a view the drill's package cannot
give, and its first run on the drill's roster, at 21:00:26Z, ended `not prepared`. And the
hold was to come from a token revoked before the run reached its merge, a race no hand
wins: it came from a token that may not merge. Read in the program while the first landing's
gate ran: a GitLab that refuses the merge and then the read of the merge request — a
token it stops taking between the checks and a merge — was let through as a fault, and
such a run would have ended `crashed`, with its hold, where nothing had merged too. The
second landing names it («The merge, and how `main` is closed»), with three tests its
fault turns red.

**Read back on msa2 once that had landed,** at 21:31:57Z: the unit runs the package a
build of the same tree had made on NixMain, store path for store path. Then, on both
drill projects again, between 21:32:17Z and 21:36:20Z:

| The drill | What the run did, and what the GitLabs showed |
|---|---|
| a token its GitLab stops taking under the merge, 21:32:17Z | a loop beside the run put other words where the twin's token is read from, at 21:33:01.8Z, the moment the record said the entry was closed. The forge's !18 merged and closed. The twin's merge was `401`, and so was the read after it: `held`, by name — `its GitLab refused the merge — 401: 401 Unauthorized; the read of the merge request after it was refused too — the same` — and no fault. The twin's !9, out of its draft, and its branch stayed, said by name; its `main` unmoved and open |
| the lift, then the merge and the closing, 21:33:17Z | the next start closed !9 and deleted its branch before it opened its own. The forge's !19 and the twin's !10 merged in 6 s, each `main` the commit the run pushed and closed by the covering rule alone |
| a hold and a first merge refused, 21:34:21Z and 21:35:28Z | as on the first program: the forge's !20 merged and closed and the twin's merge `401`, `held`, a start refused, the hold lifted; then, the twin first, nothing merged and the entry open again |

**What the hold's drill had shown** is that the station asked GitLab too little before
its first merge. GitLab called the twin's merge request `mergeable` and then answered the
merge of a token without that right `401` — after the forge's project had merged. It has
a second word, on the one who asks. Read on the twin's !13 at 21:39Z, `main` open as
declared: `user.can_merge` was `true` for a Maintainer's token and `false` for a
Developer's, the merge request called by one word for both. The third landing asks that
word for every repo before `main` is closed in the entry («The merge, and how `main` is
closed»), with two tests its fault turns red.

**Read back on msa2 once that had landed,** at 22:00:14Z, and then on both drill projects
between 22:00:32Z and 22:04:30Z, part 1 once more on the drill's roster before:

| The drill | What the run did, and what the GitLabs showed |
|---|---|
| a token that may not merge, 22:00:32Z: the twin on the Developer's token | both gates green; `its GitLab says the token that merges may not merge !14 into main`, with nothing merged in either project and `main` never closed in the entry. The record says `may_merge` true for the forge's project and false for the twin. Both merge requests closed, each `main` where it stood. The same roster had left a hold, the forge's project merged, on the program before |
| the merge and the closing, 22:01:34Z | `may_merge` true for both; the forge's !23 and the twin's !15 merged in 6 s, each `main` the pushed commit, closed by the covering rule alone; then the lift |
| a hold, 22:02:33Z: the twin's token swapped under the merge | swapped at 22:03:39.8Z. The forge's !24 merged and closed, the twin's merge and the read after it `401`: `held` by name, the unit failed, the twin's !16 and its branch left. The lift took the hold away |
| the same token, the twin first, 22:03:44Z | the start closed !16 and deleted its branch; then, as the first row, by name and with nothing merged |

**Afterwards,** at 22:04Z as at 21:36Z after the first two rounds: both projects stand as
before the drills but for their `main`, which holds the empty commits that merged — each
the one rule `main` at Maintainers, fast-forward, no merge request open, `main` alone at
its home. Over the three rounds the press opened fourteen merge requests in each project,
each as a draft and as a bot of the project's own; the ten that merged — seven on the
forge, three on its twin — did so with no merge commit and no squash. The drill's two
folders on msa2 were deleted each time. Its six tokens were revoked — `43` and `44` on the
forge's project; `60` and `62`, and the Developer's `61` and `63`, on its twin — and each,
asked of its project once more, was answered `401`. Both projects stay.

Not fired on a GitLab, each fired in the suite alone: a GitLab that is silent under a
merge, a merge whose answer is lost, a landing that gets in beside a merge, a `main` that
will not close after its merge, a stop and a crash under the merge, and a token that stops
being taken under the first merge. A first merge its GitLab refuses was fired on the
first two programs alone: on the last, the token that brought it about is found before
the merge. Not seen, each the first real run's to show
([[press-stage]]): the four real tokens merging or changing a rule — they have read their
rules; the forge's push mirror carrying `main` while the covering rule alone protects it;
an administrator of the instance against `No one`; a hold on the real wall; and a merge
that meets the hosts' quiet hours.

## Proven on msa2 (2026-11-21): every box's stage

Three landings. nas and kopia onto the lane every box carries, as `14ed3871` (!1743;
merged 09:25:28Z, applied on msa2 by 09:27:34Z, on nas by 09:29:41Z, on kopia by
09:30:37Z): each box had built its candidate system from the branch before the merge, and
a switch to it restarted nothing; read back from msa2, nas and kopia print the receipt's
line and answer a word that is not theirs with `reboot-lane: rejected request`. The
station, as `27153f7c` (!1744; merged 10:34:50Z, applied on msa2 by 10:36:55Z): msa2 had
built that candidate in 316 s, the suites in it, and the switch restarted `update-control`
alone. Read back at 10:37Z — both units name one roster, a `press-roster/v8` that still
says `through: gates`; part 2's unit lives eleven hours; `manamesh-press boxes` asked the
six real boxes and ended 0. Then what the drills and the two boxes had shown, with these
records. All times UTC. The press merged nothing on the four real repos.

**Each rule broken once on purpose**, before its landing: 51 of the station, the lift and
the roster's new words, of which 50 turned a test red and the one that did not — a lift
on a hold that reads the boxes first — got its test; and the 18 of the last landing,
each red.

**The six real boxes as they stood**, at 10:37Z and at 11:23Z: nas, kopia, msa2, nixci
and forgebee each named another system as its next boot than the one it had booted, with
nothing staged — every landing since its boot had switched it live. The command called
that `boots … next` then, which reads as a reboot owed. It says `switched live to …
since` of such a box now, and `staged … a reboot takes it live` of a stage alone.

**The drills** («Firing its sad paths», *part 2's boxes*), 10:51Z to 11:21Z: a roster of
the two drill projects that says `stage`, the forge's the one whose boxes wait for its
gate on `main`, a lane of the drill's own for each of the two boxes, five seconds between
asks and ten minutes at most; part 1 once on it — no move — and then part 2, twelve
runs. Take 1 to 2 s, the gates 40 to 69 s, the merge 5 to 7 s in each:

| The drill | What the run did |
|---|---|
| two boxes that answer and never stage | the forge's gate on `main` read green; 600 s after the station began, to the second, `held` at `forge, twin`: each *"did not stage within 10 min of the merge"*, with what it last said. A start under the hold was refused in the hold's words; `--boxes` held both to the update that run was staging, `waiting`; the lift opened both projects |
| both stage | their files written the moment both repos said merged: both `staged` at the first ask, the run `staged`, `2 of 2 staged`, 48 s in all. The drill's entry names the update, since when and the run; each project holds the covering rule alone. A second start: `refused: an update is staged already`. `--boxes`: both `staged`. The lift: `not lifted`, both named, exit 1, nothing opened. One box booted, its commit still named as staged: the lift named the other alone. Both booted: `lifted`, the update live `by the lift, by hand`, both projects open as declared |
| a box that quarantined the commit | `held` at `twin` at the first ask, `quarantined`; the other box's station done, `1 of 2 staged` |
| one that staged another system | `held`, `another system`, both paths in the sentence |
| one that staged msa2's system and boots another next | `held`, `boots another system` |
| one that took the commit live | `held`, `took it live`: *"it names … as applied and booted …, not the system msa2 built"* |
| one failed try, then the second 25 s later | the first waited on; `held` at the pass after the second, `failed twice`, with how the unit ended and when. The journal had said nothing of the first try: each is said once now |
| a box whose lane is away, one minute at most | *"unread — its lane ended 255 — ssh: connect to host …"*, said once; at the minute `held`, `did not stage within 60 s of the merge`. `--boxes` with the lane still away: that box `unread`, exit 1 |
| a red gate on `main` | `main.txt` saying `red` on the forge's project. Both merge requests' gates green, both merged, and the pipeline GitLab made for the merged commit on `main` failed: 38 s into the station `held` at `forge's gate on main`, with that pipeline's address; the forge's box red on `main's gate red`, the twin's done |
| one box stages, one runs the commit already | `staged`; the record says `staged` of one and `running` of the other. The lift named the first alone. `lift --anyway` opened both projects, took the stage out of the entry and said *"it was NOT marked live: not booted on forge"*; `live` stood as it had |
| stopped while it reads the boxes | `systemctl stop` with one box staged: `stopped`, a hold at `the boxes' stage` that names the box that had staged. The other staged afterwards, and `--boxes` showed both staged. The lift took the hold away |
| killed there | the record left `running`; the entry `main` closed with neither a hold nor a stage. The next start: `refused: main is closed by the press and no update is staged`, naming the lift, which opened both. `--boxes` said then that nothing held the press: it holds the boxes to that run's update now, as it does beside a run that still waits for them |

After every lift each project's rules were read from its GitLab's side as the one rule
`main` at Maintainers. A run that held failed its own unit, which was collected, and msa2
counted no failed unit after any of them. One run ended `staged` while the forge's gate on
`main` had not yet run: the drill's lane said `staged` at once («What it cannot see»).
The drill's own loop was wrong at first — it waited for the run's `merged`, which a run
writes when it ends — so the first run's boxes never staged, and that is the first row.

Afterwards the two tokens were revoked — `45` on the forge's project, `64` on its twin —
and each, asked of its project once more from msa2, was answered `401`; the drill's two
folders on msa2 were deleted, `main.txt` taken out again, and both projects read back
with no merge request open and `main` alone.

**wallbee, then forgebee, staged and booted once**, each on a landing by hand in its own
repo whose commit carries the press's marker, its reboot sent through the lane from msa2.
The measured times are in
[`docs/runbook-reboot-round.md`](../../../docs/runbook-reboot-round.md).

- **wallbee's first landing lost its marker.** The forge squashed !32 — the project's
  default, which the merge's `squash=false`, sent as a word, did not turn off — and the
  commit reached `main` as its title alone. wallbee switched live nineteen seconds after
  the merge, as for any landing. Read at once from `main`'s tip, which was not the commit.
- **Its second staged.** !33, `53d6af3d`, its squash off and read back before the merge
  at 11:31:36Z. Poked a second later, wallbee said *"staging … the press's marker is in
  this landing"* and had staged at 11:31:53Z — as the path an evaluation of that commit on
  an admin station had given before the push. `manamesh-press boxes` said `boots
  pkay55la… next, runs 6ab20363b772, staged 53d6af3d9f66`. The word at 11:33:33Z; the lane
  answered on a new boot, on that system, 44 s later; the box's own tick wrote the commit
  into `applied` at 11:36:00Z.
- **forgebee** (!21 on msa2's GitLab, `46f0dc1d`, unsquashed): staged at 11:37:52Z,
  sixteen seconds after its merge, its guard having found GitLab's image unchanged — as
  the path evaluated before the push. The read of the forge before its reboot found
  another session's landing between its merge and the boxes, and the word waited five
  minutes for it. Sent at 11:44:04Z; the lane answered on the new boot, on the staged
  system, 65 s later; the forge served again 3 min 46 s after the word; `applied` at
  11:46:39Z.
- **Nothing paged, and no unit failed.** Gatus was away 52 s under wallbee's reboot. The
  forge's row missed two probes of the three that page. Afterwards `manamesh-press boxes`
  said of each of the two `booted …, runs <commit>`, and nothing more.
- **A hand had rebooted wallbee that morning**, by its power button at 10:02:11Z, to move
  it on the wall: nothing was staged, it booted the system it had switched to live, and
  no alert followed.

**The real run, by hand** — the closing proof, on the four real repos, with the roster
that stops a run at its gates. `systemctl start manamesh-press-stage@newest` at 11:51:00Z
took the morning's update and ended a second later, `not staged`, not taken: *"manamesh: on
today's main the update would no longer change what it changed when it was prepared, in
flake.lock: a landing made part of the same change — this prepared update is refused, and
a new one has to be prepared"*. The day's first landing had moved manamesh's pin of
estate-lib, which the morning's update moved too. Nothing was pushed and no merge request
opened. Part 1 by hand then, run `20261121T115209Z`: prepared in 6 min 48 s, 24 moves and
2 held, msa2's own system 295 s of it. Part 2 again at 11:59:55Z, run `20261121T115955Z`,
ended at 12:35:10Z, `not staged`: the update taken and not gated, for a fault of the
update's own.

- **`take`, 20 s.** manamesh's `main` had moved in the minute since part 1, and the
  update was made again on it as `0c6d3e2f`; the three box repos' commits are part 1's.
  All six systems are the paths part 1 built.
- **Four merge requests, pushed and opened between 12:00:16Z and 12:00:20Z**, each a
  draft by its project's own bot, unsquashed: forgebee's !22, manamesh's !1750, nixci's
  !85, wallbee's !34.
- **Three gates green**: forgebee's 27 s after its push, nixci's after 49 s, wallbee's
  after 71 s.
- **manamesh's gate red, 34 min 49 s after its push.** Sixteen of its seventeen jobs were
  green within seven minutes. `flake-check` ran 2062 s — the checks are built where the
  gate runs, under the update's nixpkgs; on `main` that job takes 85 s — and failed at
  `checks.quartz-fixture`. The update moves Quartz from its source of 2026-11-10 to that
  of 2026-11-21, and under it every page of the fixture's site names
  `fonts.googleapis.com` and `fonts.gstatic.com`, though its settings say the fonts come
  from the site: the publish's own guard against outside hosts refused the built site —
  *"quartz-publish: REFUSED — outside-guard refused the built site"* — and every claim
  of the fixture after it fell with that. It is the update's own fault, and was mended
  that afternoon in a landing of its own: Quartz's head of 2026-11-21 in `main` as
  `7f9bd06d` (!1754, [[quartz-fonts-in-core]]), with the sites' fonts set where Quartz
  now reads them.
- **The run ended by name twenty seconds after the pipeline did**: `manamesh: its gate
  is red — pipeline 5271 failed — flake-check`, with the pipeline's address. It closed
  the four merge requests between 12:35:07Z and 12:35:10Z and deleted the four branches.
  The unit ended clean after 35 min 15 s; no unit failed and nobody was paged.
- **Nothing was merged.** manamesh's `main` stood at `5e5d9bcb` from the run's first
  read to its end, nixci's at `1c1f1bbc`, forgebee's at `46f0dc1d`, wallbee's at
  `53d6af3d`; afterwards no `press/update` on any of the four, no merge request open,
  the estate in sync, all 81 Gatus rows green.
- **While it ran,** `tools/estate-sync.sh` answered `WARN: the press's part 2 is running
  — one change in flight is the press`. It was started while nas and kopia were still
  applying another session's landing, which msa2 had applied.

**And three times more, on an update prepared after Quartz's landing** — the proof that
landing left to this session. Both of the day's updates then clashed with `main`, which
makes their move of Quartz itself. Part 1 by hand at 14:47:04Z, run `20261121T144704Z`:
prepared in 2 min 7 s, 23 moves and 2 held, Quartz `current`. Every `main` stood where
that update was prepared, so each commit the three runs took is part 1's own, all six
systems are the paths part 1 built, and `take` took 3 to 4 s. Each run opened its four
merge requests, read forgebee's, nixci's and wallbee's gates green within a minute, ended
by name, closed the four and deleted its branches; no `main` moved, no unit failed and
nothing paged. manamesh's gate was red twice, neither time for the update, and then
green:

- **Run `20261121T144952Z`, 14:49:52Z to 15:05:05Z** (!23, !1756, !86, !35), the estate
  in sync and nothing else in flight: red 15 min 3 s after its push, `flake-check` at
  `checks.quartz-fixture` once more, for one claim of it — the map read, *"leaflet-state=drawn
  leaflet-icons=missing: NetworkError"*, with no failed request beside it. That is the
  fixture's own miss, the third that day, where its lane had counted two in nine runs
  ([[quartz-map-icons-gate-miss]]).
- **Run `20261121T150622Z`, 15:06:22Z to 15:11:41Z** (!24, !1757, !87, !36): red 5 min 9 s
  after its push, read while its pipeline still ran, which the run then cancelled. `nix
  flake check` had said *"all checks passed!"*, the fixture's map drawn. The job failed in
  its last step, which keeps every check's result on nixci: *"gate-roots: REFUSED — an
  output the check built is not in the store; nothing rooted"*. No gate of the day had
  built that check, `unit-path-seeds`: msa2's cache offers its result, nix took the check
  for done and fetched nothing ([[gate-skips-check-msa2-holds]]).

- **Run `20261121T152056Z`, 15:20:56Z to 15:26:19Z** (!25, !1758, !88, !37): **gated.**
  Before it the result msa2's store held of that check, and one more of its kind — two
  empty files of the morning before, kept by nothing — were deleted there by hand
  (Daniel, shown both ways on: *"we do 1."*), and msa2's cache then answered `404` for
  both. forgebee's gate green 29 s after its push, nixci's after 49 s, wallbee's after
  48 s, and manamesh's after 313 s, all seventeen jobs: `flake-check` took 95 s and built
  twelve derivations, `unit-path-seeds` among them — the Quartz fixture's result stood
  in nixci's store from the gate before — and its last step kept every check. The run
  ended `not staged`, taken and gated: *"the update is taken, pushed and gated — every
  gate is green on a main that stood — and nothing was merged: this roster has a run stop
  after `gates`, its merge requests closed"*.

A run tells a red for the gate's own sake from one for the update nowhere, and retries
no gate («What it cannot see», *why a gate is red*): four runs to the gates that day, one
red for the update, two for the gate, one gated. Afterwards each `main` stood where it
had — manamesh's at `d15f4b24`, nixci's at `1c1f1bbc`, forgebee's at `46f0dc1d`,
wallbee's at `53d6af3d` — with no `press/update` and no merge request open on any of the
four, the estate in sync and all 81 Gatus rows green.

Not fired on a real box, each fired in the suite and on the drill's lanes alone: a box
that quarantines, stages another system, takes an update live or fails twice; a lane
that is away; and a real gate on `main` gone red under the press's merge. Not seen, each
the part's first real run's to show ([[press-stage]]): msa2 merging a real update and the
six boxes staging it by themselves; nas, kopia and msa2 held to a system msa2 built for
them; a hold on the real wall; and the five hours.

## Proven on msa2 (2026-11-21): what a hand holds back

Three landings in manamesh, each read back before the next ([[press-holds-by-hand]],
[[pi-consolidation]] #44): the two holds, both off (!1771, `5b1886a9`); the wall's word for
a held update (!1774, `12c40135`); and GitLab's hold on (!1777, `f7505e05`).

- **Where msa2's system is built.** On an admin station the press's package built with
  every suite green in the build's own sandbox, as the store path msa2 then ran, and the
  roster's check said *"the roster loads: 4 repos, 6 boxes"*. With `update = "";` in
  `roster.nix` the same check failed the build by name: *"prepare.Refusal: holds.update is
  neither null nor a reason: one line of at most 200 characters, said by the hand that
  holds it"*.
- **The first landing, read back at 17:49Z.** msa2 applied it at 17:47:50Z, *"switched to
  5b1886a9… and healthy"*, in 5 min 18 s, with no unit restarted and none failed. Both of
  the press's units name one roster, a `press-roster/v9` whose two holds are `null`.
- **A real run with both holds off**, by hand: run `20261121T174944Z`, 17:49:44Z to
  17:57:15Z, 312 s of it msa2's own system. `prepared`, a `press-prepared/v8` whose `holds`
  are both `null`: 24 moves — five inputs, nineteen pins — and 2 held, GitLab and nixci's
  runner in the rules' own words, as in every run before it; eleven images known from the
  run of 14:47Z, two downloaded. nixci's, wallbee's and forgebee's commits are the ones
  that run had made with the program as it was before (`fddfc7ce`, `553ce269`,
  `f5234e28`): the same `main` and the same moves.
- **A hold with no reason**, on the box (`.holds.update = ""` in a copy of the roster):
  *"refused: holds.update is neither null nor a reason: … — nothing touched"*, exit 2, and
  nothing in the state folder changed.
- **The whole update held**, in a copy of the state folder: run `20261121T175810Z`, 73 s,
  minutes after the real run had found 24 subjects to move. `prepared`, `moves` 0, each of
  the five inputs `held` with the hand's reason and no revision asked, `pins.state` `held`
  and `pins.asked` null. GitHub's allowance read 37 before it and 37 after. Each repo got
  an empty commit on its `main` — *"press: nothing moved in this repo"*, the stage marker,
  no file changed — and the six systems were built in 3 to 11 s each. **The systems built
  for nas, kopia and msa2 were the systems those three boxes ran** (`manamesh-press boxes`,
  each at `f33ad4b7`): a held update is `main` as it stands. nixci's, wallbee's and
  forgebee's differ from what those boxes run, their commit being stamped into them. The
  walk's `moves` station says *"nothing, held by hand"*, and the real state folder was
  not touched.
- **GitLab held**, in the same copy: run `20261121T180011Z`, 93 s. `prepared`, 23 moves
  and 2 held — `gitlab`: *"held by hand — a drill: GitLab's hop is a step of its own"*,
  and nixci's runner, read at 19.5.3: *"GitLab is held by hand — a drill: GitLab's hop is
  a step of its own — nothing to pair with"*. The walk asked `gitlab.com` and
  `hub.docker.com` nothing, where the real run had asked them once and twice. Every other
  subject ended as in the real run but one — Quartz's source, which a landing between the
  two had taken off the press's list ([[quartz-pinned]]) — and nixci's, wallbee's and
  forgebee's commits were the real run's own.
- **A held update is no memory.** That run was the first after the held one, which was
  then the newest prepared update in the folder, and it remembered the real run before it:
  *"the images: 13 known from run 20261121T174944Z, 0 downloaded"*, 8.9 MB received in
  all.
- **The wall's word**, after the second landing (msa2 applied it by 18:23Z, the hub's page
  with it). The reporter, started by hand, wrote the real entry anew with
  `stands.prepared.by_hand` `null`. A held run of the landed program in the copy (run
  `20261121T182351Z`, 35 s) left a status and an entry that carry the hand's reason. The
  hub's page, fed that entry on fixtures taken from the live hub, read `13d` in yellow
  with the note `tap for the menu · held by hand` — the estate had last gone live thirteen
  days before, so the age is the reading — and under the menu's title `the update prepared
  today 19:24 · moves nothing, held by hand`, on the wall's clock. The hub's own check
  holds both readings on a tile that has not aged, where the reading itself is `held by
  hand` (`chipbyhand`, `pressmenubyhand`).
- **GitLab held for real**, after the third landing. msa2 applied it at 18:34:32Z, in 24 s,
  the roster being all that changed: both of the press's units name one roster whose
  `holds.gitlab` is Daniel's reason and whose `update` is `null`. A run of the real unit by
  hand, run `20261121T190742Z`, 19:07:42Z to 19:14:07Z, 312 s of it msa2's own system:
  `prepared`, 23 moves — five inputs, eighteen pins — and 2 held. `gitlab`: *"held by hand
  — GitLab's hop is a step of its own in the rebuilt press's first run (ADR-0102, decision
  10)"*; nixci's runner, read at 19.5.3: *"GitLab is held by hand — GitLab's hop is a step
  of its own in the rebuilt press's first run (ADR-0102, decision 10) — nothing to pair
  with"*. The walk said *"its picker is not asked"* and asked `gitlab.com` and
  `hub.docker.com` nothing. Every other subject ended as in the run with both holds off,
  Quartz's source being gone from the list, and nixci's, wallbee's and forgebee's commits
  were that run's own; thirteen images were known from it and none was downloaded. The
  press's entry says `moves` 23, `held` 2 and `by_hand` `null` — a hold of GitLab is a
  count on the wall — and no unit failed. The hold stands.

The copy and the rosters were deleted afterwards; the real state stood as before, with no
ref of a drill in the press's copies of the repos and no unit failed.

Not seen, each the first real run of part 2's to show ([[press-stage]]): a held update on
the real wall, taken through the gates and merged. Not fired on msa2: GitLab's picker
ready to hop while a hand holds it — the rules cannot read the forge's pin until
[[forgebee-in-the-press]], so on msa2 the hand's hold shows as another reason on a
subject the rules held anyway; the pins' suite fires a picker that hops. The hub's check
runs in no gate ([[hub-render-gate]]).

## Proven on msa2 (2026-11-21): a stop wherever it lands

One landing in manamesh ([[press-stop-lost-in-finalizer]], [[pi-consolidation]] #48): a stop
that Python drops in a finalizer is said again, and a stop is no `Exception` (!1789,
`9cef924a`).

- **Where msa2's system is built.** On an admin station msa2's unit of part 1 built with all
  six suites green in the build's own sandbox — 37, 52, 25, 94, 122 and 22 tests — and the
  build log msa2 holds for the package it then ran says the same six, under the Python msa2
  runs, 3.13.17. The two runs whose stop lands in a finalizer are among them. On the code
  before the change, part 1's was still running when the test gave up at thirty seconds, and
  part 2's ended by itself, exit 0, with the sentence of 2026-11-21: *"not staged, the update
  taken, not gated — no verdict 20 s after the first push — still waited for: one"*.
- **The landing, read back at 21:16Z.** msa2 applied it by 21:15:57Z. Both of the press's
  units name one package, whose part 1 sets the stop's handler, alarm and hook, whose part 2
  calls the same setup, and whose `Stopped` is a `BaseException`.
- **A stop that lands in a finalizer**, in a copy of the state folder: run
  `20261121T211644Z`, started through the suite's wrapper with the unit's own interpreter and
  PATH, the trigger there from its start. The stop arrived in Popen's finalizer after the
  run's read of forgebee's `main`. Python printed *"Exception ignored in: <function __del__
  …>"* with *"Stopped: SIGTERM"*, and the run said *"the stop (SIGTERM) landed in a finalizer,
  where Python drops it — it is said again in 0.1 s"*. It finished reading forgebee's `main`,
  began manamesh's, and ended *"stopped — stopped by SIGTERM"*, exit 1: `repos` bad with
  `stopped`, nothing built.
- **A plain stop**, in the same copy: run `20261121T211645Z`, started by the unit's own
  program in a transient unit and stopped by `systemctl stop` at 21:16:45Z, 643 ms in:
  `stopped`, `stopped by SIGTERM`, at `repos`.

The copy and the drill's transient units were gone afterwards, and no unit had failed. None
of Gatus's 81 rows had failed a check since the session's first read.

Not seen on msa2: a stop of the real units, whose row would page; a stop that lands in a
finalizer under a run of part 2, fired in its suite alone; and a stop that comes while the
hook itself runs, fired in part 1's suite alone, by hand on the handler.

## Proven on msa2 (2026-11-21): part 2's first real run

The part whole, on the estate's own repos and boxes, started at the wall ([[pi-consolidation]]
#16; ADR-0102's amendment of that day). Every number below was read on the boxes, the forge and
the hub's feed that night.

- **The update that moves nothing.** The roster's `update` hold stood from 22:36:35Z to
  22:56:37Z, the minutes of two landings. Part 1 by hand under it, run `20261121T223714Z`, was
  prepared in 37 s: four empty commits with the marker, and for nas, kopia and msa2 the
  systems those boxes ran. The second landing took the hold out and set `through` to `stage`,
  and the reporter, started by hand, wrote the entry the wall reads.
- **The wall's start.** Daniel's two taps on the second row at 23:08:00Z reached
  update-control, which asked `press-feed --answer 2 20261121T223714Z` and started
  `manamesh-press-stage@20261121T223714Z` — the update the row had shown. A start of part 2
  that named no run, and one of part 1 that named one, had met 404 through the hub an hour
  before, and one while the roster said `gates` a 409 in the roster's words.
- **Run `20261121T230801Z`, `staged` at 23:15:43Z, 7 min 42 s after the taps.** `take` in about 30 s: nixci's,
  wallbee's and forgebee's commits part 1's own, manamesh's made again on a `main` the second
  landing had moved, so msa2's system was built again and the five others were part 1's. The
  gates went green in 28 s (nixci), 30 s (forgebee), 51 s (wallbee) and 119 s (manamesh): an
  update that moves nothing is a landing's gate. Each `may_merge` was true; the four merges
  made each `main` the gated commit, with no merge commit, and closed each `main` on its
  GitLab — the first time the estate's own four tokens merged or changed a rule. The boxes
  staged, each on the system msa2 built: wallbee and forgebee read so 34 and 36 s after their
  merges (the press asks every 30 s), msa2 at 23:12:40Z once manamesh's gate on `main` (pipeline 5369, 1 min 43 s) had
  moved `deploy`, nas at 23:14:12Z, nixci at its tick (23:14:42Z), kopia at 23:15:43Z. All six
  read `staged`, none `running`: nas, kopia and msa2 each ran a system it had switched to since
  its boot, and staged it for the next.
- **The forge's push mirror carried `main` while `main*` alone protected it**:
  `gitlab-mirror-watch` read msa2's copy at `a32e8171`, the merged commit, at 23:25:24Z.
- **The round by hand**, in `docs/runbook-reboot-round.md`'s order, 23:16:38Z to 23:34:46Z:
  msa2's services stopped (29 of 29 in 38.7 s, none forced); kopia, nas and msa2 by
  `manamesh-safe-stop reboot`, dark 68 s, 49 s and 55 s, msa2's GitLab answering 80 s after its
  boot; then nixci, wallbee and forgebee through the press's lane, dark 36 s, 33 s and 54 s, the
  forge serving again 3 min 45 s after its word. Each box booted the system it had staged.
  Gatus: `services_forge` failed twice and paged nobody; `deploy_forge-gate-manamesh` failed
  once; no host row went red.
- **The lift**, 23:34:58Z: each box `booted`, the update marked live (`live` in the entry,
  `by: the lift, by hand`), and `main` opened on the four GitLabs to the rules the roster
  declares.
- **Found after it**: the wall's row offered the same update again, since part 2's check read
  no `live` ([[press-refuses-live-update]]; refused since 2026-11-22, «What a start is refused
  for»). The landing that set `through` back to `gates`,
  merged at 23:39:12Z, took the row off. Not seen that night: a hold on the real wall.

## Proven on msa2 (2026-11-22): the update that went live is refused

[[press-refuses-live-update]], [[pi-consolidation]] #49, read on msa2 after !1803 (`df7ebb8f`,
applied 00:45:16Z) and before part 1's morning run. `live` named the update of run
`20261121T223714Z`, which was also the newest prepared one, and msa2's roster said `gates`:

| What was asked | What it said |
|---|---|
| the hub's row 2, at 00:20:19Z, before the landing | `the roster stops part 2 at its gates, so the wall does not start it`, and the wall's start of that run a 409 in those words |
| `press-feed --answer 2`, and with the run named, 00:45:31Z | `the update run 20261121T223714Z prepared went live at 2026-11-21T23:34:59Z — part 1 prepares the next`, exit 0 |
| `systemctl start manamesh-press-stage@20261121T223714Z`, then `@newest` | each `refused:` in those words, `this start did nothing`; each unit `Result=success`, exit 0; `runs-2` twelve runs before and after, `status-2.json` untouched |
| the reporter by hand, then the hub's feed | row 2 in the same words, `live` false and no update named |
| the wall's start of that run through the hub, 00:45:41Z | a 409 in the same words; update-control's journal: `part 2 not started — …`, and no unit started |

No unit failed and no row of Gatus's 81 turned red; part 1's row was pushed green after the
refused starts. Not seen: the real wall's panel itself, which draws the row the feed carries,
and the row once part 1's next run has prepared a newer update, when it says the roster's
word again.

## Proven on msa2 (2026-11-22): a hold's page

[[press-hold-page]], [[pi-consolidation]] #51, read on msa2 after !1814 (`35f25dca`, merged
22:37:08Z, main's gate green 22:39:02Z, applied by 22:44:45Z). The reporter's unit then ran on
`press-report/v3`, its `pages_url` the roster's `https://ntfy.manamesh.org/manamesh-update`; a
pass by hand said `green — pushed`, with no hold where the press stands, no `hold-page.json`
and no failed unit. The drill was «A hold's page, fired for real», as written there, at
22:45:09Z, its hold at `nas`, of run `drill`, saying it is a drill:

| The pass | What it said | What it kept |
|---|---|---|
| 1, to `https://ntfy.manamesh.org/press-drill`, a door that takes no page | `the hold at nas was not paged: ntfy answered 413`, then `RED: the hold at nas was not paged — ntfy answered 413; the next pass sends it`; exit 0 | no `hold-page.json` |
| 2, to the roster's address | `paged the hold at nas — ntfy took it as B6b7TtO0KX1N`, then `green` | `hold-page.json`: the hold's `at`, `box` and run, `sent` 22:45:09Z |
| 3, the same hold | `the hold at nas stands — paged at 2026-11-22T22:45:09Z`; nothing sent | the same |

Each push went to an address nothing listens on, so the real row took none. Read back from
NixMain on the topic, 15 minutes wide: one message, `B6b7TtO0KX1N` at 22:45:09Z, priority 4,
title `press held at nas`, and the three lines in Daniel's words, ending `part 2, run drill,
since 22:45 UTC`; the `press-drill` topic holds nothing — nginx answered 413 and ntfy never
saw it. It arrived on Daniel's phone: *"yes the page arrived on my phone"*. The real state folder was left as
it was, and the drill's folders were removed.

In msa2's build, on NixMain: all six suites green — the reporter's 30 tests, eight of them new,
each of sixteen rules of the page broken once on purpose and turning it red — and msa2's
evaluation refused part 2's unit without `reporterPoke` as its ExecStopPost, by the
assertion's message. Not seen: a hold written by a real run and paged by the pass its unit
starts; a page ntfy did not take, sent by the timer's next pass on msa2.

## Proven on msa2 (2026-11-23): the first week

The seven mornings that decided the locks and the pins, read on msa2 at 09:07:50Z with the
commands of «Where a run is kept, and how to read it» and «What is kept», while no part of the
press and no build ran and with the weekly cleanup of 01:30Z behind them
([[press-first-week-read]]). Each ended `prepared`, and none waited for msa2's build lock. CPU,
peak, received and written are systemd's own count; *new* is what a run reached that no kept run
before it did.

| Morning, 06:45 UTC | Run | Took | Walk | msa2's system | Downloaded — images fetched, known | CPU | Peak | Received | Written | New |
|---|---|---|---|---|---|---|---|---|---|---|
| Tue 2026-11-17 | `20261117T064500Z` | 5 min 43 s | 229 s | 91 s | 1,855,202,812 B — all 13, no memory yet | 2 min 34 s | 4.3 G | 1.7 G | 2.5 G | 0.67 GB |
| Wed 2026-11-18 | `20261118T064501Z` | 5 min 34 s | 69 s | 198 s | 282,306,753 B — 1, 9 | 4 min 7 s | 13.2 G | 512.6 M | 6.5 G | 4.54 GB |
| Thu 2026-11-19 | `20261119T064501Z` | 6 min 59 s | 151 s | 245 s | 1,014,940,170 B — 5, 6 | 3 min 49 s | 6.3 G | 978.4 M | 4.6 G | 2.74 GB |
| Fri 2026-11-20 | `20261120T064501Z` | 8 min 1 s | 225 s | 155 s | 1,854,917,253 B — 6, 6 | 6 min 1 s | 16.1 G | 2.4 G | 14.9 G | 10.90 GB |
| Sat 2026-11-21 | `20261121T064501Z` | 3 min 30 s | 60 s | 68 s | 140,635,587 B — 1, 12 | 3 min 7 s | 14.6 G | 568.8 M | 6.4 G | 5.37 GB |
| Sun 2026-11-22 | `20261122T064500Z` | 7 min 3 s | 32 s | 321 s | 2,329,256 B — 0, 12 | 4 min 31 s | 5.5 G | 120.8 M | 2.5 G | 0.28 GB |
| Mon 2026-11-23 | `20261123T064500Z` | 7 min 38 s | 60 s | 330 s | 267,735,045 B — 1, 11 | 4 min 42 s | 4.8 G | 265 M | 2.1 G | 2.43 GB |

- **The week:** 44 min 25 s of runs and 28 min 50 s of CPU. 5.42 GB downloaded, 1.86 GB of it on
  the first morning, before a run remembered its images (since that day's landing, «Proven on
  msa2 (2026-11-17): a run fetches an image once») — about 590 MB a morning since. Podman's image,
  about 265 MB, moved on four of the six mornings that remembered. 21 to 24 subjects moved each
  morning, two of them held, since nothing was merged all week. GitHub was asked 13 to 22 times
  a walk, of its 60 an hour.
- **msa2's own system** took 68 to 330 s, the largest part of a morning from Wednesday on:
  manamesh's `main` moved under every morning, and on the three mornings whose build logs were
  read — 2026-11-19, 22 and 23 — its build made 51 to 62 derivations again, `press-prepare` among
  them, whose build runs this folder's suites. That those are most of its seconds is not measured.
- **What a week keeps:** the 20 kept runs — the five of 2026-11-16, the seven mornings and eight
  runs by hand — reach 8,393 paths, 198,349,344,208 bytes (184.7 GiB). 1,114 of them,
  14,423,264,528 bytes (13.4 GiB), are reached by no other root on msa2: what a cleanup would free
  if the press kept nothing — 29.2 GiB on 2026-11-16, while the first update that moved anything
  was new. msa2's store held 130,377 paths, 421.3 GiB, and its disk had 691,010,347,008 bytes free
  of 1,967,317,549,056 (63 % used): 16.1 GB less than at 06:58Z on 2026-11-17, across everything
  msa2 writes, after the cleanup of 01:30Z had freed 41,267.2 MiB of the store and 14.9 GB of
  docker's.
- **The memory peak**, 16.1 G at most, is a run's largest draw on msa2, which has 91 GiB.

Daniel's call on these numbers: Monday and Friday is the cadence of part 1 and of the whole
press, and part 1 stays daily while the press is built (ADR-0102's amendment of 2026-11-23).
Not carried out: on 2026-11-30 part 1 left its timer altogether («The schedule»).

## Proven on msa2 (2026-11-23): the box repos after the estate's own gate

[[own-repo-boxes-stage-after-main-gate]], [[pi-consolidation]] #50; ADR-0102's amendment of that
day. Every number below was read on the GitLabs, the hub's feed and the boxes' own journals.

- **The drill** («Part 2's wait for the estate's own gate»), after !1820: with the forge's gate
  at 90 s the twin stayed a draft, its `main` unmoved, from the forge's merge (11:53:01Z) until
  that merge's pipeline on `main` (5421) passed, and merged one second after the press read it
  green (11:54:39Z).
- **What the drill found.** A red `main.txt` showed no red gate: GitLab made no pipeline at all
  for the merged commit on `main`. Its CreatePipelineWorker said *"You do not have sufficient
  permission to run a pipeline on 'main'"* 1.4 s after the merge, the press having closed `main`
  in between; in the case before, the pipeline had come 0.4 s after the merge. wallbee's `main`
  had lost its pipeline for #16's merge the same way. Since !1821 each closing waits for that
  pipeline, a minute at most («The merge, and how `main` is closed», 5).
- **The drill again**, after !1821: the forge's pipeline 5427 was made before the closing and
  went red on `main`, and the run held at `forge's gate on main` 45 s into its merge station,
  the twin never merged — its merge request closed, its `main` and its rule untouched — and the
  lift opened the forge alone. With a 60 s clock and a 150 s gate, it held at that gate 60 s
  after the merge.
- **The real run**, run `20261123T143350Z`, on the update that moves nothing (part 1 by hand
  under the `update` hold, run `20261123T124629Z`), started by Daniel's two taps at 14:33:50Z and
  `staged` at 14:44:47Z. manamesh merged at 14:36:23Z; GitLab made pipeline 5437 for it at
  14:36:24.775Z, before the closing; it passed at 14:38:12Z, the press read it green at
  14:38:33Z, and only then merged nixci (14:38:35Z), wallbee (14:38:36Z) and forgebee
  (14:38:39Z), each of which then got a pipeline of its own on `main` (2898, 5438, 2899). The
  feed said `waiting for manamesh's gate`, the merge station at `1 of 4`, from 14:36:49Z. By the
  boxes' own journals wallbee built from 14:38:45Z and staged at 14:39:14Z, forgebee from
  14:38:47Z to 14:39:12Z, and nixci at its tick, from 14:44:09Z to 14:44:26Z: nixci's own build
  no longer meets manamesh's gate. nas and kopia ran the update already; msa2 staged at 14:38:41Z.
- **The round by hand**, in `docs/runbook-reboot-round.md`'s order, 14:46:21Z to 15:05:03Z:
  msa2's services stopped (29 of 29, none forced, 40.1 s); kopia, nas and msa2 by their safe
  stop, dark 72, 51 and 52 s, msa2's GitLab answering 78 s after its boot; nixci and wallbee
  through the lane, dark 32 and 37 s; forgebee's word at 15:01:17Z, after wallbee's 15:00 tick,
  and the forge serving again at 15:05:03Z. Each box booted the system it had staged.
- **The lift**, 15:05:13Z: every box booted, the update marked live, `main` open on the four
  GitLabs, and the wall's second row refusing the live update by name. The landing that set
  `through` back to `gates` followed.
- **Not seen**: whether the update tile shows `part 2 · waiting for manamesh's gate` whole at
  the wall's width; a red gate or a clock out on the real repos (fired on the drill projects);
  a real repo whose GitLab makes no pipeline within the minute.

## Proven on msa2 (2026-11-23): part 3's start and its stop

[[press-stops-the-services]], [[pi-consolidation]] #53, read on msa2 after !1825 (`1e81e938`,
applied by 17:46:51Z) with the estate in sync and nothing staged, by two runs by hand, each
started over one ssh session that waited on msa2 itself — the second killed under the stop, on
Daniel's D5 (*"pages and downtime are not an issue. we can go with B."*). Before either, part 3's
answer on msa2 and, once the reporter had written the entry anew (17:47:09Z), the hub's row 3:
`no update is staged — part 2 stages one`.

| | Run `20261123T174730Z`, by hand | Run `20261123T175121Z`, killed under the stop |
|---|---|---|
| started | 17:47:30Z, `systemctl start --wait manamesh-press-live` | 17:51:21Z, `--no-block`; SIGKILL to the unit's cgroup at 17:51:23.5Z, its stop 1 of 29 in |
| the stop, by its own receipt | 29 of 29 stopped in 40.3 s; 4 already down — factorio, both Foundry worlds, minecraft; none left running, failed, unread or forced; hub and ntfy active, by the receipt and by the run's own read | went on without its client: 29 of 29 in 16.3 s, green |
| the band, from the hub's feed | `stop` counted 1, 26, 28 of 29, then `29 stopped`, 41 s; `not live` at 17:48:11Z | `died` at once — the feed's own rule — and `ended without a word` on `stop` |
| the stop step | 29 of 29 active again in 17 s, 17:48:29Z; the unit clean | waited 15 s for the stop, then 29 of 29 active again, 28 s in all, 17:51:51Z; recorded the run `died` — `killed by SIGKILL — signal; found by its unit's stop step`; the unit `failed`, `Result=signal` |
| msa2's service units | 31 active before and after, the same 31 | the same |
| Gatus | `services_gitlab` and `services_obsidianai` each missed one probe and were green on the next, by 17:50:48Z and 17:51:08Z: one short of ntfy's two. Nothing paged | `services_gitlab` missed one probe, green on the next; `hosts_msa2` red at its 17:54:42Z push, `1-failed-units` — the killed run's unit — one page by ntfy at priority 4, resolved at its 17:59:58Z push after `systemctl reset-failed manamesh-press-live` by hand at 17:54:51Z |

- **The wall's own screen**, read off wallbee's kiosk session at 17:55:39Z, the menu opened with
  one tap and closed by itself: row 3, *go live*, `no update is staged — part 2 stages one`,
  `last ran today 18:51 · died` — the wall's clock is Berlin's — and `not now`.
- **Measured on the way:** the stop took 40.3 s in the first run and 16.3 s in the second, the
  spread GitLab's own stop is known for (`docs/runbook-reboot-round.md`); the services were off
  about a minute from the first unit's stop to the last one's start, and GitLab served again
  about two minutes after its start. While the services come back the wall shows their reds
  plainly: the run has ended, and no station of it is running to explain them.
- **A unit that failed keeps `hosts_msa2` red** — a stop, a crash, a death or a stop step that
  failed — until a hand clears it, once it has read the record (`systemctl reset-failed
  manamesh-press-live`), or the next run of part 3 ends clean: part 3 has no lift of its own yet.
- **Not seen on msa2:** a stop that went wrong, a stop step that failed, a crash, a run that
  carried a staged update — each fired in the suite alone; the band on the wall's own screen
  while a run of part 3 was in flight, read off the hub's feed instead.

## Proven on msa2 (2026-11-23): part 3's snapshots

[[press-takes-its-snapshots]], [[pi-consolidation]] #54, read on msa2 after !1827 (`f4ff1e3b`,
applied by 19:33:13Z) with the estate in sync and nothing staged, by three runs by hand, each
over one ssh session that waited on msa2 itself — on Daniel's D5 (*"B - we dont care about
downtime"*): one whole, one killed in its snapshots, one with a job failed on purpose. Each run's
snapshots were read back from the backup box's own inventory, the kopia server's `snapshot list
--all`, for the run's window.

| | Run `20261123T200400Z`, whole | Run `20261123T202142Z`, killed in its snapshots | Run `20261123T203005Z`, craig's job failed on purpose |
|---|---|---|---|
| started | 20:04:00Z, `systemctl start manamesh-press-live` | 20:21:42Z, `--no-block`; `systemctl kill --signal=KILL --kill-whom=main` at 20:24:10.6Z, 0.4 s after GitLab's job — the seventh — began | 20:30:05Z, after a runtime drop-in gave `kopia-backup-craig` an `ExecStartPre` of `false`, read back by `systemctl cat` |
| the backup box | answered the first asking, in 1 s | answered | answered |
| the stop | 29 of 29 in 39.7 s, 4 already down, hub and ntfy up | 29 of 29 | 29 of 29 in 39.2 s |
| the snapshots | 16 of 16 in 414 s: ntfy's window first and alone, 20:04:41–48, then one start every 20 s to 20:09:28; each job 2–12 s, but GitLab's 29 s and nextcloud's 187 s — nas's own snapshot of `/tank/nextcloud`, 2 min 56 s, last night's whole job 31 s; none of the stop's units back after, hub and ntfy up; `16 taken` | six had ended when the run died, GitLab's running: it ran to its own end at 20:24:15.18Z, nas's half in 1.4 s; the band `ended without a word` on `backup`, 6 of 16 | 15 of 16 in 289 s; craig's start returned 1 — `Job for kopia-backup-craig.service failed because the control process exited with error code` — and the station said `1 failed: craig`; the run ended `not live`, *the snapshots: failed: kopia-backup-craig.service* |
| each job's own words | every journal: *no service unit was running before the snapshot — leaving stopped*; ntfy's stopped and restarted the pager; wallbee's took the watch-tower's identity with Gatus's pod running, active since 14:54:40Z | the same | the same; the drop-in removed at once after the run, `DropInPaths` empty |
| the backup box's inventory | 24 new: msa2 15 of 15, nas 8 of 8, wallbee 1 of 1, forgebee 0 of 3 | 9 new — the seven jobs started: msa2 7, nas 1, wallbee 1, forgebee 0 | 23 new: msa2 14 of 15, craig's missing, nas 8 of 8, wallbee 1 of 1, forgebee 0 of 3 |
| the stop step | 29 of 29 active again in 18 s, 20:11:53Z; the unit clean | waited 5 s for GitLab's job, then 29 of 29 active again in 22 s; the first service began starting at 20:24:15.89Z, 0.7 s after the job ended, the last at 20:24:20.93Z; recorded the run `died` — `killed by SIGKILL — signal; found by its unit's stop step`; the unit `failed`, `Result=signal` | 29 of 29 active again in 15 s, 20:35:49Z; the unit clean |
| Gatus | the services' rows missed 4 probes each, 20:04:4x–20:10:4x, and paged; ntfy's missed 1, its own window; all green again at 20:21:27Z, GitLab the slowest back | the killed unit, reset by hand at 20:25:34Z between `hosts_msa2`'s pushes, paged nothing; all green at 20:29:53Z | `hosts_msa2` red at its 20:33:08Z push, `1-failed-units` — craig's job — and paged; craig's unit reset by hand at 20:36:38Z |

- **The forge was not touched**: no snapshot of forgebee's in any window, its pod active since
  15:02:42Z throughout; its snapshot is forgebee's own reboot unit's ([[forgebee-in-the-press]]).
- **Measured on the way:** the services were off about 7 min 52 s in the whole run. The spacing
  alone puts the last start 4 min 47 s after the station begins; the slowest job sets the rest,
  and a nas-side snapshot can take minutes when a day's changes wait for it.
- **A run's outage meets whatever runs on a schedule inside it.** Run 3 met two:
  forgebee's self-update ticked at 20:30:11Z, could not fetch its repo from msa2's GitLab, which
  the stop had stopped, and failed at 20:32:11Z — *no press has said it is away* — so
  `hosts_forgebee` went red from its 20:35:03Z push, green again at 21:02:08Z after its 21:00:14Z
  tick fetched cleanly; and obsidianai's hourly box check ran at
  20:33:42Z with its gateway stopped, and its two self-test boxes failed and stayed failed units,
  `hosts_msa2` red until a hand reset them at 20:53:37Z. Neither is part 3's fault; both are
  inputs for [[press-carries-on-after-msa2]] (GitLab is away from the stop on, not only at msa2's
  reboot) and [[press-intended-downtime-quiet]].
- **Not seen on msa2:** the backup box not answering, a snapshot still running at the stop step's
  bound, a start queued and not yet begun, a run stopped in its snapshots, a service that came
  back — each fired in the suite alone; the band on the wall's own screen.
- **Found and not mended:** a killed run's record lacks the job it had just started — run 2's
  names six started, GitLab's start not yet written when it died — since the record is written
  at the band's moves; the stop step waits on every job's unit regardless.

## Proven on msa2 (2026-11-24): part 3 reboots nas and kopia

[[press-reboots-nas-and-kopia]], [[pi-consolidation]] #55, read on msa2 after !1849 (`d8c29efc`,
applied on nas by 19:38:39Z, kopia by 19:40:40Z and msa2 by 19:44:07Z) with the estate in sync,
Gatus green and nothing staged, by two runs by hand, each over one ssh session that waited on
msa2 itself — on Daniel's D5 (*"B - no downtime concerns"*): one whole, to kopia's reboot, and
one killed with SIGKILL while nas was away. Before them, on both boxes, sudo allowed the lane's
user its status script and `systemctl start --no-block manamesh-safe-reboot.service`, and no
plain reboot; and the installed `press-feed`, with the module's hand-over and an update staged in
a scratch state folder under `/run`, answered `part 3 is built as far as kopia's reboot, so the
wall does not start it`.

| | Run `20261124T194517Z`, whole | Run `20261124T202310Z`, killed while nas was away |
|---|---|---|
| started | 19:45:17Z, `systemctl start manamesh-press-live` | 20:23:10Z, `--no-block`; `systemctl kill --signal=KILL --kill-whom=main` at 20:31:27Z, the second its record said nas was away |
| the backup box, the stop | answered the first asking; 30 of 30 stopped in 38.9 s, 3 already down, none forced | answered the first asking; 30 of 30 in 18.0 s |
| the snapshots | 16 of 16 in 289 s, nextcloud's the slowest at 18 s | 16 of 16 in 461 s, nextcloud's 234 s — nas's own snapshot, 32 minutes after nas's reboot |
| nas | sent its reboot at 19:50:47Z; its safe stop `prepared in 0.1s — clean` at 19:50:48Z, its journal stopped 19:50:51Z; away to the lane 19:51:03Z; its kernel 19:51:20Z; `back in 61 s` at 19:51:48Z, on `md027qqm…`, the system it was to boot, its pool ONLINE | sent at 20:31:11Z; its safe stop at 20:31:12Z; away 20:31:27Z, and the run killed; its kernel 20:31:44Z, sshd 20:31:53Z, its NFS server 20:32:04Z; boot `c65625a3…`, on `md027qqm…`, its pool ONLINE |
| kopia | sent at 19:51:48Z; its safe stop the same second; away 19:52:03Z; its kernel 19:52:32Z; `back in 75 s` at 19:53:04Z, on `cvy2ysk7…`, its pool ONLINE | not reached, as its station waited |
| the stop step | 30 of 30 active again in 16 s at 19:53:19Z, no box left to wait for; the unit clean | recorded the run `died` — `killed by SIGKILL — signal; found by its unit's stop step` — waited 45 s for nas (`boxes_waited_s`), then had 30 of 30 active again at 20:32:26Z: msa2's first services started at 20:32:12Z — gitlab and nextcloud, jellyfin a second later — 8 s after nas's NFS server, and none between the kill and nas's return; the unit `failed`, `Result=signal`, reset by hand at 20:33:12Z |
| the services off | 8 min 1 s, 19:45:18Z–19:53:19Z | 9 min 1 s to the first start, 20:23:11Z–20:32:12Z |

- **Each box went down through its safe stop**, read in its own journal of the boot before —
  `[safe-stop] sync: 0.01s`, `prepared in 0.1s — clean. Handing over to reboot.` — a second after
  the press's send, and came back on a new boot id, on its next boot from before the run (a
  landing had switched it there live since its last boot), with `zpool status -x` healthy.
- **msa2 did not reboot**, and its services came back over its hard NFS mount, whose server had
  rebooted beneath it: `/tank` read at once after each run, and jellyfin and nextcloud, both on
  `/tank`, answered 200 from a mesh peer.
- **A run's outage meets whatever runs on a schedule inside it**, as #54's did: obsidianai's
  hourly self-test boxes at 19:47:05Z, with its gateway stopped, failed and stayed failed units,
  `hosts_msa2` red until a hand reset them at 19:54:01Z; the mesh's handshake canary could not
  restart its stopped sidecar (`canary-restart-failed`, two probes in each run) and was green at
  its first probe after; and the update ticks of the two boxes that take their repo from msa2's
  GitLab found it stopped by run 2 — `no press has said it is away` — and failed: nixci's at
  20:31:03Z, mended by its 20:44:03Z tick, `hosts_nixci` red from 20:37:09Z to 20:49:05Z; and
  forgebee's at 20:30:25Z, `hosts_forgebee` red from its 20:33:24Z push to 21:00:28Z, after its
  next tick — every row green from then on.
- **Not seen on msa2:** every way a reboot goes wrong — refused, never down, not back, back on
  another system, a pool not ONLINE — and a box held to a staged update's system, each fired in
  the suite alone; a box that does not come back is #57's ([[press-holds-at-a-box]]), fired there
  by pointing its loader at an older generation by hand. The band on the wall's own screen while a
  run rebooted a box; and the row's words on the wall, whose row says `no update is staged — part 2
  stages one` with nothing staged.
- **Found and not mended:** obsidianai's doors check, back after run 1, lost both of its first
  pushes to Gatus — `push failed: URLError` at 20:06:04Z and 20:07:07Z — while msa2's own host row
  pushed at 20:03:29Z and 20:08:38Z, so the row stayed red until its heartbeat ran out at 20:21:49Z
  and its next push landed at 20:21:58Z. The check names the error's type and not its reason
  (`hosts/msa2/obsidianai-doors/doors_check.py`, `push`), so the cause is unread: a sighting for
  [[mesh-reachability-gaps]].

## Proven on msa2 (2026-11-25): part 3 reboots msa2 and carries on after its boot

[[press-carries-on-after-msa2]], [[pi-consolidation]] #56, read on msa2 after !1860 (`a0c314a9`,
merged 08:26:12Z, applied on msa2 by 08:36:21Z; nas and kopia took no new system) with the estate in
sync, Gatus green and nothing staged, by two runs by hand — on Daniel's D6 (*"B"*): one whole, to
`green`, and one killed with SIGKILL while its carry-on waited for green. Each was started with
`systemctl start --no-block manamesh-press-live` and followed from the hub's feed, and the kill was
one ssh session on msa2 that waited for the green station to be under way. Before them, the landing
itself started `manamesh-press-carry-on.timer`, whose first run, 30 s after the switch, said `no
run of part 3 waits to be carried on — nothing to start` and ended clean; and the installed
`press-feed`, an update staged in a scratch state folder under `/run`, answered `part 3 is built as
far as the estate turning green, so the wall does not start it`.

| | Run `20261125T083732Z`, whole | Run `20261125T090218Z`, killed in its green wait |
|---|---|---|
| started, the stop, the snapshots | 08:37:32Z; 29 of 29 stopped in 22.9 s, 4 already down; 16 of 16 in 289 s | 09:02:18Z; the same, the stop at 09:02:19Z |
| nas, kopia | `back in 61 s`, `back in 75 s`, each on the system it was to boot, its pool ONLINE | `back in 61 s`, `back in 70 s` |
| msa2's send | 08:45:03Z: its safe stop `0/0 stopped` — the services were off — the hub and the pager dropped, `prepared in 4.1s — clean` at 08:45:07Z | 09:12:33Z; `prepared in 4.2s — clean` at 09:12:37Z |
| the shutdown's stop of the unit | 08:45:07Z: `msa2 goes down by part 3's own reboot (SIGTERM) … the run carries on after it`; its stop step the same second, `which is going down … nothing is started`; the unit `Deactivated successfully` — the record still `running`, `parked` | 09:12:37Z; the stop step at 09:12:38Z, the same words |
| msa2 dark | journal stopped 08:45:10Z, kernel 08:45:34Z; the hub up at 08:45:50Z, the wall's feed away about a minute (08:45:13Z–08:46:13Z, read every 15 s) | journal stopped 09:12:40Z, kernel 09:13:00Z; the hub up at 09:13:17Z |
| the trigger and the carry-on | 08:46:19Z: `msa2 is back from part 3's own reboot of run 20261125T083732Z — manamesh-press-live.service started`; the same second `carried on after msa2's reboot`, `msa2: back in 76 s`, on `jam4iw0x…`, the system it was to boot, a new boot id | 09:13:46Z, `back in 73 s` |
| `green` | 28 asks, 19 rows red at most, green at 08:59:53Z — 813 s; the last red `hosts_nixci`, from nixci's update tick that failed while msa2's GitLab was away (red 08:47:53Z–08:59:44Z) | 4 asks, still red (`mesh_handshake-canary`, `services_obsidianai-doors`), when the kill came at 09:15:26Z |
| how it ended | `not live` — `part 3 is built as far as the estate turning green, and a run ends there: msa2's boot started its services`; the stop step started nothing, the unit clean | the stop step recorded it `died` — `killed by SIGKILL — signal; found by its unit's stop step` — `green` bad, `ended without a word`; started nothing; the unit `failed`, `Result=signal`, reset by hand at 09:15:53Z; every row green again at 09:20:08Z, `services_obsidianai-doors` last |
| the services off | 08:37:33Z until msa2's boot brought them back — gitlab, nextcloud and jellyfin at 08:48:11Z, about 10½ minutes | 09:02:19Z to 09:13:39Z, about 11 minutes |

- **The press's own reboot hands over and nothing holds the shutdown**: the run's process ended at
  the shutdown's SIGTERM in the second its safe stop finished, its stop step started nothing and
  wrote nothing over the waiting run, and msa2 was dark 24 s (run 1) and 20 s (run 2) from its
  journal's end to its kernel. The reporter's poke at that stop was refused by systemd — `Transaction
  … is destructive` — and its `-` kept it from failing anything.
- **The run waits to be carried on, and is**: `carry-on.json` stood from the send until the carry-on
  took it, the wall drew the run at msa2's station across the reboot, and the trigger started the
  unit once, 45 s after msa2's kernel (run 1: its timer's 30 s after the boot's timers). The run's
  `away` for msa2 stayed empty: the shutdown's stop reached it before its next once-a-second read of
  systemd saw `stopping`.
- **What msa2's boot starts is what runs** (D5): the pirates world, down before run 1, ran after its
  boot — started by `foundryvtt-smoke-start` (ADR-0052), the boot's own unit, not by part 3.
- **The green wait waited out the press's own reds**, as #56 sized it: every row but `hosts_nixci`
  was green within seven minutes of msa2's kernel — `services_gitlab` at 08:50:43Z,
  `services_obsidianai-doors`, whose check had failed in the outage, at 08:52:18Z — and `hosts_nixci`
  last, a tick inside the GitLab's absence. forgebee's ticks fell outside that absence in both runs,
  and nixci's in the second. `reboot_nixci`, `reboot_wallbee` and `reboot_forgebee` were excused and
  none was red.
- **Not seen on msa2:** a send systemd refuses, an msa2 that never goes down, one that comes back on
  another system or past its 20 minutes, a green that ends at its bound, and the trigger finding a
  file it cannot read — each fired in the suite alone; msa2 back on another system is #57's to fire
  live ([[press-holds-at-a-box]]). A run killed between msa2's send and its way down.


## Proven on msa2 (2026-11-25): part 3 holds where a box does not come back as it was to, and where the estate does not turn green

[[press-holds-at-a-box]], [[pi-consolidation]] #57, read on msa2 after !1871 (`1955f4c5`, merged
12:23:55Z, applied on msa2 by 12:34:01Z; nas and kopia took no new system) by three runs by hand,
nothing staged — Daniel's D5 (*"as recommended"*), each started with `systemctl start --no-block
manamesh-press-live` and followed from the hub's feed, each hold lifted once read back. Each box
was made to fail by its own loader, with no code of the estate's (systemd-boot 260.5 on nas, kopia
and msa2, `One-shot entry control` and `One-shot menu timeout control`). The route changed from
the one laid out, said to Daniel before the first run and taken with his *"Ok proceed as
recommended"*: nas's and kopia's generations before their current ones differ from them only in
the lane — the older one's `reboot` is a bare `systemctl reboot`, from before
[[press-reboots-nas-and-kopia]] — so the box pointed at its older generation was kopia, brought back
onto its own by its safe stop before the lift, that no run would send the older lane its reboot;
nas would have needed msa2's services stopped first, for msa2 holds its `/tank` as a hard mount.

| | Run `20261125T123525Z`: another system | Run `20261125T125025Z`: not back | Run `20261125T132546Z`: not green |
|---|---|---|---|
| how it was made | kopia's loader pointed once at generation 150 (`bootctl set-oneshot`, 12:35:20Z) | after the first lift; kopia's loader told to wait 1320 s at its menu (`bootctl set-timeout-oneshot`, 12:50:16Z) | after the second lift; the hello pod stopped by hand at 13:38:45Z, right after msa2's boot |
| every box first | nas, kopia, msa2 `ready` | the same | the same |
| the stop, the snapshots | 29 of 29 in 41 s, 4 already down; 16 in 395 s | 29 in 40 s; 16 in 505 s | 29 in 40 s; 16 in 398 s |
| nas | `back in 61 s` | `back in 61 s` | `back in 61 s` |
| kopia | sent 12:43:43Z; read back on a new boot on `a23im2ak…`, not the `cvy2ysk7…` it was to boot: `booted another system` | sent 13:00:32Z, away from 13:00:48Z: `not back in 20 min` at 13:20:32Z | `back in 75 s`, on its own 151 |
| msa2 | — | — | sent 13:35:22Z; dark 21 s, its journal's end to its kernel; carried on in its new boot, `back in 73 s` at 13:36:35Z |
| the hold | 12:44:59Z at kopia, its why the station's sentence, `main` open; the unit `failed` (`exit-code`) | 13:20:32Z at kopia, `… — msa2's services stay dark until it is back, and a hand starts them`; the unit `failed` | 14:26:35Z at `green`: `still red 50 min after it began: estate_hello, services_claude-usage-credential`, 101 asks over 3000 s, the boxes after msa2 excused their reboot debt; the unit `failed` |
| its page | `LNiphykaZurL`, 12:44:59Z, priority 4: `press held at kopia` · the why · `lift on msa2: manamesh-press lift` · `part 3, run 20261125T123525Z, since 12:44 UTC` | `Qx12Eyl2pR9o`, 13:20:32Z, with the dark-services words | `ju092vzO5t9o`, 14:26:35Z: `press held at green` |
| the stop step | kopia up on 150, nas up: 29 of 29 started again in 16 s | kopia away: `kopia not back 0 s on — msa2's services stay dark …`, nothing started, `· not started again: kopia not back` | `the press's own box rebooted, and its boot started the services`: nothing started |
| after it | kopia back onto 151 by its safe stop with a 60 s menu wait (12:46:10Z–12:48:09Z; loader 1 min 1.3 s) — the countdown seen working; the lift at 12:48:36Z | kopia booted its own 151 at 13:23:30Z, loader 21 min 58.8 s; the 29 units started by hand from the stop's receipt at 13:23:43Z, 29 active in 18 s; the lift at 13:24:07Z | the canary green at 14:27:00Z, hello started at 14:27:35Z; the lift at about 14:27:40Z |
| the services off | 12:35:26Z–12:45:15Z, about 10 minutes | 12:50:26Z–13:24:01Z, about 33½ minutes | 13:25:47Z until msa2's boot started them, about 11 minutes; hello alone, on purpose, until 14:27:35Z |

- **The run writes the hold where it ends, after its last status**: at kopia twice, by the run
  itself, and at `green` by its carry-on after msa2's boot. Each carried the run as it ended
  (`held`, red at its station), left `main` open, failed part 3's unit, was paged once by the
  reporter, stood in the wall's entry, and turned part 2's and part 3's answers into the hold's
  words. Part 1 ran on.
- **The lift takes it away, and part 3 runs again from its start**: runs 2 and 3 each started after
  a lift and walked from the stop; kopia, which held run 2, came back in run 3 on its own system.
  Each lift cleared part 3's failed unit (`inactive success`).
- **The services do as they would without a hold**: the stop step started all 29 in run 1, kopia
  being up though on another system; kept them dark in run 2 while kopia was away, a hand starting
  them from the stop's receipt once it was back; and started nothing in run 3, msa2's boot having
  started them.
- **The loader did the failing, with no code of the estate's**: kopia's one-shot entry and one-shot
  menu wait, each consumed by the boot that read it — 1 min 1.3 s and 21 min 58.8 s in its loader.
- **The outage's own reds were read, then cleared**: the hourly check of obsidianai's agent box,
  12:37:03Z, failed two self-test boxes in run 1's outage — reset, and the check run again by hand:
  success; a login of `estate-off` that ended inside msa2's boot, 13:38:26Z, left
  `session-3.scope` failed — reset (both «What it cannot see»). The handshake canary failed its
  restart test twice during run 1's stop and was green again at 12:48:25Z. The Claude usage meter's
  login passed its monthly deadline at 10:01:03Z, and its first refresh after it, at msa2's boot in
  run 3, blanked its token: a real red, which the hold at `green` named beside hello — a re-seed
  ([`app/claude-usage/README.md`](../../../app/claude-usage/README.md)), not the press's doing.
- **Not seen on msa2:** msa2 itself not back or back on another system, whose hold the carry-on writes
  by the same lines as `green`'s; a hold while an update is staged, and that update taken again from
  its start after the lift — nothing was staged (D2 of #52); a landing on top of the stage after a
  lift, which the first ask of every box ends with nothing stopped; and a hold whose entry cannot be
  written — each fired in the suite alone.

## Proven on msa2 (2026-11-25): part 3 whole — nixci, wallbee and forgebee after msa2, `main` opening, and the wall across wallbee's reboot

[[press-boxes-after-msa2]], [[pi-consolidation]] #59, read on msa2 after !1896 (`c45f2eb0`, merged
21:59:25Z, its gate green at 22:01:16Z, applied on msa2 by 22:10:39Z; nas and kopia took no new
system) by one whole run by hand, nothing staged — Daniel's D6 (*"as recommended"*) — started at
22:31:15Z with `systemctl start --no-block manamesh-press-live`, once Gatus's 81 rows were green, no
pipeline ran on the forge and the estate was in sync, just after the half hour so that msa2's
GitLab was away between forgebee's ticks. It was followed from the hub's feed and read back in its
record, on each box's own journal and from NixMain.

| Station | What it did |
|---|---|
| every box first | all six `ready` — nixci, wallbee and forgebee asked with nas, kopia and msa2 before anything stopped |
| the stop, the snapshots | 29 of 29 stopped in 31.7 s, 4 already down; 16 of 16 taken in 369 s, the forge's left to its own box |
| nas, kopia | `back in 61 s` (sent 22:37:58Z), `back in 75 s` |
| msa2 | sent 22:40:14Z, carried on in its new boot at 22:41:30Z, `back in 76 s`; the hub away 60 s from NixMain |
| green | `green in 392 s`, 14 asks, from 35 rows red to none — the three later boxes' reboot debt excused |
| nixci | sent 22:48:02Z: its press reboot asked the runner to finish what it held — it held nothing — and rebooted plainly, its kernel unchanged; away at 22:48:27Z, `back in 55 s` on the system it was to boot |
| wallbee | its station `goes dark in a moment` from 22:48:57Z, the hub's feed carrying it at 22:48:58Z, `wall` and `watch` on the station; sent at 22:49:27Z after its 30 s; away at 22:49:53Z, `back in 40 s`; its kiosk's session at 22:50:09Z, `the screen comes up on` |
| forgebee | sent 22:50:08Z: its own unit copied and took the mesh's Terraform states, stopped the pod at 22:50:10Z, took `/var/lib/gitlab` in 8 min 51 s and the forge's mesh identity, and rebooted at 22:59:19Z; away at 22:59:31Z, `back in 595 s` on the system it was to boot |
| open | 23:00:03Z to 23:03:04Z, 181 s: the four `main`s found open as the roster declares them — the forge's after its GitLab served again — and nothing marked live: `main stood open — nothing staged` |
| how it ended | `live` at 23:03:04Z, 31 min 49 s after its start; its unit `inactive success`; its stop step started nothing, msa2's boot having started the services; the press's entry as before the run — `main` open, nothing staged, no hold, `live` still the update of 2026-11-23 |

- **The forge was dark 12 min 42 s** by 2-second probes from NixMain (22:50:13Z to 23:02:55Z): GitLab's
  snapshot took 8 min 51 s, where #58's took 4 min 20 s and the nightly 56 to 108 s, and its GitLab
  answered 502 for some minutes after the box was back. `open` waited for it inside the lift's own 15
  minutes. `services_forge` failed seven probes in a row, so it paged at its sixth: a window this long
  is past what Daniel's six failures absorb ([[forgebee-in-the-press]]). `hosts_nixci` read
  `forge-unreachable` and `deploy_forge-gate-manamesh` its pull, both red until their next read.
- **What the forge's dark window took with it on the boxes that read from it**: wallbee's
  `gatus-config`, which fetches manamesh's deploy two minutes after every boot, gave up at 22:59:44Z
  after 7½ minutes — wallbee reboots right before forgebee, so that fetch meets the forge's window in
  every run — and the half-hourly ticks of wallbee at 23:00Z and of probepi failed on its 502; each
  box's row reddened on its failed unit. The three units were started again by hand at 23:05Z, once
  the forge served, and went through; at 23:10:47Z none of Gatus's 81 rows was red. The box's tick
  says why it took the failure for a fault: no press note said the forge was away
  ([[press-note-from-the-stop]]); the pages of a press's own outage are
  [[press-intended-downtime-quiet]]'s.
- **The wall's last frame was not seen by eye**: what the page on the wall reads was measured — the
  feed carried wallbee's station running, marked `wall`, with its beat's word, 29 s before the reboot
  went out, the kiosk's page loaded hours before the station began — and the page's drawing from it is
  the hub's check (`bandwall` and its four neighbours). The first real run, with Daniel at the wall,
  is where the glass shows it ([[press-backup-and-reboot]]).
- **Not seen on msa2:** an update staged — the boxes read booted and the update marked live by the run
  (D2 of #52: each build session proves itself with nothing staged); a box after msa2 not back, or not
  ready at its station; `main` that does not open, its hold, and the lift that reads the boxes there; a
  GitLab that answers 502 at `open` beyond the lift's wait — each fired in the suites alone. The run's
  ask of every box found all six ready, and nixci's runner idle, so neither its drain nor forgebee's
  wait for a tick was met.

## Proven on msa2 (2026-11-26): part 3 refuses while the estate is red

[[press-refuses-on-red]], [[pi-consolidation]] #62, read on msa2 after !1902 (`3df56d6c`, merged
16:05:15Z, main's gate green 16:08:08Z, applied on msa2 by 16:17:36Z; nas and kopia took no new
system): the unit's wrapper hands `PRESS_ESTATE_FIRST_S=${PRESS_ESTATE_FIRST_S-'1800'}`, the
installed `live.py` asks the estate first, and the unit's start timeout reads `4h 1min` (14460 s,
from 10630). Two runs by hand, nothing staged, `main` open, all 81 rows green and the estate in
sync before the first — Daniel's D7 (*"as recommended downtime is not an issue."*). Each was
started by a guard on msa2 that would have stopped the unit had its record ever said the estate
was read green (none did), with the wait shortened by a runtime drop-in on the unit — `/run`
only, read back by `systemctl show` before each run and removed after the second, `DropInPaths`
empty:

    # /run/systemd/system/manamesh-press-live.service.d/62-drill.conf, then systemctl daemon-reload
    [Service]
    Environment=PRESS_ESTATE_FIRST_S=120
    # the second run alone: the watch-tower, denied to this unit only
    IPAddressDeny=100.94.182.150

| | Run `20261126T161933Z`: a red row | Run `20261126T162305Z`: Gatus unread |
|---|---|---|
| how it was made | the hello pod stopped by hand at 16:18:11Z; `estate_hello` red on Gatus from its 16:19:20Z probe | the watch-tower's address denied to part 3's unit alone; msa2's host read Gatus (HTTP 200) at the same moment |
| the run | 16:19:33Z – 16:21:33Z, 5 asks over its 120 s, every box's reboot debt and `services_press-prepare` excused | 16:23:05Z – 16:25:06Z, 3 asks, each up to the read's 20 s |
| its ending | `not live` — `the estate: still red 2 min after the run began to ask: estate_hello, hosts_forgebee — nothing was stopped` | `not live` — `the estate: Gatus was not read 2 min after the run began to ask: Gatus did not answer: timed out — nothing was stopped` |
| the band | `stop` red, `still red at 2 min — estate_hello, hosts_forgebee`; `backup` and every reboot waiting | `stop` red, `Gatus unread`; the rest waiting |
| touched | nothing: no box asked (`ready` null), the backup box not asked, no stop (msa2 holds no stop receipt this boot), no reboot | the same |
| the unit | `inactive`, `success` — no page from the press; its stop step: `never reached its stop — nothing to start` | the same |
| the wall's feed | part 3, `not live`, at `stop` | the same |

- **A real red joined the drill**: `hosts_forgebee` turned red at 16:20:36Z, `1-failed-units` —
  forgebee's `manamesh-reconcile` had failed at 16:16:18Z when Cloudflare's API answered the DNS
  stack's plan with HTTP 503, nothing written — and the first run named it beside hello.
- **hello was down 4 min 31 s** (16:18:11Z – 16:22:42Z), answering again at 16:22:45Z: two failed
  probes, then two that went through, so `[I]` by the thresholds one ntfy page and its resolve, and
  no email, which needs four.
- **Not seen here**: a red that clears inside the wait, and the carry-on after msa2's boot asking
  nothing first — both the suite's (`test_live.py`), the first proven for real by part 3's first
  real run, which reads green before it stops anything ([[press-backup-and-reboot]], #17); the
  30-minute bound in a run, which the drill shortened; a NetBird outage or a full disk for real,
  which are red rows to the read (`estate.py`, WHAT IT STANDS ON) that the flake's check
  `press-estate-rows` holds Gatus's config to declaring; and the wall's glass, the feed it draws
  being what was read.

## Proven on msa2 (2026-11-26): a box's own way down

[[press-reads-reboot-unit]], [[pi-consolidation]] #64, read on msa2 after !1906 (`cc5344f0`, merged
19:07:54Z, main's gate green 19:10:02Z, applied on nas by 19:12:33Z, kopia by 19:13:46Z and msa2 by
19:19:46Z): nas's and kopia's lanes say `reboot_unit=manamesh-safe-reboot.service`, msa2's `none`,
each `system_state=running`; the unit's wrapper hands `PRESS_REBOOT_BOUND_S=${PRESS_REBOOT_BOUND_S-'1200'}`.
nixci's, forgebee's and wallbee's lanes, read from msa2 after their own landings, said the same of
theirs (estate-lib !31; nixci !95, forgebee !34, wallbee !44). One whole run by hand, nothing
staged, `main` open, the estate green by `estate.py` and in sync before it — Daniel's D3 of #64 and
his *"Show it at kopia (Recommended)"* — with three runtime drop-ins, each read back by `systemctl
show` before the run:

    # msa2, manamesh-press-live: the reboots' bound for the boxes before msa2 (gone with its reboot)
    Environment=PRESS_REBOOT_BOUND_S=300
    # kopia, manamesh-safe-reboot: its safe stop waits 7 min first (gone with its reboot) — its own
    # start timeout, 2 min, would have killed the wait, so it was raised for this run alone
    TimeoutStartSec=600
    ExecStartPre=/run/current-system/sw/bin/sleep 420
    # forgebee, forgebee-press-reboot: kopia reaches no server, as #58's sad run (removed by hand)
    IPAddressDeny=any

and a real gate job on nixci at its turn: a draft merge request on an empty commit (!1908, the
update guide's rehearsal shape, closed and its branch deleted after), whose pipeline a watcher on
NixMain started the moment `estate.py` read the estate green — 20:05:20Z, pipeline 5633.

Run `20261126T192810Z`, 19:28:10Z – 20:10:52Z, `held` at forgebee:

| box | sent | what its station said | its own unit, as part 3 last read it on its old boot | back |
|---|---|---|---|---|
| nas | — | `safe stop and reboot`, `away — waiting for its boot` | — | 71 s |
| kopia | 19:34:52Z | `its own reboot at work` from 19:34:58Z, then `away — waiting for its boot` at 19:41:58Z | `activating`, last at work 409 s after the send — past the 5 minutes; no line, the wait being a step before its main process | 486 s |
| msa2 | — | its own reboot, the hub blind 19:43:08–19:44:09Z | — | 74 s |
| nixci | 20:05:46Z | `its own reboot at work` from 20:05:54Z, `away` at 20:06:48Z | `activating`, last at work 46 s after the send: `press-reboot: asking gitlab-runner to finish what it holds and take nothing new` — four gate jobs ran on it from 20:05:30Z, and pipeline 5633 went green | 93 s |
| wallbee | — | `goes dark in a moment` at 20:07:36Z | `none` | 46 s |
| forgebee | 20:08:35Z | `its own reboot at work`, then `its own reboot failed` | `failed` (`exit-code`), last at work 122 s after the send: `forgebee-press-reboot: not rebooting: the forge's snapshot failed — the stop step starts the forge again, and this box stays up` | never went down |

- **`green` waited 20 minutes** (19:45:36Z – about 20:05:50Z) for two rows the press's own absence
  turned red: `hosts_forgebee`, forgebee's 19:30 tick having failed while msa2's GitLab was away,
  and `hosts_nixci`, whose 19:44 tick failed at 19:46:17Z — `gitlab.manamesh.org does not answer` —
  with msa2 back but its GitLab not yet ([[press-note-from-the-stop]]).
- **forgebee's failure was named within one ask**: its journal says the three snapshots failed
  from 20:08:35Z, `not rebooting` at 20:10:12Z, then the stop step started the forge again; part 3
  last found the unit at work at 20:10:37Z, its stop step still running, and held at the next ask,
  20:10:52Z, the unit's own line the hold's why — where until #64 it would have waited for 20
  minutes from the send, to 20:28:35Z, and said `never went down`.
- **After**: forgebee's drop-in removed and its unit reset at 20:11Z, no failed unit, the forge's
  pod active; the forge dark from its pod's stop at 20:09:18Z to its sign-in page answering by
  20:13:12Z; the lift waited for the forge's GitLab and found `main` open on all four repos, the
  hold gone; every row green at 20:15:00Z and the estate in sync. msa2's and kopia's drop-ins had
  gone with their reboots, kopia's safe stop back to its 2 minutes.
- **Not seen here**: the three hours' bound in a run, a box going down after its unit failed, and
  the stop step keeping msa2's services dark while a box's unit still works — each the suite's
  (`test_live.py`); nixci waiting out a self-update tick, whose line is its own; the hold's page
  on a phone, which the reporter sends as for any hold.

## Proven on msa2 (2026-11-28): probepi in the press

[[pi-consolidation]] #28, on Daniel's D3 B: an update that moves nothing, the `update` hold on and
`through` at `stage`, through the three parts started by hand on msa2, with probepi the seventh box
([[probepi-in-the-press]]; ADR-0102's amendment of that day). Every number was read on the boxes, in
the runs' records and on the hub.

- **The lane's `reboot`, nothing staged** (00:10:46Z): `probepi-press-reboot` said *the profile is the
  committed generation … a plain reboot boots it*; probepi was back 34 s later on the same system,
  booted plainly, a new boot id.
- **Part 1**, `20261128T001300Z`: prepared in 117 s, no moves, both holds read; seven systems, probepi's
  aarch64 one in 51 s under emulation — `6r4m3f5r…`, its view `ready-built`; the views' station `5 of 5`.
- **Part 2**, `20261128T001524Z`: `main` closed at the merge, every box staged at 00:29:34Z, 14 min 10 s
  in all. probepi at its 00:22 tick: *msa2 serves d545a05 as 6r4m3f5r…*, staged in 14 s — its profile
  set, `trial.conf` naming that system, the box still on what it booted. No tick waited on the
  manifest: the builder had served the commit before probepi asked (the wait is fired in estate-lib's
  check).
- **Part 3**, `20261128T040229Z`, started at 04:02Z — after the nightly backups and inside Gatus's
  mute, so that the forge's dark window paged no one at night — `live` at 04:25:26Z, 22 min 57 s: nas
  61 s, kopia 76 s, msa2 75 s, then nixci 40 s, probepi 87 s, wallbee 41 s, forgebee 107 s, each on the
  system it was to boot. probepi's unit at 04:18:16Z: *trial.conf names the profile's system … its one
  boot*; health at 04:18:49Z, the commit at 04:18:54Z, part 3's read at 04:19:41Z.
- **After it**, the forge's GitLab took minutes to answer after forgebee's boot, `services_forge` and
  `hosts_nixci` red meanwhile, muted; and msa2's deploy loop, which takes no timed pull between 02:30
  and 06:00, still named the stage as owing a reboot until its first pull after 06:00 — estate-sync's
  warning, no row red.

## Proven on msa2 (2026-11-27): part 3's first real run, from the wall

[[press-backup-and-reboot]], [[pi-consolidation]] #17 (ADR-0102's amendment of that day): decision
10's second step, an empty landing through parts 2 and 3, each part started by Daniel's two taps
at the wall. Every number below was read in the runs' records, on the boxes and on Gatus.

- **The update that moves nothing.** The roster's `update` hold (!1925, `3afae06c`, applied on
  msa2 by 07:48:54Z); part 1 by hand under it, run `20261127T074905Z`, prepared in 67 s — four
  empty commits with the marker, and for nas and kopia the systems they ran. !1926 (`49c6f20d`,
  applied 08:20:55Z) took the hold out and set `through` to `stage`, and the reporter by hand wrote
  the entry: the wall's second row named that run.
- **Part 2**, run `20261127T091508Z`, his taps at 09:15:08Z: `staged` at 09:29:44Z, 14 min 36 s —
  the gates done by 09:18:03Z, `main` closed on the four repos by 09:18:13Z, msa2 staged at
  09:20:46Z, wallbee by 09:21:18Z, nas by 09:22:19Z, kopia by 09:23:50Z, nixci at its 09:29 tick,
  forgebee last. manamesh's commit was made again on a `main` the second landing had moved
  (`0acac4a1`); the box repos' were part 1's own.
- **Part 3**, run `20261127T105233Z`, his taps at 10:52:33Z: `live` at 11:41:20Z, 48 min 47 s.

| Station | What it did |
|---|---|
| the estate, every box, the backup box | green; all six `ready`, each held to the staged update; kopia answered at the first try |
| the stop | 29 of 29 in 22.9 s, 4 already down — factorio, the two Foundry worlds, minecraft — none forced |
| the snapshots | 16 of 16 in 314 s, the longest 87 s; the forge's left to its own box |
| nas, kopia | sent 10:58:14Z and 10:59:15Z, `back in 61 s` and `back in 76 s` |
| msa2 | sent 11:00:30Z, carried on in its new boot at 11:01:58Z, `back in 88 s`; the hub's feed unread 70 s from NixMain |
| green | 1,926 s, 65 asks — held by `hosts_nixci` (red from 11:04:32Z) and `hosts_forgebee` (11:06:36Z to 11:28:23Z), each a tick of 10:59 or 11:00 that failed while msa2's GitLab was away, until forgebee's 11:30 tick turned its row green |
| nixci | sent 11:34:04Z, `back in 40 s` |
| wallbee | its 30 s beat, sent 11:35:15Z, `back in 55 s` |
| forgebee | sent 11:36:11Z: its own unit took the applier's states, stopped the forge at 11:36:14Z, took `/var/lib/gitlab` in 1 min 1 s and the forge's mesh identity, and rebooted at 11:37:33Z; `back in 126 s` |
| open | 11:38:17Z to 11:41:20Z, 183 s, the forge's GitLab answering last: every box `booted`, the update marked live at 11:38:18Z `by part 3, run 20261127T105233Z`, and the four `main`s opened to the rules the roster declares |

- **Every box booted the system part 2 staged** — `want` against `booted`, all six — and
  `manamesh-press boxes` read after: nas, kopia and msa2 on `0acac4a1`, nixci on `9502fef`, wallbee
  and forgebee on the systems they staged for `5a7dbb7` and `42639b5`. Its stop step started
  nothing: msa2's boot had started the services.
- **The forge was dark about five minutes**, its pod stopped at 11:36:14Z and Gatus's probe green
  again at 11:42:10Z: GitLab's snapshot took 1 min 1 s, where #59's took 8 min 51 s, and
  `services_forge` failed twice and paged nobody.
- **After it.** wallbee's tick at its boot gave up at 11:39:56Z on the forge's 502 — `no press has
  said it is away` ([[press-note-from-the-stop]]) — and was started again by hand at 11:43:23Z,
  once the forge served, and went through; wallbee's `gatus-config`, which gave up in #59's run,
  went through at 11:41:05Z. `hosts_nixci` was red at its 11:40:55Z push, `forge-verify-http-502`,
  the forge not yet serving, and green again at its 11:46:40Z push: all 81 rows green at 11:48:24Z.
- **A box's own unit at work with an update staged**, for the first time: part 3 found forgebee's
  at work 78 s after the send and waited, then read the box back on what it staged. nixci's went
  down 26 s after its send with no job to drain, so a drain at its turn stays #64's alone.
- **Not seen**: the wall's glass, which nobody watched then (Daniel: *"i did not look in that
  timeframe"*) — its last frame in wallbee's beat
  and `unreachable · expected` on his stations; the feed carried the beat, wallbee's station on
  from 11:34:47Z and its send at 11:35:15Z.

## Proven on msa2 (2026-11-28): the rules in a file of their own

After the landing that gave the rules their own file, [`rules.py`](rules.py), and deleted the old
press's file and module (!1934, `5fb0f385`; msa2 applied by 09:43:42Z, [[press-rules-own-file]]):

- **The switch did what the evaluation beforehand said it would.** By msa2's journal it stopped and
  started `update-control`, reloaded `dbus-broker` and restarted the user units' activation, and
  started no unit of the press; no unit failed. nas's and kopia's systems did not change.
- **msa2 runs the package built and tested beside the change**: `press-pins` is
  `6pfhgmg2…-press-prepare`'s, handing the walk `lib/press/rules.py`, and no `update-press.py` is in
  it. The two older merge tokens and the lane's key are in `/run/secrets` as before, kopia's and
  nixci's host keys pinned.
- **A run of part 1, started from the wall by Daniel at 09:45:25Z** (`20261128T094525Z`), ended
  `prepared` at 09:55:59Z — 24 moves and 2 held, as the morning's run under the old file
  (`20261128T064500Z`) — and its 31 pin subjects are the morning's, each with the same outcome, from,
  to and reason: 19 moved, 2 held, 10 current. It remembered the morning's update, so all 14 images'
  hashes were known and nothing was downloaded.


## Proven on msa2 (2026-11-29): the forge's pin

After the landing that taught the rules to read and move the forge's GitLab where forgebee keeps it
(!1962, `bc515ea8`; msa2 applied by 01:43:25Z, [[press-reads-forge-pin]]):

- **The switch did what the evaluation beforehand said it would.** By msa2's journal it stopped and
  started `update-control` (its self-test 16/16) and reloaded `dbus-broker`, started no unit of the
  press, and ended `switched … and healthy`; nas's and kopia's systems did not change. `press-pins`
  is `biq7501i…-press-prepare`'s, and its wrapper names `/run/secrets/press_runner_read_token`,
  which sops-nix decrypted on msa2: root's, 0400, 53 bytes.
- **A dry walk by hand with GitLab's hold out** — the drill's own plan, `holds.gitlab: null`, at
  01:44Z — read both pins, `gitlab (dry): msa2 19.5.3, forge 19.5.3, target 19.6.2`, named the
  forge's move for forgebee's repo, and wrote nothing.
- **A real walk by hand** over the same trees, the newest prepared update remembered (01:44:48Z to
  01:48:22Z), took GitLab 19.5.3 → 19.6.2 on both instances under the runner's floor — nixci's
  runner read at 19.5.3 through the forge's API with the press's own read-only token, in two
  requests — with msa2's runner image and nixci's runner to 19.6.1, the latter on GitLab's signed
  checksum. The 19.6.2 image was downloaded once, as amd64: 1.47 GiB in 2 min 14 s. forgebee's
  tree then held the forge's recipe moved — its digest, hash and tag msa2's, its `arch` amd64 as
  the repo has it — and the walk said for forgebee's commit `paths: [app/forge/image.nix]`, `;
  gitlab 19.5.3 → 19.6.2` and the line `gitlab 19.5.3 → 19.6.2`. It wrote nothing outside the
  drill's folder, which was deleted after.
- **Each way the forge's pin cannot be read holds GitLab by name**, nixci's runner with it (dry walks
  at 01:44:53Z and 01:45:31Z): with no tree of forgebee, *"the forge's GitLab pin is unread: this walk
  has no tree of forgebee"*; with the recipe's tag line commented out, *"… unread in forgebee's
  app/forge/image.nix: recipe finalImageTag: 0 matches (want exactly 1)"*. A token the walk cannot
  have, or one the forge refuses, is fired in the pins' suite, where the gate sees it.
- **The roster's hold keeps GitLab out of a morning's update**: a run of part 1 started by hand at 02:44:48Z
  (`20261129T024448Z`), with GitLab's hold still in the roster, ended `prepared` at 02:59:03Z, 25
  moves and 2 held. Its 31 pin subjects are those of Daniel's run of 2026-11-28 (`20261128T094525Z`),
  each with the same outcome, from, to and reason, but factorio, which upstream moved from 2.1.24 to
  2.1.25 in between: GitLab `held by hand — GitLab's hop is a step of its own in the rebuilt press's
  first run (ADR-0102, decision 10)`, nixci's runner held with it, nothing to pair with. forgebee's
  commit moves its lock alone — `press: flake.lock — disko, estate-lib, nixpkgs, sops-nix` — and
  leaves `app/forge/image.nix` as `main` has it. 14 images' hashes were known, factorio's fetched.
- **GitHub's patience.** Each walk asks api.github.com 13 times without a login, and GitHub answers
  sixty an hour: after three of the walks msa2 had 21 left and the real walk took 13 more, so part 1
  waited for the hour to turn at 02:44:31Z, as a session that walks by hand before a run should.

## Proven on msa2 (2026-11-29): what each flake is evaluated from

Part 1 keeps each flake's inputs since !1974 (`6387d2d5`, merged 10:09:19Z, on msa2 by 10:22:03Z;
[[press-keeps-flake-inputs]], [[pi-consolidation]] #46). Measured beforehand by evaluation against
its base: nas's and kopia's systems the same derivations, and on msa2 seven units changed — the five
press units, `update-control` and `dbus-broker`. Then, by hand, as Daniel called it (D4):

- **Part 1, `20261129T102842Z`** (10:28:42–10:40:20Z): `prepared`, 26 moves and 2 held. It kept the
  inputs of the four repos whose boxes evaluate here — manamesh 10 paths, nixci, wallbee and forgebee
  8 each, `main`'s and the commit's — and none of probepi's (`none`, ready-built). Eight archives,
  each exit 0 and each 0 s: the builds had fetched every input already. The views' station said
  `5 of 5` in 15 s, as on any morning.
- **msa2's cleanup**, `estate-gc` started by hand (10:41:10–10:43:36Z): `ok`, 9,410 paths and
  48,947 MiB. Every path the run's four links keep was held after it. That morning's prepared
  `nixpkgs-unstable`, `4q90qzyf…`, held before it with no root — kept by no run, since that run's
  program kept no inputs and the branch had moved since — was gone. All 74 `needs/` and `inputs/`
  links of the kept runs were whole. The links keep 816 MiB, 421 MiB of it by nothing else: `main`'s
  and the commit's `nixpkgs-unstable`, 207 and 210 MiB.
- **nas's cleanup**, the same unit by hand (10:43:59–10:44:27Z): `ok`, 875 paths and 5,939 MiB.
  Before it nas held all five of its flake's sources; `nixpkgs` was kept by its own generations' 23
  systems and `disko`, `estate-lib`, `nixpkgs-unstable` and `sops-nix` by nothing. After it those four
  were gone and `nixpkgs` held.
- **nas's evaluation**, as root, from the checkout it updates from (`70612a27`), with Nix asked to say
  what it fetches (D5) — `nix eval -vv --no-eval-cache --raw
  "/var/lib/manamesh/repo#nixosConfigurations.nas.config.system.build.toplevel.drvPath"` — 10 s, the
  very system nas runs (`haqc0b3k…`). For each of the four: `copying path '/nix/store/…-source' from
  'http://100.94.12.253:5000'…` and `substitution of path … succeeded`. Its only downloads were
  those four from msa2's cache; no line named github.com or cache.nixos.org.

What it rests on, read the same day:
- msa2's cache serves these sources with `CA: fixed:r:sha256:…`, read from nas; `sops-nix`'s carries
  msa2's signature alone, which nas does not trust, so nas takes it by its content.
- On NixMain, nix 2.34.9 asks a cache for a **locked** input first, before its own Git cache —
  `querying info about '…-source' on '…'`, `copying path … from '…'`, `substitution … succeeded` —
  and says so at `-vv` only: at `-v` and below it prints nothing, which is why a box's apply names
  no fetch (nas's of 2026-11-23 took 52 MB in and said nothing). A bare `builtins.fetchTree` is no
  locked input: it never asked the cache and took the tree from the Git cache.

  Where a box takes its flake's inputs from, read on the box any day:

      nix eval -vv --no-eval-cache --raw "<checkout>#nixosConfigurations.<box>.config.system.build.toplevel.drvPath" 2>&1 \
        | grep -E "copying path '/nix/store/[^']*-source' from|downloading 'https"

## Proven on msa2 (2026-11-29): the landing bars

Part 3 reads a recipe's landing bar again since !1981 (`c0405ca4`, merged 12:15:28Z, on msa2 by
12:18:06Z; [[press-landing-bar-unread]], [[pi-consolidation]] #65), on Daniel's calls (D3, A: every
branch in the gate, both real rows read after the landing, the real wait at the first run's step 3).

- **Before the merge**, msa2's system built from the branch on msa2 itself, the press's suites passing
  inside the build, and `switch-to-configuration dry-activate` there would restart `update-control`
  and reload `dbus-broker`, nothing else — no pod, nothing of imagegen's. The landing switched msa2 to
  that very system, `i6pffwgj…`, and did just that: `update-control` back with its self-test at 16/16,
  `dbus-broker` reloaded, no unit failed.
- **After it**, both real rows asked through the installed `estate.py` with the press's own Python,
  read-only, at 12:18:35Z: msa2's boot, `btime`, 2026-11-28T04:10:45Z; Authentik's walk pushed at
  04:13:33Z, 2 min 48 s after it, and nothing since, there having been no move; SilverBullet's look at
  12:16:53Z. Each row is `met` for a moment just before its newest result and `not yet` for that
  result's own moment; `landing()` with both bars counted from the boot says the estate green and both
  met.
- **The row's own red, as Gatus serves it** — Authentik's drill of 2026-09-28, kept among its results,
  `flow-walk: 1 failure(s): drill: this walk fails on purpose (FLOW_WALK_DRILL='1')` — judged `failed`
  in its own words.

What no read by hand shows — a run waiting at `green` after a real move, and Gatus's own red for
SilverBullet's silence while part 3 has its pod stopped — is the first run's step 3 (#13), which
moves both recipes that name a bar.

## Proven on msa2 (2026-11-29): the first run's step 3 — everything that moved during the wait

[[press-after-the-pis]], [[pi-consolidation]] #13 (ADR-0102's amendment of that day): decision 10's
third step, the first update with moves the rebuilt press took live, GitLab held, and by Daniel's
calls Kestra's sandbox and SilverBullet too. Every number below was read in the runs' records, on the
boxes and on Gatus.

- **The update**, part 1 by hand after !1984 (`3e97121c`, `through` at `stage`, both holds):
  `20261129T144036Z`, prepared in 12 min 35 s — nixpkgs 26.05 `c56a87d` → `2ced669`, estate-lib,
  sops-nix, disko and nixpkgs-unstable, and 19 pins: Authentik 2026.8.7 with its bar, Synapse 1.166,
  ntfy 2.38.3, Nextcloud 35.0.3, Postgres 18.7, Redis 8.12, the NetBird sidecar 0.83.2 in both repos
  among them; GitLab and nixci's runner held. msa2's kernel 7.3.1 → 7.3.6, the others' 6.18.65.
- **Part 2's first run went red at its gate**, `20261129T145620Z`, his tap at 14:56:20Z: four gates
  green within minutes, manamesh's `flake-check` (pipeline 5819) building the whole move for 96 minutes,
  then one of part 3's 95 tests red on a loaded nixci — the identical `press-prepare` derivation had
  built on msa2 in the run's `take` ([[press-test-ntfy-window-race]]). The run ended `not staged`,
  nothing merged, `main` open.
- **Part 2 again**, `20261129T163529Z`, his tap at 16:35:29Z: `staged` at 17:33:23Z, 57 min 54 s — the
  gates on what nixci had kept, the five merges, `main` closed, six boxes staged by 17:18; probepi's
  first try had failed at 17:11:03Z, its downloads from msa2's cache timing out at 17:08 while nas,
  kopia and nixci took theirs, and its second went through.
- **Part 3**, `20261129T174532Z`, his tap at 17:45:32Z: `live` at 18:13:03Z, 27 min 31 s — the stop in
  40 s, 16 snapshots in 289 s, nas back in 61 s, kopia 76 s, msa2 75 s (`btime` 17:53:51Z); `green` in
  542 s and 19 asks; nixci 47 s, probepi 95 s, wallbee 55 s, forgebee 168 s; the update marked live at
  18:10:18Z `by part 3, run 20261129T174532Z`, and the five `main`s opened to the roster's rules.
- **The landing bar, waited on for real**: part 3 read `services_authentik-sign-in` from part 1's record
  before anything stopped, and `green` met it at 17:56:38Z on a green result stamped 17:56:33Z, 2 min
  42 s after msa2's boot. SilverBullet held, its own case — Gatus's heartbeat red waited past — stays
  proven in the gate alone.
- **After it**: every box booted what part 2 staged (`manamesh-press boxes`); every moved service's row
  green on a result after its box's reboot. Three rows went red on the forge's own reboot and came
  back: `hosts_nixci` (18:10:28Z `forge-unreachable`, green at 18:17:41Z), `deploy_forge-gate-manamesh`
  (18:12:27Z, green at 18:17:27Z), and `hosts_wallbee` from 18:15:57Z — wallbee's tick at its boot gave
  up on the forge at 18:11:21Z, `no press has said it is away`, as in #17, and went through when
  started again by hand at 18:22:14Z.

## Proven on msa2 (2026-11-29): the first run's last step — GitLab's hop

[[press-after-the-pis]], [[forge-gitlab-door]], [[pi-consolidation]] #13 (ADR-0102's amendment of that
day): decision 10's last step, GitLab's hop, on Daniel's three taps. Every number below was read in the
runs' records, on the boxes, on both GitLabs and on Gatus.

- **The update**, part 1 from the wall once GitLab's hold had come out (`66e131f4`): `20261129T183453Z`,
  prepared in 4 min 31 s — GitLab 19.5.3 → 19.6.2 on both instances, msa2's runner image 19.5.2 → 19.6.1
  with it, nixci's runner 19.5.3 → 19.6.1, and the `nixpkgs-unstable` lock. Nothing else moved: against
  what each box ran, msa2's closure changed by its two GitLab images, nixci's by its runner and
  forgebee's by the forge's image, probepi's and wallbee's by no package, nas's and kopia's not at all.
- **Part 2**, `20261129T190639Z`, his tap at 19:06:38Z: `staged` at 19:37:29Z, 30 min 50 s — `take` in
  3 s on part 1's own commits; the five gates green in 770 s, GitLab's admission ticket in manamesh's
  (job 54452: *"ADMISSIBLE: server 19.5.3 → 19.6.2 crosses no unvisited stop; runner 19.6.1 paired (lag
  0 ≤ 2)"*); the five merges and `main` closed in 332 s; seven boxes staged, probepi last at its 19:37
  tick.
- **msa2's door at its stage**: at 19:22:42Z `preflight: gitlab image MOVES … inside a PRESS stage-only
  landing … running the checks now anyway`, migrations drained (`batched=0`), a fresh
  `kopia-backup-gitlab` pair — msa2's GitLab down 19:22:43–19:23:23Z — then `PASSED`, and the landing
  staged for the boot at 19:23:25Z. Part 2's read of nixci's `main` met that window once and asked again.
- **The forge's door at forgebee's stage** ([[forge-gitlab-door]]): at 19:25:04Z `gitlab-pin-guard:
  gitlab-ee MOVES (19.5.3-ee.0-1f6cd94a2feb -> 19.6.2-ee.0-21a4d17cf032) in a press stage — the running
  forge is asked for its migrations`, then `the running forge has finished its batched background
  migrations — the press's stage may move GitLab`; staged `6488532c` at 19:27:28Z as the system part 1
  built, 3.9 GiB from msa2's cache.
- **Part 3**, `20261129T200147Z`, his tap at 20:01:47Z, just after the :00 ticks: `live` at 20:42:54Z,
  41 min 7 s — the stop in 40 s, 16 snapshots in 412 s, nas back in 61 s, kopia 70 s, msa2 78 s (`btime`
  20:12:03Z); `green` in 1,205 s and 41 asks; nixci 40 s, probepi 87 s, wallbee 55 s, forgebee 137 s, its
  reboot unit taking the forge's three sources first (`/var/lib/gitlab` in 1 min 13 s); the update
  marked live at 20:38:49Z, and `main` open on every repo at 20:42:54Z, 247 s of it waiting for the
  forge's GitLab to answer on 19.6.2.
- **Green waited on msa2's GitLab**: it started 19.6.2 at 20:14:44Z, `services_gitlab` red until
  20:15:26Z; nixci's 20:14 tick failed while it was away, `hosts_nixci` red 20:18–20:26Z until its 20:29
  tick.
- **After it**: every box booted what part 2 staged (`manamesh-press boxes`); both GitLabs answer
  `19.6.2-ee`, healthy; msa2's runner pod and nixci's runner on 19.6.1, forgebee's gate job retried on
  nixci's runner at 20:44Z green. msa2's batched background migrations had all finished within the half
  hour; the forge's had 6 running at 20:43Z, and its door's `--drill` refused then on the running forge's
  own answer, as it will until they finish. wallbee's and probepi's ticks at their boot gave up on the
  forge during forgebee's reboot (`no press has said it is away`, [[press-note-from-the-stop]]) and went
  through when started again by hand at 20:43:51Z and 20:43:53Z; Gatus all green at 21:08Z.
- **What it found**: msa2's runner lane for nixci's own gate pulls nothing, its runner's helper image
  among it — nixci's gate job retried at 20:44Z failed at preparation, `gitlab-runner-helper:x86_64-v19.6.1`
  not on msa2, which held every earlier version's — so that lane starts no job until another lane has
  fetched the helper ([[nixci-gate-helper-image]]).
