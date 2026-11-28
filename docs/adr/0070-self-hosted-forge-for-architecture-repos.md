# 70. Self-hosted forge: architecture repos move to GitLab EE on a dedicated Pi

- Status: Accepted (2026-08-08)
- Date: 2026-08-06
- Deciders: Daniel
- Amended by: [ADR-0074](0074-aarch64-builder-and-cache.md) (2026-08-17) — §6's premise
  *"msa2 is x86_64 and cannot build an aarch64 toplevel"* is retired: binfmt makes it one
  option, and msa2 becomes the estate's aarch64 build bench. §6's **conclusion** stands
  unchanged — the gates stay eval-only, because a build gate is not what the builder is for.
  §6's corollary *"harmonia serves x86_64 only (ADR-0060, deliberately not extended)"* was
  never in ADR-0060, which says nothing about architecture; 0074 extends the cache to both
  Pis for exactly what no other cache serves.
- Revised: 2026-08-08 — cutover planning session: §7's page named as a hook to build, §8
  becomes native push-mirroring instead of plain deletion, the endgame becomes
  archive-then-delete. Decisions recorded in [[github-exit]]'s log. Later the same day:
  §4/§5 runner topology revised — nixci becomes the sole architecture gate box, the
  msa2 forge-runner is not built (simplicity over runner redundancy; Daniel).
- Revised: 2026-08-08, scope session (post-[[forge-runners]]): `nixsurfer` + `meglaptop`
  reclassified out of the exit — personal device repos that stay GitHub-native (§3/§4) —
  and §5's parked corner closes: `nixci`'s repo is hosted **and** gated by msa2, the one
  deliberate exception to nixci-gates-all (self-gating circularity; Daniel). Recorded in
  [[github-exit]]'s log.
- Amended 2026-09-04 — **§5: the gate runner's job image is nixci's own nix build, and
  its `/nix` volume is a cache the box owns** ([[gate-image-nix-cache]], session 35 of
  [[estate-nix-native]]). The paragraph under §5 records it.
- Amended 2026-09-14 — **§5: manamesh's `flake-check` builds with its own repo's
  `nixVersions.latest`, not the image's nix** ([[gate-realisation-memory]],
  [[press-one-run]] session 1). The second paragraph under §5 records it.
- Amended 2026-11-15 — **§5: every check manamesh's gate builds keeps its root, taken from the
  check's own log** ([[gate-keeps-check-results]], [[flake-check-evaluates-once]], session 1 of
  [[nixci-improvements]]). The third paragraph under §5 records it.
- Amended 2026-11-22 — **§5: every gate's flake check builds every check, on its own repo's
  `nixVersions.latest` with `--print-out-paths`** ([[gates-build-every-check]], session 7 of
  [[nixci-improvements]]). The fourth paragraph under §5 records it.
- Amended 2026-08-09 — **workstation forge auth is `glab` + the OS keyring** (Daniel's
  call, at the first post-cutover clone). The cutover notes had recorded "no long-lived
  forge PAT exists by design"; that posture is deliberately replaced, because after the
  cutover the forge is the ONLY way to ship and minting a throwaway token per session is
  friction on every change. A durable `daniel` PAT (`api` + `write_repository`, expires
  2027-08-01) lives in the OS keyring via `glab auth login --use-keyring` — not in
  `~/.config/glab-cli/config.yml`, which holds only `use_keyring: "true"`. Git reaches it
  through `credential.https://forge.manamesh.org.helper = glab auth git-credential`,
  preceded by an EMPTY helper entry that resets the chain — the `gh`/github.com pattern
  already on the box. Two traps this closes, both hit for real:
  (a) **libsecret will happily serve the wrong forge identity.** It had captured
  `kopia-deploy-pull` — a HOST deploy token — as the workstation's ambient forge
  credential, because a git command ran with that token in the URL and git's helper chain
  stores on success. Read worked, pushes would not have, and a rotation of kopia's token
  would have broken the workstation for no visible reason. Erased; the empty-first chain
  is what keeps it from recurring.
  (b) **`glab` subcommands need `GITLAB_HOST=forge.manamesh.org`** from a forge clone —
  glab's default host is msa2's instance, and per-repo `glab config --local` is not
  supported. Git fetch/push need no env var (the helper is URL-scoped); only `glab` does.
  **Not yet declarative**: NixMain's `~/.config/git/config` is home-manager-generated and
  read-only, and NixMain is not configured from this repo, so the helper currently lives
  in the clone's local `.git/config`. The global entry belongs in NixMain's own config
  beside its existing `gh auth git-credential` line.
- Amended 2026-08-10 — **the forge pair's update owner is decided**
  ([ADR-0071](0071-touch-driven-update-ownership.md)): a second, press-fired Renovate
  lane on msa2's instance covers `manamesh/forgepi` + `manamesh/nixci` — automerge below
  an attend line that keeps `gitlab-ee` version moves human, `gitlab-runner` from a
  nixpkgs-unstable override in nixci (stable's ceiling is 18.11.3 against 19.x servers),
  and a skew watcher enforcing the server↔runner pairing this ADR never stated. Closes
  the "no bot reaches this GitLab until forge-train-and-bots" interim recorded in the
  forgepi repo.
- **This ADR amends** ADR-0018 and ADR-0020 (their category ban on an in-house forge in
  the deploy path), ADR-0024/ADR-0057 (the cloud un-wedge lane), and ADR-0025 (the
  mirror retires). It extends ADR-0062 (the aarch64 standalone-repo pattern) to a second
  Pi. **Accepted 2026-08-08** (Daniel): the Verification condition was met the same day —
  `wallpi` serves from forgepi with its gate green on nixci and its self-update
  converging from the forge (the forge-fleet-repos task). The amendment notes on
  0018/0020/0024/0025/0057 landed with acceptance; from here the ADR is immutable and
  later refinements arrive as dated amendment bullets.
- Amended 2026-08-31 — **the `glab` host trap inverted, and this ADR's own "not yet
  declarative" note closes** (measured at a fresh clone on NixMain). Trap (b) above rests
  on two claims that no longer hold. *glab resolves the host from the current repo's
  remote*: with `GITLAB_HOST` unset, `glab api projects/1` answered from the forge in
  `repos/forge/manamesh`, from msa2's instance in `repos/gitlab/forgepi` (404 for id 1 —
  and `projects/manamesh%2Fforgepi` returned that instance's `web_url`), and from a
  non-repo cwd fell back to gitlab.com and failed *Unauthenticated* — loud, not wrong.
  *And there is no configured default to fall back to*: `~/.config/glab-cli/config.yml`
  sets no top-level `host:`. Per-repo glab config is supported now (1.99 writes the
  repo's `.git/glab-cli/config.yml` unless `--global`), but it lives inside `.git/`, so
  it dies on every re-clone — not a mechanism to rely on. The trap therefore reversed
  direction: **the devShell's `export GITLAB_HOST=forge.manamesh.org` had become the
  thing sending cross-repo calls to the wrong instance** — inside that shell, `glab api
  projects/1` from the forgepi clone answered from the FORGE. The export is removed
  (`flake.nix`); resolution-by-remote is the mechanism, and a one-off against the other
  instance passes `GITLAB_HOST` inline. Separately, the 2026-08-09 amendment's
  "**Not yet declarative**" note is now **closed**: the URL-scoped helpers for both
  manamesh forges and github — each with the empty-first entry that resets the chain —
  live in NixMain's home-manager `~/.config/git/config`, which is why this clone reached
  both instances with no local config at all (`git fetch` against the forge, `git
  ls-remote` against msa2's instance, both clean).
- Amended 2026-10-14 — **§5 and §7: nixci is reached over the mesh or at its console, no
  longer over the LAN** ([[host-lan-accept-list]], session #2 of [[lan-topology-rework]]).
  The paragraph under §7 records it.
- Amended 2026-10-28 by [0096](0096-estate-lib-shared-code-imported.md) — **§4's one exception:
  forgepi takes an input from the forge it hosts**, `architecture/estate-lib`, the code the repos
  share (Daniel: *"7. A"*). Its build needs the forge only when that pin moves, which happens only
  while the forge is up; a builder that has lost the files while the forge is dark reads a clone
  instead (`--override-input`, forgepi's README). The repo is public, so the `architecture` group
  is too; its other projects stay private. **Withdrawn the same day by 0096's amendment** (session #35 of
  [[press-runs-itself]]): forgepi's gate starts each job on an empty store, so a dark forge would
  have failed every forgepi pipeline; forgepi and nixci read estate-lib's copy on msa2's GitLab
  instead, which the forge's push mirror writes, and §4 holds without an exception.
- Amended 2026-10-21 — **§3's device carve-out takes `megbook`**, mum's new laptop and
  `meglaptop`'s successor ([[meglaptop-omnibook]]): `TraceKotae/megbook` is GitHub-native like the
  two before it, and the `manamesh-renovate` App is installed on it. `meglaptop` leaves the
  carve-out when its repo is archived at the Yoga's decommission ([[meglaptop-decommission]]).
- Amended 2026-11-09 — **§2: the forge's box is forgebee, a Beelink MINI-S13 (x86), no longer a
  Pi** ([[forge-beelink]], [[forge-on-beelink]]). forgepi's NVMe drive kept leaving its bus, and
  Daniel replaced the box with an x86 mini PC *"basically another nixci box"*. The pod is the
  same — GitLab EE omnibus in a container, so §2's reason holds: the host OS stays almost
  irrelevant to the forge. It moved by GitLab's documented server move, a full `gitlab-backup`
  restored onto the same version (Daniel: *"yes"*; PostgreSQL's own files do not cross from
  aarch64 to x86 safely — `char` signedness), and the sidecar's NetBird state was carried, so the
  forge kept its peer `forge` and its mesh address. **§4 holds as written**: the box's config is
  `manamesh/forgebee` on msa2's GitLab, gated on nixci. §2's Pi specifics (ADR-0062's pattern, the
  vendor kernel, the image built on the Pi) and §6's eval-only gate no longer describe the forge's
  box: forgebee is installed by nixos-anywhere from NixMain like nixci, and its gate evaluates an
  x86 system. **§10**: the kopia source is `root@forgebee:/var/lib/gitlab`; forgepi's snapshots stay
  as history. forgepi hosts nothing and retires later; the press lands forgebee from
  [[forgebee-in-the-press]] on (ADR-0101).
- Amended 2026-11-26 — **§9: what GitHub keeps holding, after the account's audit**
  ([[github-credential-audit]]; the keep list is Daniel's): the device repos `nixsurfer` and `megbook`
  and the ledger both write, `fleet-logs`; five deploy keys — each device's read of its own repo,
  msa2's nixcache read of `nixsurfer`, and each device's write to the ledger; the `manamesh-renovate`
  App on exactly those two repos, with the two private keys their secrets hold; and the admin
  stations' `gh` login. `manamesh-pinbot` is deleted, and `meglaptop` stays archived. The archived
  `manamesh`, `nixci` and `wallpi` were deleted on 2026-08-31 (Daniel: *"deleted on purpose"*), ahead of
  [[kopia-offsite-second-box]]: the free off-estate copy the Consequences count as lost is gone until
  that box exists. The read-only token of [[github-read-only-token]] joins the list when it lands.
- Amended 2026-11-28 — **the forge protects `deploy`, not only `main`; §8's mirror carries it**
  ([[deploy-gate-only]]; Daniel: *"D2 a"*). Every box builds what `deploy` names and only the gate
  was meant to move it, but the forge protected `main` alone: any Developer — `image-ident`'s `api`
  token among them, which every merge request pipeline touching a compose file holds — could push or
  force-push `deploy`. It carries a rule of its own now: push Maintainers, merge No one, no force
  push. Fired the same day on a throwaway project before it was set here: a pipeline's job token
  still fast-forwards the branch when an Owner or a Maintainer started the pipeline (Daniel's or an
  agent's merge, the press's bot) and is refused when a Developer did; a Developer token is refused
  by git and by the commits API, `force` included; a force push is refused even to an Owner.
  **Left open, and accepted** (*"D2 a"*, over a deploy key the rule would name alone, which needs an
  SSH door into the forge): any job of a pipeline Daniel, an agent as Daniel or the press starts — a
  merge request's own CI runs before review — and every Maintainer or Owner credential, the press's
  `update-press` and the stations' logins among them; ADR-0020's hand fast-forward stays the second
  advancer. Maintainers can still remove the rule — the free tier cannot say who unprotects — so
  Gatus reads it every ten minutes (`forge-deploy-rule`), and the boxes keep a half of their own: a
  `deploy` that is not a fast-forward of what a box applied is never built (ADR-0008's amendment of
  the same day). **§8:** the push mirror carries protected branches only, so `deploy` now reaches
  `manamesh/manamesh` on msa2's GitLab beside `main`; there it starts no job — the root CI runs
  `landing:render` on `main` alone and its diagnostics by hand — wakes no hook, since msa2's ci-poke
  listens to pipelines and jobs, and is read by nothing.

## Context

CLAUDE.md's no-third-party posture governs *services*: mesh-only, TLS on estate hardware,
nothing on WAN. It has never governed the repo itself. Five architecture repos —
`manamesh`, `nixci`, `meglaptop`, `nixsurfer`, `wallpi` — live on github.com, where GitHub
both stores the estate's source of truth and gates every deploy into it. Daniel's call
2026-08-04: a **full exit**, not a mirror. This ADR settles the shape. (Revised
2026-08-08: the exit's boundary is the *estate* — `nixsurfer` and `meglaptop` are
personal device configs and stay on github.com; see §3.)

The blocker was our own architecture. ADR-0018 forbids hosts pulling `deploy` from
"in-house GitLab"; ADR-0020 names it the ouroboros and reduces GitLab to image-build +
registry precisely to break the circle — a forge deployed *by* the loop must not be the
engine *of* it.

Measured in the checkout, 2026-08-06:

| | |
|---|---|
| GitHub Actions to replace | **749 lines** — manamesh 472 (5 workflows), nixci 77, meglaptop 85, nixsurfer 82, wallpi 33 |
| GitLab CI already authored here | **1,286 lines** — 12 `.gitlab-ci.yml` files plus `ci/recording-*.yml` |
| every repo we own, packed | 265 MB (`manamesh`: 5.0 MB over 919 commits) |
| hosts on the pull loop | 3 — msa2, nas, kopia, each holding a `github_deploy_key` in sops |
| msa2's live GitLab | `gitlab/gitlab-ee:19.2.1-ee.0` + a runner pod on its own CI network |

## Decision

### 1. The invariant — a relationship ban, not a category ban

> **No component hosts or gates the architecture that controls it.**

This replaces ADR-0018/0020's rule that hosts must never pull from an in-house forge. That
ban was always a *proxy* for the relationship it was trying to prevent, and it
over-forbids: a forge that the deploy loop does not deploy is not an ouroboros, whatever
its brand or address. Stating the relationship directly is both stricter (it also catches
a runner gating its own host, which the old rule missed — the reason ADR-0057 moved CI off
msa2) and permissive enough to allow this migration without carving an exception.

### 2. The forge — GitLab EE omnibus, in a container, on `forgepi`

A dedicated Raspberry Pi 5 (8 GB, NVMe), separate from `githubpi`, running **NixOS
aarch64** with GitLab EE as an **omnibus container** — the estate's standard pod mold
(ADR-0003/0007), the same image family msa2 already runs.

Deliberately **not** NixOS's `services.gitlab`: that is not omnibus — different units,
different upgrade surface — so the operational knowledge we actually have would not
transfer. Running the container makes the host OS almost irrelevant to the forge, which is
what lets two years of Daniel's omnibus-on-Pi experience (arm64 EE, under Raspberry Pi OS)
carry over intact.

The host follows **ADR-0062's wallpi pattern**, which already solved aarch64 NixOS on a Pi
5: standalone repo (out-of-flake), `nixos-raspberrypi` vendor kernel for NVMe boot,
image built on the Pi under an RPi OS SD system and `dd`'d across — no nixos-anywhere,
because kexec is broken on Pi kernels.

### 3. Scope — architecture repos only

`forgepi` holds the repos the **estate's** deploy loop converges on — `manamesh` and
`wallpi` — except where hosting there would be circular: `nixci`'s repo and `forgepi`'s
own config live on msa2's GitLab instead (§4). Revised 2026-08-08: `nixsurfer` and
`meglaptop` are **not estate architecture** — personal device configs (Daniel's Surface,
mum's laptop) that stay on github.com, GitHub-native on purpose: gates and weekly
Renovate-with-automerge on `ubuntu-latest` free minutes (already their live shape), the
mesh deliberately kept out of their deploy path. The devices remain mesh *peers*; the
mesh is just never load-bearing for their convergence. What moves is a fraction of the
measured 265 MB, onto a near-idle box. Everything else — recording pipelines, daily
notes, and every other larger workload — **stays on msa2's GitLab**, which also keeps the
42 GB registry and the image-build CI. The Pi is not a general forge and must not become
one; msa2 and the NAS are what the bulky work is for.

### 4. Topology

| Repo | Hosted on | Gated by |
|---|---|---|
| `manamesh` (msa2, nas, kopia) | forgepi | nixci |
| `wallpi` | forgepi | nixci |
| `nixci` | **msa2 GitLab** (revised 2026-08-08) | **msa2** — untagged build lane; the one exception to nixci-gates-all |
| **`forgepi`'s own config** | **msa2 GitLab** | **nixci** (project runner; was msa2 — revised 2026-08-08) |
| `meglaptop`, `nixsurfer` | **github.com — stays** (device carve-out, 2026-08-08) | GitHub-hosted runners (`ubuntu-latest`; already true today) |
| recording pipelines, notes, larger work | msa2 GitLab | msa2 |
| custom images → registry | msa2 GitLab | msa2 |

The two GitLab instances are each other's fallback: neither hosts the repo that controls
it. `forgepi`'s config is therefore a **standalone repo on msa2**, not a `control/`
directory inside `manamesh` — the `control/rpi5` and `control/rpi3-reaper` precedent
cannot be followed here, because `manamesh` will live on the very box being configured.
`nixci`'s repo joins it there for the same class of reason (decided 2026-08-08, closing
§5's corner): gating it on nixci's own runner would be exactly the "runner gating its own
host" case the invariant names, so msa2 hosts *and* gates it — the one deliberate
exception to "all architecture gates on nixci".

### 5. Runners — revised 2026-08-08: one gate box, no new agent on msa2

Daniel's call (simplicity over runner redundancy, superseding the same-day
msa2-primary idea and the original mutual-fallback design): **nixci runs the
architecture gate for both instances** — an instance runner registered to forgepi's
GitLab (every architecture repo hosted there) and a project runner registered to msa2's
GitLab scoped to `manamesh/forgepi` (the one architecture repo living beside the
workloads). **msa2 registers nothing new**: the earlier §5's nix-only msa2 runner is not
built, ADR-0057's no-code-exec-on-msa2 posture survives intact, and the existing
image-build runner pod keeps its docker surface and its scope (workloads and images,
minus the forgepi gate) unchanged.

The accepted trade, with §7's eyes: **no mutual runner fallback** — forge gates pause
while nixci is down. Recovery is §7's manual path: nixci is a LAN-reachable box
(`nixos-rebuild switch --rollback`), and an Owner override-merge exists on the forge.

That corner closed 2026-08-08 (Daniel): `nixci`'s repo is hosted beside `forgepi`'s
config on msa2's GitLab and gated by msa2's untagged build lane (invariant-clean, the
#930 precedent). Self-gating was rejected — "a runner gating its own host" is exactly
the case the invariant names. Execution: [[forge-nixci-repo]].

**Amendment 2026-09-04 — the job image and the volume** ([[gate-image-nix-cache]]). The
runner's job image was a digest-pinned `nixos/nix` typed in two homes (nixci's runner
config and every gated repo's CI file) over a persistent `/nix` volume keyed to the pin.
Measured the first time the press moved the gate file's copy: docker had seeded the volume
from the first image that mounted it, the volume hid the moved image's own store, and
eleven gate jobs died at gitlab-runner's shell probe with `shell not found`. Decided
(Daniel): **the job image is nixci's own nix build** — `forge-gate:nix`, a root layer
only, static busybox, bash and nix copied outside `/nix`, the official image's nix.conf
contract kept, no git (a gate job takes every tool from its repo's nixpkgs via `nix shell`)
— docker-loaded on the box at every converge under a fixed tag, both runner entries
defaulting to it, so its nix version is nixci's `flake.lock` and moves with every press;
**the gated repos name no image** (manamesh, wallpi, watchpi, buildpi, forgepi — a job
that names none gets the runner's default; the fence admits `forge-gate*` and, once every
repo had dropped its line, no longer admits `nixos/nix*`, so a pinned job is refused by
name); **the volume is a cache and nothing else** — created non-empty by the box so no
image can seed it, a root per manamesh pipeline for the toplevels the gate built, the
newest six kept, `nix-collect-garbage` weekly through the loaded image, deferring behind a
live job, one receipt; no Gatus row — a failed run is a failed unit on `hosts_nixci`, a
dead timer a publisher fact. nixci's own gate stays on msa2's lane with its hand pin
until that lane loads the image ([[nixci-own-gate-loaded-image]]). The same seed premise
sits under msa2's edgewalk lane volume, its own task ([[edgewalk-nix-volume-seed]]).

**Amendment 2026-09-14 — the nix that builds manamesh's gate** ([[gate-realisation-memory]]).
The image's nix is nixpkgs' default `nix`, and on 2026-09-13 that default, 2.34.8, was
OOM-killed at 11 GiB under the 12g cap in a nine-day bump's first `flake-check`, with 1843
derivations to build. The cause is nix 2.34's build scheduler, not the size of the work:
each time a build finishes it wakes every derivation waiting for a build slot, and each wake
that finds no slot holds memory until that derivation builds, so memory grows with
derivations-to-build × builds-finished (NixOS/nix#15611 fixed it in 2.35). nixpkgs keeps its
default `nix` on 2.34 in both `nixos-26.05` and unstable, and no public cache carries a
static 2.35, so the image cannot move without nixci compiling nix. Decided (Daniel):
**`flake-check` builds with manamesh's own `nixVersions.latest`** — the rule every other gate
tool already follows (a job takes its tools from its repo's nixpkgs), extended to the nix
that builds. The image's nix keeps its one home in nixci's `flake.lock` and runs every other
job; both versions write the volume's store (schema 10). `latest` is never older than the
default, so it moves with the press and needs no return; the job prints the nix it ran and
its container's `memory.peak`. The measurements are the task's Log.

**Amendment 2026-11-15 — every check keeps its root** ([[gate-keeps-check-results]],
[[flake-check-evaluates-once]]). The 2026-09-04 paragraph has `flake-check` root the three
toplevels it built, so nixci's Monday collection deleted every other check's result and the
first merge request after it ran them all again — 105 derivations in 1565 s on 2026-10-19, where
91–157 s was usual. Daniel, that day: *"yes keeping the tests makes sense or they will just be
rebuilt without reason"* — so **the gate roots every check it built**, the three systems among
them, each as `gcroots/gate/<sha>/<check>`. A finished check is mostly an empty file: the 77
outputs beyond the three systems took under 1 MiB together on 2026-11-15. The roots come from the
check's own log — the pairs `nix flake check` prints, which merge-watch already reads — so finding
them evaluates nothing, where the step before evaluated the three systems a second time, 44 s a
run. `ci/gate-roots.sh` refuses, red, when the log names less than it should, and
`ci/gate-roots.nix` fires each refusal in the gate. The newest six pipelines' roots stay kept.

**Amendment 2026-11-22 — every gate builds every check, on its own repo's nix**
([[gates-build-every-check]]). Since nix 2.32 `nix flake check` builds only the checks it finds
missing, and a check whose result a cache offers is not missing to it: nix counts the check passed
on the cache's word, its signature unchecked. Every gate asks msa2's cache first (ADR-0102 decision
2), so a check msa2 had built passed without running — nixci's own gate passed its runner pin on
msa2's build in all 18 of its runs from 2026-11-14 to 2026-11-22. manamesh's `flake-check` builds
every check with `--print-out-paths` since that day (ADR-0102's amendment of it); the image's nix,
2.34, has no such flag. Decided (Daniel, *"3 b as recommended"*): **every other gate — estate-lib's,
forgebee's, wallbee's and probepi's on nixci, nixci's own on msa2 — runs its flake check on its own
repo's `nixVersions.latest` with `--print-out-paths`**: the 2026-09-14 rule, extended from
manamesh's gate to every gate. The image's nix and the hosts' stay as they are. None of those gates
keeps a check's result, and by Daniel's call that day none gets a witness of its own: a later nix
that stopped building every check under the flag would pass silently there. manamesh's
`gate-roots` refuses an output its store lacks, under the nix the repos that pin nixpkgs share;
estate-lib commits no lock and runs the release's newest, so it would meet such a nix first.

### 6. Gates for aarch64 hosts are eval-only

msa2 is x86_64 and cannot build an aarch64 toplevel — and does not need to. ADR-0062
already settled this: `nix flake check` **evaluates** `nixosConfigurations.<pi>` cross-arch
on an x86 runner just fine, catching removed/renamed options; the build gate is the Pi's
own atomic `nixos-rebuild switch` plus generation rollback. `wallpi`'s existing 33-line
workflow is the template — it ports to `.gitlab-ci.yml` and points at the msa2 runner.

Corollary, inherited from ADR-0062: **the Pi never compiles.** msa2's harmonia cache serves
x86_64 only (ADR-0060, deliberately not extended), so forgepi substitutes from
cache.nixos.org and `nixos-raspberrypi.cachix.org`. Its closure stays small — base NixOS,
container runtime, netbird, sops — precisely because GitLab is a container.

### 7. No cloud un-wedge lane

Daniel's call, 2026-08-06. ADR-0057 §5 kept nixci's own repo CI on `ubuntu-latest`, and
flake-check kept a `workflow_dispatch` override to `ubuntu-latest`; both are third-party
compute and both go away. What replaces them:

- **Alert loudly.** A failed pipeline pages through Gatus → ntfy + email (ADR-0033); the
  alerting plane runs on `githubpi` and is independent of both forges. Retry where a retry
  is honest, then alert on repeat failure.
- **Recovery is manual and already blessed.** ADR-0020 names two advancers: Actions, "or a
  human fast-forward from nixmain". That path needs no third party and survives untouched.
  A wedged runner is a LAN-reachable box: `nixos-rebuild switch --rollback`.

The "alert loudly" half is a hook to *build*, not an existing wire — nothing today
connects pipeline verdicts to the alerting plane. The forge being a mesh peer is what
makes it buildable: a project webhook (or an `on_failure` job) can reach ntfy directly,
which GitHub never could. It ships with the gate port ([[forge-manamesh-gate]]).

The accepted trade: an unattended escape hatch becomes an attended one. `[[verify-break-glass-path]]`
records that the outgoing lane had **0 dispatch runs in 300** — it was never exercised, so
what is being given up is a hatch of unproven value.

**Amendment 2026-10-14 — the way in, without the LAN** ([[host-lan-accept-list]]). §5 and
this section call nixci *a LAN-reachable box*, recovered with `nixos-rebuild switch
--rollback` over that path. It no longer is one: nixci takes the mesh's port from the LAN
and nothing else, as every estate box does from that day (ADR-0068 #6). The path was
already gone in practice — measured that day from the management LAN, nixci's sshd on the
isolated guest Wi-Fi did not answer, and its journal held no LAN login after its install. **Daniel, 2026-10-14:** *"Nixci needs a physical way in though."* So root logs
in at nixci's console with a password and nowhere else: sshd refuses root and every
password. The same password opens rescue and emergency mode, which a locked root had made
dead ends. Its yescrypt hash is a sops secret in nixci's repo (`secrets/console.yaml`,
rendered before users exist); the passphrase is Daniel's alone. A wedged runner is
recovered **over the mesh**, or **at its console** — root's login, or an older generation
from the systemd-boot menu, which needs none — or from Daniel's bootable USB stick, which
mounts its ext4 root. The login was accepted without a keyboard test (Daniel: *"i have
another backdoor into nixci which is a bootable usb stick. we will accept without
testing."*); the box holds root's hash and the console's getty, read back the day it
landed. The Pis keep no console login (Daniel: a Pi is repaired from its drive on another
machine); msa2, nas and kopia take nixci's shape in ADR-0068 #8 ([[flake-host-console]]).

### 8. What retires — revised 2026-08-08

ADR-0025's mirror **unit** (`hosts/msa2/gitlab-mirror.nix` and its 5-minute timer) exists
because "GitLab is mesh-only, GitHub can't push to it"; the unit is deleted. The mirror
*relationship* survives, because msa2's `manamesh/manamesh` project is load-bearing
beyond source delivery: its pushes are what trigger the image-build and pin-bot pipelines
(ADR-0017/0031), and obsidianai's infra profile reads it with a Reporter token
(ADR-0034). The replacement is GitLab-native **push-mirroring** — the forge mirrors
`manamesh` to that project, free tier, protected branches only — so every consumer keeps
working untouched and the estate deletes code instead of porting it. Semantics shift from
deployed-HEAD to merged-HEAD (both gate-passed; branch-scoped mirroring preserves "an
unmerged branch never builds"). That mirrored pushes trigger pipelines on the receiving
instance is a named unknown, drilled at [[forge-prove-throwaway]].

**The unit's second job survives — as a watcher (2026-08-09).** The push unit also *was*
the estate's only mirror-health signal: it failed loudly, `health-publisher` counted the
failed unit, and Gatus paged. Deleting it outright would have removed that signal, and a
dead mirror is silent by construction — it breaks no deploy, it just stops the image-build
and pin-bot pipelines (ADR-0017/0031) and starves obsidianai's infra profile (ADR-0034).
So `hosts/msa2/gitlab-mirror-watch.nix` replaces it: same file, same guards, same loud-
failure path, minus the push — it compares the forge's `main` to the target's and fails
only when they stay apart across a full 20-minute window.

The obvious shape — a Gatus check on `GET /projects/:id/remote_mirrors` beside
`forge-gate-manamesh` — was **rejected on measurement**, not on taste. That endpoint needs
**Maintainer**: Reporter+`read_api` and Reporter+`api` both return 401, Maintainer+`read_api`
returns 200. And a Maintainer+`read_api` token on the project reads every project CI/CD
variable back in plaintext, masking notwithstanding (verified against `RENOVATE_TOKEN` and
`RENOVATE_GITHUB_COM_TOKEN`). Gatus runs on the rpi5 control node — the outside observer
that holds read-only Reporter reach by design (ADR-0033) — so that check would have put a
forge-write and a github.com credential on the one box whose whole premise is that it can
only read. The watcher runs instead on msa2, which already holds deploy-grade secrets, and
mints no new reach at all: it reuses deploy-pull's read-only forge deploy token on one side
and, on the other, the same `monorepo-mirror` token the forge pushes the mirror with.

**The mirror went live 2026-08-09** as remote-mirror id 3 on `architecture/manamesh`:
`only_protected_branches: true`, `keep_divergent_refs: false`, target
`manamesh/manamesh`. Only `main` is protected on the forge, so `main` is the only ref the
mirror carries — `deploy` does not appear on the target and nothing there needs it. The
push credential is `monorepo-mirror`, the retiring unit's own token, reused rather than
replaced: the `Daniel` account is only **Reporter** on the target project (`root` owns it),
so minting a fresh purpose-named token needs the admin path in `app/gitlab/README.md`, and
one credential doing exactly the job it was named for beats a duplicate. The cost is a
two-consumer rotation, recorded there.

### 9. What GitHub keeps doing — forever

The estate stops **hosting** on GitHub. It does not stop **consuming** GitHub: `nixpkgs` is
`github:NixOS/nixpkgs` and the Pi pattern needs `github:nvmd/nixos-raspberrypi`. "GitHub
holds nothing" is about our repos, never about upstream package sources.

And two things GitHub keeps doing by choice (2026-08-08): **hosting the two device
repos** — `nixsurfer` and `meglaptop`, outside the estate boundary (§3) — with the
`manamesh-renovate` App surviving descoped to exactly those two, and msa2 keeping its
read-only nixcache deploy key for `nixsurfer` (ADR-0060's prebuild keeps consuming a
repo that stays; the cache is never in a deploy path by that ADR's own invariant).

### 10. Backups

forgepi joins msa2's orchestrated kopia window (ADR-0011) via `modules/kopia-client.nix`,
which applies now that the box is NixOS. Backup is **stop → snapshot → start**, never local
`gitlab-backup` tarballs — those would double DB+repos on disk for no benefit. This needs a
mesh policy from forgepi to the kopia repo.

## Consequences

- **The estate's source of truth sits on owned hardware.** The no-third-party posture now
  reaches one layer above services.
- **The invariant is enforceable where the old ban was not.** "No self-gating" is a
  property you can check per repo; "no in-house GitLab" was a brand check that both
  under- and over-fired.
- **Deletions outnumber additions in several places**: ADR-0025's mirror unit, the cloud
  un-wedge lane, the `manamesh-pinbot` GitHub App (`manamesh-renovate` survives descoped
  to the two device repos — §9), three `github_deploy_key` entries, and the pin-bot's
  cross-forge hop (msa2 and forgepi are one API family, one `glab`).
- **Two GitLab instances to operate and update.** Accepted: their roles do not overlap, and
  merging them would either put 42 GB of registry on a Pi or put the source of truth on a
  box the loop deploys.
- **A second aarch64 Pi**, with ADR-0062's costs attached: manual commissioning, a Cachix
  trust entry, and a `nixos-raspberrypi` input pinned to a `nixos-26.05` branch — a second
  upstream to track beside nixpkgs.
- **The free off-estate replica is lost.** GitHub has been a no-cost off-site copy of every
  repo; kopia covers forgepi but kopia is on-site. This lands squarely on
  `[[kopia-offsite-second-box]]` and is the migration's one genuine regression in
  durability. Sequenced accordingly (2026-08-08): [[forge-cut-github]] only **archives**
  — read-only, credential-free — and deletion waits for the off-site box
  ([[github-delete-archives]]), so the frozen replica holds the DR floor until it is
  replaced.
- **A wedge now needs a human.** Bounded: hosts stay on the last good `deploy`, quarantine
  and rollback are local and need no network, and git is replicated to every host checkout,
  nixmain and the workstation — so a dead forge costs deploys, not data.
- **The Pi becomes a deploy-loop client of msa2's GitLab.** A broken msa2 pauses
  forge-config updates while forgepi keeps serving git off its running generation. This is
  the one place the old ADR-0018 wording is literally violated, and the invariant is what
  permits it: msa2 does not gate itself here, and forgepi does not gate itself either.
- **Agent ergonomics move from `gh` to `glab`** — the update train, `ci-stats`, and the
  ADR-0059 trio are `gh`- and `api.github.com`-shaped today. This is the least-trodden path
  in the plan and is deliberately sequenced last.

## Alternatives considered

- **Forgejo.** Genuinely close. First-class NixOS module, official arm64, one Go binary,
  and Actions that run GitHub-workflow syntax — which would let most of the 749 lines port
  rather than be rewritten. It lost on four counts: this repo already authors **1,286 lines
  of GitLab CI against 749 of Actions**, so GitLab CI is the language the estate speaks
  more fluently; two years of operating omnibus beats a forge we have never run; `glab` is
  mature where `tea`/`fj` are not, and agent ergonomics is the plan's weakest link; and the
  "free port" is not free — `actions/create-github-app-token` (Renovate's auth) cannot work
  off GitHub on *any* forge, while the gate jobs are mostly `run:` shell bodies that
  transfer verbatim into `script:`.
- **GitLab via NixOS `services.gitlab`.** Not omnibus: different units, different upgrade
  surface, a large Rails closure on aarch64. The "we already run it" advantage evaporates
  precisely where it would be needed. Rejected.
- **No forge — bare git plus a `post-receive` hook.** The ladder's first rung, and origin
  plus `deploy`-advance really are trivial without a forge. Rejected on Daniel's hard
  dependency: the gates (`nix flake check`, tofu validate, sops-guard, gatus-config,
  tasks-lint) are the estate's safety boundary and they belong in a pipelines ecosystem,
  not in hand-rolled hooks.
- **The forge on msa2.** The ouroboros, unchanged: msa2 is deployed by the loop. Rejected
  by the invariant.
- **Retiring msa2's GitLab entirely** and replacing the registry with a plain OCI registry.
  Attractive on paper — one instance instead of two — but msa2's GitLab also holds the
  non-architecture repos and the larger workloads the Pi is deliberately not for. Rejected
  2026-08-06.
- **Mirror only, keeping GitHub as origin.** Rejected 2026-08-04: a full exit is the point.
- **Keeping a hosted-cloud un-wedge lane.** Rejected 2026-08-06 — see §7.

## Verification

Realization is decomposed across `[[github-exit]]`'s children, each of which carries its
own outcome verification. This ADR moves to **Accepted** when the first architecture repo
serves from forgepi and its gate runs green on an estate runner.

**Met 2026-08-08** — `wallpi` (forge-fleet-repos): hosted at `architecture/wallpi` on
forgepi, gate pipelines green on nixci's `forge-gate` runner, and the box's self-update
applied a forge-only commit unassisted. Accepted the same day.
