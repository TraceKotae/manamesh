# 20. GitOps engine: deploy path decoupled from the deployed estate

- Status: Accepted
- Date: 2026-06-09
- Deciders: Daniel
- Amends: ADR-0008, ADR-0017, ADR-0018 (the "one GitLab runner builds images + applies terraform + advances `deploy`" model)
- **Amended 2026-08-08 (ADR-0070 accepted):** the ouroboros ban generalizes to ADR-0070
  §1's invariant — the deploy path stays decoupled because the forge (forgepi) is
  deliberately *not* deployed by the loop it feeds: its config is hosted and gated on
  msa2's GitLab. At the manamesh cutover the Actions gate's advancer role passes to the
  forge pipeline; "a human fast-forward from nixmain" remains the second advancer. The
  cloud un-wedge dispatch retires (ADR-0070 §7: alert loudly, recover by hand).
- **Amended 2026-06-10: activation-failure rollback.** "Atomic switch" only ever covered
  eval/build failures. A commit that *builds* but fails to *activate* (`nixos-rebuild switch`
  nonzero — a unit refused to start, e.g. a pod's `compose up`) has already moved the profile
  and torn down the old units: quarantine alone left the host live on the broken generation
  until a fix-SHA arrived (2× ~20 min Nextcloud downtime, 2026-06-09). The loop now rolls
  back to the prior generation (the health-check mechanism) before quarantining. See §2.
- **Amended 2026-09-14: a quarantine names the sha's own fault** ([[press-one-run]] session 5).
  The 2026-09-13 update had a good landing quarantined twice on msa2, each needing a hand to
  clear it. **A build failure** of a sha the gate built can only be the host's (its line, disk
  or memory — the gate builds every host's toplevel): the apply keeps nix's error lines in the
  journal and retries the build, three attempts five minutes apart, before it quarantines
  ([[deploy-apply-build-error-discarded]]). **A switch onto the generation already running** —
  every prose-only sha, every post-reboot finalize — has no prior generation to roll back to:
  a nonzero switch or a failed health-check there is logged and the sha recorded applied, never
  rolled back or quarantined; the failed units still red the host by name
  ([[msa2-fstrim-activation-quarantine]]). Both live in `modules/deploy-pull/apply-lib.sh`,
  whose harness runs at build.

## Context

ADR-0008/0017/0018 put the GitOps engine *inside* GitLab: a single self-hosted runner would build images, `terraform apply`, and advance the `deploy` branch. But GitLab is itself a service deployed *by* the loop — making it both the engine **of** the loop and a subject **of** it (an ouroboros). A breaking change to GitLab, or to msa2 underneath it, would take out the very thing that ships the fix. ADR-0018 already protected the *pull* side (hosts pull `deploy` from GitHub, never in-house GitLab); this completes the principle on the *advance* side.

## Decision

Split the one-runner role into three parts, **none of which depends on the deployed estate**:

### 1. Build gate + `deploy` advance → GitHub-hosted Actions (`.github/workflows/flake-check.yml`)
- On PR and push to `main`, `nix flake check` **builds** all three host toplevels — exposed as a `checks` flake output, because plain flake check only *evaluates* nixosConfigurations, and sops-nix validates secret-key presence at *build* time. A config that can't build must fail the gate.
- On a green push to `main`, a job fast-forwards `deploy` using the built-in `GITHUB_TOKEN` (`fetch-depth: 0`, or the FF lineage can't be verified — a shallow clone is rejected "fetch first").
- **Secret-less by design:** flake check never decrypts sops (decryption happens at host *activation* with the host's own age key, never at eval/build), so no plaintext touches GitHub. Free-tier Actions covers it; add a Nix store cache to keep minutes/latency down.

### 2. Per-host convergence → the pull loop (`modules/deploy-pull.nix`)
Each host pulls `deploy` from GitHub over **SSH-over-443** (`ssh.github.com:443` — the router allows outbound 443, not 22) with its own **read-only deploy key** (sops, per host, individually revocable), every 5 min in 06:00–24:00 UTC, `ls-remote`-gated to a near-no-op when unchanged. Safety, in layers:
- the switch + health-check + rollback run in a **detached `systemd-run` transient unit** — a deploy that changes the loop's *own* unit (a nixpkgs bump, or an edit to this module) would otherwise have `switch-to-configuration` restart the loop mid-rebuild and kill it before verification (`restartIfChanged=false` is not sufficient when the script itself changes);
- **atomic build** (the toplevel builds *before* any activation — a failed eval/build cannot apply);
- **activation rollback** *(amendment 2026-06-10)* — a built commit whose **activation** fails (a unit refused to start; the ADR-0021 dbus-refusal class) is *not* atomic: the profile has moved and old units are down, so the loop rolls back to the prior generation before quarantining — never stranded live on an unvalidated generation. (For the dbus-refusal class the rollback's own activation may refuse again — best-effort, logged; no worse than a stall, and the profile pointer stays truthful.);
- per-host **health-check incl. storage gates** (sshd + mesh + ZFS `tank` import on nas/kopia, NFS automount on msa2) → **auto-rollback** to the prior generation on failure;
- **quarantine** of a bad sha so the loop doesn't rebuild it every tick;
- **per-host splay** (0/90/180 s) so a build-passing-but-runtime-broken deploy can't take all three at once.
GitHub host keys are pinned (no TOFU).

### 3. `terraform apply` → the Pi control node (`control/rpi5/`)
A Raspberry Pi 5 (Raspberry Pi OS — the estate's **one non-NixOS box**, a conscious exception) is the always-on `terraform apply` runner: on our hardware, off the estate. It holds the NetBird **admin** token (sops, decrypted by its host-key age identity) and the in-house state, and runs `manamesh-tofu` (plan/apply) + a daily drift `plan`. terraform never runs on GitHub-hosted Actions — that would put the admin token on third-party infra **and** force state off-hardware (a hosted runner isn't on the mesh, so it can't reach an in-house backend). Enrolled as `frd_me_rpi5` — **not** `admin` (no host SSH); it only needs the public NetBird API + GitHub.

### GitLab's reduced role
GitLab is now **image build + registry only** (custom services, Phase 7+) — a pure *consumer* of the loop, never its engine. A GitLab outage can never block deploying its own fix.

### Renovate
Self-hosted as a scheduled GitHub Action authed via **our own GitHub App** (`manamesh-renovate`): App-token PRs trigger the gate (the default `GITHUB_TOKEN`'s PRs would not — GitHub's anti-recursion rule), with no third-party app holding repo write. Managers: nix (flake.lock via lockFileMaintenance), github-actions (SHA-pinned), docker-compose.

## Consequences

- **The deploy path can't self-brick.** The advancer (GitHub Actions, or a human fast-forward from nixmain) and the terraform runner (Pi) both live off the estate. Recovery is always available: a manual `deploy` fast-forward, per-host NixOS generation rollback, and the NetBird dashboard as the mesh break-glass.
- **Validated under fire:** the 25.11→26.05 migration's failing live-switch was *quarantined on every host* by the loop — nothing bricked (ADR-0021).
- **Trade-offs (accepted):** two CI systems (GitHub Actions for the gate, GitLab for images) and one non-NixOS box (the Pi). Each role is simpler than the original all-in-one runner. Renovate's token-rotation is avoided by the App; the Pi's apt/standalone tooling is the non-NixOS cost.
- **Branch protection is paywalled** on Free/private repos (classic + rulesets). Not set — but the build-gate is enforced by the **workflow DAG** (`advance-deploy needs: check`), so a non-building commit can never reach `deploy` regardless.

## Alternatives considered

- **One GitLab runner does everything** (ADR-0008/0017/0018 original) — the ouroboros; rejected.
- **Terraform on GitHub-hosted Actions** — exposes the NetBird admin token to a third party and forces state off-hardware; rejected (Pi instead).
- **Hosts pull from in-house GitLab** — circular dependency (a GitLab outage blocks its own fix); rejected (ADR-0018).
- **HTTPS + PAT for host pulls** — works on 443 too, but tokens expire (rotation) and GitHub has no HTTPS deploy-token; SSH deploy keys are repo-scoped, read-only, and don't expire. Chosen.
