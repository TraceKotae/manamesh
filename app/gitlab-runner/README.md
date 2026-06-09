# app/gitlab-runner/ — GitLab CI runner (image-build only)

The instance-wide GitLab Runner that builds custom-service images **rootless** (`moby/buildkit:rootless`,
no privileged / no dind) and pushes them to `registry.manamesh.org` (ADR-0017, amended by ADR-0020). A
pure GitOps *consumer* — never in the deploy path; its only output into the estate is a registry push.

## Shape
`gitlab-runner` agent + netbird sidecar (peer `gitlab-runner`, group `scar_gitlab_runner`). The agent
registers to `gitlab.manamesh.org` over the mesh (`scar_gitlab_runner → scar_gitlab:443`) and uses the
**docker executor** (`privileged = false`). It mounts the host docker socket to spawn job containers
**— control plane only; the build jobs never get the socket** (ADR-0017 as amended: no socket *in jobs*,
the runner's control-plane socket is accepted). Jobs build with rootless BuildKit and reach the registry
over the local `manamesh-ci` docker network (aliased on the GitLab sidecar — see `app/gitlab/`).

## Secrets (`secrets.yaml`, sops)
- `gitlab_runner_nb_setup_key` — the sidecar's NetBird one-off setup key.
- `gitlab_runner_token` — the runner **authentication** token (`glrt-…`), injected into `config.toml`
  at activation (replacing `__RUNNER_TOKEN__`); the git `config.toml` carries only the placeholder.

## Backup — EXEMPT (onboarding §10), deliberately, never silent
The runner holds **no durable state worth backing up**:
- `config.toml` + the auth token are reconstructible from git + sops.
- The registered runner itself is re-creatable via the GitLab API (`POST /api/v4/user/runners`); if its
  GitLab-side record is lost, re-mint the token and refresh sops.
- `.runner_system_id` (under `/var/lib/gitlab-runner/config`) regenerates on start.
- Build caches / job workspaces are ephemeral; built images live in the registry (its own backup source).

So there is **no Kopia source** for this service — a conscious skip, recorded here.
