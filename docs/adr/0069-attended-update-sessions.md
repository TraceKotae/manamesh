# 69. Attended update sessions — discovery at the button

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])

> **Superseded 2026-08-18.** The train this ADR drove is retired (ADR-0073). Its core principle — discovery happens at an attended button, nothing proposes unattended — carries forward unchanged: the one-press update job is exactly a press, and its unattended-timer mode waits on boot-counting.
- Date: 2026-08-06
- Deciders: Daniel — target: "Without manual interaction no new PRs are created by
  Renovate. On a button press the train starts working more or less unchanged from today
  and automerges what it can but with a shorter soak time. […] Its basically 'automatic,
  attended updates', while keeping 'manual attended updates' separate as before."
- Amends: [0056](0056-daily-update-cadence-safe-t1.md) (discovery cadence + the rebase
  pump's transport — every gate and tier rule survives) /
  [0066](0066-fast-follow-train.md) (how a drain session starts + the soak table — the
  drain machinery itself survives)
- Anchors: [0067](0067-hub-control-plane.md) (the hub-button shape this extends),
  [0064](0064-media-rescan-doorbell.md) (the webhook-doorbell mold), 0049/0061/0065
  (eligibility, probes, watchdogs — all untouched)
- Amended 2026-08-12 — **the pump's class test + the residue sweep** (see the amendment at
  the end; [[update-manual-residue]])

## Context

2026-08-05 → 08-06 the train ran ~40 merges in ~25 hours and never drained: python:3.14
published four digests inside a day, nextcloud:34-fpm three in two days, and each upstream
push fans out per-service × two phases (bump → pin), ≈ 12–16 merges. Every part of the
machinery behaved exactly as ADR-0056/0061/0066 designed — the churn *is* the
unattended-continuous premise. Meanwhile the estate's actual need is Daniel reading
receipts, not a repo that shivers all day.

The 2026-08-04 verdict ([[investigate-train-alternatives]]) stands: the train/Kestra
chassis stays. ADR-0066's rejected everything-at-once convoy also still binds: the
landing bar must not weaken. What changes is only **when discovery happens and how long a
verified landing pads beyond its physical floor**.

## Decision

**No Renovate run — and therefore no new bot PR — without a press. A press opens the
day's batch and the existing drain machinery lands it serially at soak 5, then goes
silent.** Four moves:

1. **`renovate.yml` keeps only dispatch triggers.** Both discovery crons and the
   push-to-main rebase pump are removed; `workflow_dispatch` (the human/t2/break-glass
   knob) stays, and `repository_dispatch: [train-session, train-pump]` is added. The
   train PAT fires both — fine-grained Contents:write covers `repository_dispatch`
   (verified live 2026-08-06: 204 from the kestra pod's own token), so **no PAT change
   and no new GitHub credential**. wallpi rides the same workflow and becomes
   button-paced with it (its substitute-only gate remains the safety net).
2. **`train-start` is the button** — a small Kestra flow (Execute in the UI, or the hub
   dashboard's "start the train" control): dispatch `train-session`, **wait for the
   Renovate run to finish**, then raise `update-train-draining` and receipt the queue
   size to Matrix. Order matters: raised before the PRs exist, the first drain tick
   would drop the flag again. It also stamps `update-train-last-session` (see
   consequences). The hub half follows ADR-0067's grammar with a webhook key instead of
   a daemon: the key is a **capability that starts exactly one flow** — nginx embeds it
   server-side (envsubst part, the agenda-token mold), the browser never holds it, and
   the mesh grant is one peer added to `srv_acc_kestra` (the media-rescan doorbell's
   exact shape). Where ADR-0067 rejected a webhook for `taskmesh-sync`, the caller there
   was msa2, which can operator-auth; the hub pod cannot, and giving it the Kestra
   basic-auth instead would put an operator credential in the pod — the worse trade.
3. **The rebase pump moves in-flow.** `decide` dispatches `train-pump` **unconditionally
   after every merge it performs** — pins included, and deliberately so: a pump run is
   full discovery, and mid-session riders are wanted (Daniel: "the button communicates
   'get autoupdatable stuff up to date'. If something comes in during the train's run →
   can ride along"). An anchor-merged late pin pumping riders is the same accepted
   backdoor, and an interrupted batch finishes via anchors. On a **foreign**
   main-advance the pump fires **only while an open train-class bot PR could be
   un-stranded by it** — this is the one conditional, and it is load-bearing: without
   it, any docs merge on a drained queue would run discovery, open PRs, and let the
   anchors start a whole unattended session through the back door. A failed dispatch is
   owed in KV state and retried next tick.
4. **The soak table flattens to `{"t0":5,"t1":5,"pin":5,"build":5,"extra":25}`.** The
   landing bar is untouched and is the real clock: deploy carries the sha, **every**
   `deploy_<host>` reporter has pushed after the merge (~8–10 min physical), the estate
   stayed green throughout, §4 probe greens ride on top. Soak 5 stops padding beyond
   that floor. Accepted blast radius, Daniel's words: once red the train stops, so "the
   'this was faulty' collapses to 2 or maximum 3 changes made — annoying but turns an
   update day into an update hour." `update/extra-soak` (25) survives as the hand-label
   escape hatch. A pin debt younger than the §1 page threshold now also holds the drain
   flag, so a session's pin tail keeps the 5-minute follow without ever spinning on a
   wedged rebuild.

Everything else is byte-identical: eligibility, ranking, the t2 absolute veto, §1–§5,
pins-first, the games lane, merge window, 90-minute stop, anchors as the 24/7
chase/watchdog/heartbeat baseline — and the t2 manual loop (tick the dashboard, `gh
workflow run renovate.yml`) is exactly as before.

## Consequences

- **Quiet is now the default.** Zero presses = zero Renovate runs = zero new bot PRs;
  anchors keep chasing, receipting foreign merges, and heartbeating. A press produces one
  contiguous session at ~10 min/item (reporter freshness bound, not soak bound), then
  silence.
- **The security stream waits for a press.** ADR-0056's "digests land within ~a day"
  becomes "digests land at the next session" — consciously accepted. Mitigation: the
  morning briefing reads `update-train-last-session` and says how old the last session
  is, so staleness is audible instead of silent.
- Same-day upstream flapping (the python:3.14 × 4 case) collapses for free: point-in-time
  discovery sees only the digest of the moment.
- `minimumReleaseAge: 3 days` and the Friday `lockFileMaintenance` window are evaluated
  at press time — the lockfile PR appears at the first session on/after a Friday.
- The hub pod holds a second capability (agenda-close bearer + train-start key), still no
  SaaS or operator credential. The key pair lives in `app/hub/secrets-train.yaml` in two
  encodings (Kestra needs base64 transport, nginx envsubst cannot decode) — generated
  together, rotated together; a separate file only because sops file *creation* needs no
  YubiKey while editing `app/hub/secrets.yaml` does.
- Degradation story unchanged in kind: a dead button/webhook leaves the pre-0069 train
  minus discovery (anchors still land anything already open); a crashing train still
  force-drops the drain flag to anchor cadence; `workflow_dispatch` still exists for a
  handmade discovery run if Kestra itself is down.

## Alternatives considered

- **Keep crons, gate PR creation behind the dashboard for every tier** (global
  `dependencyDashboardApproval`) — rejected: it turns every trivial digest into a manual
  tick (the exact #513-era pathology ADR-0049 undid), and the churn's cause is discovery
  cadence, not approval width.
- **A session gate on the pump** (only pump while a session is open; queue-empty = end of
  session) — rejected by Daniel: backdoor riders are wanted, and interrupted batches
  should finish via anchors without a second press.
- **Unconditional pump on foreign advances too** — rejected in design: every human merge
  would re-open unattended discovery (docs merge → new PRs → anchors merge them), which
  is the disease being treated.
- **Routing the button through agenda-control** (no new secret, no mesh change) —
  rejected: ADR-0067's "one bearer opens exactly one verb" property would break, or a
  second bearer appears and the secret saving evaporates; a train verb inside the agenda
  daemon is also the wrong scope.
- **A 12-minute flat soak** (Daniel's first sketch) — superseded by his own 5-minute
  call once the table showed 12 would *slow* t0/t1; 5 with the landing bar as the real
  floor keeps every safety property that matters.

*(Amended 2026-08-12 — the pump's class test + the residue sweep,
[[update-manual-residue]]: two halves of keeping decision #3's conditional honest.
**(1)** "Train-class bot PR" is now judged by branch shape as well as label: build-input
t1 branches (`renovate/<svc>-build-inputs`) outside the FUNC_PROBE allowlist are the human
two-phase class step 4 always hands back, so one of them being open no longer re-arms full
discovery on every foreign merge — 2026-08-07's timestamped reproduction
(`done/train-pump-class-gate.md`) showed the back door this decision said it closed was
standing open through the gap between the cheap label check and the real gate.
**(2)** With the pump genuinely conditional, nothing re-based human-lane MRs between
presses — rebase and discovery are the same Renovate run, and on an ff-only forge
behind-main is unmergeable, so a hand-merge of one t2 stranded the rest until the next
press. The train now re-bases residue MRs itself (step 0b) via the forge rebase verb —
platform-side, no discovery, acting as its own `train-merge` bot. Made safe by
`renovate.json` `gitIgnoredAuthors` carrying that bot's commit email: Renovate's
`isBranchModified` reads author AND committer, and a server-side rebase keeps the author
while stamping the acting user as committer (verified live 2026-08-12, probe !129).
Fail-closed against the token-rotation trap: before its first rebase of a tick the sweep
re-reads `gitIgnoredAuthors` from main and checks its own `commit_email` against it — a
rotated token is a NEW bot user, and the mismatch parks the sweep and pages instead of
silently marking every bot branch user-modified. The no-unattended-discovery property is
untouched: the sweep never runs Renovate, never opens an MR, and never holds the drain
flag.)*
