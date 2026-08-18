# 31. Automated custom-image digest pins (pin-bot)

- Status: Superseded by [ADR-0073](0073-service-shapes-nix-native.md) (2026-08-18 — the update machinery retired; see [[retire-renovate-and-train]])
- Date: 2026-06-13
- Deciders: Daniel
- Amends: ADR-0025 (the "Digest bumps stay manual (two-PR cadence)" decision)
- Extends: ADR-0010 (image pinning + Renovate), ADR-0017 (custom-image build)

## Context

ADR-0010 is the estate's image philosophy: pin every image by tag+digest, and bump it via
*"updates proposed automatically but applied deliberately (PR + merge)"* — it explicitly
**rejects "manual pin bumps only" as "toil and drift."** Renovate delivers that for upstream
artifacts.

Our OWN images (`registry.manamesh.org/...`) are the lone exception: GitHub-hosted Renovate
can't reach the mesh-only registry (ADR-0025), so their digests are bumped by a **manual
two-PR cadence** — a human hand-edits the new `:<sha>@sha256:<digest>`. ADR-0025 accepted this
*"at one-custom-service scale"* and pre-wrote the exit: *"revisit … (e.g. a tiny digest-pin PR
bot on the mesh)."* That premise has lapsed — **six** custom images (claude, dnd-worker×2,
whisper, craig, craig-export) — and the Fable→Opus migration (#133 build / #142 hand-pin)
showed the toil first-hand (a hidden pin file in `app/claude/.gitlab-ci.yml` was even missed
on the first hand pass because it's hand-driven).

## Decision

A build-triggered **pin-bot** restores "manual = merge a PR" for custom images.

- **Where — GitLab CI.** A `<svc>:pin` job (new `pin` stage) runs after `<svc>:build`. GitLab
  CI is the only on-mesh CI: it reaches `registry.manamesh.org` and has outbound 443 to GitHub.
  The self-hosted GitHub Actions runner can't (sandboxed `DynamicUser`, host mesh/split-DNS
  masked), and GitHub-hosted runners can't reach the mesh at all. **Deploy hosts stay read-only
  toward GitHub** — the write credential lives only in disposable CI.
- **What.** `ci/pin-bot/open-pin-pr.py` reads the just-built tag's digest from the registry API
  (`JOB-TOKEN`), rewrites the service's pin line(s), and opens/updates a GitHub PR `pin/<svc>`.
  A no-op (already pinned) opens nothing. The per-service pin-location map (`PIN_MAP`) is the
  single source of truth (e.g. `dnd-worker` → its `ci/recording-*.yml` files +
  `app/dnd-worker/compose.yaml`; `craig` and `craig-export` → independent pins, each rewriting
  only its own line in `app/craig/compose.yaml` — #344 Bug 2).
- **Who authors the PR — a dedicated `manamesh-pinbot` GitHub App** (Contents + Pull-requests:
  write, this repo only). A bot identity with no static expiry (short-lived install tokens minted
  from the App key), and — crucially — **its PRs trigger flake-check** (a raw `GITHUB_TOKEN`'s
  would not). App id / install id / private key are masked GitLab CI variables on
  `manamesh/manamesh`.
- **Propose-only.** The bot never merges or deploys — `main` is protected + gated and a human
  merges. `allow_failure: true` keeps a pin hiccup from failing the build that pushed the image;
  hand-pinning remains the fallback. Inert until the `PINBOT_GH_APP_*` variables exist.

A human merges the PR; the existing GitOps loop (ADR-0018) builds + activates it with rollback,
exactly as for any other change. The `registry.manamesh.org/** enabled:false` Renovate rule
stays (Renovate still can't reach the registry); the pin-bot is its on-mesh stand-in.

## Consequences

- Custom images get the same propose-then-merge flow as every other dependency; the manual
  hand-pin (ADR-0025 §"Digest bumps stay manual") is **superseded**.
- One new credential — a GitHub App write token scoped to this repo, in disposable CI (not on a
  deploy host). Blast radius is *opening PRs*; merge + deploy stay human-gated. Re-provisionable
  like the other GitLab/mirror tokens (`app/gitlab/README.md`).
- Build pipelines gain a fast `pin` stage; the bot also fixes existing pin drift (the lagging
  `dnd-worker` watcher pin) on the next build.
- GitLab CI now writes to GitHub (a bot PR) — a new direction, but a *human-gated proposal*, not
  a content mirror-back; ADR-0025's "GitHub is the only source of truth" holds (nothing lands
  without review on the gated `main`).

## Alternatives considered

- **Keep the manual two-PR cadence** — rejected: ADR-0010 calls it "toil and drift"; six images now.
- **GitHub-Actions pin-bot reusing the Renovate App** — rejected: neither the self-hosted runner
  nor GitHub-hosted runners can reach the mesh-only registry to read the digest.
- **msa2 host timer** — rejected: would hand a deploy host a GitHub-write credential, eroding the
  read-only-deploy-key posture (ADR-0018).
- **Scheduled drift reconcile** (a periodic re-pin of every service) — deferred; build-triggered
  covers the need, and the same script can later run on a schedule per service.

## Addendum (2026-06-18): the churn loop — scope `:build`/`:pin` to image inputs

**Symptom.** Merging a `pin/<svc>` PR re-triggered that service's `:build`, which produced a
fresh (cosmetic) `pin/<svc>` PR — every time. "Merge the pin" never converged; only *closing*
the PR ended it (counter-intuitive). Nothing auto-merges, so it never ran away, but it was a
standing annoyance and PR-list noise.

**Root cause.** `:build`/`:pin` gated on the whole `app/<svc>/**/*`, which includes
`compose.yaml` — the very file the pin rewrites. The build tags by commit SHA
(`$CI_COMMIT_SHORT_SHA`), so each re-trigger yielded a new tag → a new pin even when the image
was byte-identical.

**Decision.** Scope the `:build` and `:pin` `changes:` to the real **image inputs** — the
`Dockerfile` + the COPYed code (`app/**`, or `src/**` for obsidianai; for craig the build's
`entrypoint.sh` / `ecosystem.docker.config.js` and the exporter's `exporter/**`). `compose.yaml`
is a *deploy* spec, never COPYed into the image, so excluding it cannot block a real image bump
(Renovate base bumps land in the `Dockerfile`; code/dep changes are under the code dir — both
still watched). Merging a pin now changes only `compose.yaml` → no rebuild → **`merge` is
terminal again.** `:test` deliberately stays broad (`app/<svc>/**/*`) as a safety net.

The commit-SHA **tag is kept** (image→commit traceability; registry GC reaps *untagged*
manifests first), so "pin by digest only" / "content-hash tag" were rejected — the fix is at the
*trigger*, not the tag.

**Accepted risks (deliberate):**
1. **Under-trigger.** GitLab `changes:` can't negate ("everything except compose.yaml"), so the
   inputs are *listed*. Adding a new image-input path to a service without adding it here means
   that change won't rebuild. Mitigation: `:test` stays broad, so for the five services with a
   test job a missed code path still *runs the suite* (visible). **craig has no test job**, so its
   list is the sole guard — keep it matched to the Dockerfile's `COPY`s.
2. **CI-recipe / compose changes don't rebuild.** Editing `app/<svc>/.gitlab-ci.yml` or
   `compose.yaml` no longer rebuilds the image; re-run the pipeline manually if a build-script
   change must take effect immediately. (This is why *this* change — which edits only the CI
   files — triggers no rebuilds on merge.)

## Addendum (2026-08-09): the proposal moves to the forge, and the App's reason evaporates

The GitHub exit (ADR-0070) splits this ADR's two halves across two instances. **Where the job
runs is unchanged** — msa2's GitLab CI, because that is where the image is built and the only
place the mesh-only registry can be read. **Where the proposal lands changes to the forge**
(`architecture/manamesh`): since ADR-0070 §8, msa2's `manamesh/manamesh` is the forge's
push-mirror target and its `main` is force-updated, so an MR merged there would be overwritten
unread. Authoring lives on the forge; msa2 only builds. The cross-instance hop this ADR
described is therefore not removed by the exit — both of its ends simply become GitLab.

**The `manamesh-pinbot` GitHub App is retired, and the property it was chosen for does not
need replacing.** The Decision above picked an App because *"its PRs trigger flake-check (a raw
`GITHUB_TOKEN`'s would not)"* — that is GitHub's anti-recursion rule, and GitLab has no
equivalent. Measured 2026-08-09 on the live forge: an MR opened by the `pinbot` project access
token created a `merge_request_event` pipeline on both the initial push and a force-push
refresh, and it passed the full gate in 54 s. So the App, its JWT dance and the
`pyjwt[crypto]` dependency all drop out; the bot sheds a dependency rather than porting one.

**Propose-only stops being a convention and becomes a platform property.** The new credential
is a project access token at **Developer** (`api` + `write_repository`), and forge `main` is
`push: No one` / `merge: Maintainers` — the bot *cannot* merge its own MR. Developer is also
deliberately the ceiling: a Maintainer token on this project reads `GET /projects/1/variables`
in plaintext, which would put the forge's Renovate credentials inside every pin job. Verified:
`403` on variables, `401` on `remote_mirrors`, `200` on the project and its merge requests.

**One reach caveat, recorded because it is load-bearing and borrowed.** The job container sits
on the `manamesh-ci` docker network, which has no mesh sidecar; it reaches
`forge.manamesh.org:443` by NAT out of **msa2's host** mesh identity, which holds
`srv_acc_forge`. That path is the same unintended container→mesh opening
`kestra-sandbox-mesh-fence` exists to close, so this bot is a named consumer of it: fencing
`100.64.0.0/10` at `containerEgress.privateSpaces` breaks the pin lane unless it is excepted.
The Alternatives above are unchanged — a host timer is still rejected, now for a forge-write
credential rather than a GitHub-write one.
