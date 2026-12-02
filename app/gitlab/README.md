---
consumes: [kestra, ntfy]
---

# app/gitlab — GitLab EE (omnibus, unlicensed = GitLab Free) pod

Git-repo engine — the monorepo mirror, the pipeline lane, the Pi repos — plus a container
registry that stays live but UNUSED since 2026-09-03: the in-house image-build role of
ADR-0017 and the deploy-time pull path of ADR-0025 are retired ([[registry-machinery-retire]]). A pure GitOps *consumer* — never in the deploy path. The pod itself is in
`compose.yaml` (the **monolith exception** to ADR-0012 — omnibus's bundled nginx terminates the
wildcard, no separate nginx/db container); the host wiring is in `hosts/msa2/services.nix`. Migrated CE→EE at 19.0.1 on 2026-06-13 (ADR-0032) — a one-line image swap, everything else preserved by the bind-mounts; EE-Free (no licence) until one is ever applied.

- Reachable mesh-only: `https://gitlab.manamesh.org` + `https://registry.manamesh.org` (one
  sidecar peer, two server blocks on `:443` by SNI), browser-trusted via the in-house LE wildcard.
- Access (ADR-0013): **`acc_gitlab` → `:443`** = regular use (web/git/registry, declarative
  membership); **`admin` → `hosts:22`** = box admin (`gitlab-ctl` / `gitlab-rails console`).
- **Accounts + access + instance hygiene are DECLARATIVE** (`hosts/msa2/gitlab-users.nix`, Phase 8):
  user existence + per-user project/group memberships + the instance asserts below (signups off,
  private default visibility, no personal projects, Auto DevOps off) + instance-wide OAuth apps
  (e.g. the glab CLI public client) converge on every switch via
  `gitlab-rails runner` (zero credentials — no admin PAT). `root` is adopted in place; humans stay
  non-admin (the role split). Passwords never managed (the invite is `send_reset_password_instructions`);
  `enabled = false` ⇒ `state: blocked`; no auto-delete.
  **One group is declared there too**, since 2026-10-13: `silverbullet-twins`, where the SilverBullet
  twin of every vault lives (ADR-0092). The unit makes it when it is missing — plain model calls, like
  everything in that driver — and asserts it private and closed to sharing with other groups, with
  Daniel its one member. It is no row of the table of hand-made objects below; every other group and
  every project still is.
- **A restart of the pod by day** is `systemctl restart manamesh-pod-gitlab` on msa2 — the stop and
  start the nightly backup makes, with 120 s for GitLab to stop. Measured 2026-10-13: stopped in 35 s
  with Postgres's own `database system is shut down`, answering again 1 min 54 s after the stop began;
  one probe of the `gitlab` row fails. Two units fail if their tick falls into the gap, and each stays
  failed until its next tick, which its host's row says at its next push: nixci's `nixci-self-update`
  (it pulls its repo from here every quarter of an hour) and msa2's `recording-lane-reporter`
  ([[unit-script-set-e-lint]]). Starting each once more clears it. The pod's NetBird client draws a new
  relay at every start ([[mesh-home-relay-far-away]]).
- **Its logs stay in its own files, out of msa2's journal** (since 2026-11-15, [[gitlab-journal-flood]]).
  The image tailed every log file to its output, which docker hands to the journal — 83 % of the
  journal's lines; `GITLAB_SKIP_TAIL_LOGS` in `compose.yaml` turns the tail off. Read GitLab's logs in
  `/var/lib/gitlab/logs/` on msa2, or live with `docker exec gitlab gitlab-ctl tail <service>`; the
  journal keeps the container's start-up and reconfigure output (`journalctl CONTAINER_NAME=gitlab`).
  Until then its job log quoted commit messages into the journal: `ProcessCommitWorker` logged every
  commit that references something (`!N`, `#N`), message included — 14 of 14, measured 2026-11-01. Any
  container's output can still quote, so anything that searches the journal's text names who is
  speaking ([[force-kill-check-reads-quotes]], ADR-0033).
- **Its tuning holds only where GitLab reads it** — `compose.yaml`'s omnibus block, checked line by
  line on 2026-12-02 ([[investigate-msa2-gitlab-tuning]]). GitLab passes over a setting it does not
  know in silence, so a line is read back where GitLab rendered it, never trusted from
  `compose.yaml`: Sidekiq's threads in `/opt/gitlab/sv/sidekiq/run` (`-c`) and its process title
  (`of N busy`); Puma's workers and threads in `/var/opt/gitlab/gitlab-rails/etc/puma.rb`; the
  worker's memory ceiling in `/opt/gitlab/etc/gitlab-rails/env/PUMA_WORKER_MAX_MEMORY`; `MALLOC_CONF`
  in that folder and in `/opt/gitlab/etc/gitaly/env/`, and live in Gitaly's and `sidekiq-cluster`'s
  `/proc/<pid>/environ`, read from the host. Puma's and Sidekiq's own read empty — not even
  `RAILS_ENV` — because Ruby writes their process titles over that memory, so empty there is unread,
  never unset (2026-12-02); nginx's workers in `/var/opt/gitlab/nginx/conf/nginx.conf`;
  Postgres's buffers by `SHOW shared_buffers`. A GitLab hop can rename a setting, and the names a
  release reads are in its cookbooks, `/opt/gitlab/embedded/cookbooks/`: most in the `attributes/`
  files, nginx's only where its libraries and templates read them. A worker the
  memory watchdog recycles leaves one `rss memory limit exceeded` line, with its RSS and the
  ceiling, in `gitlab-rails/application_json.log` under `/var/lib/gitlab/logs` on msa2.
- **It sends GitLab Inc. nothing** ([[gitlab-sends-no-usage-data]]). A Free GitLab reports by
  default, and until then this one did: Service Ping, a weekly report to `version.gitlab.com`, every
  Saturday at about 22:55Z; the version check, a daily call there asking for the newest release; and
  an event to `events.gitlab.net` for every push, pipeline and build, 645 on 2026-12-01.
  `compose.yaml`'s `usage_ping_enabled = false` stops the report and locks its toggle. The rest are
  settings in GitLab's database with no `gitlab.rb` line in 19.6, which `hosts/msa2/gitlab-users.nix`
  asserts: `version_check_enabled`, `gitlab_product_usage_data_enabled`, and
  `usage_ping_generation_enabled`, the report's weekly build, which runs even when nothing sends it.
  GitLab's docs give a `gitlab.rb` line for that build, `gitlab_rails['usage_ping_generation_enabled']`,
  which 19.6 does not read. A licence, Duo, or `GITLAB_PRODUCT_USAGE_DATA_ENABLED` in the rails
  environment would open what these settings do not close; none is here. Read it back in GitLab's
  own records under `/var/lib/gitlab/logs/gitlab-rails/`: `product_usage_data.log` gets a
  `sending event` line just before each event goes out, and `application_json.log` a
  `Version check` line for each call; the `raw_usage_data` table gets a row for each report built,
  with `sent_at` once sent. The forge sends nothing either, by the same settings (forgebee's README).

## CI runner + instance settings (Phase 5.2b)

- The **CI runner** is its own pod — `app/gitlab-runner/` (ADR-0017/0020). Until 2026-09-03 it was
  the only consumer that pushed to the registry (rootless `moby/buildkit`); that build role retired
  with the last in-house image ([[registry-machinery-retire]] — the tool images are nix builds), and
  the registry stays live, unused (Daniel, 2026-09-01). **What proves this instance's function now**,
  all read-side and free: the `gitlab` page-load probe, `gitlab-registry` (the vhost speaks v2),
  msa2's `gitlab-runner-verify` unit (all three lanes registered and reachable, every 15 min), and
  the pipeline lane's real work (the recording dead-men, the publish jobs). The on-demand
  build-and-push canary that once summoned a real push retired the same day; its row and flow went
  together (a heartbeat whose pusher is deleted is a guaranteed page).
- **Auto DevOps is disabled instance-wide** (`auto_devops_enabled = false`). manamesh runs **only
  explicit `.gitlab-ci.yml` pipelines** — left on, GitLab injects an Auto DevOps `build` (dind!) +
  scanning jobs into every project. This is a GitLab **application setting** living in its **DB**
  (no omnibus/gitlab.rb knob), but `hosts/msa2/gitlab-users.nix` now **asserts it declaratively**
  on every switch (alongside signups-off, private default visibility, and `default_projects_limit=0`),
  so a from-scratch rebuild re-applies it automatically — no headless `PUT /api/v4/application/settings`
  step. (The DB-side groups/projects/tokens in `docs/runbook-phase8-campaigns.md` are still manual.)

## Monorepo mirror + registry pull (Phase 7, ADR-0025) — DB-side objects

The custom-image pipeline builds from a **one-way mirror** of the monorepo into the private
project **`manamesh/manamesh`**. Since ADR-0070 §8 the mirror is **GitLab-native
push-mirroring from the forge** (`architecture/manamesh`, protected branches only) — msa2's
5-minute push unit is gone. The forge is the source of truth; never push to the mirror
directly (it diverges silently — the mirror force-updates protected refs, so a direct push
is simply overwritten, and `hosts/msa2/gitlab-mirror-watch.nix` reds a systemd unit until it
is). Two consequences of the swap: the mirror carries **merged** `main` rather than the
deployed checkout, and mirror health now lives in the forge's API instead of in a local
unit's exit code — which is what the watcher exists to translate back into a page.

Like the runner registration and `auto_devops_enabled=false` above, these are **DB-side**
objects — captured by the backup, not by git. On a from-scratch rebuild, re-provision
headlessly with a short-lived admin PAT (mint via `gitlab-rails runner`, e.g.
`user.personal_access_tokens.create!(scopes: ['api'], name: …, expires_at: 1.day.from_now)`,
then **revoke after use** — no admin credential persists):

> **You will also need that PAT for routine token work here, not just for a rebuild**
> (2026-08-09). The `Daniel` account is only **Reporter (20)** on `manamesh/manamesh`;
> `root` (50) owns it. So `POST /projects/3/access_tokens` as Daniel fails with *"User
> does not have permission to create project access token"* — minting anything in the
> table below goes through the admin path above, or through the UI as `root`. This is not
> a misconfiguration to fix on sight: the project was created by admin during Phase 7 and
> nothing has needed Daniel to own it. Worth knowing before you plan a change around
> "I'll just mint a token".

| Object | API | Notes |
|---|---|---|
| Group `manamesh` + private project `manamesh/manamesh` | `POST /groups`, `POST /projects` | default branch `main` (created by the first mirror push) |
| Project access token `monorepo-mirror` | `POST /projects/:id/access_tokens` | `write_repository`, access_level 40 (protected `main`); **expires 2027-06-01** — re-mint + re-sops before then; authenticates as the project bot user, not an admin. Since ADR-0070 §8 it has **two** consumers: the forge holds it inside remote-mirror id 3 (`architecture/manamesh` → here) and msa2's `gitlab-mirror-watch` uses it to `ls-remote` this project. Do not rotate it without updating BOTH — the mirror's copy lives in GitLab's own encrypted config on forgepi, not in sops, so a sops-only rotation leaves the mirror pushing with a dead token and the watcher is what will tell you |
| Deploy token `msa2-registry-pull` | `POST /projects/:id/deploy_tokens` | `read_registry` only; registry-only identity (no GitLab login); no expiry. **Consumer retired 2026-09-03** ([[registry-machinery-retire]]: zero `DOCKER_CONFIG` opt-ins since craig's migration); **revoked 2026-09-03 22:28Z** (deploy token id 1, by a short-lived root PAT); **proven unread 2026-09-04** — a converge and a full press ran green with it gone (the receipt: [[registry-machinery-retire]]'s Log), then the `docker-registry-config.json` template and both sops secret declarations were deleted the same day, the two dead keys in `app/gitlab/secrets.yaml` at the task's close (the row stays as the mint-history record) |
| Project access token `obsidianai-infra-ro` | `POST /projects/:id/access_tokens` | `read_repository`, access_level 20 (Reporter); obsidianai's READ-ONLY `infra` profile (ADR-0034) — read sibling of the mirror token; **expires ~2027-06**; value sops'd in `app/obsidianai/secrets.yaml` (`obsidianai_infra_read_token`), not here |
| Project access token `hub-cistats` | `POST /projects/:id/access_tokens` | `read_api`, access_level 20 (Reporter); the hub dashboard's pipeline view (`hosts/msa2/ci-stats.nix`) — the image-build half of every two-phase update, which was otherwise invisible until the train's pin watchdog paged 30 min later. **Expires 2027-08-01**; value sops'd in `secrets/hosts/msa2-cistats.yaml` (`cistats_gitlab_token`), not here. Read-only telemetry over a mirror of already-deployed code |
| Deploy token `forgepi-self-update` on `manamesh/forgepi` | `POST /projects/:id/deploy_tokens` | `read_repository` only; **no expiry** (the `msa2-registry-pull` precedent); authenticates the forge Pi's q15min self-update pull (ADR-0070 §4 — msa2 gates the forge Pi's config). Value sops'd in the **forgepi repo's** `secrets/forgepi.yaml` (`self-update-token-user`/`-token`), not here. Pull-only by construction: a compromised forgepi cannot alter any config. **Revoked 2026-11-11** with the box's retirement ([[forgepi-retired]]): so was `msa2-nixcache-pull` (id 5), the cache's read of the same project, which this table never listed; `pibuilder-pull` (id 6), buildpi's, once buildpi ran a system without the target. The project's two poke hooks (ids 4 and 5) were deleted the same day, and the project was **archived** at 22:22Z as `root` (`Projects::ArchiveService` in `gitlab-rails runner` — Daniel is Maintainer there, and archiving is an owner's act): it still answers `ls-remote` and the files API. The project access token `update-press` (id 45) stays until the press is rebuilt, because the press reads the forge's GitLab version out of this repo |
| Group `architecture` (id 67) + project `architecture/estate-lib` (id 28), both **public** | `POST /groups`, `POST /projects` | Created 2026-10-28 ([[press-runs-itself]] #35, ADR-0096's amendment): a **read-only copy** of the forge's `architecture/estate-lib`, the code the repos share, for the box repos hosted here — nixci and forgebee build and gate from it. The forge's remote-mirror id 4 writes it (protected branches only); merge requests, issues, CI, wiki and the rest are off, `main` is protected (Maintainers, no force push). Public, as on the forge (Daniel: *"public is ok"*): read with no credential by the gates, nixci, the press, msa2's cache builder and buildpi — and by anyone who reaches this GitLab. Never change it here: change the forge's repo |
| Project access token `forge-push-mirror` on `architecture/estate-lib` (id 56) | `POST /projects/:id/access_tokens` | `write_repository`, access_level 40; **expires 2027-10-27** — re-mint and replace the forge's remote-mirror id 4 before then. **One consumer:** the forge holds it inside that mirror (GitLab's own encrypted config on the forge's box, forgebee); it is in no sops file and nothing on msa2 reads with it — `gitlab-mirror-watch` reads both public sides with no credential, and is what says a dead token: the copy stays behind, the unit fails, `hosts_msa2` reds |
| `only_allow_merge_if_pipeline_succeeds` on project `edgewalk/edgewalk` (id 18) | `PUT /projects/:id` | Set 2026-10-30 ([[edgewalk-task-board]], ADR-0096's amendment of that day): a merge request with a red pipeline cannot merge, so a stale or invalid task board cannot reach `develop` that way; a direct push still lands, and its pipeline reds. Fired once with a stale board: `detailed_merge_status` read `ci_must_pass`, and the merge call answered 405. Read it back with `GET /projects/18`. |
| Project `manamesh/nixci` (id 23) | `POST /projects` + `PUT /projects/:id` | ADR-0070 §4 as revised 2026-08-08 (forge-nixci-repo): the CI box's standalone repo, hosted **and** gated by msa2 — the one deliberate exception to nixci-gates-all (self-gating circularity). Private; `merge_method: ff`, `squash_option: default_on`, `only_allow_merge_if_pipeline_succeeds` (the forge-prove-throwaway recipe). Created 2026-08-08 by the short-lived-PAT one-shot above |
| Project `manamesh/forgebee` (id 30) | `Projects::CreateService` in `gitlab-rails runner` on msa2 | ADR-0070 §4: the Beelink that takes the forge over from forgepi ([[forge-beelink]]), so its box config can never live on the forge — hosted here beside forgepi's and nixci's, gated on nixci's runner (`tags: [nix]`, forgepi's shape). Private; `merge_method: merge`, `squash_option: default_on`, `only_allow_merge_if_pipeline_succeeds`, the source branch removed — forgepi's settings, read back. **`merge_method: ff` since 2026-11-18 20:25 UTC** (`PUT /projects/30` with Daniel's own login, read back): the press merges its own commit as it is, and a merge commit is another commit than msa2 built from (Daniel, 2026-11-14; ADR-0102's amendment of 2026-11-18) — a landing by hand there needs its branch on `main`'s tip. Created 2026-11-09 by the runner as root, no admin PAT ([[beelinks-on-mesh]]). Daniel's account is no member of the `manamesh` group, so it could not make it; his Maintainer membership was granted by the same kind of one-shot at his word (*"a"*) and is declared in `hosts/msa2/gitlab-users.nix`, which adopts it |
| Project `architecture/press-drill` (id 31), private, in the public group `architecture` | `POST /projects` and a push of the forge project's `main`, with Daniel's own login from NixMain (2026-11-18) | The press's drill project on THIS GitLab — the twin of the forge's `architecture/press-drill`, same files, and no copy of it: nothing mirrors it and nothing deploys from it ([[pi-consolidation]] #42, ADR-0102's amendment of that day; `hosts/msa2/press/README.md`, «Firing its sad paths», *part 2's merge*). `merge_method: ff`, `squash_option: default_on`, `only_allow_merge_if_pipeline_succeeds`, the source branch removed; `main` protected for Maintainers by the instance's default; its gate (`tags: [nix]`) runs on the instance runner `nixci-runner`, read at its first pipeline. It is in `architecture` and not in `manamesh`, where nixci's and forgebee's repos are, because Daniel's account is no member of that group and cannot create there. A drill mints a project access token there and revokes it afterwards; none stands between drills |
| Deploy token `nixci-self-update` on `manamesh/nixci` | `POST /projects/:id/deploy_tokens` | `read_repository` only, **no expiry**; authenticates nixci's q15min self-update pull — the forgepi-self-update twin. Value sops'd in the **nixci repo's** `secrets/gitlab.yaml` (`self-update-token-user`/`-token`), not here |
| Deploy token `forgebee-self-update` (id 7) on `manamesh/forgebee` | `POST /projects/:id/deploy_tokens` (a JSON body: glab's `-f 'scopes[]=…'` reached the API as no scopes, HTTP 400) | `read_repository` only, **no expiry**; authenticates forgebee's self-update pull, woken by the `forgebee-deploy` poke ([[forgebee-updates-itself]], 2026-11-10) — the nixci-self-update twin, proven by a read of main before it was sealed. Value sops'd in the **forgebee repo's** `secrets/gitlab.yaml` (`self-update-token-user`/`-token`), not here |
| Deploy token `msa2-nixcache-pull` on `manamesh/nixci` | `POST /projects/:id/deploy_tokens` | `read_repository` only, **no expiry**; minted for msa2's nixcache prebuild target (ADR-0060), which nixci left on 2026-11-15 — since then the press's part 1 reads nixci's repo with it (`hosts/msa2/press.nix`, ADR-0102). Value sops'd in `secrets/hosts/msa2-nixcache-nixci.yaml` |
| Pipeline trigger token `pair-lane session opener` on `manamesh/forgepi` | `POST /projects/:id/triggers` | ADR-0071: was train-start's SECOND igniter — started that repo's `renovate` job (the forge pair's lane, forgepi + nixci) and can do nothing else. Created 2026-08-11 (Daniel via glab). **Orphaned 2026-08-18**: the pair lane was retired with the train (Daniel's call; ADR-0073 — the one-press job resolves one nixpkgs rev across every repo). **Deleted 2026-08-22** ([[update-one-press]] remnant sweep; the row stays as the mint-history record) |
| Pipeline trigger token `gitlab-canary` on `manamesh/manamesh` | `POST /projects/:id/triggers` | [[gitlab-pod-lane]]: summoned `ci/gitlab-canary.yml`'s one job (the instance's FUNCTION probe — trigger → rootless BuildKit build → registry push) and could do nothing else, fired on demand by `app/kestra-flows/gitlab-canary.yaml`. **Consumer retired 2026-09-03** with the build role ([[registry-machinery-retire]]): job, flow and `app/kestra/secrets-canary.yaml` deleted; **trigger id 2 deleted 2026-09-03 22:28Z** (the row stays as the mint-history record) |
| Project access token `canary-probe` on `manamesh/manamesh` | `POST /projects/:id/access_tokens` | [[gitlab-pod-lane]]: `read_api`, access_level 20 (Reporter) — polled the canary job's status and nothing else, split from the trigger token on purpose. **Consumer retired 2026-09-03** with the canary ([[registry-machinery-retire]]); **token id 44 revoked 2026-09-03 22:28Z** (the row stays as the mint-history record) |
| Group access token `hub-recstats` (id 42) on group `campaigns` | `POST /groups/:id/access_tokens` | `read_api`, access_level 20 (Reporter); the recording-story wall strip ([[recording-story-wall]]) — pipelines/commits/trees across all three campaign repos with one credential, and since [[recording-finished-work]] the two campaigns' content repos' pipelines and a failed pipeline's jobs, for how a session ended. **Expires 2999-12-31** (instance requires the field but allows any date; `require_personal_access_token_expiry: false`, no max lifetime). Created 2026-08-11 via a 24 h admin PAT; push verified blocked (403) at mint. Value sops'd in `secrets/hosts/msa2-recstats.yaml` (`recstats_campaigns_token`), not here |
| Project webhook `manamesh-deploy` (id 1) on forge `architecture/manamesh` | `POST /projects/1/hooks` | ADR-0008 amendment ([[deploy-event-poke]], created 2026-08-09; recorded here 2026-08-12 when the webhook convention joined this table): `push_events` filtered to branch `deploy` → `https://ntfy.manamesh.org/manamesh-deploy`, SSL verify on, **no secret token** — the poke carries zero capability, so the URL holds nothing to protect. **Declared since 2026-10-12** in the forge box's repo — forgepi's then, forgebee's since 2026-11-09 (`modules/forge-users.nix`, its `pokes` list — adopted in place by its address), and it sends the fixed body `{"poke":"push"}`, nothing of the push ([[forge-poke-hooks-declared]], [[poke-hooks-publish-payload]]). **A webhook to a poke topic is declared, never made by hand:** one made in the UI on either GitLab sends the whole event, which ntfy's front door answers 413 since 2026-10-12, and GitLab backs the hook off (`app/ntfy/README.md`, "The door rule"; [[poke-topics-fixed-body-row]]) |
| Project webhook `manamesh-ci-poke` (id 2) on forge `architecture/manamesh` | `POST /projects/1/hooks` | [[hub-ci-poke]] (2026-08-12): `pipeline_events` + `job_events` → `https://ntfy.manamesh.org/manamesh-ci-poke`, SSL verify on, no secret token (zero-capability poke). **Declared since 2026-10-12** with the row above, sending `{"poke":"ci"}`; the same list declares the forge's Pi hooks, which no table had: since 2026-10-23 `manamesh-builders` on every Pi repo there — `architecture/buildpi` and `architecture/probepi` (ids 6 and 7), one list in forgebee's file (forgepi's until the forge moved), so buildpi builds a merge at once ([[pi-repos-builder-poke]]); wallpi's two (`wallpi-deploy` and `manamesh-builders`, ids 3 and 4, [[pi-deploy-poke]] 2026-08-18) and watchpi's (id 5) were deleted on 2026-11-13, when the boxes retired ([[pi-consolidation]] #3); for those hooks the consumer that notices what it never heard exists: buildpi's journal names a build on a pass no poke started. ⚠ Both forge hooks share the NAMED gap: GitLab auto-disables a hook after repeated failures (`alert_status`/`disabled_until` on `GET /projects/1/hooks/:id`) and nothing estate-side watches that yet — and a Gatus check on that field would NOT be it: [[deploy-event-poke]] measured (2026-08-16) ntfy 429s dropping deliveries while the hook stayed `executable`; the honest signal is the delivery log, or the consumer noticing what it never heard (the shape [[recording-pipeline-pokes]] builds). The msa2-instance twins (same topic, on `manamesh/manamesh` + `edgewalk/edgewalk`), the four `obsidianai-scan` enqueue-poke hooks (push-to-main on the queue-carrying campaigns content repos, 2026-08-27), forgepi's own two (`forgepi-deploy` and `manamesh-builders` on `manamesh/forgepi`, made by hand 2026-08-18 and adopted 2026-10-12) and silverbullet-sync's `sync-poke` hooks (push-to-main on every repo of `app/silverbullet-sync/vaults.nix`, 2026-10-04) need no rows here: asserted declaratively and re-armed each switch by `hosts/msa2/gitlab-users.nix`, each with a fixed body since 2026-10-12 — the sync hooks had theirs from the start |
| PAT `renovate-pair-lane` (id 40) for the `renovate` bot | `POST /users/21/personal_access_tokens` via a 24h admin PAT (2026-08-11) | ADR-0071: `api` scope, **no expiry** (Daniel's call — rotation is a deliberate act, not a calendar chore). Getting there took flipping `require_personal_access_token_expiry` to false, now asserted declaratively in `hosts/msa2/gitlab-users.nix`; ids 38/39 were the 365-day-capped attempts, revoked create-prove-delete style. Held as **masked + protected CI/CD variables on `manamesh/forgepi`**: `RENOVATE_TOKEN` (this PAT) and `RENOVATE_GITHUB_COM_TOKEN` (a copy of the forge group's read-only github.com datasource token — rotating THAT one now has two homes). Never in git, never in sops — the CI job that consumed them cannot decrypt sops. The bot is Maintainer on exactly the two pair projects (declarative), which is what let its automerge classes merge protected `main`. **Consumer retired 2026-08-18** (the forge-pair Renovate lane died with the train — Daniel's call, ADR-0073). **Swept 2026-08-22** ([[update-one-press]]): PAT revoked, both CI variables deleted, the account blocked (`enabled = false` in `hosts/msa2/gitlab-users.nix` — the module's kill switch; kept for MR-history attribution) |
| PAT `silverbullet-sync` (id 53) for the `silverbullet-sync` bot (user id 27) | `POST /users/27/personal_access_tokens` via a temporary admin PAT (2026-10-04) | ADR-0092, decision 7: the one credential of the worker that keeps a vault repo and its SilverBullet twin equal — `write_repository` alone, so git and Git LFS over HTTPS and no API (`GET /user` answers 403), **no expiry**. Value sops'd in `app/silverbullet-sync/secrets.yaml` (`silverbullet_sync_gitlab_token`), not here. The account is declared in `hosts/msa2/gitlab-users.nix` (`bot = true`: no welcome mail), Maintainer on exactly the repos listed there — `campaigns/research-de` at mint — because a vault's `main` takes a push from nothing less. Account, membership and token were made on 2026-10-04 by Daniel's own hand, through the API, before the declaration landed: the session's permission system does not let an agent grant access, and an account that already exists is adopted by the unit instead of sending msa2's landing through its create path. Read back at mint from the worker's image: research-de's branches and its 20 LFS files answer, `campaigns/obsidianbuddy` answers "could not be found". The admin PAT (`tempaccess`, id 52) was revoked the same hour (204, then 401). Re-mint: the same call with `name=silverbullet-sync`, `scopes[]=write_repository`, then a NEW value in the sops file needs a YubiKey touch (`docs/runbook-sops.md`) |
| PAT `silverbullet` (id 55) for the `silverbullet` bot (user id 29) | `user.personal_access_tokens.create!` in `gitlab-rails runner` on msa2 (2026-10-05) | ADR-0091, decision 9: the one credential of SilverBullet's own server, which pushes the twin repos of the vaults silverbullet-sync keeps equal — `write_repository` alone, so git and Git LFS over HTTPS and no API, **no expiry**. Value sops'd in `app/silverbullet/secrets-gitlab.yaml` (`silverbullet_gitlab_token`), piped from the runner into sops and never shown. The account is declared in `hosts/msa2/gitlab-users.nix` (`bot = true`), Maintainer on exactly the twins of `app/silverbullet-sync/vaults.nix` — `campaigns/research-de-sb` at mint — and was created by the accounts unit itself (2026-10-05 08:14:53Z), its create path run in a rolled-back transaction beforehand. No admin PAT was involved: the runner needs none. Re-mint: revoke id 55, run the same call for a token named `silverbullet` with `write_repository`, then a NEW value in the sops file needs a YubiKey touch (`docs/runbook-sops.md`) |
| Project `silverbullet-twins/research-de-sb` (id 26) | `POST /projects` + `POST /projects/26/repository/commits`, with Daniel's own login from NixMain (2026-10-04); moved by `PUT /projects/26/transfer` with the same login (2026-10-13) | ADR-0092: the SilverBullet **twin** of `campaigns/research-de` — the same notes, with the repo's root as the vault — kept equal with that repo's `vault/` by silverbullet-sync. Private, LFS on; `main` is protected for Maintainers with no force-push. Its first commit is its `.gitattributes`, research-de's byte for byte (blob `2a042847`): a twin that would store a PDF itself has every LFS pointer turned away. No `.gitlab-ci.yml`, so a push starts no pipeline. **It was made in `campaigns` and moved to the group `silverbullet-twins` on 2026-10-13** ([[silverbullet-twins-own-group]]): beside its vault, the three `campaigns` access tokens were members of it through the group, and a push of theirs to its `main` passes silverbullet-sync by. Its members now are the two bots, `silverbullet-sync` and `silverbullet`, each a direct member at Maintainer — asserted, with its push hook, by `hosts/msa2/gitlab-users.nix` from `app/silverbullet-sync/vaults.nix` — and Daniel through the group, which that unit declares. **A further twin is made in that group from the start**, by `POST /projects` with the group's id as `namespace_id`, BEFORE its entry in that list activates: the accounts unit raises on a repo that is not there, and fails the build on a twin outside the group. **Moving a project** is `PUT /projects/:id/transfer` with `namespace=<group id>`, as its Owner; the call answers with the old path and the move is done a moment later (`app/silverbullet/README.md`, "When a twin moves", has what was measured) |

The mirror token's value lives sops-encrypted in `app/gitlab/secrets.yaml`
(`gitlab_mirror_token`). The docker config msa2 rendered from the registry pull pair
(`gitlab_registry_pull_user`/`_token`) for `DOCKER_CONFIG`-opted pod units left on 2026-09-04
with the pull path; the two dead keys leave the file at the task's close
([[registry-machinery-retire]]).

## Backup (ADR-0011 / onboarding §10) — LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

GitLab is backup-isolated by construction — **two distinct, isolated Kopia sources**:

| Source | Path | Holds |
|---|---|---|
| `root@msa2:/var/lib/gitlab` | msa2 **NVMe** | Postgres DB + Gitaly repos + `/etc/gitlab` config & `gitlab-secrets.json` |
| `root@nas:/tank/gitlab` | NAS **NFS**, snapshotted by the **nas-resident** Kopia client (no msa2 hop) | container registry + artifacts + LFS + packages + uploads |

**Method — coordinated, NOT independent (this is the important bit).** A live snapshot of a
running Postgres + Gitaly can restore to a **torn / inconsistent** state, and the DB references
blobs that live on the NAS — so both sources must be captured in the **same pod-stopped window**
(ADR-0011 *stop → snapshot → start*): stop the pod (Postgres shuts down cleanly, repos quiesce) →
snapshot `/var/lib/gitlab` **and** `/tank/gitlab` together → start. GitLab's own
`gitlab-backup create` is the alternative self-consistent dump, but it duplicates everything into
a tarball; the stop-window approach fits ADR-0011 and avoids that cost. **Never** snapshot the two
sources in unsynchronised windows.

**Retention.** The NVMe DB/repos/config source is the **must-keep** (project metadata, CI history,
users, push state). The NAS blob source is largely **reconstructible** — registry images rebuild
from the Dockerfiles in git via the pipeline (ADR-0017), artifacts are ephemeral — so it may take
lighter retention or, with a recorded note, be excluded. Decided at Phase 9 against real sizes.

**Registry note (GitLab 19 — verified 2026-06-14).** The container registry **spans both
sources**: its blobs are on the NAS (`/tank/gitlab/registry`, ~16 G) but the registry
**metadata database is enabled** (`database.enabled: prefer`) and lives as a dedicated
`registry` DB in the **bundled postgres** on the NVMe source (beside `gitlabhq_production`,
captured by the whole-cluster snapshot). So the two halves of the registry land on different
sources — restoring mismatched halves = orphaned blobs / dangling tags. This is *the* reason
the gitlab window is coordinated; always restore the **same night's** pair.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (git), [gitlab-runner](../gitlab-runner/README.md), [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md), [silverbullet](../silverbullet/README.md), [silverbullet-sync](../silverbullet-sync/README.md)
<!-- graph:end -->
