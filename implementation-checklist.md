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

## Phase 2 — NetBird mesh + Terraform base (ADR-0013/0004) ✅ done (pull loop deferred)
- [x] Service-user **API token** (Admin role — Network Admin lacks setup-key write). Supplied via gitignored `*.auto.tfvars` (sensitive), interim per ADR-0009.
- [x] `netbird/` Terraform (OpenTofu, provider pinned `0.0.9`): 8 groups, 4 **one-off** per-host/admin setup keys, 3 one-way policies (`srv_acc_nas_nfs→host_nas:2049`, `srv_acc_kopia→host_kopia:51515`, `admin→hosts:22`). Applied; re-plan idempotent. *(manamesh.org DNS zone deferred to the first H2S service — Phase 5/6.)*
- [x] `modules/netbird-host.nix`: agent on each host, **WG port pinned 51820**, declarative setup-key login. Deployed to msa2/nas/kopia; **nixmain enrolled** (admin → mesh-SSH).
- [x] **netbird 0.60.2 → 0.71.4** on all hosts via a nixpkgs-unstable overlay (ADR-0019); state-compatible, boot-persisted.
- [x] **Default-deny**: built-in allow-all imported into Terraform and `enabled=false` (ADR-0013); verified (ICMP denied, allowed tcp reachable, admin SSH intact, peering 3/3).
- [ ] ~~Host pull loop (ADR-0018)~~ **deferred** — needs a git remote to pull from (none yet). Interim: push-deploy from nixmain (`nixos-rebuild --target-host`); the pull loop comes online with GitLab (Phase 5) or a remote.
- [x] Router: single inter-subnet **UDP 51820** rule (done on the router by Daniel).
- **Gate ✅ PASSED** — all three on the mesh (kernel WG); with **microseg ON**, a forced re-handshake left msa2↔nas and msa2↔kopia **Direct/P2P** on `:51820` (host/host, sub-ms latency, not Relayed); `iperf3` **~840 Mbit/s** over the encrypted overlay (NAS holds near line rate).

## Phase 3 — Secrets (ADR-0009) ✅ core done
- [x] NetBird Admin token → sops (`secrets/netbird-token.yaml`, 5 recipients); plaintext tfvars deleted; tofu runs via `sops exec-env secrets/netbird-token.yaml 'tofu …'`. (No longer "interim".)
- [x] sops-nix on all hosts: root `.sops.yaml` — admin set (nixmain + both YubiKeys + break-glass) + per-host SSH→age keys; **unattended host decrypt at activation**. `nix develop` devShell holds the tooling.
- [x] Host **setup keys → sops** (`secrets/hosts/<host>.yaml`, decrypted at activation to `/run/secrets/netbird_setup_key`); **plaintext deleted** from all hosts; login unit stays valid (avoids the `bad-setting` wart of `login.enable=false`). Note: keys are spent enrollment keys — reinstall is re-mint + re-key (host SSH→age key changes), not hands-off.
- [x] **Both YubiKeys verified** (op-1 + op-2 each decrypt with a touch) — two-key redundancy is real.
- [x] **Pre-commit guard** (`.githooks/pre-commit`, auto-activated by the `nix develop` shellHook) refuses plaintext secrets.
- [ ] **Durable scdaemon fix** — *nixmain/zaneyos, not manamesh*: `services.pcscd.enable = true;` + `programs.gpg.scdaemonSettings.disable-ccid = true;` so age-plugin-yubikey and gpg coexist (no manual `gpgconf --kill scdaemon`).
- **Gate ✅ PASSED:** test secret decrypted (1) unattended on msa2 at activation, (2) by nixmain via its host key, (3) by YubiKey (both op-1 and op-2) with a touch.

## Phase 4 — Storage (ADR-0014) ✅ done
- [x] **ZFS mirrors via standalone disko** on nas + kopia. `modules/storage-zfs.nix` = zfs module + per-host `hostId` (nas `45d480db`, kopia `feb543dc`) + monthly scrub; `hosts/<h>/tank.nix` = the `tank` layout, **also exposed as `diskoConfigurations.tank-<h>`** so the one-time create touches ONLY sda/sdb, never the boot NVMe. `ashift=12`, `lz4`, `xattr=sa`, `acltype=posixacl`; nas pool `recordsize=1M`→`/tank`; kopia adds `tank/kopia`→`/tank/kopia`. **Created with disko `--no-deps`** so the host's zfs (2.3.7, matching the running kmod) runs `zpool create`, not disko's bundled 2.4.2 — avoids a userland/kmod feature-flag skew. Module loaded live via `modprobe -d /run/current-system/kernel-modules zfs` (no first reboot needed).
- [x] **NFS over the mesh** (`hosts/nas/nfs.nix`, `hosts/msa2/storage.nix`): nas exports `/tank` **NFSv4.2-only** (`rw,sync,no_subtree_check,no_root_squash,fsid=0,crossmnt`) to msa2's mesh IP, `nfsd threads=32`, **TCP 2049 on wt0 only**. msa2 **automounts** it (`nfsvers=4.2,nconnect=8,hard`, gated on `netbird-mesh.service` so boot never blocks). Pre-authorized by the existing `srv_acc_nas_nfs→host_nas:2049` policy.
- [x] **Kopia repo + server** on kopia (`hosts/kopia/kopia.nix`): repo on `tank/kopia`, `kopia server` over **self-signed TLS** (kopia's client mandates https; cert pinned by SHA-256 fingerprint — no CA, ADR-0006 untouched) bound to `:51515`, **wt0-only firewall**; creds in `secrets/kopia.yaml` (sops, 7 recipients incl. host_kopia/msa2/nas). Clients are repo **user accounts** (`root@msa2`, `root@nas` pre-provisioned for the Phase-9 NAS client).
- **Gate ✅ PASSED**: msa2 read/writes `/tank` over the mesh at **~104 MB/s write / ~106 MB/s read** (4 GB, `fdatasync` / cache-dropped) — the WireGuard P2P line rate (Phase-2 iperf3 ≈ 840 Mbit/s ≈ 105 MB/s), so NFSv4.2+`nconnect` adds no overhead. **Both mirrors survive a reboot** (auto-import + mount). msa2 connected to the kopia repo over the mesh (TLS, fingerprint-pinned, as `root@msa2`) and **pushed a snapshot**. *(Backup orchestration — windows, retention, verify, restore — is Phase 9.)*

## Phase 5 — GitOps engine (ADR-0020 — supersedes the GitLab-engine model of 0008/0017/0018)
The engine is **decoupled from the deployed estate**: GitHub-hosted Actions gate + advance `deploy`, each host pulls + converges, and the **Pi** runs terraform. GitLab is demoted to image-build + registry only (5.2). No part of the deploy path lives on a box the loop deploys.

### Phase 5.0 — engine + pull loop ✅ done
- [x] GitHub remote (`TraceKotae/manamesh`, **private**) + `deploy` branch (FF-only after the gate).
- [x] `.github/workflows/flake-check.yml`: build-gate (`checks` *builds* all 3 toplevels — plain flake check only evals; sops validates keys at build) + FF `deploy` on a green push (`GITHUB_TOKEN`, `fetch-depth: 0`).
- [x] `modules/deploy-pull.nix`: per-host **SSH-over-443** pull with read-only deploy keys (sops); detached-`systemd-run` apply (survives self-changing deploys), atomic switch, storage-aware health-check + auto-rollback (live switches), quarantine, per-host splay, pinned host keys. **Reboot-required changes staged via `boot`** — Increment 1 is detect-and-stage only (no auto-reboot); that class is outside auto-rollback until boot-counting lands (ADR-0021).
- [x] **Pi control node** (`control/rpi5/`): always-on `terraform apply` runner (`frd_me_rpi5`, **not** admin); `manamesh-tofu` + daily drift `plan`; holds the NetBird admin token + state **off-estate**.
- [x] **Renovate** self-hosted via our own GitHub App (`manamesh-renovate`); App-token PRs hit the gate.
- **Gate ✅ PASSED:** commit → `nix flake check` → FF `deploy` → all 3 hosts **autonomously converge** (proven repeatedly; survived the 25.11→26.05 migration — the loop quarantined the failing live-switch on every host, nothing bricked).
- *Side-quest done:* base migrated **nixos-25.11 → 26.05** (kernel 6.18.34, dbus-broker; netbird kept on the unstable overlay, ADR-0019); canary reboots validated ZFS-on-26.05 (ADR-0021 captures the dbus-broker live-switch lesson, the storage-aware reboot orchestration, and the reboot-class auto-rollback gap).
- [x] *Hardening (ADR-0020 amendment, 2026-06-10, #42):* **activation-failure rollback** — a commit that builds but fails to **activate** (`nixos-rebuild switch` nonzero: a pod's `compose up` refused — 2× on 2026-06-09 — or the ADR-0021 dbus-refusal class) had already moved the profile and torn the old pod down; quarantine-only stranded the host **live on the broken generation** until a fix-SHA arrived (~20 min Nextcloud downtime, twice), with a "staying on old_gen" log that was only true for *build* failures. The loop now rolls back to the prior generation (the health-check mechanism) **before** quarantining; logs + profile truthful again. *(Scope: live-switch class only — `boot`-staging failures stay ADR-0021 Increment-2 territory; service-level probing stays Phase 9.)*
  - **Gate ✅ PASSED** (2026-06-10, on msa2): an **induced pod-start failure** (throwaway clone of the applied sha with a never-healthy dependency gating hello's nginx; manual `manamesh-deploy-apply` run, isolated state dir + transient-unit name, deploy-pull timer stopped for the window) exercised the new branch live — journal: *"ACTIVATION failed for e8186ee… — rolling back to …xlycm…, then quarantining"* — and **8/8 assertions held**: apply exited nonzero; test sha quarantined; `/run/current-system` **and** the profile pointer back on the prior generation (truthful); hello pod unit active + `hello-nginx` running (restored in ~28 s wall vs the ~20 min strand); the `failer` orphan removed by `--remove-orphans`; the real loop state untouched. No regression: the #42 merge itself + the PR-7 lockfile bump live-switched clean fleet-wide through the same path.

### Phase 5.1 — TLS + DNS foundation (first H2S prerequisite) ✅ done
- [x] `security.acme` `*.manamesh.org` wildcard via Cloudflare DNS-01 (ADR-0006); CF token → sops on msa2 (`secrets/cloudflare.yaml`, msa2 + admin). **Real LE production wildcard issued + auto-renewing** (expires 2026-09-07). *26.05 nuance:* acme splits into a `minica` placeholder (`acme-<cert>.service`) + the timer-driven `acme-order-renew-<cert>.service` lego order, which auto-runs ~1 min post-switch.
- [x] NetBird **Custom DNS Zone** `manamesh.org` in Terraform (ADR-0005). **Provider 0.0.9 already exposes `netbird_dns_zone`/`netbird_dns_record` with per-zone `distribution_groups` — no bump needed.** A-records `msa2/nas/kopia/hello.manamesh.org` via the `netbird_peer` data source (declarative IPs); zone distributed to `admin`+`hosts`.
- [x] *Bonus (ADR-0022):* the mesh control plane now **auto-reconciles** from `deploy` on the Pi (5-min loop + CI `tofu validate` gate) — NetBird is fully GitOps'd; manual `manamesh-tofu apply` + the dashboard are break-glass. Proven by the loop autonomously applying the `hello` record.
- **Gate ✅ PASSED** — end-to-end on `app/hello`: nixmain resolves `hello.manamesh.org`→`100.94.19.13` (split-horizon), and `curl https://hello.manamesh.org` returns **HTTP/2 200 browser-trusted** (Let's Encrypt `*.manamesh.org`) — the wildcard bind-mounted RO into a netns-shared nginx (ADR-0006/0012), i.e. the reusable cert-into-pod mechanism for 5.2/6.

### Phase 5.2 — GitLab: image build + registry only (ADR-0017)
*No longer the engine (ADR-0020) — just builds custom images for Phase 7.*
- [x] Capacity check (msa2 RAM headroom) before the co-resident stack.
- [x] `app/gitlab/` (omnibus; repos+DB on NVMe; registry/artifacts/LFS on NAS NFS); `scar_gitlab`/`acc_gitlab`, DNS, **omnibus-nginx TLS** with the wildcard.
- [x] Instance-wide **docker-executor runner**, `privileged=false`, rootless BuildKit; `scar_gitlab_runner` (source-only; no hosts:22, no deploy key) — `app/gitlab-runner/`, control-plane socket only (ADR-0017 amended: no socket *in jobs*).
- **Gate ✅ PASSED** — GitLab live over the mesh with browser-trusted TLS; the `manamesh-ci` runner (pod + `scar_gitlab_runner` sidecar, docker executor `privileged=false`) ran a CI job that built `alpine` with `moby/buildkit:rootless` (**no privileged/dind/socket-in-job**) and **pushed to `registry.manamesh.org`** — the sidecar-less job reached the registry via the `manamesh-ci` docker-DNS alias with JWT job-token auth; blobs landed on the NAS (`/tank/gitlab/registry`). Instance Auto DevOps disabled (explicit pipelines only).

## Phase 6 — Nextcloud: first app driven by GitOps (new-service-onboarding.md) ✅ done
*First service deployed entirely through the loop — merge → flake-check → `deploy` → host pull, never hand-deployed — and the first full end-to-end exercise of the pod pattern.*
- [x] `app/nextcloud/` — the first **multi-container shared-netns** pod: `sidecar + postgres + redis + nextcloud-fpm + nginx + cron`, all on `network_mode: service:sidecar` (talk over `127.0.0.1`). Images digest-pinned. DB + code/`config`/apps on msa2 NVMe (`/var/lib/nextcloud`); bulk user data on `tank/nextcloud` NFS via `NEXTCLOUD_DATA_DIR=/data` (ADR-0014). Dedicated nginx terminates the wildcard + fastcgi to php-fpm (ADR-0006/0012). `scar_nextcloud` + `acc_nextcloud` (declarative `peers`), DNS, `acc_nextcloud_tcp → :443`. Built in 3 loop cycles (#24 identity → #25 pod → #27 DNS).
- [x] *Module refactor:* `modules/service-pod.nix` grew an additive `environmentFiles` option (the gitlab-note TODO) — the mesh-identity key (`netbird.keyFile`) and app secrets are now separate sops files.
- [x] *Two bugs caught + fixed through the loop (#26):* the redis healthcheck auth'd with an empty password (`REDIS_PASSWORD` was only in the compose `command`, not the container env) → `app`/`nginx`/`cron` (gated on redis-healthy) never started → deploy-pull correctly **quarantined** the commit; and `/var/lib/nextcloud/html` needed `0755` (the separate nginx serves static assets as worker **uid 101**, not 33; `config.php` stays `0640`/uid-33). Both reproduced + fix-verified on the box before re-merge.
- **Sub-gates ✅:** pod up (6 containers, `occ status installed:true`, v31.0.14) → DB connected → `/data` NFS mounted (NFSv4 idmap clean: `uid 33` on nas, not `nobody`) → `nextcloud.manamesh.org` resolves (split-horizon) → TLS **browser-trusted** (`ssl_verify_result=0`, LE `*.manamesh.org`) → admin login works (authenticated WebDAV `207`).
- **Gate ✅ PASSED** — the **same** sidecar IP returns **HTTP 200** for an in-group peer (nixmain ∈ `acc_nextcloud`, the agreed *friend stand-in* — real friend onboarding is Phase 8-era) and **connect-fail (`000`)** for two out-group peers (nas, Pi) whose mesh is otherwise healthy (`nas→kopia:51515` open) ⇒ access is the `acc_nextcloud_tcp` policy, not reachability/DNS. It reached msa2 **through the loop** (merge → `deploy` → pull), **no manual deploy step** (the NAS `zfs create` + the setup-key→sops mint are one-time provisioning, not a deploy). Backup-isolation declared (two different-host sources; redis exempt) — `app/nextcloud/README.md`, orchestrated Phase 9.

## Phase 6.5 — Build-gate speedup: self-hosted GitHub runner on msa2 (ADR-0024)
*Optimisation, not a service. Slotted BEFORE Phase 7 because the custom-service work is the high-merge-frequency, finnicky-edit phase (Dockerfile/config churn, build retries) — a fast `nix flake check` pays off most *during* 7, not after. 2-vCPU cloud → 32c + warm Nix store ≈ minutes → tens of seconds.*
- [x] **ADR-0024** (#33) distinguishing this from ADR-0022's *self-hosted-runner-rejected* (that was the Pi's apply loop; this is the build gate) — central justification: the cloud **fallback severs the soft circular dependency** (msa2-validates-changes-to-msa2). Logged **bidirectionally** under the ADR-0017 trusted-first-party revisit trigger (0024 §code-exec surface; 0017's standing-condition list grew item 3 = this runner).
- [x] Runner on msa2 (#36, `hosts/msa2/ci-runner.nix`): nixpkgs `services.github-runners` — **ephemeral** (one job per registration: register → job → deregister → wipe → re-register) + `replace`, label `msa2-nix`, DynamicUser sandbox, **secret-less** (nix-daemon only; registration PAT sops-scoped msa2+admin, masked from jobs via root-only ExecStartPre + InaccessiblePaths). **No sidecar / no mesh identity** — outbound 443 long-poll only. GitOps on/off switch `manamesh.ciRunner.enable` (off ⇒ unit stopped + **deregistered** on the next pull ⇒ cloud floor; the house toggle idiom). Plus bounded weekly `nix.gc` (30d) — CI churn writes into a store nothing GC'd before.
- [x] **Fallback router** (#37, the load-bearing piece): `pick` (ubuntu-latest, 3–5s) queries the runners API → `runs-on: ${{ needs.pick.outputs.runner }}`, `timeout-minutes` bounds a wedged runner, fail-open to cloud on any API/secret error; `GITHUB_TOKEN` can't list runners ⇒ read-only PAT (`MSA2_RUNNER_LIST_TOKEN`, 403-verified unable to mint). *(Amended at implementation — Daniel: **queue-on-busy** — `online` routes to msa2 busy-or-not, gate runs queue **strictly sequentially** on the one runner; cloud is only for offline/absent. `Restart=always` so a crashed listener can't strand the queue.)* Decoupled by design from the deploy-pull loop, which heals msa2 independently of the runner.
- **Gate ✅ PASSED** — *speed:* the same gate that takes **230–290s** on cloud (12-run baseline) ran in **20s** (PR #37) / **11s** (merge) on msa2; merge→`deploy` ≈ 30s end-to-end. *Fallback:* with **no runner registered** pick routed to `ubuntu-latest` live (the pre-#36 run of #37), and with the runner **deliberately stopped** the merge of this very close-out ran the gate on cloud and **still advanced `deploy` with no manual step** (runner restarted + back online after). *Secret-less:* `runner-secretless-probe` ran ON the runner — host age key, the runner's own PAT, deploy key, CF token, rendered gitlab-runner config, docker socket **all blocked** (green). Ephemeral cycle observed (job → deregister → fresh "Listening for Jobs").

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
- [ ] Kopia stop/start orchestration on msa2 — **staggered cron-style concurrent** starts from 03:05, **per-service isolated sources** with per-source GFS retention (ADR-0011 amendment); Nextcloud bulk via the NAS-resident client; measure the real full **and** incremental outage by hand first.
- [ ] Observability (0015): self-hosted push + SMTP — backup success, `kopia snapshot verify`, `zpool status`, disk thresholds, failed units, per-host heartbeat.
- **Gate:** a full backup window runs and a **test restore succeeds**; a deliberately-failed check produces an alert.

## Phase 10 — Kopia idle-shutdown + RTC wake (ADR-0011 amendment)
*Deferred to LAST on purpose: during build-out kopia auto-sleeping is more annoying than useful (you want it on-demand), and the idle-watcher needs Phase 9's orchestration to exist first so it can recognise a real backup session. Small + standalone.*
- [ ] `rtcwake`-on-shutdown: on poweroff, set the next **03:00 UTC** alarm (schedule in Nix, not BIOS).
- [ ] Idle-watcher on kopia: from **07:00 UTC**, every 15 min, power off only on **sustained** idle (≥2 consecutive checks, averaged) — primary signal **Kopia's active-session/upload state**, backstop `wt0:51515` traffic + `tank` disk activity (CPU is not a signal — the server only stores blobs). No tight uptime ceiling.
- **Gate:** kopia powers off on sustained idle after 07:00 and wakes via RTC at 03:00; a running snapshot (net/disk active) **never** triggers shutdown.

---
**Cross-cutting (every phase):** changes flow through git → hosts pull the build-verified `deploy` branch (ADR-0020/0018) and the mesh auto-reconciles from it on the Pi (ADR-0022); reboot-required changes are staged + orchestrated (ADR-0021); images pinned + Renovate (ADR-0010); secrets via sops + YubiKeys (ADR-0009); new services follow `new-service-onboarding.md`; nothing is configured by dashboard clicking.
