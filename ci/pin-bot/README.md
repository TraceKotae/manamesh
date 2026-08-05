# ci/pin-bot — automated custom-image digest pins (ADR-0031)

Restores the estate's image philosophy — *"updates proposed automatically, applied
deliberately by PR + merge"* (ADR-0010) — to our **own** images. Pipeline-built images in
`registry.manamesh.org/manamesh/manamesh/*` are digest-pinned in compose / CI files;
Renovate can't bump them (it's GitHub-hosted and can't reach the mesh-only registry —
ADR-0025). The pin-bot is the on-mesh stand-in: after a service's image builds, it opens a
GitHub PR bumping that service's digest pin, **which you merge** — no more hand-editing
`@sha256:` (ADR-0025's manual two-PR cadence, superseded).

## Flow

```
<svc>:build  pushes registry.../<svc>:<short-sha>          (GitLab CI, on the mesh)
   └─ needs ─▶ <svc>:pin   (stage `pin`, this bot)
        1. read the new digest from the GitLab registry API (JOB-TOKEN)
        2. rewrite the <svc> digest-pin line(s) in this checkout
        3. force-push branch pin/<svc> to GitHub + open/update a PR
           (authored by the manamesh-pinbot GitHub App)
                       │
                       ▼
        you review + merge the PR ─▶ flake-check ─▶ deploy branch ─▶ GitOps loop (ADR-0018)
```

Properties: **propose-only** (the bot never merges or deploys — `main` is protected + gated);
**`allow_failure`** (a pin hiccup never fails the build that pushed the image — hand-pinning
stays the fallback); **no-op aware** (already pinned to that digest ⇒ no PR).

## Files

| File | Role |
|---|---|
| `open-pin-pr.py` | the bot. **`PIN_MAP` is the single source of truth** mapping each image to the file(s) it's pinned in. |
| `pin.gitlab-ci.yml` | the `.open-pin-pr` job template (stage `pin`); `include`d by the root `.gitlab-ci.yml`. |
| `app/<svc>/.gitlab-ci.yml` | each service defines a `<svc>:pin` job that `extends: .open-pin-pr`. |

Covered images = every key in `PIN_MAP` (the source of truth in `open-pin-pr.py`): `claude`,
`claude-usage`, `whisper`, `obsidianai`, `nextcloud`, `exit`, `dnd-worker` (4 files: the three
`ci/recording-*.yml` + `app/dnd-worker/compose.yaml`), and `craig` + `craig-export` — which pin
**independently** (each rewrites only its own line in `app/craig/compose.yaml`, so a craig-only or
exporter-only change opens a single-image PR; #344 Bug 2).

## Adding a new custom-image service

Two edits, mirroring the existing ones (`obsidianai`, #167, is the worked example):

1. **`open-pin-pr.py` → `PIN_MAP`**: `"<svc>": {"<image>": ["<pin-file>", ...]}` — one key per
   image the service builds; list every file the image is pinned in.
2. **`app/<svc>/.gitlab-ci.yml`**: add a `<svc>:pin` job:
   ```yaml
   <svc>:pin:
     extends: .open-pin-pr
     needs: ["<svc>:build"]          # every build job whose image you pin
     variables:
       SVC: <svc>
     rules:
       - if: '$CI_COMMIT_BRANCH == "main"'
         changes:
           paths:
             - app/<svc>/**/*
   ```

Dry-run locally before pushing (no GitHub creds needed — the JWT import is lazy):
```sh
# real registry lookup (needs a read_api token; reaches gitlab.manamesh.org over the mesh):
SVC=<svc> CI_COMMIT_SHORT_SHA=<tag> PINBOT_GITLAB_TOKEN=<read_api> \
  python3 ci/pin-bot/open-pin-pr.py --dry-run
# or exercise just the rewrite/no-op logic with a known digest, no registry:
SVC=<svc> CI_COMMIT_SHORT_SHA=<tag> \
  python3 ci/pin-bot/open-pin-pr.py --dry-run --digest sha256:<known>
```

## Credential

The PR is authored by the **`manamesh-pinbot` GitHub App** (App ID `4043763`, Installation ID
`140026274`; permissions **Contents: write** + **Pull requests: write** on
`TraceKotae/manamesh`) — a bot identity whose PRs trigger `flake-check` (a raw `GITHUB_TOKEN`'s
would not), with no static expiry (short-lived install tokens minted from the App key). It's
wired in via three **GitLab CI/CD variables** on `manamesh/manamesh`:

| Variable | Type | Value |
|---|---|---|
| `PINBOT_GH_APP_ID` | Variable | `4043763` |
| `PINBOT_GH_APP_INSTALL_ID` | Variable | `140026274` |
| `PINBOT_GH_APP_PRIVATE_KEY` | **File** | the App's PEM private key |

Set **Protect: off** (the mirror only ever runs `main`; "protected" vars are withheld unless
GitLab marks the branch protected). The key is **File**-type because a multi-line PEM can't be
"Masked"; the script also accepts it as base64 or raw PEM. The bot is **inert** (logs a clean
skip) until all three exist. Re-provision: regenerate the App key in GitHub → update
`PINBOT_GH_APP_PRIVATE_KEY`; or recreate the App and update all three.

## Operating it

- **Watch it on GitLab, not GitHub.** The `<svc>:pin` jobs run in the GitLab pipeline
  (`gitlab.manamesh.org/manamesh/manamesh/-/pipelines`); the resulting PR lands on **GitHub →
  Pull requests** (not Actions). GitHub Actions only ever shows `flake-check`.
- **No-op-rebuild PRs.** A rebuild fires only on `Dockerfile`/`app/**` changes — compose and
  `.gitlab-ci.yml` edits build nothing (ADR-0031 §Churn; corrected 2026-08-05 — the old claim
  that a ci-file edit triggers a rebuild predates the current rules). A rebuild whose image
  inputs are content-identical (comment-only Dockerfile touch, cold-cache re-run) can still
  push a new digest, and the bot opens a `pin/<svc>` PR for it. **Close it**
  (`gh pr close <n> --delete-branch`) — merging would restart the pod for nothing. Genuine
  pin-PRs follow real input changes.
- **A failed `:pin` job** is `allow_failure` (orange, non-blocking): read the trace
  (`glab api projects/3/jobs/<id>/trace`); the image is still built + pushed, so hand-pinning
  remains available as the fallback.
- **A failed pipeline with zero jobs** (created == finished, nothing to trace) failed at
  CREATION — the config, not a job, and no image was built, so there is nothing to hand-pin.
  REST hides the reason (`failure_reason: null`); read the pipeline page's banner or GraphQL
  `errorMessages`. Known class: a `needs` target excluded by narrower `rules:changes` paths
  (update-guide §CI caveat; the gate is queued as [[gitlab-ci-needs-lint]]).
- **One PR per service**, on a deterministic `pin/<svc>` branch (force-pushed) — a re-run
  updates the same PR rather than piling new ones up.

## Why GitLab CI (not GitHub Actions, not a host)

Only GitLab CI is **on the mesh** (it builds the images and reaches `registry.manamesh.org`)
**and** has outbound 443 to GitHub. The self-hosted GitHub Actions runner is a sandboxed
`DynamicUser` with the host's mesh/split-DNS masked, so it can't read the registry;
GitHub-hosted runners can't reach the mesh at all. Hosting the bot here keeps the **deploy
hosts read-only toward GitHub** — the only GitHub-write credential lives in disposable CI, and
it can only *propose* (merge + deploy stay human-gated). See **ADR-0031** (and **ADR-0025** for
the monorepo-mirror / registry-pull path it builds on).
