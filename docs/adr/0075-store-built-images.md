# 75. Store-built images: the image is a nix derivation, docker stays the runtime

- Status: Accepted — locked with Daniel in the 2026-08-18 design session, validated the
  same day against the pinned nixpkgs (`02e08985`) and the production digests; the open
  call (gitlab-ee) decided by Daniel 2026-08-18.
- Date: 2026-08-18
- Deciders: Daniel
- Amends: [0073](0073-service-shapes-nix-native.md) (the three-shape taxonomy becomes two;
  the nspawn form retires unbuilt), [0007](0007-container-runtime-compose-systemd.md)
  (compose *stays* the only runtime after all — what 0073 opened, this closes),
  [0017](0017-custom-image-build-and-gitlab-storage.md) (the registry's self-built half
  retires service by service as migrations land)
- Anchors: [0013](0013-access-control-model.md) (per-service mesh identity — untouched, the
  sidecar mold is exactly why this amendment is cheap),
  [0060](0060-estate-nix-build-cache.md) (store-built images ride the ordinary
  build-and-cache path with no per-service wiring)
- Amended by: [0080](0080-two-lane-service-shapes.md) (2026-08-22 — "the runtime does
  not move" is revised: module-covered services get a second lane, nspawn NixOS
  containers; docker + this ADR's image mechanism remain as the vendor-image lane)

## Context

ADR-0073's Shape 2 conflated two decisions: *nix builds the software* and *systemd-nspawn
runs it*. Pressure-testing "what is Shape 2 actually buying?" in the 2026-08-18 session
separated them: every measured benefit — updates become pointer moves, `nix flake check`
builds the services, content-addressing replaces the pin cycle, rollback rides generations —
comes from the first half. The second half (nspawn) bought nothing the estate wanted and
cost a second runtime: new secrets/TLS bind rules, a `container@*` enumeration beside
`manamesh-pod-*` in every tool that lists pods, and a migration step per service that moves
identity, state and probes for no user-visible gain.

Validated the same day, on the workstation, against the pinned nixpkgs and production
digests (evidence in [[service-shape-migration-procedure]]): whisper's runtime deps exist at
the pinned rev (faster-whisper 1.2.1 exactly); a `streamLayeredImage` build is assembly-only
(~9 s, 939.5 MiB closure); the tag is content-derived and moves when contents move;
`nix-prefetch-docker` output is literally `pullImage`'s argument set; a vendor-base +
nix-layer image (nextcloud's shape) builds in 4 s with the vendor's Env merging through.

## Decision

### Two shapes, not three

| | shape | test |
|---|---|---|
| **0** | host service | needs no mesh identity of its own |
| **—** | store-built image | needs mesh identity: a docker container whose **image is a nix store artifact**, under the unchanged compose + sidecar mold |

Shape 1 stops existing as a category. Vendor vs self-built is just the derivation's body:

- **built from nixpkgs** (`dockerTools.streamLayeredImage`) — thin services whose deps
  nixpkgs carries (whisper, the pilot);
- **vendor base + nix customisation layer** — where the vendor's packaging is the value
  and the estate adds a layer (nextcloud);
- **pure `pullImage`** — the vendor's image, verbatim, as a fixed-output derivation.

**gitlab-ee rides `pullImage` like everything else** (Daniel, 2026-08-18). The ~3.8 GiB
uncompressed store cost per version was weighed against a named-residue compose pin and
uniformity won: one mechanism, no residue category, a bad digest fails at nixci's gate with
nothing touched, rollback rides generations for every service identically. Consequence:
**the one-press resolve pass writes only `pullImage` argument sets in nix — never compose
lines** — and the declared-pin lint's target is simply "no raw `@sha256:` registry reference
outside a derivation".

### The runtime does not move

docker + compose + netbird sidecar + `modules/service-pod.nix` stay exactly as they are.
`virtualisation.oci-containers` was considered and **rejected**: it wins only the image
loading and costs the whole pod mold — the sidecar netns, whole-stack lifecycle, the
instances machinery, `app/<svc>/` as the unit of a service.

The loader is one option on the existing mold: `manamesh.pods.<name>.images = [ <drv> ]`.
Each derivation is a stream script; `ExecStartPre` pipes it into `docker load` (idempotent —
already-present layers are a fast no-op), the module renders `<NAME>_IMAGE=name:tag` into
the unit's environment, and compose interpolates `${WHISPER_IMAGE}`. A failed load fails
the unit loudly — the deploy health gate sees it (that is the replacement failure signal
for the retired `:build` job's red).

### Config overlay is Env-only

Measured from `stream_layered_image.py` at the pinned rev: a derived image's config
inherits **only `Env`** from a base image. A vendor-base derivation must restate
`Entrypoint`/`Cmd` explicitly (nextcloud's, extracted from the pulled base tar:
`["/entrypoint.sh"]` / `["php-fpm"]`). This is a rule every vendor-base migration follows,
recorded here so it is not rediscovered per service.

**Sharpened 2026-09-01, by the first vendor-base landing:** restating the two fields the
pilot named is NOT the rule — **restate the base's ENTIRE non-Env config, verbatim**, and
verify it by comparing the final image's `.config | del(.Env)` to the base tar's until they
are EQUAL. nextcloud's first landing restated only Entrypoint/Cmd; the dropped
`WorkingDir=/var/www/html` broke every `docker exec … php occ` reconciler on the host
(relative `occ`, cwd `/`), the webhooks oneshot red-lined activation after its 600 s wait —
while the front door served green throughout — and deploy-pull rolled back and quarantined
`093d015`. The other silently-droppable fields are just as real: `StopSignal` (php-fpm's
graceful stop is SIGQUIT; docker's default TERM is its immediate one), `ExposedPorts`,
`Volumes`, `User`, `Healthcheck`. A Dockerfile `FROM` inherited all of them invisibly,
which is exactly why the gap wore green until activation.

### What dissolves for a migrated service

Rebuild detection, registry push, digest pins and pin-writing — **content-addressing is the
pin**. nixci gates the image as an ordinary derivation inside the host toplevel (a yanked
or garbled upstream fails at the gate, not at deploy); msa2 builds it and harmonia serves
it like any other store path; the NixOS generation carries the drv + tag, so rollback is
the generation switch it already was for host config. Registry pull credentials
(`DOCKER_CONFIG`) leave the unit with the registry reference.

## Amendment (2026-08-21): path-ruled version discovery — the picker

⚠ **Its SCOPE line is superseded by the 2026-08-29 posture amendment below** — ordinary
services get their versions moved too. The picker MECHANISM described here is unchanged and
still correct; only "that stays the rule for ordinary services" no longer holds.

[[update-one-press]] deliberately deferred version discovery: prefetch answers "what
digest is this tag now", never "does a newer version exist". That stays the rule for
ordinary services — with ONE scoped exception, decided in the [[gitlab-update-path]]
design round (Daniel, 2026-08-21): **services whose upgrades carry path rules get
their versions chosen by the press**, because without discovery the press can never
move them at all (their versions live in the tag), and their hops must be *chosen*
lawfully, not merely taken.

The mechanism (the **picker**, in `update-press.py`'s resolve): read the current
version from the service's `pullImage` recipes, read what upstream published and what
the path rules allow, take **the highest version reachable in one legal jump** per
press, and write the recipes — several stops behind simply means several presses.
Fail-closed the soft way: any unreadable input *holds that service by name* while the
rest of the press proceeds. The admission tickets remain the merge backstop and the
one-way doors the switch backstop — the picker is a third layer above them, never a
replacement. gitlab is the first path-ruled service (required stops + runner pairing,
both instances moved to the same version); nextcloud's no-major-skip rule is the
known second customer and joins as a rule function + recipes, not a redesign.

**Nextcloud joined 2026-09-03 (session 26 of [[estate-nix-native]],
[[nextcloud-major-picker]]) — as a rule function INSIDE the walker, not a fourth resolver.**
`pick_major` is the rule (one major per press: the successor tag the moment it exists, N+2
never asked about, an unreadable probe a hold by name), switched on per recipe by
`majors = "hop"` beside `trackedTag` in the recipe's `let`; the hop rewrites the three pin
lines and the `trackedTag` line together, so the next press walks inside the new major.
The merge backstop is `ci/nextcloud-upgrade-ticket.sh` (no skip, no downgrade, trackedTag
major = pin major; a seeded matrix on every run) — the walker cannot propose a skip, a
hand MR could. There is no switch-side door: a press landing is stage-only and the
reconcilers defer through `occ upgrade` ([[nextcloud-upgrade-rollback-door]]'s answer).
Daniel's call, 2026-09-03: hop the day the tag exists, no `.0.1` wait — majors auto-land
like foundryvtt and kestra, the kopia pair taken before the reboot is the net.

**Authentik joined 2026-09-28 (session 4 of [[authentik-sign-in]], [[press-release-lines]]) —
the third path-ruled service, again a rule inside the walker.** Its release lines must be
taken in order, from the newest patch of the current one (upstream's `upgrade.mdx`; the image
refuses a skipped line at start, before any migration), and they are not arithmetic, so
`pick_line` READS the next line from the tag list — the smallest line tag above the tracked
one — and hops only when the recipe holds its line tag's current digest and no newer patch of
the line is tagged; otherwise the press takes the patch and the receipt says the hop waits.
Switched on by `majors = "line"`; one step per press; the hop rewrites the pins and the
`trackedTag` line together. A target labelled as a pre-release or older than the running
version is never taken — an older Authentik only warns on a newer database, so the way back
is the Kopia restore the press takes before its reboot. The merge backstop is
`ci/authentik-upgrade-ticket.sh` (no downgrade — the revert of a press MR after its move above
all — trackedTag line = pin line, tag = digest); it reads no registry, so a skip stays the
walker's to refuse and the image's to stop at start.

## Amendment (2026-08-29): the netbird sidecar's version is DERIVED, not discovered

Decided by Daniel (*"A — lets keep it simple"*); built 2026-09-03 as `resolve_netbird()` in
`update-press.py` ([[netbird-sidecar-version-picker]]), beside the walker of the 2026-09-02
amendment below — a host agent OLDER than the sidecar holds by name rather than moving the
sidecar backwards.

**The problem.** The netbird **host agent** moves on every press through the ADR-0019
unstable overlay, while the pod fleet's **sidecar** is a digest nothing proposes — so the
two drift apart by construction, not by neglect (measured 2026-08-29: host
`pkgs.netbird.version` = 0.77.1, the shared recipe = 0.77.0). Closing that gap needs a
version for the sidecar, and the 2026-08-21 amendment above gives the press licence to
*choose* versions only for PATH-RULED services. netbird has no path rules.

**The decision does not spend that licence.** The sidecar's target is **derived from
`pkgs.netbird.version`** — the number nixpkgs already chose for the host agent — so the
press performs no discovery for netbird at all. *"Prefetch answers what digest is this tag
now, never does a newer version exist"* therefore stays the rule for ordinary services,
unamended: netbird's version is not an answer the press looks up, it is a value it reads
out of the lock it has just moved. Mechanically this is the pairing half of the gitlab
picker (both instances to one version), not a new capability.

Two consequences, both accepted knowingly:

- **The pod fleet's mesh client moves at nixpkgs' pace** — the same bargain lane 1 makes
  for every module service. A release nixpkgs has not packaged does not reach the pods, and
  that is the intended ceiling, not a defect to route around.
- **Pairing is not a protocol requirement.** Mesh peers routinely differ in version — every
  phone and laptop on this mesh does. What this buys is *one number moved by one mechanism*
  instead of two numbers drifting; it is a maintenance property, not a correctness one, and
  the amendment says so rather than implying the stronger claim.

Rejected, with their reasons, so a later session does not silently re-open them:

- **Upstream discovery scoped to netbird** (ask the registry for the newest tag) — a second
  discovery mechanism to own, and it would pick "newest" with no path rules to say which
  versions are safe. Path-ruled services have that guidance; netbird does not, which is
  precisely why it is not in this ADR's exception class.
- **Generic lane-2 version discovery** — [[update-one-press]]'s ⭐, deliberately unbuilt,
  and explicitly outside [[estate-nix-native]]'s Done means. An arc, not a session.
- **A build-time assertion that the recipe matches the agent** (no press work at all) — it
  converts a silent drift into a *deploy-blocking* one on an input that moves every few
  weeks: a loud problem that stops the estate, where derivation self-heals. Enforcement is
  the right instinct and the wrong lever here.

## Amendment (2026-08-29): the vendor-image sweep — four fleet pins, and the toolbox rule

[[nginx-alpine-drv]] applied this ADR to every image the estate ran in more than one
place. `nginx:alpine` (14 seats), `postgres` (5 seats, two variants), `redis` (2 seats,
two variants) became `pullImage` recipes under `modules/`; the two `alpine:3.24`
config-render seats became a **store-BUILT** busybox image. Nothing about the decision
above changed — this is it being spent — but three things are worth recording, because
the remaining [[estate-nix-native]] sessions will each meet at least one of them.

**A toolbox seat takes the store-BUILT half, not `pullImage`.** Ask what the container
actually runs. `app/livekit` and `app/matrix` each ran a vendor image whose entire job was
`command: ["sh", "/render.sh"]` against a script mounted from the pod's own `config/` — no
application, no port, no state. Both scripts had already written the constraint into their
own headers ("busybox ip/awk/sed only"). Measured 2026-08-29: alpine's core userspace IS
busybox 1.37.0, the same version this flake pins, with `sh`/`awk`/`sed`/`ip` all resolving
to `/bin/busybox` — so the swap was busybox-for-busybox, and it bought the one property no
`pullImage` recipe has: **the version moves on every press with the package set, needing no
bump mechanism at all**. Where a seat is genuinely just a shell, `streamLayeredImage` is
not the harder option, it is the finished one.

**Two recipes for one image can be load-bearing.** `modules/postgres-image.nix` and
`modules/postgres-alpine-image.nix` carry the SAME upstream release (18.6, measured) and
must not be merged: glibc and musl order text differently, so a PGDATA initialised under
one libc has silently wrong collation-dependent indexes when served by the other. craig's
cluster is glibc, the other four seats are musl. The convergence is a dump/restore
(`app/craig/update-mechanism.md` §8), never an image swap. By contrast the redis pair
(also same version, also split by libc) is ephemeral on both sides and *should* converge —
recorded in those recipes' headers so the difference is not re-derived.

**The sweep's discipline: the version does not move.** Every digest landed byte-identical
to the one its compose file already carried, so any behaviour change at cutover was a
migration bug and never a version surprise (the gitlab/kokoro/sidecar precedent). Reading
the pins is now one file each; *moving* them is the deliberate MR that follows.

⚠ This supersedes the Consequences line below that scopes [[docker-retention-90d]] to
"the unmigrated residue and the sidecar images": nginx, postgres, redis and the
config-render toolbox are store-fed too as of this sweep, so the residue is smaller again.

## Amendment (2026-08-29): everything autoupdates — the target posture, and what it supersedes

**Decided by Daniel, 2026-08-29:** *"I want everything to autoupdate. Some apps like gitlab
might need some more care, but that's the goal. The one exception for this is the minecraft
server."*

**What this corrects is how the estate had WRITTEN ITSELF DOWN, not what it wanted.** Several
places recorded "days behind is the accepted state, not a defect" in a voice that reads as a
preference — CLAUDE.md, `update-guide.md` twice, this ADR's picker amendment. Daniel's
clarification: *"accepted is not the 'i want to be there', it was an accepted tradeoff."* It
was the price of a deliberate rebuild window (ADR-0073 retired Renovate and the train before
building the press), and a price paid is not a destination. Every one of those sentences has
been corrected in the same change as this amendment.

**The 2026-08-21 picker amendment's scope line is SUPERSEDED.** It said version discovery
"stays the rule for ordinary services — with ONE scoped exception" for path-ruled services.
That exception is now the general case: **ordinary services get their versions moved too.**
Path rules did not become less important — gitlab and nextcloud still have hops that must be
*chosen lawfully*, which is MORE care than an ordinary service needs, not less. What changes
is the default: an ordinary service's version moving on its own is the goal, not a violation.

**The cheapest form needs no discovery at all, and that matters for sequencing.** Four of the
five recipes this sweep created pin a MAJOR-pinned floating vendor tag (`postgres:18-alpine`,
`postgres:18`, `redis:8-alpine`, `redis:8`), and nginx pins `alpine`. For a floating tag,
"what digest is this tag now" — the operation the original rule always permitted — *is* the
version move, because upstream does the choosing and the estate only follows. No registry
version-listing, no comparison, no ladder. `[M] 2026-08-29` the version needed to compose
`finalImageTag` is readable straight from the image config (`NGINX_VERSION=1.31.3`,
`PG_VERSION=18.6`, `REDIS_VERSION=8.10.0` — each matching what a running container reported),
so the whole bump is mechanical without executing anything.

⚠ **nginx's tag is the one to look at twice.** `postgres:18-alpine` and `redis:8` float
within a major; `nginx:alpine` tracks nginx **mainline** and crosses minors freely
(1.31 → 1.32 → …). Daniel's call, asked and answered 2026-08-29: **take it — automated
updates, not a stable-branch pin.** Recorded because the risk profile genuinely differs from
its four siblings and a later session should not "fix" it by pinning a branch.

**The single exception is minecraft**, and it predates this amendment: that server takes no
automated bumps of any kind by Daniel's decision, recorded in `app/minecraft/README.md` and
carried by [[service-shape-migrate-minecraft]]. It is an exception to the posture, not an
oversight in it — and the reason lives with the service, not here. [amended 2026-09-13: no
longer the single one — the Higgs speech engine's image moves by hand too, by Daniel's rule for
it (*"Updates that dont break the setup or are needed for security."*), and that reason lives
with its service as well: ADR-0085 §3.]

## Amendment (2026-09-02): the update half — three homes, pinned CI images, and what is out

**Decided by Daniel, 2026-09-02, at the [[estate-nix-native]] realignment.** The arc's goal
was always *"I press a button → everything updates"*; the migration (its sessions 1–22) was
the first half. What this amendment fixes as the second half:

- **Everything but minecraft.** Every surface the repo can drive moves on a press: the vendor
  recipes — majors included, foundryvtt too (kopia is the net) — the CI job images, the
  Kestra flow images, the Pi repos' every input, x86 microcode. The 08-29 exception stands and
  is now a rule about game content: a server and its content move when the group moves —
  minecraft entirely (compat with the friends' clients and the existing world); factorio's
  stable channel IS the group's move. [amended 2026-09-13: and the Higgs speech engine's image,
  which is not game content — a vendor runtime whose move can break the engine unseen and that
  security rarely needs, so it moves by hand (ADR-0085 §3).]
- **Three homes.** A version lives in `flake.lock` (moved by `nix flake update`), in a
  `pullImage` recipe with a declared **tracked tag** (moved by the press's walker: resolve the
  tag's digest, prefetch, rewrite — or hold by name; parts 1 and 2 live 2026-09-03: a NAME
  tag re-resolved (the floating class) or the highest version tag matching a declared SHAPE
  (the exact-tag class), the contract being `trackedTag` + `versionFrom` in a `let` above the
  call with `lockstep`, `landingBar` and `baseConfig` as per-recipe riders —
  `update-guide.md` §Vendor recipes), or behind a **picker** where a path rule
  exists (gitlab; nextcloud majors). Anything else is residue the declared-pin lint keeps
  visible; the arc closes with an empty waiver list.
- **CI images stay pinned — built by nix, loaded without a registry.** Floating tags were
  weighed (zero machinery, always current) and rejected: a change must happen at a known
  moment, gated, with a receipt and a revert. Keeping the registry and rebuilding by CI was
  weighed and rejected on mechanism: the digest exists only after the build (a second commit
  per press — the pin-bot cycle ADR-0073 retired), the artifact lives outside git (a revert
  rebuilds, it does not restore), and the press stops the GitLab that would build it. The
  in-house tool images become `streamLayeredImage` derivations loaded onto msa2's docker
  daemon — where every mirror job container is created — by a loader unit under a fixed tag,
  with the pipeline lane's pull policy using the local image; rollback is the previous
  generation's loader. Vendor job images are digests the walker rewrites in place — built
  2026-09-04 ([[press-recipe-versions]] part 3): a `# tracked: <tag|shape>` marker on the
  line is the declaration, the same two classes as the recipes, with `# lockstep: <recipe>`
  and `# loaded: <recipe>` naming the other two homes an image line can have, and
  `# held: <reason>` for a line a named mechanism limit stops from moving (the Kestra task
  images until [[kestra-task-images-loaded]]; the gate's own image wore it for one day
  before it left the file — since 2026-09-04 the forge gate runs in nixci's runner
  default, a nix build of nixci's own nixpkgs loaded on that box, and the nix version's
  home is nixci's `flake.lock`, [[gate-image-nix-cache]], ADR-0070 §5's amendment); the
  declared-pin lint reads the same lines through the walk's own parser, reds a bare tag,
  and its waiver list is empty. With no
  consumer left, ADR-0017's build lane, canary and deploy token retire as a chore.
- **Attended, not frozen: the OpenTofu providers** — hand MRs under the full-object diff rule
  (the partial-model trap, ADR-0002's 2026-08-24 amendment).
- **A mechanism limit, named:** a postgres major is a dump-and-restore, so its tracked tag
  stays inside the major and the press reports a newer major as a hold.
- **Not updated, and that is the whole statement:** the x86 BIOS/UEFI, the Pi bootloader
  EEPROM, the router. No repo change moves them.
- **Outside the arc:** the button stays a button; a timer waits for [[boot-counting]].

## Amendment (2026-09-04): a second daemon — the loader mold at the Kestra exec sandbox

The 2026-09-02 amendment above put the in-house tool images on **msa2's docker daemon**,
loaded by a unit under a fixed tag. That sentence named one daemon because there was one.
There are two now, and the mold — not the daemon — is the decision.

**The forcing limit, measured 2026-09-04 11:11:18Z.** Kestra's Docker task runner cannot
PULL a `name:tag@sha256:…` reference: docker-java splits the ref and asks for
`…@sha256:latest`, which podman's compat API rejects. The image-line walk moved the Kestra
flows' python digest exactly as designed, and every script task on the estate died — the
old digest had only ever worked because the sandbox already held it. A digest nobody can
fetch is not a pin, it is a cache with a pin painted on it.

**The decision.** A store-built image reaches a consumer's runtime through a loader unit at
**that consumer's own daemon socket**, whatever kind of daemon it is. For the Kestra exec
sandbox that is a rootless podman running *inside* a container, reachable from msa2's root
over the compat socket the pod already publishes (`/var/lib/kestra/run/podman.sock`), which
the plain `docker` CLI drives with `-H`. Everything else is the `ci-images.nix` shape:
`streamLayeredImage`, a DECLARED fixed tag, a oneshot that re-loads at every converge,
rollback by the previous generation's loader script. Three deltas, each forced by the
setting and recorded so they are not read as drift:

- **The name is fully qualified as `localhost/…`.** The sandbox's registries.conf is
  `short-name-mode = "enforcing"`; a qualified name means podman stores what the derivation
  declares and Kestra asks for what podman holds, with no resolution step to be wrong.
- **Three verdicts, not two** (the shared-host gate rule): load error → non-zero, the
  switch fails, deploy-pull quarantines; socket never answers → exit 0 loudly, because a
  down sandbox is the pod unit's red and the consumer's dead-man
  (`services_exec-heartbeat`, 25 min) carries the real signal.
- **No `<NAME>_IMAGE=` Environment lines.** Those exist in `ci-images.nix` so the estate GC
  can derive *docker's* keep-set; this image lives in podman's graphroot, which that GC
  does not see and must not be told about. The unit prunes untagged images itself instead,
  so the sandbox holds one generation rather than one per press.

**Consequence for the marker vocabulary:** `# held:` now has no wearer in the repo. Both
lines that ever wore it — the gate's own image and these eight — left it by *fixing the
mechanism limit* within two days, not by tolerating it. A hold is a receipt for a gap, not
a home for one. And the general lesson the press paid for: **a `# tracked:` line asserts
that its consumer can FETCH by digest — measure the consumer's pull path before declaring
it, not only its run path.**

## Amendment (2026-09-04): the fourth home — a SOURCE pin with a tracked ref

**Session 33 of [[estate-nix-native]] ([[craig-upstream-on-press]]).** The three homes above
cover a version that arrives as an *image*. Two of the estate's store-built images are
compiled from somebody else's **source** at a pinned rev with fixed-output hashes beside it —
craig's upstream tree and its fdkaac helper, quartz-builder's Quartz tree — and that class had
no home at all: nothing resolved it, nothing reported it, and the declared-pin lint could not
see it. It is now the fourth home, with the same shape as the others: a declaration in the
file, a resolver in the press, a tooth in the lint.

**A source pin declares its own ROUTE, because "the latest release" is not a universal
signal.** Measured 2026-09-04 across the three pins, and the reason the contract carries a
route rather than one global rule:

| upstream | releases | tags | what "latest" actually is |
|---|---|---|---|
| `CraigChat/craig` | **0** (`releases/latest` → 404) | **0**, ever | a branch: images are tagged by branch name, `package.json` version is `0.0.0` on the live line, the ghcr image carries **no OCI labels**, and the `:latest` its own compose tells self-hosters to run has never been pushed |
| `jackyzha0/quartz` | 4, newest **v4.0.8 from 2023-08-21** | to v5.0.0 | a branch: `npx quartz update` is a branch pull in both majors (the version rule recorded 2026-09-03) — the releases endpoint would answer with something three years stale |
| `nu774/fdkaac` | **0** | to v1.0.9 | a tag: `master` is byte-identical to `v1.0.9` |

So the contract is `trackedRef = "branch:<name>"` or `"tags:<shape>"`, the second reusing the
walker's own `pick_version_tag` unchanged. A branch-routed pin whose file carries a version
attribute takes nixpkgs' own shape for the case, `<base>-unstable-<commit date>`.

**Three rules this class needs and the image classes did not:**

1. **The prefetch is pinned to a SHA, never to a name.** Both routes resolve their ref
   through the forge API first, so the tree cannot change between the read and the fetch,
   and the echo assertion is exact. (The tags route learned this on its first real run: a
   tag name handed to `nix-prefetch-git` comes back as the resolved sha, which an
   equality check read as a mismatch and held a perfectly good pin.)
2. **What moves with the rev moves in the SAME write.** A `yarnHashAttr` is recomputed from
   the `yarn.lock` *inside the fetched tree* (craig's lock changed +107 −1 across a
   3-commit hop), and `coupledFiles` are copied out of that tree (quartz vendors upstream's
   `package.json` + `package-lock.json`, and its build fails when they differ from the
   rev's). A rev written without them is a red gate by construction.
3. **A `successorRef` is REPORTED every run and never taken.** This is the postgres-major
   rule at a source pin: craig's `master` became v3 on 2026-08-30 (a different build system
   and container contract — [[craig-v3-hop]]) and quartz's `v5` is a recorded hold with
   named blockers. The receipt names the successor, its head and its distance; a press that
   hopped either would be performing a service migration nobody asked for.

**And the standing caution, because this class differs from every other one in the press:
a source move is a REBUILD.** A bad digest still builds and can be held one line at a time;
a bad rev reds the gate and stops the whole press. That is why both branch-routed pins track
a line whose SHAPE the build is written for, why the successor is a report, and why the
session that shipped this built each moved rev before the press ever saw it.

**The lint's third tooth:** every `sha256-…` literal under `app/` and `modules/` that is not
a `pullImage` recipe's own pin is either an attr some contract declares or carries
`# lockstep: <what it moves with>` (craig's Node tarball and its two prisma engines ride
`craigRev` by upstream's `install.config` / `yarn.lock`; the pm2 cache rides the estate's own
lock). A new `fetchFromGitHub` with a typed rev now reds the gate on the day it is written,
rather than being silently skipped by every press.

## Amendment (2026-10-02): Quartz v5 beside v4, and the sites' own libraries

**[[quartz-v5]]'s pilot ([[quartz-v5-pilot]]).** Quartz's `v5`, the recorded hold above, gets a
recipe of its own rather than a hop: `app/quartz/image.nix`, tracking `branch:v5` under the same
source contract, loaded as `quartz:ci` beside v4's `quartz-builder:ci` (Daniel, 2026-10-02:
*"quartz:ci is good"*). The sites move one group at a time, each in its own change, because every
content repo speaks v4's config dialect until its move; v4's `successorRef` stays reported until its
recipe leaves ([[quartz-v4-leaves]]). The hold's July reason — the explorer and search fetching an
absolute `/static/contentIndex.json` — was a fault of the `v5.0.0` tag that cut pinned, fixed upstream
two days later and measured gone on the branch head (the goal's Briefing).

**What a reader's browser fetches is served by the site** (Daniel, 2026-10-02: *"i actually prefer
of having the dependancies loaded from inside the mesh"*, *"we host the stuff fetched in-mesh
(font/graph etc.)"*). Quartz v5 and its plugins load fonts from Google, KaTeX and the graph's d3 and
pixi.js from jsDelivr and Mermaid from cdnjs; the image carries those files and the publish points the
pages at them (`app/quartz/README.md`, "Served from the site"). They are npm files, pinned by the
`dist.integrity` npm publishes — a **sha512**, which the lint's source-hash tooth now reads too — and
the press has no route for an npm file, so they carry `# lockstep:` markers and move by hand (Daniel,
2026-10-03: *"yes, move them by hand and open the press task"*); the gate's test reds when a Quartz
move makes a plugin ask for one the image does not carry. The route for npm files is
[[press-npm-pins]], and the BPMN viewer [[bpmn-on-the-sites]] names would be the next of the kind.

## Amendment (2026-10-27): nixci's runner — GitLab's own binary, moved as GitLab's pair

**[[press-runs-itself]] session 6 ([[gitlab-runner-floor]] part 2).** nixci's gitlab-runner gates
both GitLab instances, and the picker's floor lets GitLab move only as far as that runner allows. It
came from a nixpkgs-unstable input (ADR-0071 §5) whose source build stood on 19.2.1 from 2026-08-11
while GitLab shipped 19.5, a required stop, so both GitLabs stood on 19.4 — §5's *"if unstable
proves unreliable, pivot then"*. Daniel's call of 2026-10-27, from four options: *"sounds like option
2 is the only one that makes sense here"* — GitLab's own release binary, pinned in nixci
(`modules/gitlab-runner-release.nix`) and moved by the press; the service is unchanged.

**The pair** (Daniel, 2026-10-27: *"we want to alsways have gitlab and the gitlab runner move in
sync"*, *"update to latest pair thats the next legal step"*). The picker's candidates are the versions
the running runner allows **and whose runner GitLab has published**; GitLab takes the newest legal
step among them, and nixci's runner the newest runner patch of that minor, in the same press — nixci
merges at `4-siblings`, before either GitLab moves. The one exception is a GitLab major: the floor's
same-major rule lets no 20.x GitLab pass a 19.x runner, so the runner crosses alone, one press ahead,
and GitLab follows — the agent's proposal, which Daniel took: *"as recommended"*, then *"yes"* to the
rule as built. A runner that leads is what the floor already allowed; one that trails across a major
is what it forbids.

**Three rules this pin needs:**

1. **GitLab's signature, then the bytes, then the write** (Daniel, *"as recommended"*). The hash is
   GitLab's own, from the release's `release.sha256`, taken only when `gpgv` finds a good signature
   from GitLab's release key — pinned by fingerprint (`RUNNER_KEY_FPR`), the armored key in the repo
   — and written only when the downloaded binary hashes to it. The key expires 2027-02-26; a lapsed
   or replaced key holds the runner's move by name until a hand MR refreshes it, never an unchecked
   pass.
2. **Never down, and a hold splits the pair rather than stopping GitLab.** A runner move that cannot
   be verified holds by name, and GitLab's hop goes on within what the running runner allows; the
   receipt says the pair is split.
3. **The gate runs the pin.** nixci's `checks.gitlab-runner` builds the binary and refuses any version
   but the pinned one, so a pin that does not run cannot merge — which nixci's eval-only gate could not
   see.

**What tells when it fails:** a bad pin cannot merge; a binary that does not start reds `hosts_nixci`
(its publisher checks the unit); a move the press could not make is named in its receipt. Nothing pages
for a runner that merely stops moving until the forge leaves GitLab's backport window
(`forge-version-watch`, arm 2) — that watcher has no runner arm, and this says so rather than implying
one. The job helper image stays the runner's own pull by its version tag
(`gitlab-runner-helper:x86_64-v<version>`), as under nixpkgs; loading it from a recipe was not taken.

## Amendment (2026-11-15): the CI images' loader loads only what docker lacks

The 2026-09-02 amendment loads the in-house tool images onto msa2's docker daemon "by a loader
unit under a fixed tag", and the 2026-09-04 one names that shape "a oneshot that re-loads at every
converge". Both rest on the premise this ADR's Decision states for the pod loader: a present image
loads as a fast no-op. It was measured false twice — for the pods on 2026-09-12 (docker reads the
whole stream to find out; `modules/service-pod.nix` has skipped what docker holds since), and for
the CI images on 2026-11-15: 1.83 GiB written to msa2's one disk per run, 73 runs in a boot of
28.6 h while the images moved three times, one image each ([[ci-images-load-skip]],
[[msa2-unneeded-writes]]).

**The decision.** The CI loader still runs at every converge, and loads an image only when docker
does not hold the deployed generation's: each load leaves a receipt — the store path it loaded and
the image id docker gave the tag — and a run whose receipt names this store path while docker's tag
still resolves to that id loads nothing. The receipt is the loader's claim; docker's answer decides.
The pods' skip key, a content-derived tag, does not carry over: the CI tags are fixed so that the
pipeline templates can name them, and a fixed tag stays when the image moves. A second,
content-derived docker tag beside the fixed one was weighed and not taken: it keeps every superseded
image tagged, which changes what the estate GC holds and for how long. `RemainAfterExit=` was
weighed and not taken: a changed unit reloads all five images where one moved, and nothing looks at
docker again until the next change.

**What follows.**
- The loader's `<NAME>_IMAGE` lines, the estate GC's keep-set for these images (ADR-0079), carry
  the tag in the name. A run that loads nothing tags nothing, so an image the lines do not name is
  no longer kept young by every converge — and `forge-gate:nixci-gate` was one: it shared
  `FORGE_GATE_IMAGE` with `forge-gate:nix`, and a Nix attrset keeps the first. An assertion keeps one
  line per image, in this loader and in the pod loader.
- The Kestra sandbox's loader (the 2026-09-04 amendment) keeps re-loading at every converge: podman
  writes almost nothing for an image it holds — +0.1 MiB, measured in its own container on
  2026-11-15 — so a receipt there would be machinery with nothing to save.

## Amendment (2026-11-21): Quartz is pinned, and moved by hand

The 2026-10-02 amendment has `app/quartz/image.nix` track `branch:v5` under the source contract, so
every press took the branch's head. Three heads in thirteen days changed what the sites' settings must
say or how Quartz reads a link — 2026-11-08 (three plugins taken into Quartz's core), 2026-11-10 (5.1:
how a link finds its note, how an address is written) and 2026-11-21 (the fonts plugin taken into its
core) — and each stopped a press at `checks.quartz-fixture` until a session of its own caught up
([[quartz-fixture-upstream-wording]], [[quartz-51-nested-links]], [[quartz-fonts-in-core]]). Daniel had
said where that would lead on 2026-11-18: *"if changes break our press more often we will pin one
specific version."*

**The decision** (Daniel, 2026-11-21: *"lets pin quartz -> in its own session and making sure it gets
added to the list in update-guide.md"*). Quartz stays on one commit until it is moved by hand, by
decision, and `update-guide.md`'s list of what is moved by hand names it. The recipe declares no source
contract — the press's source routes are `branch:` and `tags:` alone, so a pin the press must not move is
one it does not walk — and its hash carries a `# lockstep:` marker, which the declared-pin lint reads as
declared: the mold of ComfyUI's source (ADR-0088 §3). A move is a change of its own: the rev, its hash,
the version and the vendored `package.json` and `package-lock.json` from that tree, which the build
refuses to have differ, gated by the same test, and every site re-published and read
(`app/quartz/README.md`, «Versions», has the procedure). The plugins are npm packages in that lockfile,
so they stand still with it. The rest of the image keeps its routes: the BPMN viewer and Font Awesome
are source pins of their own and move by press, and the sites' npm files stay moved by hand, as the
2026-10-02 amendment has them.

**What it costs.** Nothing tells anyone when Quartz should move: a fix the estate waits for, or a
security release, reaches the sites only when someone looks and moves it. A receipt line that says how
far upstream has moved past each source moved by hand is [[press-hand-moved-upstream]] (Daniel, the
same day: *"D5 yes, may be its own task."*).

## Amendment (2026-11-21): craig leaves the store build — upstream's image, and one datastore recipe each

Craig moves to v3 on the image its makers publish ([[craig-v3-hop]]; Daniel, 2026-11-21: *"what
about switching craig back to be docker run? This might be easier as i believe upstream publishes a
docker image."* · *"1. yes"*), the lane-2 body ADR-0080 names for a vendor OCI image: a `pullImage`
recipe, `app/craig/image.nix`, pinned by digest. Two passages above end with it.

- **The fourth home loses its founding member.** craig's upstream tree and its fdkaac helper were
  the 2026-09-04 amendment's first source pins; both contracts go with v2's build, and the quartz
  image's other pins — the BPMN viewer and Font Awesome, Quartz itself being held by hand (the
  amendment above) — keep the home. The new recipe declares no tracked tag: upstream tags its
  images by branch name and names no version anywhere the walker reads, and how the image moves
  is Daniel's open question (*"lets keep it open. tbd."* — [[craig-image-updates]]) — decided the
  same day: by hand (the amendment below).
- **The load-bearing Postgres split ends.** v3 began on an empty database (Daniel: *"if simply
  starting anew is easier we can do it"*) on `modules/postgres-alpine-image.nix`, and Redis on
  `modules/redis-alpine-image.nix` (*"yes switch database."*); the two glibc recipes that served
  craig alone are deleted. The rule they embodied stands for any live cluster — a move between
  libcs is a dump/restore — and its runbook moved from craig's retired update page to
  [`docs/runbook-postgres-major.md`](../runbook-postgres-major.md).

## Amendment (2026-11-21): Craig's image is moved by hand

The amendment above left open how `app/craig/image.nix` moves. Its makers tag images by branch name
only — `master`, and one tag per feature branch — push no `:latest`, and name no version in the
image's labels or environment; the source commit appears only in the build's attestation. The walker
wants a tracked tag and a version it can read, so the press could follow `master` only by digest — and
`master` changed its own settings twice in November 2026 (`DOWNLOAD_URL` folded two variables on 11-01,
`TOKEN_ENCRYPTION_KEYS` required on 11-16), which an image that pulls fine carries into a pod that does
not start. Three of upstream's internals are leaned on, each held to the pinned build by a stand-in
alone: kitchen's job API, the bot's control API and how kitchen names a track.

**The decision** (Daniel, 2026-11-21: *"D5 a)"* — the agent's option to move it by hand, on the
update guide's list, as Quartz was pinned that day). Craig's image stays on its digest until it is
moved by hand, by decision, and `update-guide.md`'s list of what is moved by hand names it. The recipe
keeps its form, a `pullImage` with no tracked tag, which the press never walks (the Higgs engine's
form, ADR-0085 §3). A move is the recipe's TO BUMP BY HAND block: upstream's changes read between the
pinned commit and the new build's (its attestation's `CRAIG_VERSION`), a changed contract changing its
stand-in in the same change, then the prefetch.

**What it costs.** Nothing tells anyone when upstream has moved past the pin — a fix to the bot's
Discord voice code, or a Node security release in the image — until someone looks.
[[press-hand-moved-upstream]], filed that day for the sources moved by hand, names Craig's image too:
for it, the receipt line would read `master`'s newest digest and its attestation's `CRAIG_VERSION`
against the pin. A bot that Discord breaks in the meantime is seen: its health check turns
`hosts_msa2` red ([[craig-bot-row]]).

## Amendment (2026-11-24): every image recipe takes the images' own package set

ADR-0080's amendment of 2026-11-23 decided that the estate's nix-built images leave the hosts' NixOS
release: a release bump should change the hosts and leave the services alone (Daniel). Until then an
image built from the package set took the host's `pkgs`, so a release bump rebuilt every one of them.
[[images-own-pin]] built the split:

- **The set.** A flake input of the images' own, `nixpkgs-images`, on the hosts' branch
  (`nixos-26.05`) and locked at the hosts' revision, and one binding, `imagePkgs` in `flake.nix`, with
  the overlay the hosts take (whisper's decoder is built in the set it is loaded into) and
  `modules/images-overlay.nix`. The hosts get it as an argument. While both inputs ask for one branch
  the press decides them as one and they hold one revision (`gather` in `hosts/msa2/press/prepare.py`,
  ADR-0102's amendment of 2026-11-16); it never moves either onto another release, so the images
  follow the hosts onto a new one by one change by hand (`update-guide.md`, «Moved by hand»).
- **One rule, no list.** Every image recipe is called with `{ pkgs = imagePkgs; }`: pod images, the CI
  tool images, the Kestra sandbox's task image, the gate images — and the vendor recipes too, where it
  moves nothing, since a fixed-output pull is the same path from either set. Beside them: the store
  paths a pod binds from its unit (silverbullet's git-lfs, silverbullet-sync's settings and fence,
  imagegen's ComfyUI tree and wheels), silverbullet-sync's reporter, which runs the package the
  worker's image carries, and every check of what a pod or an image runs. A check left on the hosts'
  set would test a build that does not ship, and a hosts' release bump would red it — the "on the run
  fixes" the split exists to keep out of that bump.
- **The refusal.** At one revision an image is the same build from either set, so no store path can
  tell a recipe called with the hosts' `pkgs`. The overlay marks every image `imagePkgs` builds — an
  attribute of the nix value, not of the derivation, which changes no path — and the pod module, the
  CI image loader and the Kestra loader refuse an image without the mark at eval, by name.
  `checks.image-set-refusals` forces one in a pod and one among the CI images on every pipeline, the
  page rule's way (`checks.nginx-page-revalidate-refusals`).

The landing moved no image: every box's system, every service path and every check of an image
evaluated byte-identical before and after, and with the hosts' nixpkgs moved to a newer revision of
their branch every image stayed where it was while the hosts' packages moved ([[images-own-pin]]'s
Log). What stays on the hosts' set by decision: the lane-1 containers' own systems, obsidianai's agent
box guest beside the monitor that boots it, and the code of the containers that are little more than
nginx (ADR-0080's amendment of 2026-11-23). obsidianai's own app follows in its own change
([[obsidianai-app-images-pin]]).

## Consequences

- **ADR-0073's twelve rules survive with two edits**: rule 4's `container@*` enumeration
  retires unbuilt (there is only `manamesh-pod-*`), and rule 5 (docker retention ≥ 90 days)
  now protects only images still *pulled by* compose — for store-built services the
  generation + store hold the rollback artifact, so [[docker-retention-90d]] shrinks to the
  unmigrated residue and the sidecar images.
- **[[update-one-press]]'s resolve pass simplifies**: `nix flake update` moves every
  store-built image; one `nix-prefetch-docker` pass refreshes `pullImage` argument sets;
  there is no compose-write path.
- **The store grows by vendor image closures** (gitlab-ee ~3.8 GiB/version, nextcloud base
  ~1.5 GiB/version, uncompressed), bounded by generation retention and GC — accepted
  knowingly against docker's measured 314 GB unmanaged baseline.
- **Per-service version lag becomes nixpkgs' lag** for nixpkgs-built bodies (whisper:
  fastapi 0.136.3 vs pip's 0.141.1 at migration) — accepted; version *policy* stays a
  pinned attribute per ADR-0073 rule 7.
- The migration procedure collapses: identity, state, secrets, TLS and the compose mold
  are untouched by an image-source swap, so a migration is the image derivation, the
  compose interpolation line, the `images` entry, and the same-change deletion of the old
  build machinery — with probe continuity intact (rule 8).

## Amendment (2026-11-29): SilverBullet's image is held on 2.12.1 until its checks speak 3.0

The rebuilt press's first run ([[pi-consolidation]] #13) carried SilverBullet 2.12.1 → 3.0.1, and its
gate checks, built on msa2 against 3.0.1 before anything was merged, went red in two places that 3.0's
own release notes explain: 3.0 runs scripts, styles and plugs only from pages under `Library/`, so
`checks.silverbullet-code` could not look — its plain forms, written outside `Library/`, did not run —
and it moved Libraries into its Workbench, where `checks.silverbullet-fetch` lost its socket at
«Library: Update All». Main's gate passes both on 2.12.1.

**The decision** (Daniel, 2026-11-29: *"Hold it entirely"* — against bounding the tracked shape to
`2.*.*-slim`, which would have kept 2.x's patches, the agent's recommendation, and against teaching
the checks 3.0 before the run). `app/silverbullet/image.nix` declares no tracked tag, the walker's
opt-out, as Craig's image does (above), and `update-guide.md`'s list of what is moved by hand names it
until [[silverbullet-3]] teaches the checks 3.0's rules and the recipe tracks again. **What it costs**:
no SilverBullet release reaches msa2 meanwhile, its patches included, and nothing says when one ships
([[press-hand-moved-upstream]] is where such a receipt line would go).

## Amendment (2026-12-05): Authentik's image stays on its 2026.8 line until the 2026.11 hop is safe

The last press on NixOS 26.05 ([[release-2611-last-2605-press]]) carried Authentik 2026.8.7 → 2026.11.0, a
line hop, and its gate's walk went red before anything merged. 2026.11 dropped django-tenants, so the
declarations check and the flow walk could not import `authentik.tenants.models` (its settings are one row
of `SystemSettings` now). With that fixed in a gate rehearsal (!2136), 2026.11's server exited about five
seconds after the check's own Django started in its container, twice, with no memory pressure on nixci —
and that is how msa2 runs the declarations, `docker exec` into the running server, at every switch and
hourly, so the hop could have taken the estate's sign-in down at its first run. Main's gate passes both on
2026.8.7.

**The decision** (Daniel, 2026-12-05: *"a"* — after his *"we dont need to hold authentik in my eyes"*, given
while the import was the only fault known, and against finding the cause before the press, the other
option). `app/authentik/image.nix` keeps tracking the `2026.8` tag but drops the `majors = "line"` rider,
so the walker takes 2026.8's patches and never the next line, and `update-guide.md`'s list of what is
moved by hand names it, as Jellyfin's major (above), until [[authentik-line-2026-11]] makes the hop safe
and the rider comes back; the settings fix waits for it on the branch `authentik-line-2026-11-settings`.
**What it costs**: the estate trails Authentik's newest line while the task waits, and 2026.8's fixes
reach msa2 only for as long as upstream still fixes that line.
