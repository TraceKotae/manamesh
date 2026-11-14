# 96. The code the repos share lives once, in estate-lib, and each repo imports it

- Status: Accepted — Daniel's calls of 2026-10-28, in session #31 of [[press-runs-itself]], on the
  agent's proposals (the goal's Log carries each with its question): a shared source over copies —
  *"b is preferrable. If this is already the 2nd time we do this as an "antipattern" its time to go
  down the "proper" route."*; the repo public on the forge — *"6. A as recommended"*; forgepi reading
  it from the forge — *"7. A"*; and, when GitLab would not hold a public project in a private group,
  the `architecture` group made public — *"Group public (Recommended)"*.
- Date: 2026-10-28
- Deciders: Daniel
- Amends: [0079](0079-estate-garbage-collection.md) (the GC script's verbatim copies — they move
  here), [0070](0070-self-hosted-forge-for-architecture-repos.md) (§4: forgepi takes one input from
  the forge it hosts)
- Anchors: [0020](0020-gitops-engine-decoupled-deploy-path.md) (no part of the loop depends on a box
  it deploys), [0068](0068-container-lan-default-deny.md) (policy = reachability),
  [0073](0073-service-shapes-nix-native.md) and [0075](0075-store-built-images.md) (the press moves
  everything), [0033](0033-observability-gatus-ntfy.md) (the restart check's rule)
- Amended 2026-10-28, in session #35 — **the repos on msa2's GitLab read estate-lib's copy there**,
  and §4's exception is withdrawn (the Amendment below). Daniel: *"1. A, given we can warrant that
  they really and always stay in sync."*, then *"lets stay in our own mesh then. yes, go on A.
  public is ok"*.
- Amended 2026-10-29, in session #38 — **the unit checks move here, and a box whose gate builds no
  system runs the PATH check in its own build** (the second Amendment below). Daniel: *"2. A"*.
- Amended 2026-10-30, in [[one-task-tool]] #1 and #2 — **the task board's tool and its manual move
  here** (the third Amendment below). Daniel, 2026-10-29: *"sounds good"*; 2026-10-30, on how a
  session reads the manual: *"2. A"*.
- Amended 2026-10-30, in [[one-task-tool]] #3 and #4 — **zaneyos takes the input, and §2's rule means
  configuration** (the fourth Amendment below). Daniel: *"configuration as recommended"*.
- Amended 2026-10-30, in [[one-task-tool]] #5 — **edgewalk takes the input** (the fifth Amendment below).
  Daniel: *"I actually meant the goal of having the same taskboard for manamesh, zaneyos and egdewalk"*.
- Amended 2026-10-30, in [[one-task-tool]] #6 — **the gate's job image and a lane's `/nix` cache volume move
  here** (the sixth Amendment below). Daniel: *"D1 a)"*.
- Amended 2026-11-10, in [[nix-http2-off]] — **the Nix settings every estate Nix runs with live here** (the
  seventh Amendment below). Daniel: *"estate lib"*.

## Context

Six repos besides manamesh build a box each — nixci and forgepi on msa2's GitLab; wallpi, buildpi,
watchpi and probepi on the forge — and some code runs in several of them. Until now such code was
copied into each repo that runs it: ADR-0079 put the GC script into six repos as verbatim copies,
*"drift is the price of standalone-by-design"*, and the tryboot, Wi-Fi rejoin and kopia-client
modules followed the same way. The copies drifted. The GC script's change of 2026-09-03 reached none
of the five box copies ([[estate-gc-fanout-sync]]). wallpi's Wi-Fi fix of 2026-09-10 reached no
other repo, and forgepi's trial reverted four days later on the same failure. forgepi's kopia-client
missed the canonical's patience and stayed red after the power cut of 2026-09-25
([[forgepi-kopia-connect-patience]]). Session #31 was about to make a seventh copy: the restart
check of ADR-0033's 2026-10-27 amendment, into six repos.

Read before the call (2026-10-28): no repo took a flake input from the estate's own GitLabs —
every input came from GitHub. Every machine that builds a repo already reaches the forge: msa2,
nas, kopia, watchpi, nixci, wallpi, buildpi and probepi (`srv_acc_forge`), the three admin seats
(`acc_forge`), and the gate jobs on nixci, whose job containers have both GitLabs' names pinned and
the mesh open past the container fence. The press runs a bare `nix flake update` in every repo, so a
new input moves with every press. Measured: a pinned git input whose files are already in the store
evaluates with `--offline` (nix 2.34.9).

## Decision

1. **One repo, `architecture/estate-lib` on the forge, holds the code the repos share.** Each repo
   that runs a piece imports it as a flake input of files only —
   `git+https://forge.manamesh.org/architecture/estate-lib?ref=main`, `flake = false` — and hands
   each file its own `pkgs`. No copy is kept: a file that two repos run moves there.
2. **It is public, and holds code only.** Anyone the mesh lets reach the forge reads it without a
   login — the admin seats and the fleet's boxes, nobody else — so no machine that builds a repo
   needs a credential for it: not the press or the cache builder on msa2, not deploy-pull on three
   hosts, not buildpi, nixci or either GitLab's gate jobs. It never holds an address, a host name,
   a token or a secret; what a piece needs to know about a box, the box's repo hands it. GitLab caps
   a project's visibility at its group's, so the `architecture` group is public as well: its other
   projects stay private, and the group's page and its members' names are readable by the same
   audience.
3. **The press moves it like any input.** Every repo's pin moves with every press, and each repo's
   gate builds the new files with that repo's own pins before the merge. A repo that needs a change
   sooner takes it by hand, `nix flake update estate-lib` in a merge request of its own. estate-lib's
   own gate builds its checks against the newest `nixos-26.05`: no lock is committed there, since
   nothing would move one.
4. **forgepi reads it from the forge too — the one exception to ADR-0070 §4.** A build of forgepi
   needs the forge only when its pin of estate-lib moves, which happens only while the forge is up —
   a press, or a hand bump that fetched it. Otherwise the files are already in the builder's store.
   If the forge is dark and a builder has lost them to garbage collection, the way back is a clone:
   `--override-input estate-lib git+file://<clone>`, written in forgepi's README.
5. **What moves first:** the restart check (`restart-loop-check.nix`, 2026-10-28, its code
   unchanged), with the harness the box repos' gates run their health publishers through
   (`unit-script-cases.nix`). The copies that exist move one set per session
   ([[estate-lib-copies]]), each set's boot or network path weighed in its own session.

## Consequences

- The estate's first flake input from its own GitLab: a build that moves the pin needs the forge,
  as manamesh's three hosts already need it to fetch manamesh.
- The forge's first public project, and the `architecture` group public.
- A change to a shared file reaches every box at the next press, and breaks every consumer's gate at
  once if it is wrong: estate-lib's own gate is the first line, each consumer's gate the second.
- [[estate-gc-fanout-sync]]'s drift check is not wanted any more: the copies leave instead.
- Taken on 2026-10-28 by manamesh (msa2, nas, kopia) and by probepi, wallpi, buildpi and watchpi
  ([[press-runs-itself]] #31); nixci and forgepi take it in #35, from the copy (the Amendment).

## Alternatives considered

- **Copies kept equal by a check** (ADR-0079, [[estate-gc-fanout-sync]]): drift becomes visible,
  not impossible, and every change is still one change per repo.
- **manamesh itself as the input:** no new repo, and its mirror on msa2's GitLab would serve
  forgepi — but every box would fetch the 30 MB estate tree per pin, every machine that builds a box
  would need read access to the whole private estate repo, and a change to manamesh's layout could
  break a box's build.
- **estate-lib private, with a read token on every builder:** the same repo, at the price of a
  credential in sops for each machine that builds a repo and both GitLabs' job tokens — several
  YubiKey sessions now, and a token for each new builder after.
- **A push-mirror on msa2's GitLab for forgepi:** §4 to the letter, but one more mirror to watch,
  and a token for each of its readers — it could not be public there, where friends' dev peers read.

## Amendment 2026-10-28 — nixci and forgepi read the copy on msa2's GitLab

Read in session #35, before either repo took the input: §4 holds for a builder's store, not for
the two gates.

- **nixci's own gate cannot reach the forge.** It runs on msa2's untagged lane (ADR-0070 §4: no
  box gates itself), whose jobs reach the mesh only through the runner pod's forwarder, which
  carries claude alone (until 2026-11-14: for the nixci-gate lane's own network it also carries the
  estate's cache and GitLab since then — ADR-0102's amendment of that day); msa2's fourth fence chain drops every other packet a container sends to
  the mesh (ADR-0068 #4, the row `mesh_container-fence`), and the runner's peer is not in
  `srv_acc_forge`. The Context's "gate jobs on nixci" are the forge's repos', not nixci's own.
- **forgepi's gate needs its source on every run.** `forgepi-gate` on nixci starts each job on an
  empty store (only `forge-gate` keeps a /nix volume), so it would fetch estate-lib each pipeline,
  not only when the pin moves. While the forge is dark every forgepi pipeline would fail, and
  `manamesh/forgepi` merges only on a green one: no fix of forgepi could land through its gate —
  the case ADR-0070 §1 keeps forgepi's config off the forge for.

**Decision.** `gitlab.manamesh.org/architecture/estate-lib` is a read-only copy of the forge's
repo, public like it (Daniel: *"public is ok"*), and the repos hosted on msa2's GitLab — nixci and
forgepi — import it from there, at the same path. Each repo reads estate-lib from the GitLab that
already hosts it, so no box's build or gate needs a GitLab it did not already need, and §4 holds
for forgepi without an exception: ADR-0070 §4 stands as written. The forge stays the one place
estate-lib changes. GitHub was weighed and left out: the estate stopped hosting its own code
there on Daniel's call of 2026-08-04 (ADR-0070 §9), and a GitHub login would become enough to
put code on every box at the next press — *"lets stay in our own mesh then."*

**The two copies never differ where it matters, and never quietly** — the condition Daniel's go
carried (*"given we can warrant that they really and always stay in sync"*):

1. **Only the forge writes the copy.** Its remote mirror (id 4, protected branches only) pushes
   with a project token on the copy (`forge-push-mirror`, `app/gitlab/README.md`); merge
   requests, issues and CI are off there, and its `main` is protected and refuses a force push.
   A commit on the copy is a commit of the forge, with the same content.
2. **The forge pushes every change as it lands** — the first, estate-lib !1, reached the copy
   2.4 s after its merge (2026-10-28 19:49:31Z → 19:49:34Z).
3. **The press holds every repo to one commit.** At point 2 each sibling's estate-lib is held to
   manamesh's, which reads the forge: a copy that trails is waited for, up to ten minutes, and its
   input updated again; then every lock is compared, and a press whose repos would lock different
   commits — or one commit with two contents — refuses before anything merges, each repo's pin
   named (`hosts/msa2/update-press/update-press.py`, self-tested at build).
4. **A copy that stays behind reds `hosts_msa2`.** msa2's `gitlab-mirror-watch` reads both sides
   with no credential and fails after the same 20 minutes it gives manamesh's mirror; the row says
   `1-failed-units` and the unit's journal names the pair. Fired at build in
   `ci/errexit-branches.sh`.

What a copy can still do is trail its source for the moments after a change lands, longer while
msa2's GitLab cannot take the push; nothing reads it then without (3) passing first. A repo's
hand bump of the input reads the copy as it stands — an attended merge request, as any hand bump.

**Consequences.** A second URL for one repo, which the press moves like the first. One more
mirror, watched by the unit that watches the first. The copy's audience is msa2's GitLab's —
Daniel's devices, Robin's PC and the fleet — reading code only, by this ADR's rule. The way back
for a builder that has lost the files while a GitLab is dark is unchanged: a clone,
`--override-input estate-lib git+file://<clone>`.

## Amendment 2026-10-29 — the unit checks, and the PATH check in a box's own build

Read in session #38 of [[press-runs-itself]], before the six box repos took the checks
([[errexit-lint-box-repos]]): the errexit lint reads unit text, which any gate's evaluation gives,
but the PATH check reads a built system, and five of the six box gates build none — they evaluate
an aarch64 system on nixci's x86 runner, and buildpi builds it after the merge (ADR-0078). Building
it in the gate would make every Pi merge request, the press's included, wait for the Pi lane:
ADR-0078's *"The press never waits on a build"*.

**Decision** (Daniel: *"2. A"*). `errexit-lint.py` and `unit-path-lint.py` move here from
manamesh's `ci/` with their code unchanged, their fixtures with them, and `unit-checks.nix` gives
every repo the checks it runs over its own systems, each red as a seed alone with one seeded unit
beside the repo's own. Every box repo's gate runs the errexit check, and asserts that its system
carries the PATH check (`pathDeclared`). The PATH check runs as one of the system's own
`system.checks` (`unit-path-module.nix`): the build of the system — on buildpi for a Pi, at nixci's
own switch — fails on a hit, named, before anything runs it. manamesh's gate, which builds its
toplevels anyway, keeps its PATH check before the merge.

**Consequences.** A PATH hit on a box surfaces after its merge and before any box runs it: buildpi's
row names the target and the Pi keeps the system it runs, or nixci's self-update fails. Every route
to a running system passes through that build, a hand merge in a repo whose gate may be skipped
included ([[forge-repo-merge-settings]]). The check reads a view of the toplevel's parts — etc, sw
and systemd — since a check cannot read the toplevel whose build waits for it, and it refuses a
system with lane-1 containers, which no box has, rather than leave their units unread.

## Amendment 2026-10-30 — the task board's tool

Read in [[one-task-tool]], before zaneyos took a board: the tool was on its second copy already —
edgewalk's, and manamesh's ported from it — and a third was next, the antipattern this ADR exists to
end. It is the first piece here that is not about a box, and estate-lib's README and its rules hold
for it unchanged.

**Decision.** `tasks/tasks.sh` and its manual `tasks/README.md` live in estate-lib, and the law the tool
enforces moves with it (Daniel, 2026-10-29: *"sounds good"*, *"as recommended"*). The tool finds the
repo from the working directory and reads what differs per repo — the live hint's command and the
old-form date — from the front matter of that repo's `docs/tasks/README.md`, which keeps the repo's own
rules and its board. manamesh runs the pinned copy through a thin `tools/tasks.sh`, which reads the pin
out of `flake.lock` instead of evaluating the flake, so the command and every reference to it stay as
they were. `tools/tasks.sh manual` prints the pinned manual, so a session reads exactly the law the
copy in use enforces, offline (Daniel, 2026-10-30: *"2. A"*). zaneyos joins in [[zaneyos-task-board]].

**Consequences.**
- The board's tool, which needed only bash and awk, now needs `nix`, and the forge and `git` when the
  store has lost the files. Without them it says so and exits 1; a clone's copy, run directly, is the
  way back. No host runs it. The gate's `tasks-lint` puts git on its PATH, for the reason the
  flake-check job does ([[gate-git-input-fetch]]).
- A change to what the board draws lands in estate-lib first, while manamesh's second parser of the
  grammar, `hosts/msa2/board-stats/board_stats.py`, stays here. The next pin move reds `tasks-lint`
  and `board-stats-agreement`, a press's merge request included, so manamesh takes such a change by
  hand first: the pin, the board regenerated and the parser's copy in one merge request
  (`app/hub/README.md`).
- A new file here moves no system. Measured on the commit that added these: msa2, nas, kopia, nixci,
  forgepi, wallpi, buildpi, watchpi and probepi evaluate to the same derivation with it as with the
  commit before. Both sides of that comparison took `--override-input`, because the override itself
  marks a flake dirty and so moves any box that embeds `self.rev`, whatever the input holds.

## Amendment 2026-10-30 — zaneyos takes the input, and what §2's rule means

**zaneyos imports estate-lib for the task tool**, from the forge (Daniel, 2026-10-29: *"sounds good"*),
and its board is guarded on NixMain (zaneyos ADR 0011). It is the first importer that builds no box of
the estate and lives on GitHub. Its pin is outside the press: `zcli update` moves it, and the one-commit
check of the 2026-10-28 amendment's point 3 does not see it. Measured: no module there reads the input,
so its system evaluates to the same derivation with it and without it, even with the lock on a commit
that does not exist and the forge blocked.

**§2's rule — "It never holds an address, a host name, a token or a secret" — means configuration**
(Daniel, 2026-10-30: *"configuration as recommended"*). No code here reads any of those from this repo:
what a piece needs to know about a box, the box's repo hands it, which is the rule's own stated reason.
A token or a secret appears nowhere. A comment, a fixture or the README may name a box, to say what
happened on it or who imports what, and nothing may depend on that.

Measured before the call ([[estate-lib-host-names]]): by the box names, 14 lines outside the README,
comments but for one stub journal line in a test, and 14 in it; none is a value any code reads, and the
task tool and its manual hold none. The other reading, everything, would have cost the README its
importer table, since repo names are host names, and its import URLs, and a check whose name list could
not live in this repo. The readers are mesh peers only (§2; read, not probed from outside the mesh), and
this repo's staying in the mesh is the 2026-10-28 amendment's *"lets stay in our own mesh then."*

**A check holds the half it can.** `no-addresses.nix` in estate-lib's gate reds an address or the estate's
domain in any file but the README, naming it; the tree had no such line when it landed. A host name read
as a value has no check, because its list would be the host names, and the README says so.

**Consequences.** The rule says what it protects, and the files already kept to that. If this repo ever
left the mesh, its comments and fixtures would be a new question, and this amendment does not answer it.

## Amendment 2026-10-30 — edgewalk takes the input

**edgewalk imports estate-lib for the task tool**, so the three repos that keep a board run one tool
(Daniel, 2026-10-30: *"I actually meant the goal of having the same taskboard for manamesh, zaneyos and
egdewalk"*). It reads the copy on msa2's GitLab, where it lives, by the 2026-10-28 amendment's rule. Like
zaneyos it builds no box of the estate and its pin is outside the press: a branch of its own moves it by
hand, and the one-commit check does not see it. Measured: no output reads the input, both its devShells
are the same derivations with it and without it, and nixpkgs did not move.

**Its queue takes the shared form, and the tool does not learn edgewalk's vocabulary** (*"D2 a)"*): all 103
tasks got an `area`, `round` became `change`, `ratify` became `investigate`, and the 63 live tasks got a
`## What` ahead of their old text, behind the old-form note. A rule per repo in the tool was the other way,
and it would have made three dialects of one tool.

**Each repo refuses a stale board at the door it has.** manamesh's gate; zaneyos's commit hook; on edgewalk,
"pipelines must succeed" (*"D4 a)"*), so a merge request with a stale or invalid board cannot merge. A direct
push to `develop` still lands, and its pipeline reds. Protecting `develop` would refuse that too, and would also
hand edgewalk's protected signing key to every job on that branch, which is why it stays a question of its own
on edgewalk's board (`develop-protection-drift`).

**Consequences.** `tasks-lint` there left plain Debian for the nix image, with awk from the same lock, and costs
about 20 s: the tool needs nix, and when the store has lost the files, msa2's GitLab. A pin that has not moved
keeps checking its board with the tool it names, so the three repos can run different commits, and nothing says
when edgewalk's lags. What `tasks/` holds is identical at every pin the three hold today (`git diff`).

## Amendment 2026-10-30 — the gate's job image and a lane's /nix cache volume

Read in [[edgewalk-nix-volume-seed]], before msa2's edgewalk lane took the shape nixci's gate has had since
2026-09-04. That task's notes, older than this ADR, asked for the recipe as "a manamesh derivation too", and for the
collector "one unit for the class if a second volume makes it worth generalising": a second copy of each, which §1
rules out.

**Decision** (Daniel: *"D1 a)"*). `gate-image.nix` and `nix-cache-volume.nix` live in estate-lib, and nixci and
manamesh hand them their own nixpkgs, volume, tag and runner's unit. The recipe moved as it was: at nixci's pin the
image is the same derivation from either file, and so are the runner's and the loader's units. The collector moved
with what a box of several lanes needs: it waits only behind jobs that mount its volume, because on msa2 a long
transcribe would otherwise hold it and fail its unit; with no root it collects nothing, because a collection there
would empty the cache; and a read of docker that fails is said. Its units take the volume's name, so nixci's keep
theirs. The publisher's half, the timer's state and the receipt's age, moved with it (`publisherCheck`).

**Consequences.** This is the first code here that runs as a service of its own on a box, not as a check or a
publisher's read. A change to the recipe moves every gate at the next press, so estate-lib's gate reads the built
stream as docker does and refuses an image of store links. msa2's image is built from manamesh's nixpkgs and nixci's
from nixci's, so between presses the two can differ.

## Amendment 2026-11-10 — the Nix settings every estate Nix runs with

Read in [[nix-http2-off]], before any repo set it: by default Nix sends every download from one host over a single
HTTP/2 connection, and on the estate's line one connection to cache.nixos.org's Fastly edge runs anywhere from 0.05
to 7 MB/s. Nix 2.34.9 fetching eight packages got 11.3 MB/s once and 0.5 the next time with HTTP/2, and 10.0 and 9.0
over eight HTTP/1.1 connections (zaneyos ADR 0016, measured 2026-11-10); the forge gate timed out twice on it that
evening. msa2, nas, kopia, nixci, forgebee and wallbee all ran the default (`nix config show`, read on each).

**Decision** (Daniel, 2026-11-10: *"estate lib"*). `nix-settings.nix` holds the settings every estate Nix runs with,
as a NixOS module a system imports, and `gate-image.nix` writes the same settings into the gate's `nix.conf`. It
holds `http2 = false` alone (*"as recommended"*). A setting that says nothing about any box is code by §2's rule as
the 2026-10-30 amendment reads it: it holds no address, host name, token or secret. The x86 estate takes it
(*"as recommended"*): manamesh's three hosts and msa2's edgewalk lane, nixci and its gate image and forgebee from the
copy, and wallbee. The Pis are leaving, and they take their systems from harmonia, plain HTTP that never spoke
HTTP/2; nixci's own gate runs the official image on msa2's lane until [[nixci-own-gate-loaded-image]]; and no
workstation takes it (*"no workstations need it"*) — NixMain sets the same in zaneyos (its ADR 0016).

**Consequences.**
- A box takes a change to the list when its pin of this repo moves. The switch restarts nix-daemon, whose restart
  trigger is `nix.conf` (read on msa2), and its socket stays up.
- Each download from cache.nixos.org gets a connection of its own: up to `max-substitution-jobs` (16) at once, from
  a pool of `http-connections` (25), both left at their defaults because eight connections already reached the
  line's speed. A large file still rides one connection, so a bad draw can still slow an update's tail.
- A box that wants another value says so with `lib.mkForce`. A value the gate image cannot write fails its
  evaluation, and a setting the box's Nix does not know fails its `nix.conf`'s build.
- No automatic failure signal: a regression looks like a slow download. The check during a substitution, as root,
  is `ss -tnp state established '( dport = :443 )'` — several of nix-daemon's connections, not one.
