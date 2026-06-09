# app/gitlab — GitLab CE (omnibus) pod

Image-build + container-registry + git-repo engine for the custom services in Phase 7
(ADR-0017/0020). A pure GitOps *consumer* — never in the deploy path. The pod itself is in
`compose.yaml` (the **monolith exception** to ADR-0012 — omnibus's bundled nginx terminates the
wildcard, no separate nginx/db container); the host wiring is in `hosts/msa2/services.nix`.

- Reachable mesh-only: `https://gitlab.manamesh.org` + `https://registry.manamesh.org` (one
  sidecar peer, two server blocks on `:443` by SNI), browser-trusted via the in-house LE wildcard.
- Access (ADR-0013): **`acc_gitlab` → `:443`** = regular use (web/git/registry, declarative
  membership); **`admin` → `hosts:22`** = box admin (`gitlab-ctl` / `gitlab-rails console`).

## CI runner + instance settings (Phase 5.2b)

- The **image-build runner** is its own pod — `app/gitlab-runner/` (ADR-0017/0020). It is the only
  consumer that pushes to the registry; build jobs run rootless (`moby/buildkit:rootless`).
- **Auto DevOps is disabled instance-wide** (`auto_devops_enabled = false`). manamesh runs **only
  explicit `.gitlab-ci.yml` pipelines** — left on, GitLab injects an Auto DevOps `build` (dind!) +
  scanning jobs into every project. This is a GitLab **application setting** living in its **DB**
  (no omnibus/gitlab.rb knob), so it is captured by the backup below, **not by git** — on a
  from-scratch rebuild re-apply it headlessly: `PUT /api/v4/application/settings`
  `auto_devops_enabled=false` (GitLab app-admin via the API, not an infra dashboard).

## Backup (ADR-0011 / onboarding §10) — declared now, orchestrated in Phase 9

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
