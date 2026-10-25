# 34. obsidianai read-only "infra" profile

Date: 2026-06-21

## Status

Accepted. Amends [ADR-0030](0030-obsidianai-assistant.md) (adds a third vault
profile, the first read-only one). Builds on
[ADR-0025](0025-monorepo-mirror-and-registry-pull-path.md) (the monorepo mirror
it reads) and [ADR-0031](0031-custom-image-pin-bot.md) (the image-pin gate that
shaped the rollout).

## Context

Daniel wants to chat with obsidianai about *how the manamesh estate is
configured* — "how does the backup system work", "where is the kill switch",
"why is GitLab the monolith exception" — reading the config repo and **never
writing to it**. obsidianai already drives Claude Code over git repos
(ADR-0030); the missing piece is a profile that exposes the manamesh monorepo
read-only.

The monorepo carries secrets, but only as **sops ciphertext** — the dangerous
plaintext (`*.tfstate` with setup keys, `.env`, age keys) is gitignored and
never committed. The estate already mirrors to the private GitLab project
`manamesh/manamesh`, so a fresh clone of that mirror is the safe,
already-maintained surface to expose.

> **Amended 2026-08-09 (ADR-0070 §8).** The mirror was msa2 pushing its *deployed*
> checkout every 5 minutes; it is now GitLab-native push-mirroring from the forge,
> carrying *merged* `main`. The profile below reads whatever the mirror holds, so it
> keeps working untouched — but the "reads the deployed SHA, what is actually
> running" claim in the Decision no longer holds: it now reads what is merged, which
> can be ahead of every host between the gate and the next pull. For infra Q&A that
> is arguably the better view; it is recorded here because it changed silently.

## Decision

Add a `read_only` vault profile, `infra`, that reads the existing
`manamesh/manamesh` mirror and never writes.

- **Reuse the existing mirror.** No new mirror, no GitHub read token, and
  pull-mirroring stays rejected (ADR-0025). The bot reads the *deployed* SHA —
  "what is actually running" — which is the most useful view for infra Q&A.
- **Dedicated read-only credential.** A project access token on
  `manamesh/manamesh`, scope `read_repository`, role Reporter
  (`access_level=20`): `obsidianai_infra_read_token`, the read-only sibling of
  `gitlab_mirror_token`. Least privilege — it cannot write anything, anywhere,
  even if the read-only code path regresses. obsidianai selects it per-profile
  via a new `git_token_env` field (the existing write token is scoped to the
  `campaigns` group and can't reach `manamesh/manamesh` anyway).
- **Secret exclusion via sparse-checkout.** The worker clones with a non-cone
  sparse-checkout that never materialises `secrets/`, `*secrets.yaml`, or
  `.sops.yaml`, re-asserted every job and backed by a belt-and-braces scrub.
  Secrets never touch the worktree, not even transiently.

**Read-only is enforced in four independent layers:**

1. *Credential* — `read_repository` + Reporter cannot push.
2. *Code* — `_commit_and_push` no-ops for read_only; the agent subprocess gets
   no git token (`_CLAUDE_ENV_PASSTHROUGH`); origin is the clean tokenless URL,
   so an agent `git push` has no credential.
3. *Tools* — the profile's `allowed_tools` drop Edit/Write and narrow git to
   read-only subcommands.
4. *Content* — sparse-checkout keeps secrets out of the worktree; the agent has
   no decryption keys.

The orchestrator room `#obsidianai-infra` (and its Space) self-provision from
the profile id (ADR-0030's bootstrap); no Matrix or mesh change is needed (the
bot already reaches `gitlab.manamesh.org`). The backend skips FTS indexing for
read_only profiles — the agent explores a code repo with its own
Read/Glob/Grep, the right fit — so `index_path` is set-but-unused.

**Two-PR rollout** to avoid an ordering trap. The image is pin-bot-gated
(ADR-0031) but `vault-profiles.yaml` deploys via NixOS, and an old image's
schema would reject the whole profiles file (taking daily + dnd down with it).
PR1 (#261) shipped the mechanism — the schema fields with `extra="ignore"`, the
git_ops token/sparse plumbing, the read-only guards, tests — image-baked. PR2
adds the profile entry, the token, and these docs, only after the new image is
live.

## Consequences

- A new Daniel-only `#obsidianai-infra` room answers questions about the estate,
  citing `file:line`, sourced from the deployed config (≤ ~5 min behind `main`).
- One more long-lived GitLab credential (`obsidianai_infra_read_token`, expires
  ~2027-06) to track and rotate — recorded in `app/gitlab/README.md` (DB-side
  objects) and `docs/runbook-obsidianai.md` beside `gitlab_mirror_token`.
- The profile reads the deployed lineage, not GitHub `main` tip — intentional
  (it describes the running estate), with up to a 5-minute mirror lag.
- daily/dnd are untouched: the new schema fields default off and all git_ops
  changes are backward-compatible.

## Alternatives considered

- **Bind-mount the on-host checkout `:ro`** — smallest surface, no GitLab
  credential, kernel-enforced read-only; but a special case in obsidianai's
  clone-from-`git_url` model and couples the pod to msa2's filesystem layout.
  Rejected in favour of staying consistent with the bot's existing repo
  mechanism and access-controlling via GitLab.
- **Reuse the `campaigns` write token + cross-group membership** — avoids a
  second credential, but a write-scoped token touching the config repo is a
  weaker "cannot write" story, and group-access-token bot membership across
  groups is finicky on GitLab 19. Rejected for the dedicated least-privilege
  token.
- **clone + `rm`-every-sync instead of sparse-checkout** — simpler, and
  defensible for a ciphertext repo, but allows brief on-disk materialisation of
  secret files between checkout and scrub. Sparse-checkout (never materialise) is
  the cleaner invariant; the scrub is kept as belt-and-braces.
- **Expose the whole repo (no exclusion)** — safe in principle (ciphertext only,
  no decryption keys in the pod) but pointless for the agent and weaker
  defence-in-depth. Rejected; the user chose exclusion.

## Amendment (2026-06-21): the daily vault also reads the config (read-only mount)

After the infra profile shipped, the daily assistant was given read access to the
**same** secret-free config view, so it can **proactively cross-reference** how
the estate is configured while working on notes (e.g. "how is my backup set up?"
cites the real `hosts/kopia/`).

Rather than a second standalone profile, this reuses the existing
`read_only_mounts` mechanism (the dnd `_player` precedent): the `manamesh/manamesh`
mirror is mounted read-only at `_infra/` inside the writable daily vault.
`ReadOnlyMount` gained `git_token_env` / `sparse_exclude` / `latest_branch`, so the
mount uses the **same** least-privilege `obsidianai_infra_read_token` and secret
exclusion as the infra profile — no new credential, no NixOS/compose change.
`ensure_vault` clones/refreshes the mount (clone-if-missing → self-heal; re-assert
sparse; scrub).

The new wrinkle vs. the standalone profile is that the daily vault is **writable
and Quartz-published**, so the mount must never leak into either. The worker adds
`_infra` to the daily clone's `.git/info/exclude`, so the symlink is never staged
by `git add .` — therefore never committed, pushed, or Quartz-published —
independent of obsidianbuddy's tracked `.gitignore`. The backend FTS indexer
clones `index_path` separately, so the config is never indexed. Read-only is thus
enforced the same four ways (read token can't push; never committed/pushed;
secrets sparse-excluded; prompt rule), and the same two-PR rollout (mechanism
image-baked, then the `vault-profiles.yaml` mount entry) avoids the schema/image
ordering trap.

## Amendment (2026-06-21): the infra room becomes a writable notes vault

The `#obsidianai-infra` room was reworked from a read-only config profile into a
WRITABLE "infra notes" vault — the mirror of the daily setup. The `infra` profile
now points at `campaigns/manamesh-vault` (writable, the default campaigns write
token like daily/dnd) and mounts the manamesh config READ-ONLY at `_config/` (the
same read token + sparse-exclusion + `.git/info/exclude` as the daily mount; it
also sits outside `vault/`, which is what Quartz builds, so it cannot be
published). Daniel brainstorms and captures architecture notes there; they
commit, push, and publish to `vault.manamesh.org/infra`. The config stays
strictly read-only — proposed changes are captured as notes and applied via
GitOps, never written from the bot.

The read-only-config surface is now uniform: BOTH rooms read the config through a
read-only mount (`infra`'s `_config/`, `daily`'s `_infra/`) and neither can write
it. The only new GitLab object is `campaigns/manamesh-vault` — a publish-only
vault repo seeded like obsidianbuddy (Quartz config + the
`ci/recording-pipeline.yml` publish stub, `SLUG=infra SITE=vault`). Writing to the
campaigns group (rather than a dedicated namespace + token) was the deliberate
simplification — it reuses the existing write token and the indexer's existing
access, so no new secret, `services.nix`, `compose.yaml`, or indexer change was
needed.

Once no live profile was read-only, the standalone read-only-*profile* mechanism
from the original design (the `VaultProfile.read_only` flag + its validator, the
profile-level `git_token_env`/`sparse_exclude`, the `build_indexers` skip, and the
ask_claude read-only guards) was **removed as dead code** — both rooms get their
read-only config view from a `read_only_mounts` entry, not a read-only profile.
The mount-level machinery (`ReadOnlyMount`'s `git_token_env`/`sparse_exclude`/
`latest_branch`, `ensure_vault`'s sparse-checkout, `add_local_exclude`) is what
remains and is exercised by daily + infra.

## Amendment (2026-09-16): layer 3 was not in force

Layer 3 (*Tools*) relied on `allowed_tools`, which the runner passed as `--allowedTools` under
`bypassPermissions` — a mode in which allow rules decide nothing (measured on claude-code
2.1.270, 2026-09-15). The read-only profile that layer served is gone (the amendment above), and
the config mounts stay read-only through what that amendment rests on: the read token, the
exclude that keeps a mount out of the writable vault's commits, and the sparse checkout. The
rooms that read the config are offered their tools through `--tools` since 2026-09-16
(ADR-0030's amendment of that date, [[obsidianai-lane-tools]]).

## Amendment (2026-10-25): the config mount in the agent's box

Once the daily and infra rooms run in the agent's box ([ADR-0095](0095-obsidianai-agent-box.md)),
the config mirror reaches the agent as a copy cut for each run: the mirror's tracked files as the same
sparse-checkout rules keep them, judged by git's own matcher, so neither a secrets file — not even one
left on the disk — nor the mirror's `.git`, whose history holds every earlier ciphertext, goes in. The
box mounts it read-only at `_infra/` and `_config/` as before, through a share msa2 will not let the
box write; the mirror itself stays in the assistant's data folder, which the box's uid cannot read
(Daniel, 2026-10-25: *"D1 a as recommended"*; [[obsidianai-box-readonly-mounts]]). The mount stays
read-only through what the 2026-09-16 amendment named, and in the box through the filesystem as well.
