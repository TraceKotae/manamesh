# manamesh — working agreements

Self-hosted estate for friends and family over a NetBird mesh: NixOS hosts, mesh-only
services in docker pods and NixOS containers (ADR-0080), declared in this repo, in each
standalone box's repo and in estate-lib. Solo operator (Daniel) + heavy AI assistance. The
repos are the intended state: when reality disagrees, reconcile by MR, never by hand.

This file holds the rules every session needs and points at the doc or tool that owns
everything else, so no fact about the estate goes stale here. A line enters only if an agent
reading it before the work would act differently; `tools/reflint.sh` holds the file to a
line budget and a width, refuses date stamps, and checks that the files and ADRs it names
exist — a «section» it names is checked by nothing.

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
and follow its pointers before planning estate-shaped work; the why behind any shape is its
ADR. Investigate the code, docs and live estate related to the task thoroughly.

- **A proposal states what it read**, and "it can't be done" names the invariant, ADR or
  platform limit that blocks it, read this session — without one, it is "no path found yet".
- **Broad in exploration, conservative in diffs.** The minimal-boring rule governs what
  ships, not what's considered: when the path isn't obvious, lay out the real options
  before choosing. Constraints (mesh-only, sops, ADRs) shape solutions — they don't veto
  problems; process rules (one-in-flight, session-sized) are scheduling, never
  feasibility.

## How work ships

- **The forge is `forge.manamesh.org`** (ADR-0070), mesh-only; `architecture/manamesh` is the
  origin (what github.com still does for the estate: ADR-0070 §9). A change goes MR → merge →
  the gate fast-forwards `deploy` → each host pulls and converges; there is no push-deploy
  (`README.md` «GitOps that can't brick itself»).
- **A red forge gate means deploys are paused.** A change reaches `deploy` one way: MR →
  merge → green gate → `advance-deploy` (`ci/forge-gate.yml`). An agent never goes around it
  — no merge past a red pipeline, no hand move of `deploy`. If the gate's machinery itself
  is broken, stop and bring it to Daniel; the manual recovery (ADR-0070 §7) happens with
  him. There is no cloud un-wedge lane.
- **Merged ≠ landed. Done = outcome-verified**: the change observably behaves on the live
  estate, checked from the right vantage (the monitoring, the hub, curl from a mesh peer). A
  green pipeline is necessary, never sufficient. Exception — repo-only changes (prose nothing
  on the estate consumes): done at the green main gate + `deploy` fast-forward. The boundary
  is consumption, not file type: CI workflows, `tools/`, `control/` files and anything
  nix-built keep full verification.
- **One change in flight, estate-wide.** Land through `tools/merge-watch.sh` — bare, in the
  background, again when it says `UNFINISHED`; its entry in `tools/README.md` is the manual
  — which waits its turn and merges only once the estate is in sync; never write a landing
  watcher by hand. A repo it does not land lands by hand, once `tools/estate-sync.sh` says
  the estate is in sync.
- **Docs and lessons ship with the change.** An MR that alters behavior updates the front
  door of what it touched, and what a session learns lands in the same MR where
  `docs/README.md` places it: a procedure in its runbook, an operating fact in the front
  door of what it is about, a decision in an ADR, the story in the closing Log of its task.
  Tasks are not docs: nobody answers "how does this work" from `docs/tasks/`.
- **Use best practice where it applies** — the way the platform and the tool's own docs do
  it. When a change must depart from that, say so before building: name the convention, why
  it exists and why this case differs, then wait for Daniel's call on that point.
  Conventional work needs no pause, and departures an ADR records stay decided.
- Agents merge and babysit deploys autonomously. Ask first only for: destructive or
  hard-to-reverse operations, secret rotation, spending, and anything touching other
  people's devices or accounts. An active session is an attended session: pod restarts
  and reboots are allowed unless Daniel says otherwise — and alerts still fire, outside the
  monitoring's nightly quiet hours.
- SSH to hosts is for verification and for operating what is already declared — a pod
  restart, a `manamesh-safe-stop` — never for changing configuration: the repo changes it
  and the reconcile loops converge.

## Estate invariants

- No-third-party posture: services are mesh-only, TLS terminates only on estate hardware,
  nothing is exposed to WAN. Third parties may carry ciphertext (NetBird's control plane and
  relays) but never read, terminate or reach anything unless an ADR decided it, by name.
  New capability fits this posture or does not ship. **Policy = reachability** (ADR-0068):
  every workload-to-workload path is a NetBird policy, save the local paths ADR-0068
  records.
- Secrets are sops-managed (`nix develop --command sops`). Secret plaintext belongs only
  in the session scratchpad — never in the repo working tree, not even transiently.
  Editing is full of silent traps, so **follow `docs/runbook-sops.md` for any sops edit**
  and verify the recipient set after writing (`tools/sops-recipients.py`): a wrong one is
  good ciphertext to every other check and fails only when the box activates.
  Bind no sops path into a lane-1 container and no sops directory anywhere; a pod binds one
  declared file. How each kind of service reads its secrets: `new-service-onboarding.md` §4.
- **Everything autoupdates** (Daniel) through **the press**, save what `update-guide.md`
  lists as moved by hand, each by decision. Read the guide before touching updates, never
  re-derive it.
- **Docker by default means nix pulls, docker runs** (ADR-0080): a pod's image is a nix
  recipe (ADR-0075) that the pod loads from the store, and the press moves an image only
  through its recipe — an image docker pulls itself never updates. A new service goes in a
  NixOS container (lane 1) only where NixOS integration is its value and lane 1 shows a big
  advantage; which service runs where is ADR-0080's to say.
- Architecture changes ship their ADR in the same MR (`docs/adr/`, index in its README).
- **Take a flake host down with `manamesh-safe-stop <reboot|poweroff>`, never a bare
  `systemctl reboot`** (Daniel; `modules/safe-stop.nix`), in the runbook's order: msa2's
  pods stop before nas reboots, because msa2 holds nas's `/tank` as a hard NFS mount and
  green-after is luck, not proof (`docs/runbook-reboot-round.md`). Which boxes carry the
  command: `tools/README.md` «Elsewhere».

## Before writing code — the ladder

Stop at the first "yes": 1. Does this need to exist at all? (No scaffolding, no filler
commits, no speculative features.) 2. Does the estate already do it — an existing module,
pod mold, or pattern to reuse? 3. Does NixOS/systemd/the platform have it built in?
4. Does an already-running dependency cover it? 5. Only then write new code — the minimal,
boring, explicit diff.

**Fix the cause, not the symptom.** For example: install Nextcloud correctly instead of
scripting around a bad install.

## Rules

For the machinery the estate builds to guard something — checks, gates, watchers, tools,
units — and for how a session checks its own work. Each says when it applies and why.

- **Ask the work for its own state.** To learn whether something ran or worked, read what
  the work itself wrote: its state file, its receipt, the journal scoped to this boot. A
  unit being active, a finished oneshot's `systemctl show`, an image ID, a green summary —
  each is evidence about the unit or the tool, not the work.
- **A probe that could not look reports unread, never fine.** For every check, collector,
  gate and watcher, and every check a session runs by hand: a read that failed and came back
  empty looks exactly like "nothing wrong", the slip sessions make most often. A guarded
  read tells absent from failed (`readlink -e`; a sentinel, never a bare `|| true`); code
  that skips what is not its own tells "failed" from "was never mine"; a gate has three
  verdicts — proceed, refuse, defer — and the defer is bounded.
- **Fire every branch once before trusting it.** For machinery that guards something — a
  check's red, a refusal, a self-test, a replacement's failure signal, a new monitoring row
  — make it fail on purpose, in the build where the gate can see it when it can, on the
  live estate when only the estate can, and read the result back where it is consumed: a
  check whose red branch never ran is unshipped code. When a credential or capability
  moves, the proof sits between the create and the delete.
- **Put a rule where it cannot be skipped.** What machinery must always do goes on the path
  every run takes: a refusal at the first point every run passes through, a guarantee that
  must hold when the code fails in the unit (`ExecStopPost`), never in a trap a killed run
  skips.
- **Measure from the other side.** A change is judged where its effects land, not where it
  was made: who can reach a new door; where a removed thing is still read from; what a knob
  restarts (`switch-to-configuration dry-activate`); what a provider that models only part
  of an object clears on its first write (diff the full object before and after). Hold
  everything but the one variable.
- **A replacement ships its failure signal in the same change**, and says plainly when it
  has none: machinery that replaces a mechanism, or a rule kept in prose, must show when it
  fails, or the estate loses a signal it had.

## Sessions & the task queue

- **The live queue is `docs/tasks/`** — its form and law in `tools/tasks.sh manual`, this
  repo's rules in the queue's README. A task is a goal you pick up, never steps or criteria:
  the route is designed in the session that does the work. Any branch whose work opens,
  advances or closes a task updates the task file in the same branch (`tasks.sh lint`).
- **Sessions start at the board: `tasks.sh list --live`, then `tasks.sh next` and
  `tasks.sh brief` for the session you take.** Sessions of different goals run in parallel
  in their own worktrees, and `active` means *being worked in a session*, not landing.
  Parked or absorbed intent is untrusted — its work restarts at re-verifying the premise.
- Work session-sized, with as many MRs as the work needs (Daniel). Oversized intents get split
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
  and prefer a fresh session over pushing on; before a compaction, put the same handover in
  a scratchpad note and re-read it after. **A handover marks HOW each fact was established
  — read, measured, or inferred**; the inferred ones are the next session's first checks.

## Where to look

- The estate map: `README.md`; the decisions of record: `docs/adr/`, indexed in its README.
- Where a doc goes and how docs are written: `docs/README.md`.
- The repo's tools, and the commands an agent runs on the boxes: `tools/README.md`.
- What the press does today: `update-guide.md`, `hosts/msa2/press/README.md`.
- Adding a service: `new-service-onboarding.md` — here a pod is its `app/<svc>/` folder plus
  the `hosts/` entry that enables it, and a standalone box's pods live in that box's repo.
- Retiring a service or a box, enrolling a friend: `service-offboarding.md`,
  `box-offboarding.md`, `new-user-onboarding.md`.
- Who may reach whom: `netbird/` (groups → policies, default-deny) and its README.
- Taking boxes down, the reboot round, a power cut, a Pi's clock:
  `docs/runbook-reboot-round.md`.
- The admin stations, and which account reaches which box: `docs/runbook-admin-station.md`.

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
- **`journalctl --since` reads the BOX's timezone.** Prefix `TZ=UTC` on every remote journal
  read; an empty window is unread until one line proves the window itself. Scope a
  post-landing read to `-b`: a reused unit name shows its predecessor's tidy history.
- Run `date -u` before writing any timestamp into docs, MRs or logs — never narrate time
  from memory or a plan.
- **Any watcher besides merge-watch** — a reboot, a press, a Pi landing — watches for
  FAILURE with the same priority as success and exits on it at once; its timeout is the
  backstop for hangs, never the failure detector. It keys on an observation NEWER than its
  trigger and reads from a side that needs no login: an ssh poll IS a scheduled login.
