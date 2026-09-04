# 17. Custom-image build & publish, and GitLab storage

- Status: Accepted — **build mechanism RETIRED 2026-09-03:** both in-house CI images are nix builds loaded onto msa2's daemon (dnd-worker — [[ci-tool-images-nix]]; quartz-builder — [[ci-image-quartz-builder]]; ADR-0075's 2026-09-02 amendment), so the BuildKit build role and its push canary left on 2026-09-03, and the `msa2-registry-pull` deploy token with them — revoked on the mirror 2026-09-03 22:28Z, proven unread by a converge and the 2026-09-04 press (green with it gone), then its `docker-registry-config.json` template and the sops declarations deleted on 2026-09-04, the two dead keys with the task's close ([[registry-machinery-retire]]). The untagged runner lane survives for plain jobs; the GitLab storage layout below stands; the registry stays live, unused (Daniel, 2026-09-01).
- Date: 2026-06-06
- Deciders: Daniel
- **Amended by ADR-0020 (2026-06-09):** the runner is **image-build ONLY**. The "Runner topology" below — runner also runs `terraform apply` + fast-forwards `deploy` — is **superseded**: the deploy path is decoupled from the estate (GitHub-hosted Actions gate + FF `deploy`; the Pi runs terraform). Read that section through ADR-0020; the **BuildKit-rootless build mechanism and the storage layout below still stand**.
- **Amended 2026-06-09 (Phase 5.2b, implemented):** "no host docker socket" is narrowed to **no socket *in build jobs***. A runner-as-a-pod **docker executor** must reach a Docker daemon to spawn its (unprivileged, rootless-buildkit) job containers, so the **runner container** mounts the host `/var/run/docker.sock` for the *control plane only*; the build **jobs** never receive it (they build with `moby/buildkit:rootless`, `seccomp=unconfined`, native rootless overlayfs on the 6.18 kernel — no privileged, no dind, no socket). The socket is held by the trusted, pinned `gitlab-runner` agent, not by job code. The documented hardening is a **dedicated rootless dockerd** for the executor (a runner compromise would then yield an unprivileged user, not host root) — deferred as over-scoped for ~8 trusted devs building first-party images, with an **explicit revisit trigger** (see *Deferred hardening* under Decision: revisit before the contributor circle widens beyond fully-trusted, or any pipeline runs non-first-party/untrusted code).

## Context

Several services are custom code (Whisper, the Python workers), so their images are built in-house, not pulled from a public registry — while keeping the pin-and-review discipline of ADR-0010. Builds must run on a **docker-executor** GitLab runner **without privileged or dind** (security). GitLab also stores large data (registry, artifacts, repos) and we want it on the existing disks, not new object storage.

## Decision

### Build mechanism — official BuildKit, rootless

- Custom services keep their source in `app/<svc>/` (Dockerfile + src, ADR-0016).
- The **GitLab instance-wide runner uses the docker executor with `privileged = false`**. Image builds use **BuildKit run rootless** — the official Docker build engine (since Docker 23, `docker build`/`buildx` *is* BuildKit), launched as a non-root standalone process (`buildkitd` rootless / `moby/buildkit:rootless`), driven by `docker buildx` (remote driver) or `buildctl`. **No dind, no `--privileged`, no docker socket *in jobs*** (the docker executor's control-plane socket is the amended exception in the header — jobs stay socket-free).
- Rootless BuildKit needs user namespaces + fuse-overlayfs and, depending on the kernel, `seccomp=unconfined`/`apparmor=unconfined` (far less than privileged). Because we own the runner, we grant exactly those per-job; the precise opts are **validated on our kernel at the GitLab phase**.
- Built images push to the **GitLab container registry**, are **pinned by digest** in the service's `app/<svc>/compose.yaml`, and **Renovate** bumps them (ADR-0010).

### Deferred hardening — explicit revisit trigger

The 5.2b amendment (header) accepts two reductions that are sound **only** under the current "~8 fully-trusted devs building first-party images" model, and which must be revisited — not left as forever-defaults — when that model changes:

1. **The runner agent holds the host rootful `/var/run/docker.sock`** (docker-executor control plane). A compromise of the agent is host-root on msa2 — the box that also holds GitLab's Postgres, Gitaly, and the wildcard private key. Hardening: a **dedicated rootless dockerd** for the executor (a compromise then yields an unprivileged user, not host root).
2. **Jobs are not network-isolated from each other or from GitLab.** `[runners.docker] network_mode = "manamesh-ci"` with `FF_NETWORK_PER_BUILD` deliberately off means concurrent jobs share L2 with each other and the gitlab pod. Hardening: per-build networks (requires replacing the static-network registry-reachability trick) and/or scoped egress.
3. **(ADR-0024, Phase 6.5)** The **GitHub Actions gate runner** on msa2 — the second always-listening code-exec agent on the box, riding this same standing condition by design. The smaller surface of the two: secret-less (probe-verified — no host age key, no /run/secrets, no docker socket), ephemeral (one job per registration), DynamicUser-sandboxed, nix-daemon only. Residual: a gate job runs in msa2's host network namespace, so it could emit outbound packets under msa2's host mesh identity (it holds no credentials to authenticate to anything).

**Revisit ALL THREE before either trigger fires:**
- **(a)** the contributor circle widens beyond fully-trusted operators, **or**
- **(b)** any pipeline runs **non-first-party / untrusted code** (a forked MR, a vendored build script, an unreviewed `.gitlab-ci.yml`).

Until (a)/(b), the reductions stand by deliberate decision; this block is the standing condition that ends the deferral.

### Runner topology

- The runner is its **own peer with its own sidecar** (`scar_gitlab_runner`) — source-only, tightly ACL'd: → `scar_gitlab` (pull jobs / push the registry). Per **ADR-0018** the host deploy is **pull-only**, so the runner does **not** SSH to hosts (no `hosts:22`, no deploy key) — a deliberate blast-radius cut. ~~Its jobs are: build images, `terraform apply` the mesh, and fast-forward the `deploy` branch after `nix flake check`.~~ **Superseded (header amendment / ADR-0020): image-build ONLY. Terraform runs on the Pi; the GitHub-hosted Actions gate FF's `deploy`. The runner holds no deploy key and its sole mesh grant is `scar_gitlab_runner → scar_gitlab:443` (as 5.2b implemented).**
- **Ephemeral CI job containers get no per-job sidecar.** They reach the internet (pull base images) via NAT, and **push to the registry over a local msa2 path** — GitLab, the registry, the runner and the jobs are co-located on msa2, so CI uses local docker networking, not the mesh (a sidecar-less job can't resolve the mesh-only `registry.manamesh.org`). The mesh registry name is for the admin and for deploy-time pulls.

### Bootstrapping order

GitLab and the runner themselves use **pinned upstream images** (omnibus, the runner image, the BuildKit image) — no custom build — so they stand up first and then *become* the build pipeline for Whisper/Python. Hence the service order: GitLab → runner → custom services.

### GitLab storage (no MinIO — NFS only for blobs)

| GitLab data | Location | Why |
|---|---|---|
| Postgres DB | **msa2 NVMe** | DB-on-NFS breaks locking/fsync |
| Git repos (Gitaly) | **msa2 NVMe** | GitLab dropped NFS support for repos |
| Container registry | **NAS `/tank` via NFS** | bulk; single-instance load tolerates it |
| Artifacts / LFS / packages / uploads | **NAS `/tank` via NFS** | bulk blobs |

Registry-on-NFS caveat: run **registry garbage-collection carefully** (registry stopped/read-only during GC) and watch NFS locking; acceptable at single-instance homelab concurrency. No MinIO/object storage.

## Consequences

- Custom code follows the same pinned, reviewed, Renovate-bumped flow as upstream images; **no privileged build surface**.
- ~~One self-hosted runner covers builds **and** deploy/terraform (ADR-0008) — minimal moving parts; it is a sensitive, tightly-ACL'd peer holding the deploy key.~~ **Superseded (ADR-0020 / header amendment): the runner is image-build ONLY and holds NO deploy key; deploy + terraform are decoupled onto GitHub-hosted Actions and the Pi.**
- Repos/DB stay fast on NVMe; bulk stays on the big NAS disks; no new storage system to run.
- The registry-on-NFS consistency caveat is the main operational watch-item.

## Alternatives considered

- **Kaniko** — rejected: unmaintained as of 2026.
- **dind (`--privileged`)** — rejected: the privileged hole.
- **Host docker socket** — rejected *for build jobs*: it would give a build job root-equivalent control of the host daemon and every running service container. (Amended 5.2b: the rejection is about **jobs**; the runner agent's own control-plane socket for the docker executor is accepted — see the header amendment.)
- **Buildah** — viable rootless fallback if BuildKit rootless fights the kernel; loses build caching.
- **Nix `dockerTools` images** — reproducible and daemonless, the purist option, but requires Nix-packaging each app; deferred in favour of familiar Dockerfiles + BuildKit.
- **MinIO/object storage for blobs** — rejected by preference; NFS only.
