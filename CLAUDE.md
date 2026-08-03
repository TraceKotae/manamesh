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

## How work ships

- PR → squash-merge to `main` → CI fast-forwards `deploy` (`flake-check.yml`; the FF gate
  is the safety boundary) → hosts self-pull and converge on their own timers. There is no
  push-deploy.
- **Merged ≠ landed. Done = outcome-verified**: the change observably behaves on the live
  estate, checked from the right vantage (Gatus, the hub, curl from a mesh peer). A green
  pipeline is necessary, never sufficient. Exception — repo-only changes (prose nothing on
  the estate consumes): done at the green main gate + `deploy` fast-forward. The boundary
  is consumption, not file type: CI workflows, `tools/`, `control/` files and anything
  nix-built keep full verification.
- **One change in flight** — merge, watch it land, verify, only then the next.
- **Best practice is the default; departing from it is Daniel's call.** When a change
  strays from how it's usually done, say so before building — name the convention and why
  it exists — then wait for the call on that point. Conventional work needs no pause, and
  departures already recorded (ADRs) stay decided.
- Agents merge and babysit deploys autonomously. Ask first only for: destructive or
  hard-to-reverse operations, secret rotation, spending, and anything touching other
  people's devices or accounts.
- SSH to hosts is for verification, not mutation. Let the reconcile loops converge — and
  disconnect root sessions after checking; a held session can wedge a host's deploy.

## Estate invariants

- No-third-party posture: services are mesh-only, TLS terminates only on estate hardware,
  nothing is exposed to WAN. Third parties may carry ciphertext (NetBird's control plane
  and relays) but never read, terminate or reach anything. New capability fits this
  posture or does not ship.
- Container/pod networks live in `172.16.0.0/12`. Never a `192.168.*` docker subnet
  (ADR-0063).
- Secrets are sops-managed (`nix develop --command sops`). This repo directory is
  Nextcloud-synced: secret plaintext belongs only in the session scratchpad — never here,
  not even transiently.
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

## Sessions & the task queue

- **The live queue is `docs/tasks/`** — one file per task, slug = identity, board via
  `tools/tasks.sh list`, format law in `docs/tasks/README.md`. Any branch whose work
  opens, advances or closes a task updates the task file in the same branch (`tasks.sh
  lint` before committing task changes).
- **Sessions start at the board; at most one task is `active`** — `active` = the change
  in flight (lint enforces the cap). An `active` task on `tasks.sh list` is the previous
  change still landing: verify it before starting the next.
- Work session-sized: one PR per session is the ideal shape. Oversized intents get split
  into queued tasks before work starts, not discovered mid-flight.
- When context grows heavy, write the handover *before* quality degrades: update the task
  file's Log (state, verified facts, exact next step), finish the smallest shippable unit,
  and prefer a fresh session over pushing on. Before a compaction, put the same handover
  in a scratchpad note and re-read it after.
- Exploration fans out to subagents (broad searches, audits, multi-file sweeps) so the
  main context receives conclusions, not file dumps. Known target → read it directly.
- Durable lessons land in the repo in the same PR that learned them: rule-shaped → this
  file; procedure-shaped → the relevant runbook/README/ADR.

## Canon

- `docs/adr/` — decisions of record. `update-guide.md` — the update machinery (Renovate,
  pin-bot, gates); read it before touching updates, don't re-derive it.
- `KNOWN-DEFERRED-TODOS.md` — the deferral register, **frozen 2026-08-03** (absorption
  into `docs/tasks/` is itself a queued task); treat its entries as stale-until-reverified.
- `README.md`, `implementation-checklist.md`, `new-service-onboarding.md`,
  `service-offboarding.md`, `new-user-onboarding.md` — the build/onboard/offboard guides.

## Repo cautions

- `.claude/worktrees/` holds other sessions' checkouts — one may have `main` checked out.
  Branch from `origin/main`; never `git checkout main` here. Plain `find`/`grep -r` sees
  those copies; scope searches or use tools that honor `.gitignore`.
- Run `date -u` before writing any timestamp into docs, PRs or logs — never narrate time
  from memory or a plan.
- Renovate: closing a bot PR buries that update permanently. Custom-image digests belong
  to the pin-bot (`pin/<svc>` branches), not hand edits. Details: `update-guide.md`.
