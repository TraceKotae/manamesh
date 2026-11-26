# docs/ — the documentation map

This page says where documentation lives in this repository and how it is written.
There is one idea behind both: a doc lives next to the thing it describes, written so
a person can understand it before the technical detail starts. Anything that doesn't
belong to one specific thing lives on the shelf below, and this page is that shelf's
index.

## Where a doc lives — decided by scope

Ask what the doc is about; the answer places it. (Agreed 2026-08-21; the queue that
implements the migration is `tasks/done/docs-colocate-drain.md`.)

1. **One thing we run** — a service pod, a control device, a module → **that thing's
   folder.** Its `README.md` is the front door (`app/<svc>/README.md`,
   `control/<device>/README.md`); extra depth stays in the same folder.
2. **Why a line of machinery is shaped the way it is** → **a comment in the code, at
   the line** — the second layer of the same doc system. Comments carry constraint and
   rationale (`ADR-NNNN` anchors); they never narrate what the next line does.
3. **A decision** — alternatives weighed, consequences accepted → **[`adr/`](adr/)**,
   which stays central: ADRs span components, and their amendment graph and index are
   load-bearing. Code and READMEs reach a decision by its number.
4. **A procedure that spans the estate** — onboarding, offboarding, updates, backups,
   the reboot round → **this shelf** (or the repo root for the onboarding/offboarding
   guides), indexed below. It has no single folder to live in; forcing it into one
   would lie about its scope.
5. **History** — what happened, when → **`tasks/`** (live queue +
   `done/` chronicle). Tasks are not docs: a task holds intent, state and provenance
   in transit, and durable knowledge lands in a home from rules 1–4 before the task
   closes. Nobody answers "how does this work" from a task file.

## How docs are written here

- **Plain language first.** Every doc opens with 2–4 sentences a non-operator could
  read — what this thing is and why it exists. Technical detail (paths, commands, ADR
  anchors) follows below. Jargon appears only after its plain-language introduction.
  A doc that can't be summarized plainly usually isn't understood yet.
- **Each fact gets one home; everyone else links.** The moment two files explain the
  same mechanism, one of them is already going stale. READMEs say *what it is and how
  to operate it*, code comments say *why this shape*, ADRs say *why this decision* —
  each points at the others.
- **A current count belongs in a command, not in prose.** Write how to count: a tally is
  stale the day after it is written and nothing reds when it drifts. A projection derived
  from decisions is different and safe to write down.
- **Docs ship with the change.** An MR that alters behavior updates the front door of
  what it touched, in the same MR — the way ADRs and task files already ride the
  branch. Merged without docs is unfinished the same way merged without verification is.
- **`CLAUDE.md` is not a doc home.** It holds the rules every session needs and, for the
  rest, points at the doc or tool that owns it — undated, under a line budget and a width
  `tools/reflint.sh` enforces, which also checks that its pointers resolve. A fact about a
  thing lives with the thing (rules 1–4 above), even when CLAUDE.md needs it: there it
  becomes a pointer, so the fact cannot go stale in the one file every session reads. The
  story of how it was learned goes to the chronicle (rule 5), and a lesson machinery
  already enforces to that machinery's comment (rule 2).
- **Standard relative markdown links only** — they work in the forge's rendered view,
  in editors, and under grep. Never `[[wikilinks]]` outside `docs/tasks/` board
  notation (GitLab does not render them in repo files). Gate-enforced: the `ref-lint`
  job (`tools/reflint.sh`) reds on dead relative links, a broken ADR index, dead task
  `adr:` anchors, dead path and ADR mentions in CLAUDE.md, a file that names CLAUDE.md
  instead of saying its reason (every session reads CLAUDE.md), and a
  [`tools/README.md`](../tools/README.md) out of step with its directory. Declared
  references are a separate layer with its own law: "The estate graph" below.

## The estate graph

Cross-service knowledge — who uses what — is declared once and derived everywhere
else. A doc declares its outbound references in YAML frontmatter, and
[`tools/estate-graph.py`](../tools/estate-graph.py) writes the reverse lists into
each referenced service's front door as a generated block between
`<!-- graph:begin -->` / `<!-- graph:end -->` markers — regenerated from scratch on
every run, so removals propagate and hand-edits inside the markers heal themselves
(the tasks-board pattern). Prose links are never edges; declared edges only.

    ---
    consumes: [whisper, craig (files)]
    part-of: [kestra]
    see-also: [media-rescan]
    adr: [0064]
    ---

- **Slug identity:** `whisper` means `app/whisper/`, and its front door
  `app/whisper/README.md` is where backlinks land. Every `app/<svc>/` must have that
  front door (gate-checked).
- **Vocabulary** (resist growth): `consumes` materializes as "Consumed by",
  `part-of` as "Components", `see-also` as "Related". `adr` entries are validated
  against `adr/NNNN-*.md` and stay one-way — nothing is ever written into an ADR.
- **`forbids:` declares a mesh path that must never exist** — an app front door only,
  bare entries naming mesh identities (a `scar_<x>` group, which need not be an app
  folder here: `forge` is the pod on forgebee). Any policy that joins the two, either
  way, is red with the policy as evidence, and membership follows groups computed
  from other groups. One-way like `adr`, never materialized. First use: Authentik
  forbids `gitlab` and `forge` (ADR-0090).
- **A bare `consumes:` entry claims a mesh dependency** and is cross-checked against
  `netbird/` in both directions: a bare edge no policy backs is red, and a
  service-to-service grant no front door declares is red (the error names the policy
  as evidence). Non-mesh consumption names its channel — `craig (files)` — and is a
  graph edge only. Bare entries are allowed only in app front doors, the one
  mesh-checkable place; every other doc names the channel.
- **Regenerate with `tools/estate-graph.py --write`.** The `estate-graph` gate job
  runs check mode — a stale block, dangling slug, missing front door or policy
  mismatch is red — and proves its own teeth against `ci/estate-graph-fixture/` on
  every run.
- **The walk skips dot-directories as a class**, because that is where tools park
  working copies of the whole repo — `.claude/worktrees/` holds one per parked
  session — and a copy's docs declare the same edges as the originals, so walking
  them turns every real edge into a duplicate. Measured 2026-08-28: six stale
  worktrees added 2157 `.md` files and 418 problems, not one of them real. ⭐ **A
  clean CI checkout has no dot-directory at all**, so that rule and the path rule
  beside it are invisible to the gate as it stands — they are asserted by
  `estate-graph.py --self-test`, which the gate job runs FIRST for exactly that
  reason (the `gitlab-preflight --self-test` idiom). Keep no tracked markdown inside
  a dot-directory, or the rule starts hiding real docs.

Deliberately out of v1, recorded here so the gap stays visible: host-resident
services (omada-stats, games-control and friends) have no folder front door, so
their grants go unchecked. Composite systems get home folders whose READMEs
declare channel-annotated edges — the first is the D&D recording pipeline,
[`dnd-pipeline/`](dnd-pipeline/README.md).

## The shelf

- **[`adr/`](adr/)** — the decisions of record; start at the
  [index](adr/README.md).
- **`tasks/`** — the live queue and the work chronicle.

Operating runbooks — estate-spanning, so they live here (per-service runbooks were
drained to their component folders 2026-08-21, `docs-colocate-drain`):

- [`runbook-backups.md`](runbook-backups.md) — operating the Kopia backup system.
- [`runbook-reboot-round.md`](runbook-reboot-round.md) — the orchestrated
  reboot-required maintenance window, and the restart after a power cut.
- [`runbook-briefing.md`](runbook-briefing.md) — the daily briefing (composite:
  producers + assembler + tts + Matrix).
- [`runbook-nixcache.md`](runbook-nixcache.md) — the in-estate nix cache lane.
- [`runbook-postgres-major.md`](runbook-postgres-major.md) — a PostgreSQL major in a pod:
  dump, restore into a new cluster, merge (the landing steps predate the forge's pokes).
- [`runbook-sops.md`](runbook-sops.md) — editing sops secrets: the traps and the
  procedure (moved out of CLAUDE.md; the wrapper that enforces it is queued), and what to
  do when a recipient is added or leaves.
- [`runbook-breakglass.md`](runbook-breakglass.md) — the break-glass key: making it,
  testing a copy and using it, on an offline stick only (ADR-0009).
- [`runbook-admin-station.md`](runbook-admin-station.md) — the two admin stations: what each
  can do, editing secrets with the YubiKey, adding a station, and losing one (ADR-0089).
- [`runbook-omada-stats.md`](runbook-omada-stats.md) — router/network stats export
  (msa2 host service; host services have no folder front door yet — a recorded gap
  in "The estate graph" above).
- [`dnd-pipeline/`](dnd-pipeline/README.md) — the D&D recording pipeline's home:
  the Craig→published-site chain, each hop's transport, declared graph edges.
- [`runbook-phase8-campaigns.md`](runbook-phase8-campaigns.md) — campaign-repo
  bootstrap state for the recording pipeline (one-shot GitLab-side state; the
  chain itself lives in [`dnd-pipeline/`](dnd-pipeline/README.md)).
- [`runbook-recording-repo-split.md`](runbook-recording-repo-split.md) — one-shot
  migration record (ADR-0038 Stage 0).

Frozen plans (pre-build design docs, kept as record; the ADRs they led to are the
truth): [`plan-phase8-obsidianai.md`](plan-phase8-obsidianai.md),
[`plan-phase8-recording-pipeline.md`](plan-phase8-recording-pipeline.md),
[`plan-agentic-recording-notes.md`](plan-agentic-recording-notes.md),
[`plan-tts-portal.md`](plan-tts-portal.md).

Reference and postmortems:

- [`declarative-services.md`](declarative-services.md) — the accounts/access model,
  conceptual half of `new-user-onboarding.md`.
- [`pipeline-entity-overwrite-bug.md`](pipeline-entity-overwrite-bug.md) — postmortem.

Drained to component folders (2026-08-21): obsidianai's runbook →
[`app/obsidianai/runbook.md`](../app/obsidianai/runbook.md); mailmesh's and
claude-usage's runbooks became their front doors
([`app/mailmesh/README.md`](../app/mailmesh/README.md),
[`app/claude-usage/README.md`](../app/claude-usage/README.md)); Foundry+LiveKit ops →
[`app/foundryvtt/runbook-foundry-livekit.md`](../app/foundryvtt/runbook-foundry-livekit.md);
craig's build/update deepdive → `app/craig/update-mechanism.md`, retired with Craig v2 (its
pg-major runbook → [`runbook-postgres-major.md`](runbook-postgres-major.md));
the Minecraft set → [`app/minecraft/`](../app/minecraft/).

Root-level guides (rule 4's other shelf): `new-service-onboarding.md`,
`service-offboarding.md`, `box-offboarding.md`, `new-user-onboarding.md`, `update-guide.md`;
`implementation-checklist.md` is the historical build ledger.
