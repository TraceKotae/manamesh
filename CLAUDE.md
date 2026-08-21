# manamesh — working agreements

Self-hosted estate for friends and family over a NetBird (Business-tier) mesh — NixOS
hosts, mesh-only H2S service pods, everything declared in this repo (`hosts/`, `modules/`,
`app/`, `netbird/` = OpenTofu, `dns/`, `secrets/` = sops, `ci/`, `docs/adr/`). Solo
operator (Daniel) + heavy AI assistance. The repo is the intended state: when reality
disagrees, reconcile by PR, never by hand.

## Prime rule (2026-08-03)

**Look it up and verify — don't assume.** Read the file, the ADR, the live endpoint before
asserting. Prior knowledge of this estate is a hypothesis to check, not a fact — doubly so
for numbers (ports, subnets, versions, dates) and anything "remembered" from an earlier
session — and triply so for subagent reports: an agent's claim about the estate is
verified against the repo before it becomes a proposal or a diff. Auto-memory is off by
choice: the repo is the only memory.

## Task-relevant context (2026-08-07)

**The goal is the best possible outcome; the route is investigation.** Both failure modes
are on record: context stuffed with stale memory (before 2026-08-03), context empty (the
sessions after). The target is task-relevant context, built fresh each session:
`README.md` is the estate map — read it and follow its pointers before planning
estate-shaped work. Who-may-reach-whom lives declaratively in `netbird/` (groups →
policies, default-deny); a service is its `app/<svc>/` pod plus the `hosts/` entry that
enables it; the why behind any shape is its ADR. Investigation is sized to the task at
hand — and it is never the thing to economize.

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
- **A red forge gate now means deploys are paused**, not merely "a gate is red" — nothing
  advances `deploy` while it fails. Recovery is ADR-0070 §7: nixci is a LAN-reachable box,
  and an Owner override-merge exists on the forge. There is no cloud un-wedge lane.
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
  **Access pattern (verified 2026-08-13):** flake hosts (msa2/nas/kopia) take
  `root@<host>` (`modules/base.nix`, prohibit-password); standalone boxes refuse root —
  `daniel@<host>` with the nixmain key (nixci, forgepi, watchpi, buildpi; each box's own
  repo is the truth). Bare peer names resolve from an admin workstation via NetBird peer DNS
  (`getent hosts <peer>` → `<peer>.netbird.cloud`) — the always-on watch-tower is peer
  `watchpi` (own repo `architecture/watchpi`; its Gatus config lives HERE in
  `control/watchpi/gatus/`). **Gatus from a workstation is
  `https://status.manamesh.org/api/v1/…`** — the Pi's mesh `IP:8080` (what pods push to)
  is policy-blocked from workstations and just times out (2026-08-15: an hour lost inside
  a watcher that read "no answer" as "keep waiting").

## Estate invariants

- No-third-party posture: services are mesh-only, TLS terminates only on estate hardware,
  nothing is exposed to WAN. Third parties may carry ciphertext (NetBird's control plane
  and relays) but never read, terminate or reach anything. New capability fits this
  posture or does not ship.
- Container/pod networks live in `172.16.0.0/12`. Never a `192.168.*` docker subnet
  (ADR-0063).
- Secrets are sops-managed (`nix develop --command sops`). This repo directory is
  Nextcloud-synced: secret plaintext belongs only in the session scratchpad — never here,
  not even transiently. **`sops` picks `.sops.yaml` by CWD, not by the file's path** — and
  the devShell that holds `age-plugin-yubikey` is *this* repo's, so editing another repo's
  secrets (nixci, forgepi) from here silently re-encrypts them to THIS repo's recipients,
  dropping their host key. `cd` into the target repo AND pass `sops --config <path>` before
  the subcommand (after it, sops treats it as a positional and ignores it). Always verify
  the recipient set after writing: `nix flake check` cannot see this, and the box only
  fails at activation (2026-08-10, caught by a post-encrypt check, not by the gate).
  **The two global flags take opposite positions**, measured the same day: `--config`
  before the subcommand, `--filename-override` **after** it — each silently does nothing in
  the other's place. They also answer different questions: CWD picks *which* `.sops.yaml`
  loads, the encrypted file's path picks *which* `creation_rule` inside it applies, so
  scratchpad plaintext (where it must live) matches no rule at all without the override.
  Three more from that hour: `sops … > "$TARGET"` truncates the target before sops runs, so
  a failing encrypt leaves a 0-byte secrets file and `set -e` skips the rollback — write to
  a temp and `mv`; decrypt **once** and read every key out of that plaintext, because a
  verify loop calling `--extract` per key costs one YubiKey touch per key; and do the secret
  write **last**, after the code is committed — a `git reset --hard` discards it and wastes
  every touch it cost.
- Estate hosts have no mesh DNS — from a host, reach mesh services via `curl --resolve` to
  the pod's mesh IP (pattern: `hosts/msa2/kestra-stats.nix`).
- Architecture changes ship their ADR in the same PR (`docs/adr/`, index in its README).

## Before writing code — the ladder (2026-08-03)

Stop at the first "yes": 1. Does this need to exist at all? (No scaffolding, no filler
commits, no speculative features.) 2. Does the estate already do it — an existing module,
pod mold, or pattern to reuse? 3. Does NixOS/systemd/the platform have it built in?
4. Does an already-running dependency cover it? 5. Only then write new code — the minimal,
boring, explicit diff.

**Fix the class, not the instance.** A lesson or new rule becomes machinery wherever it
can — a gate job, a lint check, a module default that makes the wrong thing impossible —
and prose only where it can't. Enforce > default > document.

**When you replace a mechanism, name the failure signal you delete with it.** The smarter
thing usually fails more quietly than the thing it replaced: a systemd unit that went red
becomes an API field nobody reads; a poke's death hides behind the fallback that covers
for it; a cached setting reads back correct while the worker serves the old one; a
stuck-detector's timer is reset by the very thing it watches for, so it stays green
exactly when the estate is busiest. Ship the replacement signal in the same change, or say
plainly that it's missing — a capability nobody can see fail is not finished (2026-08-09,
five instances in one session). And prove it: make the new signal fire once, on purpose.

**"Not yet" and "broken" are different verdicts — and a gate on a shared host must be able
to say the first.** A check that can only proceed or refuse forces every transient cause
(a dependency still draining, a pod mid-restart, a backup that failed once) to cost a human
and, on a host that runs everything, to pause everything. Give it a third answer: **defer**
— don't act, don't quarantine, retry next tick, and make the wait itself visible with the
reason attached (a named red, never a green "stuck but recently"). Then bound it, or defer
becomes the new silence: N attempts on the same input and it escalates to the hard verdict.
Ported gates get this wrong by inheritance — a contract written for a single-purpose box
reads as proven, and its blast radius is what actually changed (2026-08-13, the gitlab
one-way door: forgepi's refuse-or-proceed would have paused every msa2 deploy on
"migrations are still draining").

**When a run can exit from many places, it must record WHICH — silence is otherwise
unattributable.** A loop whose sections each hold their own early exit produces one
observable state for a dozen different decisions: succeeded, quiet, still healthy. Nothing
in that says whether it did the work, skipped it deliberately, or never reached it — so the
next reader infers, and inference under time pressure picks the alarming reading. It costs
one assignment per section and one line where the exit is taken; the payoff is that "it did
nothing" becomes a sentence instead of an hour. Name the ITEM too where a loop is involved:
*which* item ended the pass is the real question, never *whether the loop ran*. Measured
2026-08-16 — five consecutive quiet update-train ticks were read as a broken rebaser while
the train was correctly holding its merge step behind a foreign landing, working exactly as
designed. Corollary worth knowing before babysitting anything: **your own hand-merges are
foreign landings**, so merging receipts while watching a queue is what stops the queue you
are watching.

**A unit script runs under the options systemd gives it, not the ones the file appears to
set.** NixOS prepends `set -e` to every `systemd.services.<n>.script`, so a block opening
`set -uo pipefail` is running `-e` too — and a bare `x=$(cmd | …)` then aborts the whole run
*on the assignment*, one line before the `[ -n "$x" ] || { log …; exit 1; }` written to
handle it. The guard never fires, the diagnostic is lost, and everything after it is
skipped. Both estate pull loops carried this: measured 2026-08-17, one forge outage killed
`deploy-pull` with git's bare fatal and no `ls-remote failed` line, and `nixcache-build` with
no `.failed` marker and three build targets silently skipped — while its header claimed "the
unit always exits 0". Guard the ASSIGNMENT (`|| true`), or `set +e` where the script handles
its own errors throughout and say why. And when reproducing a unit script, copy the wrapper's
options too: a repro that faithfully copies `set -uo pipefail` and not the `set -e` passes
happily and proves nothing.

**A probe you can summon beats one that always runs.** When the check costs real work — a
pipeline, a build, a synthesis, anything that consumes the capacity it is testing — fire it
when something needs proving (a landing, a press, a question) instead of on a timer that
burns the estate to produce mostly-identical greens. Two conditions come with it: make the
summon path itself provable (an on-demand probe nobody can trigger is not a signal), and
keep a dead-man beside it so the capability's death is still visible between summons —
**but the dead-man must be the cheap read-side kind, never a slower copy of the expensive
probe**. A daily pipeline is still CI on a timer; an unauthenticated `/v2/` that answers 401
costs nothing and proves the registry is alive. Ask what the expensive probe uniquely proves
(here: that a build actually runs and pushes) and buy only *that* on demand — everything
else is usually readable. Corollary: an on-demand signal cannot carry a liveness heartbeat,
because it has no guaranteed cadence to be late against; size that heartbeat as a rot
detector or drop it, or it reds on a quiet weekend and teaches everyone to ignore it
(2026-08-13, Daniel — who rejected both the 15-minute version and the daily one).

**When a parser learns a new input, whatever decides WHEN the parser runs must learn
it in the same change.** A gate that can read a new file shape but is only triggered
by the old file's path skips silently on exactly the MRs the new shape produces —
measured 2026-08-21: forgepi's upgrade ticket learned to parse the recipe home in one
MR while its CI `changes:` rule still fired only on compose, so a recipe-only MR (the
press picker's precise shape) would have bypassed the gate; the manamesh twin got both
halves together and the asymmetry sat invisible until a sweep. Parser and trigger are
one capability — grep for the dispatch site before calling the parser change done.

**A dependency used only on the sad path is invisible until the sad path is real.**
Units with a restricted `path = [ … ]` run their failure branches on tools the happy
path never loads: forge-version-watch's skew-age logic used awk, gawk was never in the
unit's path, and the FIRST genuine pair skew (2026-08-21) turned a 30-minute-old skew
into a false ">7d STALE" red — every prior run took the in-sync branch and proved
nothing. This is the fire-it-once rule's corollary: a failure branch that has never
executed is unshipped code, so force each named sad path once (test seams exist for
exactly this) before trusting the unit's reds.

**A removal only takes effect where the thing is actually read from.** Deleting a file, a
variable or a workflow makes it gone in the repo, not gone in the world — a frozen mirror
keeps running what you deleted, with credentials that still work (2026-08-10:
`.github/workflows/renovate.yml` was deleted on the forge while github.com's `main` stayed
frozen at a commit from before it, live and dispatchable). Ask where the thing is READ from
and check *there*; that question, not the diff, is what says an exit step is finished. The
mirror image holds too — a capability you switch OFF is a change to what something can do,
never a cosmetic setting: wallpi's CI looked like an inert flag and was how the box deploys
(2026-08-10, Gatus red four minutes later).

**Verify the property you actually care about, not the one that is easy to print.** A check
written to avoid echoing a secret asserted `masked` and `protected` and nothing whatsoever
about the value — so two live credentials were destroyed by a flag that stored a file *path*
instead of the file's contents, and a length comparison would have caught it while leaking
nothing (2026-08-10). When a credential or capability MOVES, the proof belongs BETWEEN the
create and the delete: create the new one, prove it with a real run, and only then remove the
old one. Create-then-delete-then-hope is how a reversible move becomes an unrecoverable one.

## Sessions & the task queue

- **The live queue is `docs/tasks/`** — one file per task, slug = identity, board via
  `tools/tasks.sh list`, format law in `docs/tasks/README.md`. Any branch whose work
  opens, advances or closes a task updates the task file in the same branch (`tasks.sh
  lint` before committing task changes).
- **Sessions start at the board; at most one task is `active`** — `active` = the change
  in flight (lint enforces the cap). An `active` task on `tasks.sh list` is the previous
  change still landing: verify it before starting the next. Parked or absorbed intent is
  untrusted — its work restarts at re-verifying the premise, never at build.
- Work session-sized: one PR per session is the ideal shape. Oversized intents get split
  into queued tasks before work starts, not discovered mid-flight.
- When context grows heavy, write the handover *before* quality degrades: update the task
  file's Log (state, verified facts, exact next step), finish the smallest shippable unit,
  and prefer a fresh session over pushing on. Before a compaction, put the same handover
  in a scratchpad note and re-read it after.
- **A handover says HOW each fact was established — read, measured, or inferred.** Sessions
  verify what is cheap (a `file:line` anchor) and assert what is expensive (how a thing
  behaves at runtime), then write both in the same confident voice — and the next session
  re-checks the cheap ones and trusts the expensive ones, which is exactly backwards.
  Measured 2026-08-15 on the flake-lock handover: its four line-number anchors all held,
  while four behavioural claims were wrong or incomplete, including one that would have
  shipped a lane the primary press could never fire. Mark the inferred ones as questions and
  the next session spends its budget where the risk actually is.
- Exploration fans out to subagents (broad searches, audits, multi-file sweeps) so the
  main context receives conclusions, not file dumps. Known target → read it directly.
- Durable lessons land in the repo in the same PR that learned them: rule-shaped → this
  file; procedure-shaped → the relevant runbook/README/ADR.
- **Tasks are not docs.** A task file holds intent, state and provenance in transit;
  durable knowledge it learns lands in its `docs/README.md` home before the task closes,
  with the Log pointing at it. Nobody answers "how does this work" from `docs/tasks/`.

## Canon

- `docs/adr/` — decisions of record. `update-guide.md` — the current update posture
  (the old machinery retired and **the press** live, both 2026-08-18 — ADR-0073); read it
  before touching updates, don't re-derive it.
- `README.md` — the estate map: architecture, services, hosts, repo layout, ADR pointers.
  Session orientation starts here; the ADRs it cites are the truth.
- `docs/README.md` — the documentation map: where a doc lives (scope decides — service
  folder, code comment, ADR, central shelf, or chronicle) and how docs are written
  (plain language first, one fact one home). Placing or moving any doc starts there.
- `new-service-onboarding.md`, `service-offboarding.md`, `new-user-onboarding.md` — the
  onboard/offboard guides (`implementation-checklist.md` is the historical build ledger,
  not live process).

## Repo cautions

- **`git fetch` before you branch.** `origin/main` is a local ref, only as fresh as your
  last fetch — cut from a stale one and the branch silently omits merges that are already
  on the forge, including your own from earlier in the session. Costs nothing; caught late
  it costs a rebase and a confusing diff.
- Run `date -u` before writing any timestamp into docs, PRs or logs — never narrate time
  from memory or a plan.
- **A babysit watcher watches for FAILURE with the same priority as success** (Daniel,
  2026-08-18). A poll loop that only matches the success condition turns every refusal,
  eval error and failed unit into silence that looks like "still running" — measured
  twice in one hour: a gate refusal sat invisible for 7 minutes inside an 80-minute
  timeout, and Daniel had to ask "should something have happened?" both times. Every
  watcher enumerates its failure states (unit `failed`, a REFUSING/error line naming the
  awaited rev, a dead pipeline) and exits IMMEDIATELY on any of them with the journal
  attached — the timeout is the backstop for hangs, never the failure detector. Corollary
  from the same hour: key sha-matching on the right commit — msa2's GitLab tips main with
  a MERGE COMMIT wrapping the squash, so the squash sha never appears as the tip.
- **Babysit scripts run under zsh, and zsh does not word-split unquoted `$var`** — a poll
  loop doing `set -- $status_line; case $1 in success)…` never matches (the whole line is
  one word) and spins silently past a green gate; use `parts=(${=var})` or bash. Measured
  2026-08-18: one merge waited 7 minutes on a gate that had passed. Same session:
  `glab mr merge` fails with "SHA must be provided" — merge with
  `glab api -X PUT "projects/…/merge_requests/N/merge" -f squash=true -f sha=<head sha>`
  (the sha also makes the merge race-safe against a moved branch).
- Updates: Renovate, the train and the pin-bot retired 2026-08-18 (ADR-0073); **the
  press** is the mechanism, live since that evening. Services not yet on recipes still
  take deliberate manual pin MRs, and "days behind" is the accepted state, not a defect.
  Details: `update-guide.md`.
