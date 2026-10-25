# 46. mailmesh: Gmail sorting on Kestra + agentic daily digest on the portal

- Status: Proposed
- Date: 2026-07-05
- Deciders: Daniel
- Runbook: `docs/runbook-mailmesh.md` (the one-time Google Cloud + token-mint procedure)

## Context

Daniel's personal Gmail (`daniel@example.org`) is the one high-traffic external inbox and is
entirely unmanaged. The ask (2026-07-05): **step 1 — sort it** (label + archive the noise out of the
inbox); **step 2 — have obsidianai read the mail (strictly read-only) and process it**, starting with a
daily executive summary. Integration should stay low-code in Kestra where possible.

The estate already has every rail this needs: Kestra is the declarative scheduler/orchestrator with a
proven SaaS-sync shape (ADR-0041/0044 — sops `SECRET_*`, exec-sandbox script tasks with public-only
egress, mode-gated soaks, matrix-notify); obsidianai is the generic agentic repo-jobs portal with a
git-as-queue enqueue path, serial usage-gated worker, and Daniel's daily vault (ADR-0030/0038). What is
new is the **credential**: a personal-mailbox grant enters the estate for the first time, so the design
is shaped by blast-radius bounds — scope-split tokens, no send authority, no delete authority, and no
mail content in git, ever.

Gmail access options, verified 2026-07-05:

- **Gmail REST API (OAuth)** — first-class labels, `q=` search, `batchModify`, and it is what Kestra's
  native Gmail tasks authenticate with. Needs a one-time Google Cloud OAuth-client dance. ⭐ Two traps:
  a consent screen left in **Testing** kills refresh tokens after 7 days (must be **published to
  production**, unverified is fine for personal use — one "unverified app" warning to click through);
  and an unused refresh token dies after 6 months (our cadence never gets close).
- **IMAP + app password** — still available for personal accounts, but Google is actively retiring
  basic-auth, and Kestra's `plugin-email` has **no action tasks** (send + receive-triggers only), so all
  sorting would become raw IMAP protocol scripting. Rejected.
- **Kestra's native `plugin-googleworkspace` mail tasks** — Get / List / Send / MailReceivedTrigger
  ONLY (verified against the plugin source); there is **no modify/label/archive task**, so it cannot be
  the sorting engine. Not used in v1 (the script owns list+modify in one place).
- **gmailctl / native Gmail filters** — declarative-in-git, but a second, weaker rules brain (no
  category conditions, no regex, no age terms) that splits sorting across two systems. Rejected.

## Decision

**One Google Cloud OAuth client (Desktop type), published-to-production unverified, with TWO
scope-split grants** stored in sops (`app/mailmesh/secrets.yaml`, all values base64):

- `gmail.modify` refresh token → **only** the Kestra sort flow (list + label + archive; the scope
  cannot permanently delete).
- `gmail.readonly` refresh token → **only** the obsidianai digest handler.
- **No send path exists anywhere.** ⭐ Google has no "modify-but-not-send" scope: `gmail.modify` is
  the narrowest scope that can re-label/archive, and it technically permits `messages.send` — so the
  sort token's no-send bound is enforced by the git-reviewed flow code (which contains no send call),
  not by the grant; the digest token IS hard-bounded read-only by scope. Revocation is one click
  (Google account → third-party access) + deleting the sops keys.

**Step 1 — `gmail-sort`** (`app/kestra-flows/gmail-sort.yaml`, cycle 1): Schedule `*/15` UTC skipping
the 03/04 hours (kopia + the documented WAN blips — the taskmesh cron pattern). One inline stdlib-python
script task in the ADR-0041 exec sandbox with `networkMode: bridge` (public egress only, no mesh; the
Google creds enter ONLY the sandbox env, the taskmesh privilege split). Each run: refresh the access
token → list `in:inbox -label:mm/sorted newer_than:7d` (paged, ≤200 msgs/run) → classify against a
git-reviewed rules table (explicit sender/domain overrides → receipt detection → List-Id/List-Unsubscribe
→ Gmail's own CATEGORY_* signal as the fallback) → ONE `batchModify` per class: add `mm/<class>` +
`mm/sorted`, remove `INBOX` for noise classes. Guards, in order of authority:

- **Starred/important mail is never archived** (still labeled).
- **Unmatched mail is never archived** — it gets `mm/sorted` and stays in the inbox untouched.
- **Nothing is ever trashed** — v1 has no delete authority by scope AND no trash call by code.
- **`newer_than:7d` bounds the blast radius** — activation cannot eat years of backlog; a deliberate
  backfill is a manual execution with an explicit `query` input override.
- `mode` input: `dry-run` (default — reports what it WOULD do, acts on nothing) → `active` by a
  one-line PR (approval-as-code, the taskmesh soak). Labels are ensured idempotently at run start.

Failure posture: `errors` → matrix-notify (house pattern). **No Gatus heartbeat** — a missed sort just
leaves mail in the inbox (benign), and the 03:30/04:00 WAN blips must not gain another false-alarm
source. Kestra execution logs are the dry-run report surface (mesh-only, Daniel-only, disposable DB);
active mode logs counts only.

**Step 2 — `gmail-digest`** (cycle 3): Kestra stays the scheduler; the portal does the agentic work.
A daily flow (06:30 Europe/Berlin — clear of the kopia-gitlab window and both WAN-blip minutes in both
DST states) drops `recording-jobs/pending/<date>__email.json` into `campaigns/obsidianbuddy` via the
GitLab commits API (existing `scar_kestra → srv_acc_gitlab:443` grant; a dedicated obsidianbuddy
Maintainer project token — the ADR-0038 git-as-queue enqueue, chosen over any inbound portal call). On
the portal: the `daily` profile becomes `scan_recording_jobs: true`, suffix `email` maps to a new
**`email_digest`** handler which

1. fetches the last ~24 h of mail **read-only** into a git-excluded `_email/` staging dir inside the
   clone (the `_infra` mount pattern: outside `vault/`, in `.git/info/exclude` — **mail content never
   enters git history, any repo, or the publish**), then
2. runs the agent (Read/Write/Edit/Glob/Grep, no Bash) to write ONE `vault/Email/<date>.md` executive
   summary — actionable items first, then FYI, then what sorting auto-filed, with Gmail deep-links —
   committed + published like any daily note (vault.manamesh.org/buddy is Daniel-only), and
3. posts the note link to the daily orchestrator room on success.

Serial FIFO, the usage gate, retry/escalation (`failed/` + notify) all ride ADR-0038 unchanged; ≤1 h
scan lag after the drop is accepted. The obsidianai image change rides the pin-bot cycle (ADR-0031).

**Secrets** (`app/mailmesh/secrets.yaml`, the taskmesh secrets-carrier pattern): `mailmesh_google_client_id`,
`mailmesh_google_client_secret`, `mailmesh_sort_refresh_token`, `mailmesh_digest_refresh_token`,
`mailmesh_obsidianbuddy_token` (cycle 3). Kestra surfaces its four as `SECRET_MAILMESH_*`
(kestra-app.env + compose passthrough); obsidianai gets its three as pod env (⭐ BOTH the services.nix
render AND the compose `environment:` passthrough — the ADR-0034 lesson). Minting/rotation:
`docs/runbook-mailmesh.md`.

## Rollout (gated cycles)

- **PR-1 (this): docs only** — ADR + runbook.
- **Cycle 0 (Daniel, ~15 min, browser)**: GCP project → Gmail API on → consent screen External +
  **publish to production** → Desktop OAuth client → run the runbook mint helper twice (modify,
  readonly). Plaintext goes to the session scratchpad — **never the repo; the repo dir is
  Nextcloud-synced** — then straight into sops (new file → encrypt-only, no YubiKey).
- **PR-2 (cycle 1)**: sops file + services.nix/compose wiring + `gmail-sort` (dry-run default) +
  starter rules. Soak days; tune rules by PR.
- **PR-3 (cycle 2)**: flip `mode` default to `active` (one line).
- **PR-4 (cycle 3)**: portal `email_digest` (handler + prompt + suffix map + `daily` scan flag + env
  wiring, image via pin-bot) + `gmail-digest` flow + enqueue token.
- **Deferred, explicitly out of v1**: retention/trash of old promos, unsubscribe assistance,
  actionable-email → taskmesh handoff, multi-account.

## Consequences

- The inbox stays the source of truth and every v1 action is reversible (label/archive only). The
  digest credential's worst full-compromise outcome is mailbox read; the sort credential's is mailbox
  read + re-filing + **send** (`gmail.modify` includes send at the API level — no narrower
  archive-capable Google scope exists; permanent delete stays impossible on both). The send risk
  lives only where that token lives: the network-isolated exec sandbox env, running the reviewed
  inline script.
- A new small always-on external dependency: Google OAuth. Failures are loud (matrix-notify) and the
  documented re-mint is ~5 minutes. If Google ever force-expires unverified-app grants, the flow fails
  visibly, not silently.
- Sorting converges within 15 min of arrival, not instantly — accepted (no public webhook ingress on
  this estate by design, ADR-0041).
- Gmail's own categorisation is reused as the fallback signal rather than re-derived; rules stay a
  small reviewed table in git, and the dry-run soak is the tuning loop.
- The daily digest consumes portal/Claude budget under the existing usage gate; a busy mail day is a
  bigger prompt, not a new cost class.
- Email content exists transiently in: the sandbox task container, Kestra execution logs (dry-run
  lines), and the portal staging dir — all mesh-only, Daniel-only, disposable surfaces. Durable
  artifacts are only the summary note and label metadata.

## Amendment (2026-07-05): the deterministic two-tier engine — Daniel's n8n spec

Cycle 1's heuristic engine (mm/* classes, receipt regex, Gmail-category fallback, keep-unmatched,
never-trash) is **superseded** by Daniel's actual sorting logic, ported from the retired n8n
("this is my entire sorting logic" — fully deterministic, sender-keyed, NO AI in sorting; he
expands the rules himself; live evidence made the category fallback moot anyway — his account has
tabs off, so messages carry no CATEGORY_* labels). One flow, two schedules:

- **Intake + early (\*/5, skipping 03–04 UTC):** every not-yet-tagged inbox mail gets his
  existing `unsorted` tag — the WHOLE inbox is the staging area (Daniel's correction after the
  first live runs; the original newer_than:1d intake bound left his 401-mail inbox untouched).
  The tag itself is the watermark (`in:inbox -label:unsorted`), an initial backlog drains at
  300/tick, and steady-state ticks see only new arrivals. EARLY sender rules act immediately
  (one sender → **TRASH**, linkedin → `linkedin`); early-sorted mail loses `INBOX` + `unsorted` on the
  spot. Already-tagged mail is re-evaluated at the daily sweep (both tables), so a newly added
  early rule catches previously tagged mail next morning at the latest.
- **Daily (06:33 Europe/Berlin):** FIRST the **briefing snapshot** — everything still
  `unsorted newer_than:1d`, which by the tag mechanics is exactly *received-in-24h minus
  early-sorted minus trashed* (early-sorted mail is deliberately NOT briefed — Daniel) →
  `manifest.json` (ids + from/subject), an execution output in Kestra storage, never git. THEN
  the **sweep** over ALL `unsorted` (a poller outage's backlog included): EARLY+DAILY tables,
  everything unmatched → `needs manual sorting` (the standing list of rules worth adding); every
  swept mail loses `unsorted` + `INBOX`. The inbox is a ≤24h staging area.
- **Policy deltas, owner-decided:** TRASH is allowed per explicit sender rule (Gmail purges
  trash after ~30 days; the scope still cannot permanently delete) — the "nothing is ever
  trashed" rail narrows to "nothing is trashed except by a named sender rule". The
  starred/important exception is dropped. Labels are his existing flat names (`unsorted`,
  `linkedin`, `amazon`, `needs manual sorting`); the `mm/` namespace is dropped.
- **Delivery to obsidianai (cycle 3, decided):** the obsidianbuddy job file carries the
  manifest's **message-IDs only** (opaque, content-free — acceptable in the Daniel-only repo);
  the `email_digest` handler re-fetches those ids with its gmail.readonly token and materialises
  the json/md briefing in the git-excluded workspace for the agent. Chosen over sharing Kestra's
  all-or-nothing basic-auth admin credential with the portal (OSS has no scoped tokens), and
  over any content-bearing artifact in git. Kestra's enqueue task ships gated-off until the
  handler exists.

## Amendment (2026-07-05, cycle 3): the briefing is a MORNING-REPORT PIPELINE, email is section #1

Daniel's design call at the cycle-3 discussion: the daily digest is **not an email feature** —
weather, calendar, Todoist, and agentic news research will all feed the same morning report later.
"Making this expandable is THE value win." So cycle 3 builds a **source-agnostic two-phase
pipeline over campaigns/obsidianbuddy** (full contract: `docs/runbook-briefing.md`), and email is
merely its first producer:

- **PRODUCE** — a *source* is anything that commits a text file to
  `briefing/sections/<date>/<source>.md` (outside `vault/` → never published on its own; written
  to read well ALOUD — the same text is spoken). Deterministic sources are one Kestra flow with
  the commits API; agentic sources are one new job suffix + handler in the isolated briefing
  lane. The **email** producer: gmail-sort's daily tier commits the ids-only
  `recording-jobs/pending/<date>__email.json`; the `email_digest` handler refetches those ids
  with the gmail.READONLY token into git-excluded `_email/` staging (deleted after the run), and
  the agent writes an **importance-weighted** summary section (actionable mail in sentences,
  bulk in one grouped line — summaries, never the full mail). Zero new mail → a deterministic
  stub, no agent spend.
- **ASSEMBLE** — `briefing_assemble` is **deterministic code, no agent**: it merges the date's
  sections (known order first, unknown alphabetically — a new producer needs zero assembler
  change) into `vault/Briefing/<date>.md` (obsidianbuddy's own publish CI renders it), then
  BEST-EFFORT speaks it. Required-sections rule: email missing → fail-soft → the hourly scan
  re-enqueues → the standard escalation notifies. v1 enqueue is CHAINED from the email handler
  (same-commit job-file + direct backend enqueue); with a second source it moves to a fixed-time
  Kestra trigger — documented, not rebuilt.
- **DELIVERY (both, Daniel):** the tts portal (ADR-0043) gets a `briefing` target →
  `/tank/media/briefings` (NAS media tree, ~30 d declared, Jellyfin/Nextcloud) with a
  **client-named artifact** (`filename` API added to the portal — date-stamped names, overwrite =
  idempotent re-runs); the same wav is fetched back and posted as an **m.audio voice message into
  the daily room** (new backend `/notify-audio` + bot `send_audio`; `/notify` gains `vault_ids`
  so a headless job can target the daily room), followed by the text ping with the note link.
  TTS + audio are best-effort: the committed note is the deliverable, a synth failure only costs
  the voice message.
- **Security posture:** email is UNTRUSTED, attacker-deliverable content, so the email agent runs
  in a dedicated **headless `briefing` profile** on the same repo (same-repo-twice is the proven
  avernus-dm-vault shape) whose `allowed_tools` carry **no network** (no Bash/WebSearch/safe-curl)
  — a prompt-injection mail has nothing to exfiltrate with. This deliberately does NOT ride the
  interactive `daily` profile and its broader toolset. Assembly is pure code — injected text can
  at worst be read aloud. Raw bodies never enter git; the distilled summary does (Daniel-only
  repo, mesh-only publish — same custody as his own notes).
- **Scan cadence:** the git-as-queue scanner now waits to the **epoch-aligned grid** (interval
  3600 → every full hour) instead of hourly-from-pod-start (Daniel: "every full hour") — the
  06:33 enqueue is picked up at 07:00 sharp; audio lands ~07:05–07:15. The usage gate is upheld
  (Daniel): a throttled morning queues the email job; assemble waits for it.
- **New identity:** GitLab user `mailmesh-bot` (Maintainer on campaigns/obsidianbuddy ONLY, PAT
  scope `api`, expires 2027-07-05) is Kestra's commit credential —
  `sops app/mailmesh/secrets.yaml: mailmesh_obsidianbuddy_token` (the imperative machine-account
  precedent: taskmesh-bot/obsidianai-bot; ⭐ GitLab 19 user creation needs
  `assign_personal_namespace(Organizations::Organization.default_organization)`).

## Amendment (2026-09-16): the email lane's tool limit is enforced

The security posture above rests on the `briefing` profile carrying no network tools. Its
`allowed_tools` restricted nothing: the runner passed them under `bypassPermissions`, where allow
rules decide nothing (measured on claude-code 2.1.270, 2026-09-15), and 30 days of retained
transcripts show the email lane making 275 Bash calls (a pattern scan found no secret leaving).
Since 2026-09-16 the lane is offered exactly Read, Write, Edit, Glob and Grep through `--tools`
(Daniel: *"disallow everything not directly needed - absolutly"*), every run fails if the CLI's
init event names more, and the morning's speech script — the second agent call, which reads the
mail-derived note — is offered no tools at all (ADR-0030's amendment of that date,
[[obsidianai-lane-tools]]). Still open: Write reaches the clone's `.git/` (the goal's
suggestion (a), [[obsidianai-agent-limits]]).

## Amendment (2026-09-25): what the morning snapshot takes

Two changes to the briefing snapshot, both Daniel's:

- **It skips any mail an early rule matches**, even mail tagged before its rule landed, so a
  new early rule keeps its sender out of the very next briefing. The first such rule is the
  estate's own monitoring: Gatus's alerts file into `Manamesh` within ~5 min and are never
  read out; the rest of the estate's mail is briefed, then filed beside them
  ([[mailmesh-alerts-folder]]).
- **It looks back two days, not one.** The `unsorted` tag is the watermark — every morning's
  sweep clears it — so a wider look-back briefs nothing twice; what it catches is mail tagged
  late. The early cron pauses 03–04 UTC, and while Berlin is on summer time the 06:33 run
  falls inside that pause: mail that arrived in the ~1½ h before the run was tagged only
  afterwards and, a day later, was just past a one-day look-back — never read out (measured:
  2 mails in 14 mornings, both lost). The same look-back also carries a failed morning's
  mail into the next briefing ([[mailmesh-briefing-summer-gap]]).

## Amendment (2026-10-25): the email agent runs in the agent's box

The email digest's agent runs in a small VM of its own per morning (ADR-0095;
[[obsidianai-headless-in-boxes]]): the gateway that holds the model's token is its only door, it
holds no secret, and the worker hands it the day's mail as data — fetched read-only as before and
never written to the clone's disk. Its copy of obsidianbuddy is cut to the day's section folder and
the vault's standing instructions (`CLAUDE.md`), none of Daniel's notes (Daniel, 2026-10-25: *"a"*),
so an injected mail finds nothing of his to read either. Of what comes back only `briefing/` is
taken; anything else fails the job. The speech script stays in the worker as a one-turn call that
offers no tool (ADR-0095 §1), started where no vault's settings are read. The amendment of
2026-09-16's open point — Write reaching the clone's `.git/` — closes with it: the copy has none.
