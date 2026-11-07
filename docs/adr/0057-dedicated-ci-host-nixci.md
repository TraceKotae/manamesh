# 57. Dedicated CI host: every manamesh workflow runs on nixci

- Status: Accepted
- Date: 2026-07-28
- Deciders: Daniel
- Amends: ADR-0024 (supersedes it — the msa2 fast-lane runner, its `pick` router, and
  the cloud floor all retire); exercises ADR-0056 unchanged (the pump's triggers move
  hosts, not shape)
- Amended: 2026-08-08 (ADR-0070 accepted) — nixci is now the architecture gate box for
  **both** GitLab instances (the `forge-gate` instance runner on forgepi's GitLab + the
  `nix`-tagged lane on msa2's, gating forgepi's and later nixci's own repo — the
  forge-runners task), beside its four Actions slots until the Actions lane retires at
  the manamesh cutover. §5's own-repo cloud CI (`ubuntu-latest`) retires at
  forge-nixci-repo: msa2 hosts *and* gates nixci's repo, so a broken runner structurally
  cannot gate its own fix. The no-code-exec-on-msa2 posture survives — msa2 registered
  no new runner (ADR-0070 §5 as revised 2026-08-08).
  **Executed later the same day** (forge-nixci-repo closed): `manamesh/nixci` lives on
  msa2's GitLab, the gate runs UNTAGGED on the `manamesh-ci` lane, and the box
  self-updates over a read-only deploy token on the mesh. Decision 5's replacement was
  *demonstrated*, not assumed — the move's last MR gated green and landed on the box
  with nixci's runner service deliberately stopped. The `ubuntu-latest` lane and the
  repo's weekly Renovate lane are gone (Renovate returns via manamesh's
  forge-train-and-bots); Decision 3's `workflow_dispatch` cloud override on manamesh's
  flake-check remains until the manamesh cutover retires it (ADR-0070 §7).
- Amended by: [ADR-0101](0101-one-press-one-order.md) (2026-11-07) — nixci joins the press's one order: it stages with every
  box and the press reboots it right after msa2, so during a press the estate's reboots reach CI
  (Daniel: *"yes nixci joins the order."*).

## Context

ADR-0056's daily shape did exactly what it was designed to do — and the bill arrived:
the rebase pump runs Renovate on every main push, every rebase re-triggers PR checks,
and the train's throughput multiplies all of it. GitHub's free Actions minutes ran out
mid-month. The measured two-week shape (2026-07-14 → 07-28) located the burn precisely:

- **flake-check: 289 runs.** Even with the `check` job on the msa2 fast lane, every run
  billed ~3 cloud-minutes for its satellites — `pick` + `tofu-check` + `sops-guard`,
  each a `ubuntu-latest` job rounding up to a billed minute — and ~20% of checks spilled
  to the cloud floor anyway (the ephemeral-runner re-registration gap), billing full
  cold nix installs. ≈ 1900+ min/month, growing with train throughput.
- **renovate: cloud-only** (~150/month pre-pump, scaling with every merge post-#630).
- **kestra-flows: cloud-only** because the validate job needs docker and the msa2
  runner is deliberately docker-less (ADR-0024's safety condition).

The structural problem: the estate's core box could never safely host the docker-bound
jobs, and the cloud fallback lane only existed because the alternative was a single
fragile runner sharing a machine with 26 pods and the host age key. Meanwhile an idle
Beelink Mini S (Intel N100, 4c/16 GB/512 GB) sat unused.

## Decision

**A dedicated CI host — `nixci` — runs every manamesh workflow job. No exceptions.**

1. **The box** (Daniel's rule: "all runs on the bee; one runner; everything serial"):
   Beelink Mini S on LAN Ethernet, NixOS 26.05, config in the **standalone repo
   `TraceKotae/nixci`** (the nixsurfer pattern gone headless: disko + nixos-anywhere +
   hand-authored hardware config), sops-in-repo secrets (ADR-0009 admin set + the
   host-key age identity staged at install), and an **unattended q10min self-update**
   (pull main → switch) instead of nixsurfer's login-consent engine. Stateless: nothing
   to back up, kopia untouched.
2. **One serial runner** (`services.github-runners.nixci`, label `nixci`): ephemeral +
   DynamicUser + masked PAT — the ADR-0024 sandbox idiom — but **WITH docker**, the
   deliberate posture inversion: on a dedicated box, the docker socket is
   root-equivalent *on a machine that holds no estate secrets and rebuilds from git*.
   That single inversion is what lets renovate (the unchanged `renovatebot/github-action`,
   native pump trigger preserved) and kestra-validate run self-hosted at all.
   runner-probe retargets accordingly: secrets must stay unreachable, docker must work.
3. **`pick` and the cloud floor are deleted.** The engineered fallback existed because
   the alternative lane was billable and the runner was fragile; the replacement is a
   `workflow_dispatch` runner override on flake-check — admin-merge, then
   `gh workflow run flake-check.yml -f runner=ubuntu-latest` re-gates main on cloud and
   advances `deploy`. `MSA2_RUNNER_LIST_TOKEN` is thereby obsolete.
4. **`advance-deploy` moves too** (no cloud exception, Daniel 2026-07-28): the repo pack
   is 3.15 MiB so bandwidth is rounding error, the ephemeral `contents:write` token has
   identical power wherever the job runs, and advance `needs` the gate jobs — a down
   nixci leaves nothing to advance from cloud anyway.
5. **The un-wedge property**: nixci's own repo CI (its flake-check gate + weekly
   Renovate) stays on `ubuntu-latest` — a config that breaks the runner must not gate
   its own fix. ~30 cloud-minutes/month, the entire residual bill. *(Retired
   2026-08-08 — the amendment note above: the property is structural now, msa2 hosts
   and gates this repo; no cloud minutes remain.)*
6. **Mesh**: host-class peer (#632) — `host_nixci` + the `hosts` aggregate, the kopia
   shape: admin → :22 and the hosts → rpi5:8080 Gatus route inherited with zero policy
   changes; no `srv_acc_*`. CI traffic itself never rides the mesh (the runner
   long-polls github.com outbound on 443).

## Consequences

- **manamesh Actions minutes → ~0.** Run count stops being a cost dimension; the pump
  and the train scale freely (ADR-0056's economics restored).
- **msa2 sheds its second code-exec agent** — the trade ADR-0024 accepted is undone:
  `manamesh.ciRunner.enable = false` (the GitOps switch drains + deregisters), module
  removal after soak. The gate loses the 32-core warm store: `nix flake check` on the
  N100 is substitution-bound (cache.nixos.org downloads) — slower than msa2's 12s,
  bounded by GbE, and irrelevant to the hourly train tick. First cold run and Friday
  nixpkgs bumps are minutes of download; timeout raised to 45.
- **Availability**: nixci down ⇒ checks queue (per-ref concurrency self-cleans), the
  train pauses, break-glass dispatch covers urgent merges. CI now survives estate
  outages — and estate reboots/reaps no longer touch CI.
- **Serialization**: a main-push run's four jobs execute back-to-back (~2-4 min); a
  7-PR pump burst re-greens in ~10-15 min — inside the hourly tick, same
  queue-beats-overflow philosophy as the 0024 amendment.
- **Watch items**: Docker Hub lookups now originate from the home IP (shared with
  pin-bot/GitLab budgets; hostRules auth if 429s appear). Renovate's GitHub cron drift
  is unchanged and remains harmless (renovate.yml's own analysis).
- **Horizon** (named, not decided): the GitLab runners could follow, taking the last
  code-exec agent and the docker-socket surface off msa2 entirely.

## Verification

The flip PR's own checks ran on nixci (pull_request workflows use the PR's definition);
the post-merge main-push cycle proved gate → FF `deploy` → pump renovate run end-to-end
on the box, and runner-probe holds green.
