# ci/pin-bot — automated custom-image digest pins (ADR-0031)

Restores the estate's image philosophy — *"updates proposed automatically, applied
deliberately by PR + merge"* (ADR-0010) — to our **own** images. Pipeline-built images in
`registry.manamesh.org/manamesh/manamesh/*` are digest-pinned in compose / CI files;
Renovate can't bump them (it can't reach the mesh-only registry — ADR-0025). The pin-bot is
the on-mesh stand-in: after a service's image builds, it opens a **forge MR** bumping that
service's digest pin, **which you merge** — no more hand-editing `@sha256:` (ADR-0025's
manual two-PR cadence, superseded).

**Two instances, one direction** (2026-08-09, ADR-0031's forge addendum). The job runs on
**msa2's** GitLab because only that instance builds the image and can read the registry —
and it is msa2's build that triggers it. The MR lands on the **forge**
(`architecture/manamesh`), because since ADR-0070 §8 msa2's `manamesh/manamesh` is the
forge's push-mirror target: its `main` is force-updated from the forge, so anything merged
there is overwritten unread. Authoring lives on the forge; msa2 only builds. The hop
between instances did not disappear at the GitHub exit — both of its ends simply became
GitLab.

## Flow

```
<svc>:build  pushes registry.../<svc>:<short-sha>          (msa2 GitLab CI, on the mesh)
   └─ needs ─▶ <svc>:pin   (stage `pin`, this bot)
        1. read the new digest from msa2's registry API (JOB-TOKEN)
        2. rewrite the <svc> digest-pin line(s) in this checkout
        3. force-push branch pin/<svc> to the FORGE + open/update an MR
           (authored by the `pinbot` project bot user)
                       │
                       ▼
        you review + merge the MR ─▶ forge gate ─▶ deploy branch ─▶ GitOps loop (ADR-0018)
```

Properties: **propose-only** — and since the port this is *platform-enforced*, not a
convention: forge `main` is `push: No one` / `merge: Maintainers`, and the bot's token is
**Developer**, so it cannot merge its own MR even if it tried. **`allow_failure`** (a pin
hiccup never fails the build that pushed the image — hand-pinning stays the fallback);
**no-op aware** (already pinned to that digest ⇒ no MR).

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

Dry-run locally before pushing (no forge creds needed — the dry-run returns before auth):
```sh
# real registry lookup (needs a read_api token; reaches gitlab.manamesh.org over the mesh):
SVC=<svc> CI_COMMIT_SHORT_SHA=<tag> PINBOT_GITLAB_TOKEN=<read_api> \
  python3 ci/pin-bot/open-pin-pr.py --dry-run
# or exercise just the rewrite/no-op logic with a known digest, no registry:
SVC=<svc> CI_COMMIT_SHORT_SHA=<tag> \
  python3 ci/pin-bot/open-pin-pr.py --dry-run --digest sha256:<known>
```

## Credential

The MR is authored by the **`pinbot` project access token** on the forge's
`architecture/manamesh` (project 1) — token **id 22**, scopes `api` + `write_repository`,
access_level **30 (Developer)**, **expires 2027-08-01**. It authenticates as the project bot
user `pinbot`, not as a human. One **GitLab CI/CD variable** on msa2's `manamesh/manamesh`
wires it in:

| Variable | Type | Value |
|---|---|---|
| `PINBOT_FORGE_TOKEN` | Variable, **Masked** | the forge project access token |

Set **Protect: off** (the mirror only ever runs `main`; "protected" vars are withheld unless
GitLab marks the branch protected) and **Masked: on** — the script puts the token in a git
remote URL, so masking is what keeps it out of the job log if git ever echoes it back. The
bot is **inert** (logs a clean skip) until the variable exists. Re-provision:
`POST /projects/1/access_tokens` on the forge (Daniel is Owner there, so no admin detour),
then update the CI variable — which **does** need the admin path, since `Daniel` is only
Reporter on msa2's project 3 (`app/gitlab/README.md`'s short-lived-admin-PAT recipe).

**Why Developer and not Maintainer**: Developer is the least role that can push a branch and
open an MR, and it is measurably below the line that matters — a Maintainer token on this
project reads `GET /projects/1/variables` in **plaintext**, which would hand a pin job the
forge's `RENOVATE_TOKEN` and `RENOVATE_GITHUB_COM_TOKEN`. Verified on the live token: `403`
on variables, `401` on `remote_mirrors`, `200` on the project and its merge requests.

The **`manamesh-pinbot` GitHub App is retired but not yet revoked.** Its three
`PINBOT_GH_APP_*` CI variables on msa2's project 3 are orphaned by this port — nothing reads
them. They are deliberately left in place rather than deleted here: the App's PEM private key
exists nowhere else, so deleting the File variable is unrecoverable without regenerating the
App. Revocation belongs to the GitHub credential sweep at `forge-cut-github`.

## Operating it

- **Two places to look, one per half.** The `<svc>:pin` jobs run in msa2's pipeline
  (`gitlab.manamesh.org/manamesh/manamesh/-/pipelines`); the resulting MR lands on the forge
  (`forge.manamesh.org/architecture/manamesh/-/merge_requests`), where its gate pipeline
  runs. A bot MR **does** create a pipeline here — GitHub's anti-recursion rule, which is
  why the App identity existed, has no GitLab equivalent (verified 2026-08-09: both the
  create and the force-push refresh produced `merge_request_event` pipelines).
- **No-op-rebuild MRs.** A rebuild fires only on `Dockerfile`/`app/**` changes — compose and
  `.gitlab-ci.yml` edits build nothing (ADR-0031 §Churn; corrected 2026-08-05 — the old claim
  that a ci-file edit triggers a rebuild predates the current rules). A rebuild whose image
  inputs are content-identical (comment-only Dockerfile touch, cold-cache re-run) can still
  push a new digest, and the bot opens a `pin/<svc>` MR for it. **Close it**
  (`GITLAB_HOST=forge.manamesh.org glab mr close <n>`; the MR is created with
  `remove_source_branch`, so the branch goes with a merge but a close leaves it — delete it
  too) — merging would restart the pod for nothing. Genuine pin-MRs follow real input changes.
- **A failed `:pin` job** is `allow_failure` (orange, non-blocking): read the trace
  (`glab api projects/3/jobs/<id>/trace`); the image is still built + pushed, so hand-pinning
  remains available as the fallback. A `:pin` job that cannot reach the forge is this class
  too — the job container sits on the `manamesh-ci` docker network and reaches
  `forge.manamesh.org:443` by NAT out of msa2's host mesh identity, **not** by the runner
  pod's `scar_gitlab_runner` sidecar. See the caution under `kestra-sandbox-mesh-fence`.
- **A failed pipeline with zero jobs** (created == finished, nothing to trace) failed at
  CREATION — the config, not a job, and no image was built, so there is nothing to hand-pin.
  REST hides the reason (`failure_reason: null`); read the pipeline page's banner or GraphQL
  `errorMessages`. Known class: a `needs` target excluded by narrower `rules:changes` paths
  (update-guide §CI caveat; the gate is queued as [[gitlab-ci-needs-lint]]).
- **One MR per service**, on a deterministic `pin/<svc>` branch (force-pushed) — a re-run
  updates the same MR rather than piling new ones up (verified 2026-08-09: a second run
  force-pushed and returned the same `!30` instead of opening a second).

## Why msa2's CI (not the forge's, not a host)

The digest only exists where the image was built, and only msa2's CI is **on the mesh** with
a path to `registry.manamesh.org`. The forge builds nothing and holds no registry (ADR-0070
§4), so it cannot be the venue even though it is the destination. A host timer was rejected
at ADR-0031 and stays rejected: it would give a deploy host a forge-write credential, where
today that credential lives only in disposable CI and can only *propose* — merge + deploy
stay human-gated, now enforced by forge `main`'s protection rather than by convention. See
**ADR-0031** (and **ADR-0025**/**ADR-0070 §8** for the mirror path it builds on).
