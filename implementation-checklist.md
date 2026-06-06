# Implementation Checklist

Phased build of manamesh. Each phase has a **gate** — a concrete, testable done-condition. Work the phases in order; a phase isn't done until its gate passes, and **any session resumes at the first unchecked gate**. Decisions are fixed in `docs/adr/`; the per-service recipe is `new-service-onboarding.md`.

## Phase 0 — Foundation ✅ done
- [x] Blank NixOS baseline (`flake.nix`/`base.nix`/`disko.nix`) on msa2/nas/kopia.
- **Gate:** ✅ all three evaluate (`nix eval … toplevel`) and boot from the flake. *(commit 214aa5d)*

## Phase 1 — Repo structure & pod module (ADR-0016/0017) ✅ done
- [x] Restructured into `hosts/ modules/ app/ netbird/ secrets/` (moved `base.nix`/`disko.nix` → `modules/`; per-host `configuration.nix`/`services.nix`).
- [x] Wrote `modules/service-pod.nix` — `enable`, `dir`, `netbird.keyFile`→`EnvironmentFile`, compose→oneshot systemd unit (`up -d`/`down`), **`restartTriggers`** = pod store path (compose+config → `down && up`), no reconcile timer (ADR-0018), raw `.env` filtered out of the store. *(`hostMounts` deferred to Phase 4, `instances` to Phase 8 — added with their own gates when testable.)*
- **Gate ✅ PASSED** — `app/hello/` (kernel-mode sidecar + nginx):
  - a **second mesh peer** fetched nginx on the sidecar's mesh IP over WireGuard (`:51820`); no published host port;
  - the module's eval-verified `ExecStart`/`ExecStop` bring the pod up/down; `enable=false` ⇒ no unit; all three host toplevels evaluate on the new layout;
  - **finding:** netstack (userspace) mode does **not** serve a netns-sharing sibling (ICMP only, TCP refused) ⇒ kernel-mode sidecars mandatory (ADR-0003 amended; onboarding §2 updated).

## Phase 2 — NetBird mesh + Terraform base (ADR-0013/0004)
- [ ] One-time: create the NetBird **service-user API token** (the only manual dashboard step).
- [ ] `netbird/` Terraform: groups (`host_msa2/nas/kopia`, `hosts`), per-host setup keys, the `manamesh.org` DNS zone, baseline policies (`srv_acc_nas_nfs→host_nas:2049`, `srv_acc_kopia→host_kopia:51515`, `admin→hosts:22`). `terraform apply`.
- [ ] `modules/netbird-host.nix`: agent on each host, **WG port pinned 51820**; enroll via setup key.
- [ ] Host pull loop (ADR-0018): `nixos-rebuild switch` every **5 min, 06:00–24:00 UTC**, deploying the **committed lock**. Tracks the flake-checked `deploy` branch once the runner exists (the GitLab phase); until then track `main` with a local `nix flake check` before merge.
- [ ] Router: single-port rules (UDP 51820 between the storage subnets; outbound TCP 443 + UDP 3478).
- **Gate:** all three on the mesh; with **microseg ON**, after `netbird down/up`, `netbird status -d` shows **Direct** + endpoint `:51820` (not Relayed) for msa2↔nas and msa2↔kopia, and `iperf3` is near line rate.

## Phase 3 — Secrets (ADR-0009)
- [ ] Interim: NetBird API token via env for Terraform.
- [ ] sops-nix: per-host SSH→age recipients; both YubiKey recipients + break-glass; `.sops.yaml`.
- [ ] Stop `scdaemon` from exclusively claiming the CCID (or route via pcscd) on the secrets box — verified gotcha.
- **Gate:** a test secret decrypts **unattended on a host** at activation, **and** the admin decrypts it via a YubiKey touch.

## Phase 4 — Storage (ADR-0014)
- [ ] disko: ZFS mirror `tank` on nas + kopia (recreate on the blank data disks).
- [ ] NFS export on nas (`no_root_squash`, to msa2's mesh IP); msa2 mounts (NFSv4.2, `nconnect`, no krb5p).
- [ ] Kopia repo dataset on kopia.
- **Gate:** msa2 reads/writes `/tank` over the mesh; throughput benchmarked acceptable; kopia repo reachable from msa2.

## Phase 5 — GitLab + registry + runner: the GitOps engine (ADR-0017/0018)
*The engine can't deploy itself, so this is the **last hand-deployed** phase (manual `nixos-rebuild` + manual `deploy`-branch advance). Everything after flows through the loop.*
- [ ] Capacity check: confirm msa2 RAM headroom for the full co-resident stack (GitLab + Nextcloud + Matrix + 2× Foundry + LiveKit + Whisper + Python + Craig) before piling on.
- [ ] `app/gitlab/` (omnibus; repos+DB on NVMe; registry/artifacts/LFS on NAS NFS); `acc_gitlab`, DNS.
- [ ] Instance-wide **docker-executor runner**, `privileged=false`, BuildKit rootless; `scar_gitlab_runner` peer. Per ADR-0018 it does **not** SSH to hosts — its jobs are build-images, `terraform apply`, and fast-forward the `deploy` branch after `nix flake check`.
- [ ] Point the host deploy-pull at the **external remote (GitHub)**, not in-house GitLab — a GitLab outage must not break the ability to deploy its own fix (no circular dependency).
- **Gate:** GitLab reachable over the mesh; a CI job **builds + pushes** a test image **rootless** (no privileged/dind); a merge runs `nix flake check` → advances `deploy` → hosts converge on the next pull. **The loop is now live.**

## Phase 6 — Nextcloud: first app driven by GitOps (new-service-onboarding.md)
*First service deployed entirely through the loop — merge → flake-check → `deploy` → host pull, never hand-deployed — and the first full end-to-end exercise of the pod pattern.*
- [ ] `app/nextcloud/` pod (app + db + redis + nginx + sidecar); NAS data; DB on NVMe; `scar_nextcloud`, `acc_nextcloud`, DNS, policy.
- **Sub-gates:** pod up → TLS valid at `nextcloud.manamesh.org` → DB connected → NAS data mounted → a friend in `acc_nextcloud` logs in; one not in it is denied.
- **Gate:** a friend uses Nextcloud over the mesh with valid TLS, ACL-enforced — and it got there via a merge through the loop, with **no manual deploy step**.

## Phase 7 — Custom services (ADR-0017)
- [ ] `app/whisper/` (S2S, no nginx) built by the pipeline; `srv_acc_whisper`; CPU, capped ≈50% of cores.
- [ ] First Python worker; consumes Whisper.
- **Gate:** a Python worker calls Whisper over the mesh (`srv_acc_whisper`); both images are pipeline-built + digest-pinned.

## Phase 8 — Remaining services (new-service-onboarding.md)
- [ ] LiveKit (UDP media range, `acc_livekit`, mesh-relayed).
- [ ] Foundry ×2 worlds (one folder, two `enable`-toggled instances).
- [ ] Synapse/Matrix (friends-only, **not federated**) + Element/LiveKit calls.
- [ ] Craig (egress bot → Discord; recordings → NAS).
- [ ] Remaining Python services.
- **Gate:** each reachable/functional for its class; a Foundry world toggles on/off declaratively.

## Phase 9 — Backups & observability (ADR-0011/0015)
- [ ] Kopia stop/start orchestration on msa2 (03:00–07:00 UTC window; Nextcloud bulk via the NAS-resident client).
- [ ] Observability (0015): self-hosted push + SMTP — backup success, `kopia snapshot verify`, `zpool status`, disk thresholds, failed units, per-host heartbeat.
- **Gate:** a full backup window runs and a **test restore succeeds**; a deliberately-failed check produces an alert.

---
**Cross-cutting (every phase):** changes flow through git → the self-hosted runner deploys (ADR-0008); images pinned + Renovate (ADR-0010); secrets via sops + YubiKeys (ADR-0009); new services follow `new-service-onboarding.md`; nothing is configured by dashboard clicking.
