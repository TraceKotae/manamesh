# 32. GitLab CE → EE migration (same version, EE-Free)

- Status: Accepted
- Date: 2026-06-13
- Deciders: Daniel
- Extends: ADR-0017 (the GitLab pod), ADR-0011 (backup-first), ADR-0018/0020 (the deploy loop)

## Context

The GitLab omnibus pod (ADR-0017) ran `gitlab/gitlab-ce:19.0.1-ce.0`. We want **Enterprise
Edition** — surfaced during Robin's onboarding (`implementation-checklist.md`). EE is a drop-in
superset of CE; **EE with no licence runs as GitLab Free** (the EE binary, free features), and
the EE binary is the *only* one that can ever accept a trial/paid licence. So the migration buys
no feature today — it is the prerequisite for any future tier, and standardises the edition.

GitLab's supported path: convert at the **same version** (`19.0.1-ce.0` → `19.0.1-ee.0`), back up
the DB + secrets first, stop the CE container, start EE reusing the same name/volumes; EE runs its
added migrations on first `reconfigure`. **One-way:** never revert EE→CE once migrated (EE-only
schema; GitLab-support territory).

## Decision

**The change is one line** — the compose image (`app/gitlab/compose.yaml`) `gitlab-ce:19.0.1-ce.0`
→ `gitlab-ee:19.0.1-ee.0@sha256:6a7fd7…` (digest re-pinned, ADR-0010). Everything else is preserved
by the bind-mounts (DB + repos + `gitlab-secrets.json` on NVMe; registry blobs on `tank/gitlab`).
No Renovate edit — the docker-compose manager auto-tracks the renamed image. The declarative-users
unit (`gitlab-users.nix`, plain model calls) and the gitlab-runner (`gitlab/gitlab-runner`, edition-
independent) are untouched.

**Cutover = controlled, deploy-loop-PAUSED, backup-first** (not the bare GitOps loop), because the
one unrecoverable failure mode is a **mistimed auto-rollback putting CE back over an EE-migrated DB**:
EE's first `reconfigure` runs EE-only migrations, and if that outran the `gitlab-users` 1200s health-
wait the unit fails → `switch` non-zero → the loop's activation-rollback (`deploy-pull.nix`) would
restore the CE generation onto the now-EE DB. Procedure:

1. **Pre-pull** the EE image on msa2 (the cutover `up` is then instant — no 300s pod-unit timeout).
2. **Pause** msa2's `manamesh-deploy-pull.timer` (disarms the loop's auto-rollback for the window).
3. **Land** the swap on `deploy` via the normal PR + gate (#179).
4. **Backup** (mandatory; Kopia/ADR-0011 is still Phase-9 unbuilt, so manual): `gitlab-ctl stop` →
   `compose down` → cold `tar` of `/var/lib/gitlab` (DB + `gitlab-secrets.json` + repos) **and**
   `zfs snapshot tank/gitlab@pre-ee-<date>` (blobs) — the matched pair in one stopped window.
5. **Cut over by hand** — `nixos-rebuild switch` to the gated `deploy` sha, run **detached via
   `systemd-run`** (the loop's own pattern) so an SSH drop can't kill it mid-activation, and **guarded**
   (only switch if the checkout actually contains the EE image). A `gitlab-users` timeout here is
   non-fatal (hand-run ⇒ no loop rollback; the EE container keeps migrating).
6. **Verify** EE 1:1 *before* re-arming the loop, then **un-pause** (`applied` already == sha ⇒ no-op).

**EE-Free, no licence** — the driver is the edition itself, not a paid feature. A licence, if ever
added, is a DB-side object (sops + admin API; a `gitlab-users.nix`-style assert candidate).

## Outcome (2026-06-13)

Migrated live in one window (#179, deploy `b4a0692`). EE `19.0.1-ee` healthy; **all data 1:1** — 6
projects, 7 users, 2 groups, 2 runners, the glab OAuth app, 6 registry repos, the `manamesh/manamesh`
mirror; a **CI group variable decrypted** (`CAMPAIGNS_BOT_TOKEN`) confirming `gitlab-secrets.json`
carried over; `gitlab-users` converges on EE; the registry-token pull and the monorepo-mirror push
both work. The 630 MB DB migrated in ~1 min. Backups retained (`/var/lib/gitlab-pre-ee-2026-06-13.tar.gz`
on msa2 + `tank/gitlab@pre-ee-2026-06-13`) until EE has a confidence run, then removable.

**Field lessons (for the next stateful one-way switch):**

- **A hand-run `nixos-rebuild switch` runs `switch-to-configuration`, which REVIVES a manually
  `stop`ped-but-`wantedBy` unit** — here it restarted `manamesh-deploy-pull.timer` mid-cutover, so the
  loop re-engaged on its own and even wrote `applied`. It was safe ONLY because EE booted healthy in
  ~1 min, so the loop's captured `old_gen` was already the EE generation (a rollback could only go
  EE→EE). To truly pin a paused loop across a manual switch, **`systemctl mask` the timer, not `stop`**.
- **A hand-run `git fetch` on a deploy host needs the loop's `GIT_SSH_COMMAND`**
  (`-i /run/secrets/github_deploy_key -o IdentitiesOnly=yes`); without it GitHub auth fails. The
  cutover **guard** (switch only if the checkout contains the EE image) caught the resulting stale
  checkout and aborted — keep that guard.
- EE first-boot migrations on a small DB are minutes, well inside the 1200s wait — but **budget for it
  possibly exceeding 1200s**; a `gitlab-users` timeout is recoverable (re-run once `healthy`).

## Alternatives considered

- **Pure GitOps (merge, let the loop down-CE/up-EE)** — rejected for a one-way migration: a slow EE
  first-boot could trip the loop's auto-rollback into the CE-over-EE-DB trap. The paused, hand-driven
  window removes that class entirely.
- **`gitlab-backup create` instead of the cold `tar`** — viable, but it excludes `gitlab.rb` +
  `gitlab-secrets.json` and duplicates blobs into a tarball; the stop→cold-copy + ZFS snapshot matches
  ADR-0011 and restores by a plain extract.
- **Bump version *and* edition together** — rejected: GitLab says convert at the same version; never
  mix a version jump with the edition change.
