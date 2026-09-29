# manamesh — working agreements

Self-hosted estate for friends and family over a NetBird (Business-tier) mesh — NixOS
hosts, mesh-only services in docker pods and NixOS containers (ADR-0080), everything
declared in this repo (`hosts/`, `modules/`, `app/`, `netbird/` = OpenTofu, `dns/`,
`secrets/` = sops, `ci/`, `docs/adr/`). Solo operator (Daniel) + heavy AI assistance. The
repo is the intended state: when reality disagrees, reconcile by MR, never by hand.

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
`app/<svc>/` folder plus the `hosts/` entry that enables it; the why behind any shape is its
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
  `advance-deploy`; the FF gate is the safety boundary) → the forge pokes each host, which
  pulls and converges (a 30-minute timer is the fallback). There is no push-deploy.
- **A red forge gate means deploys are paused.** A change reaches `deploy` one way: MR →
  merge → green gate → `advance-deploy`. An agent never goes around it — no merge past a
  red pipeline, no hand move of `deploy`. If the gate's machinery itself is broken, stop
  and bring it to Daniel; the manual recovery (ADR-0070 §7 — nixci is LAN-reachable)
  happens with him. There is no cloud un-wedge lane.
- Work reaches the forge over the mesh, so **a NetBird policy that cuts a host off can
  block the fix for itself**. Host-level breakage still self-heals — quarantine and
  rollback are local and need no network.
- **Merged ≠ landed. Done = outcome-verified**: the change observably behaves on the live
  estate, checked from the right vantage (Gatus, the hub, curl from a mesh peer). A green
  pipeline is necessary, never sufficient. Exception — repo-only changes (prose nothing on
  the estate consumes): done at the green main gate + `deploy` fast-forward. The boundary
  is consumption, not file type: CI workflows, `tools/`, `control/` files and anything
  nix-built keep full verification.
- **One change in flight, estate-wide** — merge, watch it land, verify, only then the
  next. That is a live fact, never a file's (worktrees cannot see each other): read
  `tools/estate-sync.sh` before merging; its `UNKNOWN` is not OK (`tools/README.md`).
- **Docs ship with the change.** An MR that alters behavior updates the front-door README
  of what it touched in the same MR (placement law: `docs/README.md`) — merged without
  docs is unfinished the same way merged without verification is.
- **Best practice is the default; departing from it is Daniel's call.** When a change
  strays from how it's usually done, say so before building — name the convention and why
  it exists — then wait for the call on that point. Conventional work needs no pause, and
  departures already recorded (ADRs) stay decided.
- Agents merge and babysit deploys autonomously. Ask first only for: destructive or
  hard-to-reverse operations, secret rotation, spending, and anything touching other
  people's devices or accounts. An active session is an attended session: pod restarts
  and reboots are allowed unless Daniel says otherwise — and alerts still fire (Gatus
  mutes only its nightly window).
- SSH to hosts is for verification and for operating what is already declared — a pod
  restart, a `manamesh-safe-stop` — never for changing configuration: the repo changes it
  and the reconcile loops converge. No Pi account lingers yet, so a Pi login that ends
  mid-switch can fail that box's update.
  **Access:** admin stations nixmain + nixsurfer. Flake hosts (msa2/nas/kopia) take
  `root@<host>` from both (`modules/base.nix`, prohibit-password); standalone boxes (nixci,
  forgepi, watchpi, buildpi, wallpi) refuse root — `daniel@<host>`, either station's key,
  each box's repo is truth. Bare peer names resolve from an admin workstation via NetBird
  peer DNS (`getent hosts <peer>`). The always-on watch-tower is peer `watchpi` (own repo
  `architecture/watchpi`; its Gatus config lives HERE in `control/watchpi/gatus/`).
  **Gatus from a workstation is `https://status.manamesh.org/api/v1/…`** — served through
  msa2, so down while msa2 is; the Pi's mesh `IP:8080` is policy-blocked from workstations
  and just times out, which a watcher reads as "keep waiting" forever.

## Estate invariants

- No-third-party posture: services are mesh-only, TLS terminates only on estate hardware,
  nothing is exposed to WAN. Third parties may carry ciphertext (NetBird's control plane
  and relays) but never read, terminate or reach anything unless an ADR decided it —
  Mailgun's mail (ADR-0023, ADR-0090 §5), the Claude API's prompts (ADR-0027, ADR-0030).
  New capability fits this posture or does not ship. **Policy = reachability** (ADR-0068):
  every workload-to-workload path is a NetBird policy, save the local paths ADR-0068
  records (the CI street, msa2's `/tank` lane). Probe a new runtime, interface or mount
  from the sides `netbird/` does not name before its second instance ships.
- Container/pod networks live in `172.16.0.0/12`. Never a `192.168.*` docker subnet
  (ADR-0063).
- Secrets are sops-managed (`nix develop --command sops`). Secret plaintext belongs only
  in the session scratchpad — never in the repo working tree, not even transiently.
  Editing is full of silent traps, so **follow `docs/runbook-sops.md` for any sops edit**
  and verify the recipient set after writing (`tools/sops-recipients.py`): `sops-guard`
  asserts it here, but in a box repo nobody sees a wrong one until that box activates.
  A lane-2 pod reads its secrets from the env file its host renders; a lane-1 container is
  a sops recipient of its own (ADR-0080). Never bind-mount a path sops manages: the bind
  keeps a stale or dangling copy after a rotation (`new-service-onboarding.md` §4).
- Architecture changes ship their ADR in the same MR (`docs/adr/`, index in its README).
- **Take a flake host down with `manamesh-safe-stop <reboot|poweroff>`, never a bare
  `systemctl reboot`** (Daniel; `modules/safe-stop.nix`), in the runbook's order: msa2's
  pods stop before nas reboots, because msa2 holds nas's `/tank` as a hard NFS mount and
  green-after is luck, not proof (`docs/runbook-reboot-round.md`). The Pis have none yet.
- An early-activation unit (path, timer, socket) that needs a network or mesh mount leaves
  its early target — `DefaultDependencies=false`, pulled in by `multi-user.target`, the
  shutdown edges put back (`hosts/msa2/recording-ingest.nix`) — or it closes an ordering
  cycle, and systemd breaks a cycle by deleting a job, silently.

## Before writing code — the ladder

Stop at the first "yes": 1. Does this need to exist at all? (No scaffolding, no filler
commits, no speculative features.) 2. Does the estate already do it — an existing module,
pod mold, or pattern to reuse? 3. Does NixOS/systemd/the platform have it built in?
4. Does an already-running dependency cover it? 5. Only then write new code — the minimal,
boring, explicit diff.

**Fix the class, not the instance.** A lesson or new rule becomes machinery wherever it
can — a gate job, a lint check, a module default that makes the wrong thing impossible —
and prose only where it can't. Enforce > default > document.

## Rules

Short and undated. A line enters here only if an agent reading it *before* the work would
act differently, and it costs a line elsewhere: this file has a line budget and takes no
date stamps — `tools/reflint.sh` reds both. A rule machinery enforces is not written here;
everything else lands where the placement law puts it (the last rule under "Sessions").

- **Ask the work for its own state.** A unit being active, a finished oneshot's
  `systemctl show`, an image ID, a green rollup — each is evidence about something else.
  The witness is what the work itself wrote: its state file, its receipt, the journal
  scoped to this boot.
- **A probe that could not look reports unread, never fine.** Every "none" a collector
  emits has been seen returning "some" once from the same place; a guarded read tells
  absent from failed (`readlink -e`; a sentinel, never a bare `|| true`); a tolerant guard
  tells "failed" from "was never mine"; a gate has three verdicts — proceed, refuse, defer
  — and the defer is bounded.
- **Fire every branch once before trusting it.** A sad path, a self-test, a replacement's
  failure signal, a first push into a watcher row: make it fail on purpose, in the build
  where the gate can see it, and read the result back from the consumer. When a credential
  or capability moves, the proof sits between the create and the delete.
- **Put a rule where it cannot be skipped.** A refusal at the first point every shape of
  the run passes through; a guarantee that must hold when the code fails in the unit
  (`ExecStopPost`), never in a trap; a name that lives in two dialects resolved once at
  eval, never spelled in a script; a parser and its trigger changed together.
- **Measure from the other side.** Who can reach a new door; where a removed thing is
  still read from; what a knob restarts (`switch-to-configuration dry-activate` — dhcpcd
  or udevd on that list means redesign or the reboot lane); what a partial-model provider
  clears on its first write (diff the full object before and after). Hold everything but
  the one variable.
- **When a property cannot be observed deterministically, change the question.** Assert
  that the mechanism is declared rather than that its effect happened; summon a probe that
  consumes the capacity it tests instead of running it always.
- **A replacement ships its failure signal in the same change**, and says plainly when it
  has none. A run with many exits records which one it took, and a held excerpt is sized
  for the sentence, not the screen.
- **An argument you do not understand is a refusal, never something to drop.**

## Sessions & the task queue

- **The live queue is `docs/tasks/`** — one file per task, slug = identity, board via
  `tools/tasks.sh list`, format law in `docs/tasks/README.md`: a task is a goal you pick
  up — its What in plain words, an optional one-line Done means, its Log — never steps or
  criteria, because the route is designed in the session that does the work. Any branch
  whose work opens, advances or closes a task updates the task file in the same branch
  (`tasks.sh lint` before committing task changes).
- **Sessions start at the board: `tasks.sh list --live`, then `tasks.sh next` and
  `tasks.sh brief` for the session you take.** Goals are lanes: at most one session
  `running` per goal (lint); sessions of different goals run in parallel in their own
  worktrees, and `active` means *being worked in a session*, not landing. Parked or
  absorbed intent is untrusted — its work restarts at re-verifying the premise, never at
  build.
- Work session-sized: one MR per session is the ideal shape. Oversized intents get split
  into queued tasks before work starts, not discovered mid-flight.
- **In a design session the agent proposes and Daniel settles — nothing else closes a
  question.** Never write *settled*, *decided*, *agreed* or *done* about a question Daniel
  has not closed in his own words; keep his positions and the agent's proposals visibly
  separate, because a recap that merges them is how a proposal quietly becomes state; and
  a question he asked is not answered by a precedent, an ADR or a measurement — those are
  inputs to his decision, not the decision. **The session's product is the design in as
  few words as it survives**, not a record of how it was reached.
- When context grows heavy, write the handover *before* quality degrades: update the task
  file's Log (state, verified facts, exact next step), finish the smallest shippable unit,
  and prefer a fresh session over pushing on. Before a compaction, put the same handover
  in a scratchpad note and re-read it after. **A handover marks HOW each fact was
  established — read, measured, or inferred**; the inferred ones are the next session's
  first checks.
- **A current count belongs in a command, not in prose.** Write how to count: a tally is
  stale the day after it is written and nothing reds when it drifts. A projection derived
  from decisions is different and safe to write down.
- Exploration fans out to subagents (broad searches, audits, multi-file sweeps) so the
  main context receives conclusions, not file dumps. Known target → read it directly.
- **What a session learns lands in the same MR, where the placement law puts it**
  (`docs/README.md`): a procedure in its runbook or front door, an operating fact in the
  front door of what it is about, a decision in an ADR, the story in the closing Log of the
  task that learned it. **Tasks are not docs**: a task file holds intent, state and
  provenance in transit; nobody answers "how does this work" from `docs/tasks/`.

## Canon

- `docs/adr/` — decisions of record. `update-guide.md` — the update posture; read it before
  touching updates, never re-derive it: **everything autoupdates** (Daniel) through **the
  press** (the old machinery retired, ADR-0073), save the images the guide lists as moved
  by hand, each by decision. "Days behind" is a tradeoff the estate is paying down.
- Service shapes: ADR-0080 — docker by default, which means *nix pulls, docker runs*: the
  image is a nix recipe (`app/<svc>/image.nix`, ADR-0075) that the pod loads from the
  store. The press moves a pod image only through its recipe, so an image docker pulls
  itself never updates. A NixOS container (lane 1) only on a big advantage; what already
  runs is not re-decided.
- `README.md` — the estate map: architecture, services, hosts, repo layout, ADR pointers;
  the ADRs it cites are the truth.
- `docs/README.md` — the documentation map: where a doc lives (scope decides — service
  folder, code comment, ADR, central shelf, or chronicle), how docs are written
  (plain language first, one fact one home), and the estate graph (declared edges,
  materialized backlinks). Placing or moving any doc starts there.
- `tools/README.md` — the repo's tools, and the commands an agent runs on the estate's
  boxes: what each answers, how it reports, and what it cannot see.
- `new-service-onboarding.md`, `service-offboarding.md`, `new-user-onboarding.md` — the
  onboard/offboard guides (`implementation-checklist.md` is the historical build ledger,
  not live process).

## Repo cautions

- **A flake sees only the files git tracks, reading their contents from the worktree:** a
  new file is invisible until `git add`; an edit to a tracked one is built staged or not.
  Forcing a sad path is `sed`, build, `git checkout HEAD -- <file>`, read back — never
  `git checkout -- <file>`, which restores the INDEX: a staged sad copy comes back.
- **`git fetch` before you branch.** `origin/main` is a local ref, only as fresh as your
  last fetch — and worktrees share it.
- **A gate piped into `tail` cannot fail** — read the gate's exit, not its tail.
- **On a NixOS box, verify a daemon's config where the UNIT reads it, not at its
  conventional `/etc` path** — `systemctl show <unit> -p ExecStart --value` names the
  file the daemon actually parses; msa2 has no `/etc/dhcpcd.conf` at all. **A unit name
  systemd does not know answers `Result=success`, `ExecMainStatus=0`** — a guessed name
  reads as a clean run, so prove it (`-p LoadState`) before believing the receipt.
- **`journalctl --since` reads the BOX's timezone: the flake hosts run Europe/Berlin
  (CEST in summer, CET in winter), the Pis UTC.** Prefix `TZ=UTC` on every remote journal
  read; an empty window is unread until one line proves the window itself. Scope a
  post-landing read to `-b`: a reused unit name shows its predecessor's tidy history.
- **A Pi has no battery-backed clock: after a power cut it boots believing it is the
  moment power was lost, and `uptime`/`who -b` stay wrong by the length of the outage.**
  The first NTP sync steps the clock seconds in — read `/proc/uptime`, and that window
  with `-o short-monotonic`.
- Run `date -u` before writing any timestamp into docs, MRs or logs — never narrate time
  from memory or a plan.
- **A broken CI config is a pipeline that FAILED with no jobs and no `yaml_errors`.** Lint
  a CI edit against `POST /projects/:id/ci/lint` before pushing, and write multi-command
  steps as a literal block (`- |`) — a plain YAML scalar cannot contain `: `.
- **A babysit watcher watches for FAILURE with the same priority as success**, in its own
  file, in bash (zsh does not word-split `set -- $line`): it enumerates its failure states
  (unit `failed`, a refusing line naming the awaited rev, a dead pipeline) and exits at
  once on any of them with the journal attached — the timeout is the backstop for hangs,
  never the failure detector. It keys a recovery on an observation NEWER than the trigger,
  matches the tool's verdict string (`estate in sync`) and never an operand, and watches a
  landing from a side that needs no login: an ssh poll IS a scheduled login, a live switch
  fails on a user manager mid-teardown, and any account something logs into on a schedule
  sets `linger = true`.
- **Merge race-safe and sha-pinned** (`glab api -X PUT … -f squash=true -f sha=<head>`,
  the head read from the MR, never from the checkout); title the MR yourself (`--fill`
  titles a two-commit branch after the branch, and the squash commit inherits that); read
  the branch tip back — manamesh merges fast-forward, so its squash commit is main's new
  tip; a merge-method repo (watchpi, buildpi) adds a merge commit on top.
