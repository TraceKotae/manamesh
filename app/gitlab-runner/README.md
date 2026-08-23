---
consumes: [gitlab]
---

# app/gitlab-runner/ — GitLab CI runner (three lanes: image builds + the recording pipeline + edgewalk)

The GitLab Runner pod carrying THREE registered runners (`concurrent = 3`, `limit = 1` each — one
job per lane, lanes never starve each other; Phase 8 item 2 / ADR-0027, amending the #67
serialization note; the edgewalk lane since 2026-07-15):

- **build lane** (untagged, instance-wide): builds custom-service images **rootless**
  (`moby/buildkit:rootless`, no privileged / no dind) and pushes them to `registry.manamesh.org`
  (ADR-0017, amended by ADR-0020).
- **`manamesh-pipeline` lane** (`tags: [pipeline]`, `run_untagged = false` so it can never steal build
  jobs, 72h max timeout): runs the recording pipeline's jobs (`ci/recording-pipeline.yml`) — these
  reach whisper/claude by docker-DNS alias on `manamesh-ci` and mount **`/var/lib/sites` rw** (the
  publish path; the dndlog/vault containers serve the same trees RO).
- **`edgewalk-ci` lane** (`tags: [edgewalk]`, PROJECT-scoped to edgewalk/edgewalk + locked,
  `run_untagged = false`, runner id 3): the edgewalk game's flake jobs on a **persistent `/nix`**
  (named volume `edgewalk-nix` — the ~2.5GB toolchain closure pulls once, not per job; edgewalk #491
  spent 5710s re-pulling it on a slow cache.nixos.org day vs the ~100s baseline). Project-scoping +
  the tag keep the warm store OUT of image builds and image builds OUT of the warm store; edgewalk's
  plain-Debian jobs (tasks-lint, golden-smoke) deliberately stay untagged on the build lane so the
  smoke gate stays player-shaped. Reset lever: `docker volume rm edgewalk-nix` (one cold run
  follows). Edgewalk's `docs/ci.md` "The runner" mirrors this contract.

A pure GitOps *consumer* — never in the deploy path; its outputs into the estate are a registry push
and the published site trees.

## Shape
`gitlab-runner` agent + netbird sidecar (peer `gitlab-runner`, group `scar_gitlab_runner`). The agent
registers to `gitlab.manamesh.org` over the mesh (`scar_gitlab_runner → scar_gitlab:443`) and uses the
**docker executor** (`privileged = false`). It mounts the host docker socket to spawn job containers
**— control plane only; the jobs never get the socket** (ADR-0017 as amended: no socket *in jobs*,
the runner's control-plane socket is accepted). Jobs reach GitLab/registry/whisper/claude over the
local `manamesh-ci` docker network (host-owned oneshot; aliases on the service sidecars).

## Secrets (`secrets.yaml`, sops)
- `gitlab_runner_nb_setup_key` — the sidecar's NetBird one-off setup key.
- `gitlab_runner_token` / `gitlab_pipeline_runner_token` / `gitlab_edgewalk_runner_token` — the three
  runners' **authentication** tokens (`glrt-…`, which CONTAIN DOTS — capture with jq, never
  `grep -o "[A-Za-z0-9_-]*"`), injected into `config.toml` at activation (replacing
  `__RUNNER_TOKEN__` / `__PIPELINE_RUNNER_TOKEN__` / `__EDGEWALK_RUNNER_TOKEN__`); the git
  `config.toml` carries only the placeholders.

## Backup — EXEMPT (onboarding §10), deliberately, never silent
The runner holds **no durable state worth backing up**:
- `config.toml` + the auth token are reconstructible from git + sops.
- The registered runner itself is re-creatable via the GitLab API (`POST /api/v4/user/runners`); if its
  GitLab-side record is lost, re-mint the token and refresh sops.
- `.runner_system_id` (under `/var/lib/gitlab-runner/config`) regenerates on start.
- Build caches / job workspaces are ephemeral; built images live in the registry (its own backup source).
- The `edgewalk-nix` volume (the edgewalk lane's persistent `/nix`) is a **re-seedable substitute
  cache** — `docker volume rm edgewalk-nix` and the next job rebuilds it from the image +
  cache.nixos.org. Cache, not state.

So there is **no Kopia source** for this service — a conscious skip, recorded here.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (ci)
<!-- graph:end -->
