---
consumes: [gitlab, claude]
---

# app/gitlab-runner/ — GitLab CI runner (four lanes: untagged jobs, the recording pipeline, edgewalk, nixci's gate)

The GitLab Runner pod carrying FOUR registered runners (`concurrent = 4`, `limit = 1` each — one
job per lane, lanes never starve each other; Phase 8 item 2 / ADR-0027, amending the #67
serialization note; the edgewalk lane since 2026-07-15, the nixci-gate lane since 2026-11-14):

- **untagged lane** (`manamesh-ci`, instance-wide): plain jobs that set their own image —
  edgewalk's `tasks-lint` and `golden-smoke`, taskmesh's `test`, ci-smoke, the manual
  `claude:gate` and `lane:build-probe`. Since 2026-10-30 it admits `pull_policy: never` too, for
  edgewalk's `tasks-lint` on `forge-gate:nix` (below). It BUILT the in-house images rootless
  (`moby/buildkit:rootless`) and pushed them to `registry.manamesh.org` until 2026-09-03
  (ADR-0017, amended by ADR-0020); that role retired with the last such image
  ([[registry-machinery-retire]] — the tool images are nix builds, `hosts/msa2/ci-images.nix`).
  Its name still says `manamesh-ci`.
- **`manamesh-pipeline` lane** (`tags: [pipeline]`, `run_untagged = false` so it can never steal
  untagged jobs, 72h max timeout): runs the recording pipeline's jobs (`ci/recording-pipeline.yml`) — these
  reach whisper by docker-DNS alias on `manamesh-ci` and claude through **this pod's forwarder**
  (below), and mount **`/var/lib/sites` rw** (the publish path; the dndlog/vault containers serve
  the same trees RO). Since 2026-09-03 the lane also admits `pull_policy: never`
  (`allowed_pull_policies` in `config.toml`) for the store-built tool images `dnd-worker:ci`
  and `quartz-builder:ci` (the publish jobs' Quartz tree) that `hosts/msa2/ci-images.nix`
  docker-loads onto msa2's daemon whenever a converge finds it without them ([[ci-tool-images-nix]],
  [[ci-image-quartz-builder]]): never pulled, a missing load fails the job by name.
- **`edgewalk-ci` lane** (`tags: [edgewalk]`, PROJECT-scoped to edgewalk/edgewalk + locked,
  `run_untagged = false`, runner id 3): the edgewalk game's flake jobs on a **persistent `/nix`**
  (named volume `edgewalk-nix` — the ~2.5GB toolchain closure pulls once, not per job; edgewalk #491
  spent 5710s re-pulling it on a slow cache.nixos.org day vs the ~100s baseline). Project-scoping +
  the tag keep the warm store OUT of image builds and image builds OUT of the warm store; edgewalk's
  `tasks-lint` and `golden-smoke` deliberately stay untagged on the build lane: the first needs no warm
  store, and the second stays player-shaped. Since 2026-10-30 this lane admits `pull_policy: never` for
  `forge-gate:nix`, estate-lib's `gate-image.nix` built from this repo's nixpkgs and loaded by
  `hosts/msa2/ci-images.nix` ([[edgewalk-nix-volume-seed]]): it keeps nothing under `/nix`, so it can move
  under the volume, where a moved `nixos/nix` could not start (fired that day). The lane admits no other
  image (`allowed_images`), and a job that names one is refused by name. The volume is a cache and nothing
  else (`hosts/msa2/edgewalk-nix-cache.nix`): the box creates it non-empty, `dotnet-test` roots both shells
  per pipeline, and `edgewalk-nix-gc` keeps the newest six and collects weekly, Mon 02:30; a failed run or a
  timer that stopped reds `hosts_msa2`, and its receipt is `/var/lib/edgewalk-nix-gc/receipt.json`. Reset
  lever: `docker volume rm edgewalk-nix` with no job on it, then `systemctl start edgewalk-nix-volume`; one
  cold run follows (measured 2026-10-30: 561 s against 205 s warm, 2.8 GiB downloaded). Edgewalk's `docs/ci.md`
  "The runner" mirrors this contract.

- **`nixci-gate` lane** (`tags: [nixci-gate]`, PROJECT-scoped to manamesh/nixci + locked,
  `run_untagged = false`; since 2026-11-14, ADR-0102 decision 2 and its amendment of that day):
  the gate of nixci's own repo and nothing else. nixci gates every other architecture repo, so its
  own config is gated here, never on itself (ADR-0070 §4). **This is the one lane whose jobs may
  ask the estate's cache**, and it is built around that: its jobs run on a docker network of their
  own, `manamesh-gate` (172.30.2.0/24, made by `docker-network-manamesh-gate` in
  `hosts/msa2/services.nix`), where the only other resident is this pod's sidecar. The cache's door
  does not stand on the CI street because every job on this GitLab runs there — a campaign repo's
  among them, where a friend is Developer — and harmonia serves msa2's whole store to whoever
  reaches it (ADR-0060: fleet-owned machines only; Daniel, 2026-11-14).
  - **Its image** is `forge-gate:nixci-gate` (`gate-image.nix` here): estate-lib's gate image,
    loaded from the store at every converge and never pulled, its `nix.conf` asking
    `http://nixcache:5000` beside cache.nixos.org on cache.nixos.org's key alone. A job names no
    image; the lane admits no other. Edgewalk's `forge-gate:nix` is a second build of the same
    recipe that names no cache, so the two lanes stay apart.
  - **Its two doors** are the forwarder's (below): `nixcache:5000` to harmonia on msa2's host, and
    `gitlab.manamesh.org:443` to GitLab, so the job clones its repo and fetches estate-lib's copy.
    cache.nixos.org and GitHub it reaches over WAN NAT, as every lane does.
  - **No `/nix` volume**: a job starts on an empty store and fills it from the cache on this box —
    25 s for nixci's gate, its first job here, 68 paths from the cache and none from cache.nixos.org
    (2026-11-14), and on that number the lane keeps none (Daniel; ADR-0102's amendment).
  - **When the cache is away** the job's nix is cut off at the forwarder, tries again and then
    fetches from cache.nixos.org: the gate is slower, never red for it. Not fired yet on this lane —
    firing it means stopping harmonia for a minute; the boxes' own fall-through is fired
    (`docs/runbook-nixcache.md`).
  - **Reading it:** a job's log says where each path came from — `copying path '…' from
    'http://nixcache:5000'`. From the lane's seat, by hand on msa2:
    `docker run --rm --network manamesh-gate forge-gate:nixci-gate nix --extra-experimental-features nix-command store info --store http://nixcache:5000`;
    and that the door is shut to the CI street:
    `docker run --rm --network manamesh-ci forge-gate:nix /bin/sh -c 'wget -T 5 -qO- http://claude:5000/nix-cache-info'`
    must fail — `claude` is this pod's sidecar on that street.

A pure GitOps *consumer* — never in the deploy path; its output into the estate is the published
site trees (the registry push ended with the build role).

## Shape
`gitlab-runner` agent + netbird sidecar (peer `gitlab-runner`, group `scar_gitlab_runner`). The agent
registers to `gitlab.manamesh.org` over the mesh (`scar_gitlab_runner → scar_gitlab:443`) and uses the
**docker executor** (`privileged = false`). It mounts the host docker socket to spawn job containers
**— control plane only; the jobs never get the socket** (ADR-0017 as amended: no socket *in jobs*,
the runner's control-plane socket is accepted). Jobs reach GitLab/registry/whisper over the local
`manamesh-ci` docker network (host-owned oneshot; aliases on those service sidecars).

**The forwarder (`ci-forward`, since 2026-08-30 — [[ci-reach-via-runner]], ADR-0068 #2).** CI jobs
have no mesh identity on purpose, and the estate's rule is *policy = reachability*: two workloads
talk only through a NetBird policy that names them both. So the jobs' reach to claude is carried by
**this pod's identity**: the sidecar holds the `claude` alias on `manamesh-ci`, an nginx `stream`
member (`config/ci-forward.conf`) answers `:8200` in the pod's netns and proxies to claude's mesh
address under `srv_acc_claude → scar_claude:8200` — the runner's second and last mesh grant. Jobs
keep `http://claude:8200`; `claude:gate` proves the whole path. whisper's `:8000` and the
registry/gitlab `:443` aliases are expected to move onto the same forwarder later, after which
this pod is the street's only resident. ⚠ claude's mesh IP sits by value in that config — re-pin if
the peer re-enrols.

**The forwarder's two doors for the gate network** (since 2026-11-14). On `manamesh-gate` the
sidecar holds two more aliases, `nixcache` and `gitlab.manamesh.org`, and the same nginx answers
`:5000` and `:443` there: to harmonia on msa2's host under `srv_acc_nixcache → host_msa2:5000`,
which this pod's peer joined for it, and to GitLab under `scar_gitlab_runner → scar_gitlab:443`,
the grant the runner itself rides. Each of the two servers admits the gate network's subnet and
denies every other source (`allow 172.30.2.0/24; deny all;`), and that line is the whole fence:
the nginx listens in a netns the CI street reaches too. The subnet is pinned where the network is
made — change `config/ci-forward.conf` and `hosts/msa2/services.nix` together. ⚠ msa2's host
address and GitLab's mesh address sit by value in that config as well.

## Secrets (`secrets.yaml`, sops)
- `gitlab_runner_nb_setup_key` — the sidecar's NetBird one-off setup key.
- `gitlab_runner_token` / `gitlab_pipeline_runner_token` / `gitlab_edgewalk_runner_token` /
  `gitlab_nixci_gate_runner_token` — the four runners' **authentication** tokens (`glrt-…`, which
  CONTAIN DOTS — capture with jq, never `grep -o "[A-Za-z0-9_-]*"`), injected into `config.toml` at
  activation (replacing `__RUNNER_TOKEN__` / `__PIPELINE_RUNNER_TOKEN__` /
  `__EDGEWALK_RUNNER_TOKEN__` / `__NIXCI_GATE_RUNNER_TOKEN__`); the git `config.toml` carries only
  the placeholders.

## Backup — EXEMPT (onboarding §10), deliberately, never silent
The runner holds **no durable state worth backing up**:
- `config.toml` + the auth token are reconstructible from git + sops.
- The registered runner itself is re-creatable via the GitLab API (`POST /api/v4/user/runners`); if its
  GitLab-side record is lost, re-mint the token and refresh sops.
- `.runner_system_id` (under `/var/lib/gitlab-runner/config`) regenerates on start.
- Job workspaces are ephemeral; the registry (unused since 2026-09-03, still live) keeps its own backup source.
- The `edgewalk-nix` volume (the edgewalk lane's persistent `/nix`) is a **substitute cache** —
  `docker volume rm edgewalk-nix` and the next job rebuilds it from cache.nixos.org. Cache, not state.

So there is **no Kopia source** for this service — a conscious skip, recorded here.

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (ci)
<!-- graph:end -->
