# obsidianai seed — restoring the obsidianbuddy vault

P1 of ADR-0030: bring the daily vault online at `vault.manamesh.org/buddy/`,
**before** the bot exists, so the publish half is proven independently. The
content is restored from the backup but the *publishing* is the estate's
(Quartz → `/var/lib/sites`), so this is a re-platform, not a raw restore.

## What's here
- `restructure.sh` — history-preserving move of the backed-up vault into the
  `vault/` layout the publish job expects, + the original Quartz theme lifted to
  the repo root, + URL retargeting, + the publish stub. Runs read-only against
  the backup (clones it).
- `obsidianbuddy.gitlab-ci.yml` — the publish stub `restructure.sh` installs as
  the new repo's `.gitlab-ci.yml` (`include`s `ci/recording-pipeline.yml`,
  `SITE=vault SLUG=buddy`).

## Operator steps (GitOps boundary — needs mesh + GitLab admin)
1. **Create the project** `campaigns/obsidianbuddy` in the estate GitLab
   (Private; same group as the campaign repos so the cross-project `include`,
   the `pipeline` runner lane, and the `/var/lib/sites` rw mount all apply —
   `runbook-phase8-campaigns.md` §P2.2).
2. **Restructure + push:**
   ```sh
   app/obsidianai/seed/restructure.sh          # clones the backup, restructures, prints WORKDIR
   cd <WORKDIR>
   git remote add origin https://gitlab.manamesh.org/campaigns/obsidianbuddy.git
   git push origin --all && git push origin --tags && git lfs push --all origin
   ```
3. **Grant access:** add the `obsidianai` bot user **Maintainer** on the project
   (the worker pushes notes here in P4); confirm the `campaigns` group is on the
   monorepo's CI job-token allowlist and the bot is **Reporter** on
   `manamesh/manamesh` (already true for the campaigns bot — the `include`
   resolves through it).
4. **Verify the gate:** the push to `main` triggers a `publish` pipeline (only
   that job runs); when green, `https://vault.manamesh.org/buddy/` serves the
   restored vault from a mesh peer in `acc_vault`. `/avernus-dm/` + `/avernus/`
   unchanged.
5. **Merge the manamesh P1 PR** (the `sites/landing/profiles-vault.yaml` "buddy"
   card) so the private landing links the now-live `/buddy/`.

## Notes
- **History + LFS preserved** — the 26 image/PDF LFS objects come across via
  `git lfs push --all`. For a clean single-commit seed instead, `git checkout
  --orphan` before step 2 (loses the bot's audit trail).
- **Theme** — the original `quartz.config.ts`/`quartz.layout.ts` are stock
  Quartz v4 (v4.5.2-compatible); the publish job overlays them, preserving the
  "Obsidian Buddy" look. If a future Quartz bump breaks them, delete both from
  the repo root and the job falls back to stock + the `CAMPAIGN` title.
- This is re-runnable for disaster recovery: re-seed from the backup, force-push.
