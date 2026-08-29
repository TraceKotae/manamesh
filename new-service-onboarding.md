# New-Service Onboarding

**Read this before adding any service.** It is the repeatable recipe that turns the ADRs (`docs/adr/`) into steps. Follow it top to bottom; every rule links to the ADR that owns it.

> ⚠ **This guide predates ADR-0080's two lanes and has not been rewritten yet** —
> [[onboarding-guides-two-lanes]] is the task. Everything below describes **lane 2** (docker +
> compose + sidecar), which is a permanent, legitimate destination for roughly half the
> estate's services — but a service with a first-class nix path should be a **lane-1 nspawn
> container** instead (ADR-0080; molds: `app/vault/container.nix`, `app/claude-usage/container.nix`),
> and none of the pod steps below apply to it.
> **Two instructions here are actively superseded, whichever lane you take**: images are
> **store-built recipes**, not hand-pinned `tag@sha256:` digests (ADR-0075 — the declared-pin
> lint fails an unwaived digest), and custom services are **not** built by CI into the registry
> any more (that machinery is being retired — [[registry-machinery-retire]]). Read ADR-0075 and
> ADR-0080 before §1.

## 0. Classify the service — this decides its shape
| If it is… | Class | Pod | ACL prefix | DNS + TLS? |
|---|---|---|---|---|
| HTTP, used by humans | H2S | app (+db) + **nginx** + sidecar | `acc_<svc>` | yes |
| an internal API other services call | S2S | app (+db) + sidecar | `srv_acc_<svc>` | no |
| an outbound bot/client | egress | app + sidecar | egress only | usually no |

## 1. Folder (ADR-0016, 0007)
- Create `app/<svc>/compose.yaml` — the real, runnable stack. `docker compose up` must work standalone.
- Add `config/` for nginx/app config; for **custom** services add `Dockerfile` + `src/` (ADR-0017).
- **Pin every image by tag + digest** (`name:tag@sha256:…`) (ADR-0010).

## 2. Pod composition (ADR-0003, 0012)
- **Sidecar: always.** It is the pod's mesh identity; the app joins its netns (`network_mode: "service:<sidecar>"`).
- **Sidecar runs kernel-mode WireGuard.** Give it `cap_add: [NET_ADMIN]`, `devices: [/dev/net/tun]`, and `sysctls: { net.ipv4.conf.all.src_valid_mark: "1" }` so a real `wt0` exists in the shared netns for the app/nginx to bind on. **Netstack/userspace mode does NOT serve a netns-sharing sibling** (ICMP only, TCP refused) — proven by `app/hello` (ADR-0003). Copy the sidecar block from `app/hello/compose.yaml`.
- **nginx: only if it serves HTTP to humans** — it terminates TLS with the wildcard cert (read-only mount of `/var/lib/acme/manamesh.org`, ADR-0006) and proxies to the app on loopback. nginx is the only proxy we use (ADR-0012).
  - **Reload nginx on cert renewal — mandatory for any long-lived pod.** msa2 renews the wildcard *in place* (~day 60), but the pod's nginx holds the cert in memory from startup and `restartTriggers` only fires on config changes — so without a hook a stable pod serves a stale cert and, past expiry, a dead one. `security.acme.certs.<name>.reloadServices` restarts *host* units, not containers, so wire a renewal action that reaches into the pod: `docker exec <pod>-nginx nginx -s reload` (or restart the pod's systemd unit). The same hook covers the 26.05 cold-start window where acme serves a self-signed *minica placeholder* until the real lego order completes (a freshly-deployed pod can briefly present the placeholder until reloaded).
    - **Omnibus / bundled-nginx pods (the GitLab exception):** the reload is a single `gitlab-ctl hup nginx` — omnibus runs ONE nginx serving both the app and registry server blocks, so one hup reloads the cert for both names (the `registry` runit service is the Go blob server on plaintext localhost:5000 and terminates no TLS). Because the acme renew service runs as the unprivileged `acme` user (no docker-socket access), drive the reload from a **root `systemd.path`** watching `…/fullchain.pem`, not `acme.certs.<n>.postRun`/`reloadServices`. Worked example: `gitlab-cert-reload` in `hosts/msa2/services.nix`.
- **db: on msa2 NVMe**, never on NFS (ADR-0014).
- The whole pod is **one compose stack**; lifecycle is **stack-level, never per-container** (shared netns — ADR-0003).

## 3. Data placement (ADR-0014, 0016)
- **Bulk/blobs/media → a `tank/<svc>` dataset on the NAS**, surfaced to msa2 over NFS and bind-mounted into the pod (pods get no L3 reach to the NAS — ADR-0003). To add one:
  1. `zfs create -o recordsize=1M tank/<svc>` on nas (1M suits bulk; override only for an unusual pattern), then declare it in `hosts/nas/tank.nix` (`zpool.tank.datasets.<svc>`) so a rebuild reproduces it.
  2. **No NFS export or msa2 mount change** — `/tank` is exported `crossmnt`, so msa2 auto-traverses into `/tank/<svc>` under the existing automount (verified).
  3. Bind-mount `/tank/<svc>` into the pod as a plain volume in `compose.yaml`.
  - Live pool/dataset mechanics (scoped, version-matched disko): ADR-0014 → *Implementation notes*.
- DB + hot/latency-sensitive → msa2 NVMe. **Never a DB on NFS** (breaks locking/fsync — ADR-0014).

## 4. Secrets (ADR-0009)
- Put **this service's** secrets (DB passwords, API tokens, license keys) in **`app/<svc>/secrets.yaml`** (sops-nix, age) — co-located with the service. Reference via env from `config.sops.secrets.*`. (Host/shared-infra secrets go centrally instead.)
- Recipients come from the central root **`.sops.yaml`** (host key + both YubiKeys + break-glass); `sops updatekeys` after changes. **Never commit a plaintext secret** — a pre-commit/CI guard enforces it; raw `.env` for local testing is gitignored.

## 5. Mesh identity + access (ADR-0013; Terraform in `netbird/`)
- Identity group `scar_<svc>` (the sidecar) — the **destination** of policies.
- Setup key for the sidecar: `auto_groups = [scar_<svc>]` (+ any `srv_acc_*` it consumes as a client).
- Capability group: `acc_<svc>` (human/mixed) or `srv_acc_<svc>` (server-only) — the **source**.
- Policy **per protocol**, named `<capgroup>_<proto>`: source = capability group, destination = `scar_<svc>`, `bidirectional = false`, action `accept`. Posture checks on `acc_`/human policies.
- If H2S: DNS record `<svc>.manamesh.org` → the sidecar's mesh IP in the `manamesh.org` zone (split-horizon, ADR-0005).
- Grant a consumer access by adding the capability group to *its* setup key (re-key to change tier).

## 6. Run it (ADR-0016)
- `manamesh.pods.<svc>.enable = true;` in `hosts/msa2/services.nix` (+ `hostMounts`, `netbird.keyFile`).
- Multi-instance (e.g. Foundry worlds): one folder, parametrised `instances`, each with its own `enable` — **declarative on/off only**, no runtime toggling.

## 7. Custom image build (ADR-0017) — only for in-house code
- Source in `app/<svc>/`; the GitLab instance-wide runner builds it with **rootless BuildKit** (no privileged/dind), pushes to the GitLab registry; pin the digest in `compose.yaml`. Digest bumps land via the one-press update job (ADR-0073; until it lands, bumps are manual — docs/tasks/estate-nix-native.md).
- The build runs from the service's **own `.gitlab-ci.yml`** — the instance has **Auto DevOps off** (no implicit pipelines; see `app/gitlab/README.md`). The `manamesh-ci` runner is instance-wide + untagged; use a `moby/buildkit:rootless` job (`entrypoint: [""]`, `BUILDKITD_FLAGS=--oci-worker-no-process-sandbox`, `buildctl-daemonless.sh build … --output …push=true`) with `$CI_REGISTRY_USER`/`$CI_REGISTRY_PASSWORD` auth — jobs reach the registry over the `manamesh-ci` docker network.

## 8. Egress (ADR-0016)
- Internet egress is **already available** to every pod — no action. Inbound stays mesh-only.

## 9. Verify — the vertical-slice gates
1. Pod up: `systemctl status manamesh-pod-<svc>`; `docker compose ps`.
2. (H2S) TLS valid at `https://<svc>.manamesh.org` from a mesh peer.
3. DB reachable; NAS data dir mounted.
4. A peer **in** the capability group reaches it; a peer **not** in it is **denied** (test both — ADR-0013).
5. (custom) the running image is the pinned digest the pipeline built.
6. (stateful) a **distinct, isolated** Kopia source is declared per §10 (or a justified exclusion is recorded).
7. (H2S) **monitored** — add the service to `control/watchpi/gatus/config.yaml` (a probe endpoint with its real status code — Gatus follows redirects, so usually `[STATUS] == 200`) and to the `srv_acc_monitor_tcp` destinations in `netbird/policies.tf`, so Gatus watches it and it appears on `status.manamesh.org` (ADR-0033).

## 10. Backup (ADR-0011) — backup-by-default
Decide this **before** the service ships:
- **Source(s):** the stable path(s) holding the service's state — its DB on **msa2 NVMe** and/or its **`tank/<svc>`** on the NAS. Each is a **distinct Kopia source** (`root@<host>:/<path>`). **Never reuse another service's path/source** — per-source retention would evict it (ADR-0011 source-isolation gate).
- **Retention:** inherit the global GFS default unless this service needs a different duration; a service's multiple sources share **one** policy.
- **Method:** stop → snapshot → start, msa2-orchestrated in the nightly window (RTC-wake 03:00 UTC). *Nextcloud's bulk is the exception* — a NAS-resident client snapshots `tank/nextcloud` directly, so it's a source on **nas**, not msa2.
- **Or exempt — explicitly:** stateless (Whisper, LiveKit) or fully git-reconstructible services carry a one-line note in `app/<svc>/` recording the deliberate skip — never silent.
- Orchestration itself (stagger, retention counts, verify/restore) is **Phase 9**; this step only guarantees the service is built **backup-isolated**.

## Hard rules (non-negotiable)
- All encryption peer-to-peer; **no third-party TLS termination** (no NetBird reverse proxy) — ADR-0002/0006.
- **nginx** is the only proxy / TLS terminator — ADR-0012.
- **DB never on NFS**; bulk on NAS, DB on NVMe — ADR-0014.
- **Pin by digest**; updates land via the one-press update job (ADR-0073; until it lands, bumps are manual).
- **Stack-level restart only** — ADR-0003.
- Everything declarative + in git; **no dashboard clicking** (NetBird via Terraform) — ADR-0002/0013.
- Secrets only via sops + YubiKeys — ADR-0009.
- **Every stateful service has its own isolated Kopia source** — never a shared/reused path (last-writer eviction) — ADR-0011.
