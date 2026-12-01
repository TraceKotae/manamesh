# tools/ — the repo's own tools

These are the small programs this repository carries for working on itself: the task
board, the tool that lands a change, a check of whether the estate has caught up with the
repo, and the checks the forge's gate runs on every change. Each entry says what the tool
answers, how it answers, and what it cannot see — read that last part before trusting a
quiet result. The commands an agent runs on the estate's own boxes are listed at the end.

Every tool here refuses an argument it does not take: it prints its usage and exits 2
before reading anything, so a typo never runs a different check than the one asked for.
The gate keeps this note in step with the directory: a tool with no entry here, or an
entry whose tool is gone, is red (`reflint.sh`, check 6). An entry is a level-three
heading that names the tool's path in backticks.

## In this directory

### `tools/tasks.sh` — the task queue

What work exists and what comes next: the board, the next session of each goal, the brief
a session starts from, and whether every task file is valid. The tool lives in estate-lib
(`tasks/`, ADR-0096), and this file is the thin wrapper that runs the copy `flake.lock` pins.
The format it reads and the full list of its commands are its manual, `tools/tasks.sh
manual`; what is manamesh's own is in `docs/tasks/README.md`.

- **Answers:** `lint` prints `tasks: OK — …`, or one `lint:` line per problem and exits 1;
  warnings are printed and never fail it. `new` and `close` stamp dates in UTC. `manual` prints
  the pinned copy's manual, so what it says is what this repo's tool enforces.
- **Cannot see:** whether anything is landing — task state is file state. `list --live`,
  and `lint` outside CI, append the `estate-sync.sh` hint for that.
- **The board that lands is `merge-watch.sh`'s.** `board` rewrites the block in your checkout,
  so you can look at it and keep `lint` clean while you work; whatever `merge-watch.sh` pushes
  carries the board drawn again from its own task files, so a board you left stale, or drew
  before another change landed, does no harm.
- **Runs in the gate:** `tasks-lint`, on every pipeline, whose log names the copy it ran. A
  flake check also compares the wall's board page with the pinned copy's `list`, so the two
  cannot quietly disagree.
- Needs `nix`, and the forge and `git` when the store has lost the pinned files; without them
  it says so and exits 1. With the forge dark a clone runs too, from this repo: `bash
  /path/to/estate-lib/tasks/tasks.sh …`, which is also how a change to the tool is tried
  before its pin moves.

### `tools/merge-watch.sh` — land a change and say how it ended

One command takes a committed branch to "the boxes say they applied it": it moves the
change on top of main where that needs no looking at, draws the task board, waits for its
turn, pushes, opens the merge request, follows its gate, waits for the estate to be in sync,
merges, follows main's gate and the `deploy` fast-forward, and waits for the boxes. It
replaces the watcher every session used to write by hand. It prints one verdict and nothing
else, so run it in the background and read the line it ends on. It lands the repo it is run
in: manamesh, or estate-lib (below).

- **Run:** `tools/merge-watch.sh land <branch> --title "…" [--description FILE]
  [--message FILE]`. `--message` is the squash commit's message: a branch of one commit
  keeps its own message without it, and a branch of several is refused without it — left
  to itself the forge squashes under the merge request's title alone, and the commits'
  bodies and trailers are gone. `mr <branch> --title "…"` stops at the merge request's
  gate and merges nothing; `watch <full sha>` follows a commit that is already on main.
  `--all` waits for all three boxes; `--anyway` merges although the estate is not in sync
  or the boxes are in their quiet hours. Run it bare and in the background, never through
  a pipe, which hides its exit code, and leave the checkout's copy of the script alone
  while it runs: bash reads a script as it goes, so an edit to the file mid-run shifts what
  it reads next (a stray `ile: command not found` on 2026-11-26). It keeps no state of its own and asks the forge where
  the landing stands, so the same command run again continues it and never merges twice:
  that is what `UNFINISHED` asks for. Its ceiling is 50 minutes (`--ceiling` to change it),
  counted while it waits for its turn and for the boxes after it, never while it holds the
  turn — save a forge that does not answer.
- **Takes turns:** the forge merges only what sits on main's tip, so of two gates that run
  together the first to merge makes the other worthless. A run therefore pushes nothing and
  opens no merge request while another change is in flight, and holds the turn until main's
  gate for its own merge has finished (Daniel). In flight, as the forge shows it — so the
  other station, a hand merge and the press count too: another open merge request into main
  whose gate runs or is about to start; another green one that can merge, until 30 s have
  passed with no pipeline running and the estate in sync; and main's tip without a finished
  pipeline. A red main frees the turn, so the fix for it can have its gate. On one station
  the runs also take a kernel lock, `$XDG_RUNTIME_DIR/merge-watch.turn.lock`
  (`/tmp/merge-watch-<uid>.turn.lock` without it), freed when a run ends however it ends;
  beside it, `merge-watch.turn` is one line — who holds the turn here and where it is: `cat`
  it for a glance. `mr` takes a turn, since it starts a gate; `watch` takes none. A gate
  rehearsal (`update-guide.md`) holds every landing behind it for the whole of its gate.
  Each repo takes turns within itself (Daniel): estate-lib's landings wait for estate-lib's
  and manamesh's for manamesh's, since across the two no gate is thrown away; estate-lib's
  lock and label are `merge-watch.estate-lib.turn.lock` and `merge-watch.estate-lib.turn`.
- **Answers:** the last line on stdout is the verdict and the exit code is its class —
  `LANDED`, `GREEN` or estate-lib's `MERGED` 0, `RED` 1, `REFUSED` 2, `HELD` 3, `STALLED` 4, `STAGED` 5,
  `UNFINISHED` 6 — and every line says whether the merge happened, which of your commits the
  pushed one was made from when it is not your branch's own, and, once, how long it waited
  for its turn and behind whom ("waited 14 min for the turn, behind !1597"). Evidence, when
  there is any, is printed above the verdict; the rest of what it read is in the log the
  line names, under `~/.local/state/merge-watch/`. `--progress` shows each step on stderr:
  it reads every 10 s and writes a line only when what it waits on changes in kind, plus one
  after five minutes with nothing new; the log writes a line repeated in a row once, counted.
- **What it pushes:** the forge merges only what sits on top of the latest main, so before
  a branch's first push the tool works out the commit to push. A branch on main's tip is
  pushed as it is. A branch behind main is moved there when the two changed no file in
  common: the tool makes one commit on main's tip — main's files with the branch's changed
  files laid over them, no merging inside a file — under the landing's message, with the
  branch's author, and pushes that. Either way the task board in what is pushed is drawn
  again, by the tasks tool that commit pins, fetched from estate-lib with git and run on a
  copy of `docs/tasks/`; where the board alone was off, it goes on top as a commit of its
  own, which the merge squashes into the change. **Your branch, its index and your files
  are never touched** (Daniel): the commit it makes lives in git's object store and on the
  forge. A first push costs one draw of the board, 17–18 s on nixmain on 2026-11-14.
- **Which boxes:** msa2 always; nas and kopia only when the change gives them a different
  system than the one they run. It reads that off the gate: `flake-check`'s log names each
  box's system on every pipeline, and the tool compares the change's pipeline with the
  pipeline of the commit the box runs. A box whose record it could not read is awaited,
  and the verdict names the commit whose record was missing — which is also what a nix
  upgrade that words those log lines differently would look like: every landing awaiting
  all three, slower and never wrong. Before any merge it waits for all three to be in sync
  (`estate-sync.sh`), whatever the change: one change lands at a time.
- **estate-lib:** run in a clone of `architecture/estate-lib` with this tool from a manamesh
  checkout — `/path/to/manamesh/tools/merge-watch.sh land <branch> --title "…"` — it lands
  estate-lib's merge requests the same way: the move onto main, the turn, the gate, the squash
  under the commit's own message ([[merge-watch-estate-lib]]). No box reads estate-lib's main,
  so it draws no board, waits for no estate and no quiet hours, follows no `deploy` and no
  boxes, and refuses `--all` and `--anyway`. After the merge it follows estate-lib's main gate,
  then waits up to 10 minutes for the copy on msa2's GitLab, which nixci and forgebee read, to
  carry the commit (`STALLED` when it does not), and ends on `MERGED`, never `LANDED`: no box
  runs the change until its repo's pin moves (`nix flake update estate-lib`, in that repo's own
  merge request — manamesh's lands through this tool). The line names what each repo of the
  forge's `architecture` group pins — `carries it`, or how many commits behind — and says that
  repos off the forge are not read: msa2's GitLab answers no read without a login.
- **Starts no `nix`,** on either admin station — an evaluation freezes nixsurfer — so it
  runs bare on both. What a landing needs evaluated, the gate has evaluated. The boxes'
  quiet hours it reads as text, the two defaults in
  [`modules/deploy-poke.nix`](../modules/deploy-poke.nix), and it answers `HELD` instead
  of merging inside them.
- **Refuses, and never does itself:** a rebase that needs looking at, and any force-push.
  A branch behind main that changed a file main also changed is refused before anything is
  pushed, each file named with the merge request that brought main's side in. A rename
  counts as both its names, a file where the other side has a directory counts, and the
  queue's page counts only outside its board block. A branch the forge already holds is
  never moved: when main moves under it after the push, or when you change your branch
  after a commit made from it was pushed, the line says so and the way on is yours —
  rebase onto `origin/main`, force-push, run it again. In that rebase a conflict inside the
  board block can be taken from either side, since the board is drawn again. Also refused:
  a board it could not draw (the pinned tasks tool cannot be had, or fails), a gate config
  that fails the forge's lint, a merge past a red pipeline, a push to `deploy`.
- **Reads:** the forge through `glab api` and `git ls-remote origin` — `flake-check`'s
  log of two pipelines among it — estate-lib at the rev `flake.lock` pins, with `git fetch`,
  for the tasks tool; for an estate-lib landing, its copy with `git ls-remote` and each
  group repo's `flake.lock` through `glab api`; the hub's `/api/host`, the `deploy_<box>` rows through
  `status.manamesh.org`, and the forge's poke delivery log when a box is late.
- **Cannot see:** whether the change works — `applied` is the box's word that it switched
  and passed its health check, nothing more. Whether two changes that share no file still
  fit together: that is the gate's to say, and it runs on the commit that was pushed.
  forgebee's reconcile (the mesh's Terraform),
  wallbee's fetch (Gatus's config and secrets) and msa2's GitLab: the verdict says "not watched" when
  the change touches what they read. Any CI file but the
  forge gate's own, which is the only one it lints. The box repos, which it refuses. For the
  turn: a run on the other station, or under another `$XDG_RUNTIME_DIR`, in the seconds
  between its read of the forge and its gate showing there — two such runs can both start; a
  session whose branch predates the turn, which runs the tool its own checkout holds; and the
  other repo's merge requests, since each repo's turn is its own. The press and a hand merge
  take no turn: it waits for them, never they for it.
- **A box repo lands by hand**, since the tool refuses one: the branch on main's tip, the
  merge pinned to the merge request's head (`sha=`) with the commit's message as
  `squash_commit_message`, and main's tip read back as that commit — or, for a branch of one
  commit, unsquashed (`squash=false`), so that main's tip is the branch's commit itself and a
  system built from it beforehand, for `switch-to-configuration dry-activate` on the box, is
  the very one the box builds (forgebee, 2026-11-25 and 2026-11-29). The box repos squash by
  default on both GitLabs (`squash_option` `default_on`: probepi and wallbee on the forge, nixci
  and forgebee on msa2's, read 2026-11-30), so a merge request opened in the web page carries
  `squash=true`, and the merge call's `squash=false` does not clear it — probepi !38 was squashed
  anyway, its message cut to the title (2026-11-29). Open it through the API with `squash=false`
  instead: nixci !102, forgebee !42 and wallbee !51 carried `squash=false` and merged unsquashed,
  each branch's commit main's tip (2026-11-30); pass `squash_commit_message` either way, and take
  the `sha=` from `git rev-parse`, never typed — a sha typed wrong is refused, as it should be. A
  merge request's title takes 255 characters at most, so a longer subject is refused as the title
  (`is too long`) and goes in shortened; merged unsquashed, the commit keeps its whole message
  (wallbee !54, 2026-12-01).
  It merges once `estate-sync.sh` says the estate is in sync — its `OK:` line, never its exit, which
  is 0 for every verdict: nixci !103 merged on a `WARN: main ≠ deploy` that a guard keyed on the exit
  let through, and its switch was then held by hand until that gate's jobs on nixci had finished
  (2026-11-30, [[nixci-job-log-noise]]). A free turn is not that: a run
  frees its turn when main's gate has finished, before the boxes have applied, so wait for them
  with `tools/merge-watch.sh watch <main's tip> --all`, then ask `estate-sync.sh`. Read a box after
  its switch, never by logging in again and again during it: a session that ends while
  `switch-to-configuration` reloads the logged-in users' units can fail the switch — *"Error: Failed
  to get GID for daniel"* on forgebee at 15:48:11Z on 2026-11-30, daniel's user manager stopping that
  second while a watcher logged in every 30 s (the cause inferred). The system part had gone live; the
  self-update's receipt said `failed`, and its next tick, started by hand, found main's tip running
  and recorded it applied.
- **Runs in the gate:** the flake check `merge-watch-selftest` runs its `--self-test` —
  every ending fired once against a stand-in forge and hub
  ([`ci/merge-watch-fixture/`](../ci/merge-watch-fixture/run.sh)), two runs started together
  from two clones among them, sharing a lock and not, beside a `nix` that
  fails the run if anything calls it — and shellcheck over it and `estate-sync.sh`. The
  same check holds the quiet hours the tool reads to the ones msa2, nas and kopia
  evaluate to, and the board the tool pushes to the one the pinned tasks tool draws in a
  plain checkout. It is rebuilt only when one of those changes. At a workstation,
  `--self-test` draws its boards with a stand-in and says so on its last line;
  `MW_TASKS_TOOL=/path/to/estate-lib/tasks/tasks.sh` hands it the real one.
- Plain bash with `git`, `glab`, `jq`, `curl` and `flock`.

### `tools/estate-sync.sh` — has the estate caught up with the repo?

Asked before merging: is a change already landing somewhere? A hint, never a gate —
nothing reads its exit code. `merge-watch.sh` asks it before every merge and waits for
its `OK` line.

- **Answers:** one `OK: estate in sync — …` line; or `WARN:` lines — `main` ≠ `deploy`
  (the gate is pending or red), a host still converging, staged (a reboot owed) or
  quarantined (a landing rolled back), and of the press: its part 2 or 3 running, a
  `main` it has closed, a box it is held at; or `UNKNOWN:`
  lines — the forge or the hub could not be read, the hub answered with something that
  is not the feed, `jq` is missing, a host has no live deploy state, no applied
  commit, or no row at all, or the press's entry is missing from the feed, says it could
  not read what it is made from, does not say whether `main` is open, or says something
  this tool does not know. **UNKNOWN is not OK.** It always exits 0: the verdict is the printed line.
- **The press is read from its own entry** on the feed, `press`
  ([`hosts/msa2/press/`](../hosts/msa2/press/README.md), «The entry on the hub's feed»). A
  run of part 1 is no change in flight — it builds on msa2 and touches no box and no
  repo — so it holds no landing. An entry that is missing is never "no press": while it
  is, `merge-watch.sh` waits and then answers `HELD`, and the landing that repairs the
  entry goes out with `--anyway`.
- **Reads:** the forge's `main` and `deploy` tips (`git ls-remote origin`) and the hub's
  `https://hub.manamesh.org/api/host`.
- **Runs in the gate:** `merge-watch-selftest` reads it on doctored feeds and with the
  forge and the hub unreachable — each `WARN` of the press and each `UNKNOWN` above but
  a missing `jq` is fired once, and a landing is held behind a `main` the press closed.
- **Cannot see:** the Pis. They land from their own repos through the Pi lane
  (ADR-0078); their facts are at the hub's `/api/host.pis`.

### `tools/reflint.sh` — do the repo's pointers still point at something?

A renamed file breaks every pointer to it without a sound; this finds them. Eight checks:
relative markdown links resolve (task records in `docs/tasks/done/` and ADR bodies are
history, and skipped); the ADR index in [`docs/adr/README.md`](../docs/adr/README.md)
matches the directory both ways; task `adr:` anchors name real ADRs; backtick paths in
CLAUDE.md exist, a bare `*.md` name counting as a doc at the repo's root (the deliberate
exceptions are [`ci/reflint-waivers.txt`](../ci/reflint-waivers.txt), where a waiver
nothing needs any more is itself an error); CLAUDE.md stays within its line budget (the
trunk's length rounded up to the next ten) and 100 characters a line, and carries no date;
this note matches its directory both ways; every ADR CLAUDE.md names exists; and nothing
else names CLAUDE.md — every session reads it, so a comment states its reason in its own
words. The task files, ADR bodies, the files that describe CLAUDE.md as a file and those
that mean another CLAUDE.md (obsidianai's vaults) are not read for it; the list, with each
reason, heads check 8 in the script.

- **Answers:** `reflint: OK`, or one `reflint:` line per problem and exit 1.
- **Run:** `tools/reflint.sh`; `--root DIR` runs checks 1, 4, 5, 6, 7 and 8 against DIR.
- **Runs in the gate:** `ref-lint`, which also runs it against the seeded
  `ci/reflint-fixture/` and requires every seeded fault to be named.
- **Cannot see:** a file named in prose without a link, a path outside CLAUDE.md that is
  not a link, `[[wikilinks]]`, and in CLAUDE.md any pointer that is neither a path nor an
  ADR number — a «section», an ADR's §, a command or a job name.
- Plain bash, grep and sed; no flake needed.

### `tools/sops-recipients.py` — who can open each secret?

Every file `.sops.yaml` governs must list exactly the recipients its rule declares:
correct ciphertext with the wrong recipients passes every other check and fails only when
the box that needs it activates. It reads public keys only, so it needs no YubiKey.

- **Answers:** `sops recipient lint: OK — …`, or one line per violation and exit 1 — a
  governed file that is not ciphertext, ciphertext no rule governs, a recipient set that
  differs from its rule (named key by key), and anything it cannot model, which it
  refuses rather than passes. Exit 2 when `yq` is missing.
- **Run** after every sops edit ([`docs/runbook-sops.md`](../docs/runbook-sops.md)):
  `nix shell --inputs-from . nixpkgs#python3 nixpkgs#yq-go --command python3 tools/sops-recipients.py`
- **Runs in the gate:** `sops-guard` — its `--self-test`, the repo, and the seeded
  `ci/sops-recipient-fixture/`.
- **Another repo:** `--root <its clone>` checks that repo's `.sops.yaml` and files — the
  five box repos read cleanly (2026-10-03). Their own gates do not run it yet, so there it
  is a check by hand.
- **Cannot see:** a recipient listed twice: it compares sets, so a file re-keyed twice
  passes. `sops-rekey.sh` below is what refuses to write one.

### `tools/sops-rekey.sh` — a key leaves: every file that lists it is re-keyed

When a key that can open secrets is lost, exposed or retired, taking its name off the
list is not enough: a file's values are encrypted with a data key the leaving key has
already held. This gives every tracked sops file that lists the leaving key a new data
key and the new recipient list, one decrypt — one YubiKey touch — per file.

- **Run** from inside the repo being re-keyed, once its `.sops.yaml` says the new
  recipients: `tools/sops-rekey.sh --replace OLD=NEW --rm KEY`. `--list` first: it says
  what would be done and decrypts nothing. The procedure is "When a recipient leaves" in
  [`docs/runbook-sops.md`](../docs/runbook-sops.md).
- **Answers:** one line per file, then `No tracked sops file lists a key that leaves.`
  and exit 0; or the files that still do, and exit 1 — run it again, finished files are
  skipped. A result that is not exactly what was asked for is `REFUSED` and never written.
- **Runs in the gate:** `sops-guard` runs its `--self-test` — the pass on a seeded repo
  with throwaway keys, each refusal, and the contrast with `sops updatekeys`.
- **Cannot see:** whether the files now match `.sops.yaml` — `sops-recipients.py`
  answers that; a sops file that is not YAML, which makes it refuse the run by name; and
  the history, where every earlier version still opens with the key that left.
- Works in any repo, the box repos included; needs `sops`, `age` and `git`.

### `tools/netbird-token.sh` — NetBird's API token gets a new value

The token tofu and Gatus use runs out after 365 days at most, and a new value should never pass
through a station, a clipboard or a transcript. This does the work on forgebee, over ssh, with
forgebee's own age key, which is a recipient of the file — on watchpi until it retired
([[pi-consolidation]] #3). On forgebee `list` has run and `--self-test` passes; `mint` and `retire`
have not, and fire there first at the token's next renewal.

- **Run** from the root of a manamesh checkout: `list`, `mint` or `retire TOKEN_ID REV`. The
  order, and what to do once a token has expired, is "The API token" in
  [`netbird/README.md`](../netbird/README.md).
- **Answers:** `list` prints each token's id, name and dates, never a value. `mint` leaves the new
  value in `secrets/netbird-token.yaml`, or names what failed, exits 1 and leaves the file alone,
  deleting a token it had already made. `retire` ends `OK:` only when NetBird refuses the old value
  (a 401, or a 404 saying `invalid token`) and accepts the current one, and it first needs the old
  value accepted, so that refusal means something.
- **Refuses:** a mint while two tokens exist or when the box's file is not the branch's, and a
  retire of the newest token or of a commit holding the value in use.
- **Runs in the gate:** `sops-guard` runs its `--self-test` — each ending against a stand-in API
  with throwaway keys, and no value in any output or in the arguments of `curl`, `jq` or `sops`.
- **Cannot see:** whether every reader has moved, which is `list`'s last-use column read twice by
  hand; and tokens on human users, which NetBird does not show the service user.
- Needs `ssh` to `daniel@forgebee` with passwordless sudo there, and `sops`, `jq`, `curl` and `git`
  on the box (forgebee's `manamesh-tofu` wrapper carries them).

### `tools/breakglass-ceremony.sh` — the break-glass key, made and used offline

The break-glass key is the spare for both YubiKeys: one line of text that opens every
secret, kept only on paper and metal. The few times it touches a machine — the day it is
made, the day a copy is tested, the day it is needed — go through this script, so the key
is never typed into a command by hand.

- **Run** on the offline stick, where it is `breakglass` on the PATH: `make`,
  `drill FILE`, `with-key COMMAND…`. The procedure is
  [`docs/runbook-breakglass.md`](../docs/runbook-breakglass.md).
- **Answers:** `make` ends on the key's public half, the only thing that leaves the
  machine; `drill` prints `OK. The copy opens FILE.` or `FAILED` with the reason, never a
  value.
- **Refuses,** with no override: a machine that has a network address or a default route,
  one whose addresses it cannot read, and any run whose input or output is not a terminal.
- **Runs in the gate:** `sops-guard` runs its `--self-test` — every check and refusal on
  a throwaway key.
- **Cannot see:** where the paper and metal are kept, or whether an old copy was destroyed.

### `tools/breakglass-stick.nix` — the offline stick the ceremony runs on

A live image built from this repo's own nixpkgs pin: it runs from memory, mounts no disk,
asks for no network address, and carries `age`, `sops` and the ceremony script. It holds
no secret, so it is not kept: it is built the day it is needed.

- **Run:** `nix build -f tools/breakglass-stick.nix`, then write `result/iso/*.iso` to a
  USB stick with `dd`. `--arg drillFile ./path/to/a/secrets.yaml` puts one sops file
  aboard for `breakglass drill`.
- **Answers:** an image, or a build error; the build runs shellcheck over the script.
  `nix eval -f tools/breakglass-stick.nix config.networking.useDHCP` reads a setting back.
- **Has no gate.** Nothing reds when the image stops building; the day it is needed is
  the day that shows.

### `tools/installer-stick.nix` — the stick a new x86 box is installed from

A live image built from this repo's own nixpkgs pin: NixOS's minimal installer, which asks
for an address on every cable and lets root in over ssh with the two admin stations' keys
alone (`modules/admin-keys.nix`). A new box's install then runs from NixMain, with nothing
typed at the box but its firmware settings. It holds no secret and is built the day it is
needed.

- **Run:** `nix build -f tools/installer-stick.nix -o "$SCRATCH/stick"`, then write
  `"$SCRATCH"/stick/iso/*.iso` to a USB stick with `dd`. For Wi-Fi where no cable reaches,
  two lines — `SSID=…` and `PSK=…` — go from the scratchpad into a copy of the image, the
  way the file's header shows, and never into the build, whose output every local user can
  read in the Nix store.
- **Answers:** an image, or a build error; the build runs shellcheck over `parts-read` and
  the Wi-Fi unit. `nix eval -f tools/installer-stick.nix config.services.openssh.settings`
  reads a setting back.
- **Has no gate.** Nothing reds when the image stops building; the day it is needed is the
  day that shows.
- **Its Wi-Fi joined on neither Beelink** (2026-11-09): the profile from `wifi.env` worked in
  QEMU, but on both MINI-S13s the radio held no address on the stick; not investigated — the
  stick was not to be used again (Daniel). Bring a cable.

### `tools/parts-read.sh` — who made a box's drives and memory

ADR-0100's arrival check as a read. Run as root on the box — on the installer stick it is
`parts-read` — it lists the firmware and Secure Boot, every drive with its model and its
`by-id` names, every memory module's maker and part number, and each network chip with the
MAC a house key binds, written the way the controller writes it.

- **Answers:** its last line — `crucial: none` (exit 0), `crucial: FOUND …` (1) or
  `crucial: unread …` (3); a Micron part, Crucial's maker, is named on that line as Daniel's
  call. A wrong argument or a run without root exits 2.
- **Cannot see:** a maker the firmware does not report, which reads `unread` — then the
  answer is a look at the part — or a Crucial part sold under another brand's name. A maker
  of zeros is one it does not report, with or without `0x`: the first Beelink's memory said
  `0x0000`, which read `none` until 2026-11-09. A drive whose model names no maker (the
  Beelinks' `SSD 512GB`) is judged by that model alone.
- **Has no gate.**

### `tools/estate-graph.py` — who uses what

Docs declare what they depend on in their frontmatter (`consumes:`, `part-of:`,
`see-also:`, `adr:`, `forbids:`). This checks that every declaration resolves and that
the mesh edges agree with the policies in `netbird/`, both ways, and it keeps the reverse
lists ("Consumed by", "Components", "Related") in each referenced front door. The law is
"The estate graph" in [`docs/README.md`](../docs/README.md).

- **Answers:** `OK: estate-graph — …`, or `ERROR:` lines and exit 1. `--write`
  regenerates the generated blocks in place; `--self-test` proves its walk's own rules.
- **Run:** `nix shell --inputs-from . nixpkgs#python3 --command python3 tools/estate-graph.py`
- **Runs in the gate:** `estate-graph` — the self-test, the repo, and the seeded
  `ci/estate-graph-fixture/`.
- **Cannot see:** services that run on a host with no folder of their own, and links in
  prose — only declared edges count.

## Elsewhere — commands an agent runs on the estate's boxes

- **`manamesh-safe-stop reboot|poweroff`** — the one way to take a flake host (msa2, nas,
  kopia) down: it stops the box's services cleanly, then reboots or powers off
  ([`modules/safe-stop.nix`](../modules/safe-stop.nix)), in the runbook's order — msa2's
  pods stop before nas goes down
  ([`docs/runbook-reboot-round.md`](../docs/runbook-reboot-round.md)). No other box carries
  it: nixci, forgebee, wallbee and probepi have no such command.
- **`systemctl start --wait manamesh-stop-pods.service`** — stops every service and takes
  nothing down, so it can be drilled on a live box
  ([`modules/stop-pods.nix`](../modules/stop-pods.nix)). Start the unit, not the binary:
  the binary gets its list of services from the unit and refuses to run without it.
- **`systemctl start manamesh-press-prepare`** — on msa2: the rebuilt press's part 1, which
  decides what an update moves in every repo — its lock and its pins — as a commit per repo
  that stays on msa2, builds all seven boxes' systems from those commits, reads what each of
  the other five x86 boxes would fetch itself and holds that for them, and keeps the run under
  `/var/lib/manamesh-press/runs/`. No timer starts it since 2026-11-30 — the one schedule line
  in `hosts/msa2/press/roster.nix` is null — so this, or two taps on the wall's menu, is a run. It ends clean whether or not
  the run ended prepared, so read `/var/lib/manamesh-press/status.json` or the run's record,
  not the unit; its Gatus row, `services_press-prepare`, says the same within seconds
  ([`hosts/msa2/press/README.md`](../hosts/msa2/press/README.md)).
- **`manamesh-press boxes`** — on msa2, as root: what every box of the press booted, which
  commit it runs, and what it has staged or could not apply — one line each, asked through
  the press's lane, msa2 itself included. A box whose next boot is another system than it
  booted says which it is: `staged … a reboot takes it live`, or `switched live to … since`,
  which waits for nothing. It changes nothing and takes no lock, so it can be asked at any
  time, beside a run too: with an update staged, after a hold, or while a run that merged
  waits for the boxes, each box is held to that update, and its first line says which. It
  ends 1 when a box could not be asked, and that box's line says `unread`. To reboot a box that
  staged, [`docs/runbook-reboot-round.md`](../docs/runbook-reboot-round.md). Its sibling
  **`manamesh-press lift`** opens `main` again after part 2 closed
  it; with an update staged it does so only once every box has booted it, unless told
  `--anyway` ([`hosts/msa2/press/README.md`](../hosts/msa2/press/README.md), «What every
  box says» and «The lift»).
- **`kopia-mesh`** — the backup repository by hand, on msa2 and nas
  ([`modules/kopia-client.nix`](../modules/kopia-client.nix),
  [`docs/runbook-backups.md`](../docs/runbook-backups.md)).
- **`TZ=UTC journalctl -g 'docker-[0-9a-f]+\.scope: Consumed'`** — on nixci: what each gate
  container cost, one line per container as it stops — CPU time, wall time, memory peak, bytes
  read and written, network in and out. Every repo nixci gates writes here. A job runs two
  containers or more, its clone first; each starts with the job and stops by its end, so the
  line's time less its wall time places it, and the forge's job times (`projects/:id/jobs`) say
  whose it was. Up to four jobs run at once (two before 2026-11-15), so a container that fits
  several goes to the one it starts or ends with.
