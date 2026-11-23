# 80. Two service lanes: nspawn NixOS containers where a nix path exists; store-built images for the rest

- Status: Accepted — decided by Daniel 2026-08-22 after a four-lane research round
  (nspawn reality, podman/quadlet, alternative shapes, per-service nix-path audit;
  findings of record below). **Spike delivered 2026-08-23**: dndlog runs as the
  first lane-1 container and all five proofs hold with measured receipts
  ([[nspawn-first-container]] Log — identity carried over without re-enrollment
  and the netbird-inside-nspawn pair works; cost ≈ +10 MiB closure / +1 s eval;
  rollback = boot-into-previous-generation, ~76 s measured). Two operational facts
  the spike added to the record: the FIRST container on a host feeds dhcpcd's
  config via `boot.enableContainers` (so that one landing must never live-switch
  remotely — reboot-lane it; later containers are ordinary landings), and lane-1
  nginx reads the wildcard cert via the acme `group = "nginx"` pattern (static
  uid/gid 60 on both sides of the container boundary). The migration lane is OPEN;
  tts is the designated second migration — **amended 2026-08-23 (Daniel): vault
  goes second, tts third.** vault is dndlog's exact twin (sidecar + `nginx:alpine`
  over a read-only `/var/lib/sites/*` bind and the host wildcard), so it rides the
  proven mold with no new mechanism, extracts a static-site mold from two members,
  and MEASURES this ADR's "later containers are ordinary live-switch landings"
  claim — which is inferred, not measured — before tts has to depend on it.
  Ordering only: tts's designation as the first stateful + estate-code migration is
  unchanged. **Superseded 2026-08-23 (Daniel): tts landed in LANE 2, not lane 1** — its
  engine ships only as an image, and one netns cannot hold two runtimes; the reasoning and
  the measurements are in the Consequences note and in [[service-shape-migrate-tts]]. **vault landed 2026-08-23** ([[service-shape-migrate-vault]]), and the mold
  extraction it was picked for found one thing a single container could not show: the
  veth-egress rules dndlog shipped as a *per-service* unit used a chain name with no
  service in it, flushed on every start — so member two would have silently wiped member
  one's MASQUERADE and dropped its peer off the mesh. The lane's egress is therefore ONE
  unit per host (`hosts/msa2/container-nat.nix`) rendering a merged member list, with the
  per-service file declaring only its own /24; see the hygiene rule below. gitlab stays omnibus
  `pullImage` (Daniel, same session — the omnibus package's upgrade machinery and
  support story are worth more than lane-1 uniformity there).
- Date: 2026-08-22
- Deciders: Daniel
- Amends: [0075](0075-store-built-images.md) (the runtime DOES move — for
  module-covered services; docker remains as the vendor-image lane, still with
  store-built images), [0073](0073-service-shapes-nix-native.md) (the nspawn form
  un-retires in *module* form — NixOS modules inside `containers.<name>`, never
  OCI images under nspawn; rule 4's two-dialect coexistence returns, deliberately)
- Anchors: [0013](0013-access-control-model.md) (per-service mesh identity — preserved:
  the netbird client becomes a systemd unit *inside* the container's netns),
  [0003](0003-per-service-pod.md) (one netns per service survives; the sidecar
  *container* does not, in lane 1), [0060](0060-estate-nix-build-cache.md) (lane-1
  systems ride the ordinary build-and-cache path inside the host toplevel),
  [0068](0068-container-lan-default-deny.md) (lane-1 veth egress must satisfy the
  same no-LAN posture as docker pods)

## Context

ADR-0075 chose "docker stays the runtime" on the 2026-08-18 finding that every
measured benefit came from *nix builds the software*, and on the assumption that
uniformity was cheap because vendor-vs-self was merely a derivation-body choice.
The 2026-08-22 research session re-opened the runtime half deliberately (Daniel:
"the best shape, not the one most like today") and changed the decision's inputs.

### Findings of record (research session 2026-08-22; sources in the session's four reports, the load-bearing facts restated here because the repo is the only memory)

**Coverage — measured against the pinned nixpkgs, not recalled.** Of 30 pod-bearing
services: **17 are MODULE-READY** (NixOS module + package exist — the entire matrix
stack including mautrix-whatsapp and lk-jwt-service, jellyfin, vaultwarden, factorio
at *exact version parity* with the running vendor tags; nextcloud, livekit, ntfy,
gitlab+runner, six static nginx sites), **~11 are estate code or packageable**
(whisper — already migrated, tts portal + `python3Packages.kokoro` in the pin,
obsidianai, claude/claude-usage, dnd-worker, exit, craig-hard, foundry/minecraft via
third-party flakes), and **only 2 are vendor-only: kestra and ytqueue**. A
container-free shape is blocked by no irreplaceable service. Caveats found: the
nixpkgs nextcloud tops out at 32 vs the running 34 (majors can't skip — lane 1 waits
for a channel that ships 34) *(this caveat EXPIRED 2026-09-01 — the pin moved to ship
34.0.3, the running release exactly; nextcloud stayed lane 2 as a choice at parity, see
the residents amendment below)*; nixpkgs `gitlab-ee` exists with aarch64 platforms but
GitLab's official ARM support is doubtful — moot, gitlab stays lane 2 by decision.

**nspawn mechanics — verified in module source.** `containers.<name>` has first-class
`enableTun`/`allowedDevices`/`additionalCapabilities`; tailscale-inside-nspawn
(including unprivileged) is proven prior art; **netbird-inside-nspawn has zero
published prior art** — the one genuinely unproven pair, hence the spike. sops
bind-mounts work unchanged with default `privateUsers`. Guest journals merge into the
host's (`journalctl -M`). Each container's system closure is built inside the host
toplevel — **the forge gate builds every lane-1 service pre-merge, config included**.
Sharp edges, all named: ~11-char container-name limit (veth IFNAMSIZ), host
resolv.conf is garbage inside `privateNetwork` (run resolved inside — netbird wants
it anyway), `timeoutStartSec` defaults to 1 min, per-container `system.stateVersion`
is mandatory, and the eval tax requires the shared-`pkgs` workaround
(`nixpkgs.pkgs = pkgs;`) from container one (measured elsewhere: 10 naive containers
≈ 7 GB eval RAM).

**The vendor-image door on nspawn is dead.** `--oci-bundle` rejects the bundle spec
podman/containerd emit and has sat unmaintained since 2022; `pull-dkr` was removed
from systemd; skopeo/umoci→rootfs is a hand-maintained chroot with no production
users found. Software distributed only as an OCI image can never ride lane 1 —
which is why lane 2 is permanent, not transitional.

**Alternatives, rejected with named blockers.** *podman/quadlet*: one real win
(healthcheck→unit red via `--health-on-failure=kill`), everything else lateral, and
NixOS support means a single-maintainer community flake on every service's critical
path plus a known rootful-pod reboot race — wrong trade for 30 rewrites.
*microvm.nix*: best generation-integration of any shape, but reserved RAM per VM
× 30 services and no story for an 8 GB Pi. *NetBird `client/embed`* (the tsnet
equivalent — it exists, userspace netstack, no TUN/root/sidecar; caddy-netbird
consumes it): a technique, not the architecture — bespoke proxy per non-Go service,
mesh DNS unsupported and host-originated UDP broken in netstack mode (kills livekit
media and the exit pod); kept on file for future lightweight cases. *k3s*: cluster
state lives outside generations — violates repo-is-truth structurally. *Incus*:
imperatively-updated guests. *Bare netns-per-service*: the single host nginx cannot
carry 30 identities; multi-unit modules break — it rebuilds the pod mold by hand.

**What changed since 0075**: that session weighed uniformity against a *named-residue
category* it assumed was large. The audit shows the permanent residue is **two
services** and the module-ready upside is **seventeen** — the coexistence tax buys
far more than it was priced at on 08-18.

## Decision

### The ladder — one question per rung, asked in order

| lane | test | what it is |
|---|---|---|
| **0** | needs no mesh identity of its own | plain NixOS host service (unchanged) |
| **1** | a first-class nix path exists: NixOS module, or estate code | **nspawn NixOS container**: `containers.<name>` with `privateNetwork + enableTun`; inside, three ordinary systemd units — the service (typed module options), `services.netbird.clients` (the pod's mesh identity, kernel WireGuard on its own `wt0`), and resolved. **No image, no sidecar container, no docker.** |
| **2** | everything else (vendor OCI image is the artifact) | ADR-0075 unchanged: docker + compose + netbird sidecar, image as a store-built derivation (`pullImage` / vendor-base+layer / `streamLayeredImage`) |

Vendor-vs-self stays a body choice *within* lane 2. Lane assignment is direction,
not per-service decision — each migration still records its reason in its own task
(ADR-0073's Migration rule stands).

**Amended 2026-09-27 (Daniel) — lane 2 is the default, and lane 1 has to earn its place.**
His words: *"the 'nix pulls, docker runs' shape is preferred, even if a nix module exists.
Both lanes should be looked at when setting up a new service and nix only wins if it has a
big advantage over docker run."* So the ladder above no longer stops at "a first-class nix
path exists". Rung 0 stands (no mesh identity of its own → a plain host service); for
everything else, both lanes are weighed when a new service is set up. Lane 2 — nix pulls the
image (a `pullImage` recipe, or an image built from the package set, ADR-0075) and docker runs
it beside its sidecar — is chosen unless lane 1 shows a big advantage, and that advantage is
named in the service's task and ADR. A NixOS module existing is not one by itself; what this
ADR already records as lane 2's price (gate-checked config, per-unit reds, store-served code —
the matrix and nextcloud entries below) are the kinds of advantage to weigh. "Lane assignment
is direction, not per-service decision" no longer holds for a new service: its lane is its own
decision. The amendment speaks to setting up new services; the services already in lane 1 are
not re-decided by it. The title records the rule as first written.

**Amended 2026-09-29 (Daniel) — rung 0 retires, and one question decides for every app.** His
words: *"'Does the app need its own mesh identity? If not, it's a plain NixOS service on the
host and there's no lane to pick.' should not be a rule. For all apps rule 2 [weighing the
lanes] should be the deciding factor. this keeps it simple. 'We go with docker unless nix
offers a big advantage'."* So rung 0 no longer stands: an app that needs no mesh identity of
its own is weighed like any other — docker unless nix offers a big advantage, named in its task
and ADR. In docker it is a pod, and every pod gets the sidecar; `modules/service-pod.nix`
reserves a sidecar-less flag for the first pod that needs none. Like the amendment above, this
speaks to setting up an app, not to what already runs: *"This does not mean I want to migrate
existing lane 1 containers."*

**Amended 2026-10-23 ([ADR-0095](0095-obsidianai-agent-box.md) §4) — the first pods with no
sidecar.** obsidianai's agent box reaches the world through two doors, squid and the gateway that
holds the subscription token, and Daniel's design took them as pods in container-land with no mesh
identity (ADR-0095, *"B block ok"*): nothing on the mesh, the LAN or another pod reaches them — msa2's
own host does, over their bridges. So they are the first users of the flag the amendment above
reserved, `sidecar = false` (`app/obsidianai-squid`, `app/obsidianai-gateway`): the sidecar's image is
neither loaded nor a restart trigger for such a pod, and an assertion refuses it a setup key or a
sidecar seat. A pod that anyone else has to reach is a service and keeps its sidecar.

**Amended 2026-11-14 (Daniel) — the services already in lane 1 move to docker too, on images apart
from the hosts' release.** Read that day against NixOS 26.11's parent ([[release-2611-upgrade]]): a
release bump changes every lane-1 container whole, because each takes the host's module set and
package set, and seven of the fifteen items the read found came from services sharing the hosts'
release — ntfy's module and its door test, two of obsidianai's tests, the hub's fonts, Jellyfin 12 and
vaultwarden's move, all lane 1, and Craig's image, built from the host's package set; the twelve
vendor images pinned by digest did not move at all. Daniel had asked for a release bump that *"just"
changes the underlying system and not the individual containers*, with docker and compose as the
easiest way there. To the agent's proposal — third-party apps on their official images, the estate's
own code on nix-built images whose package set is not the hosts' release, lane 1 kept where NixOS
integration is the service's value — his words: *"yes lets adopt this direction."* That reverses the
line both amendments above drew around what already runs (*"This does not mean I want to migrate
existing lane 1 containers."*).
- **A third-party app** runs its upstream's official image: a `pullImage` recipe pinned by digest,
  which the press moves by its tracked tag (ADR-0075).
- **The estate's own code** runs a nix-built image on a package set that is not the hosts' release.
  Daniel set its bounds — not unstable for everything (*"I dont think switching over to unstable for
  everything is a good idea either?"*), and no hand deciding when it moves (*"I wouldnt want to make the
  decision "update or not" by myself"*); how the press keeps it current is designed with the rebuilt
  press ([[images-own-pin]], ADR-0102). Until then a new image takes the host's set, as today.
- **Lane 1 stays** where NixOS integration is the service's value: exit, whose WireGuard tunnel, policy
  routing and kill switch are NixOS's own networking.
- **One service at a time**, each a task of its own under [[docker-lane-migration]]: Jellyfin first
  (*"Jellyfin can be first, yes."*), on its official image at the version it runs, ahead of msa2's move
  to 26.11, so that 12 comes later as a move of its tag; the others after 26.11 — the agent's proposed
  order, landed at Daniel's go.

**Amended 2026-11-23 (Daniel) — the moves land before 26.11, obsidianai's own code leaves the release
inside its container, and the containers that are little more than nginx stay.** A planning session of
[[docker-lane-migration]] read what each remaining move waits for and found nothing technical: a docker
move needs no newer release, and the press's part 1 decides every input a flake names by its source and
branch, so a package set of the images' own is kept current within its release with no new press code
(ADR-0102's amendment of 2026-11-16). Daniel: *"Unless there are technical reasons for waiting i suggest
we complete the goal (perhaps excluding cleaning up old databases or "leftovers") before 26.11 drops. The
whole goal is about moving stuff out of the press that doesnt need to depend on nix so major rollovers
(like 26.05 -> 26.11) can happen easier without needing on the run fixes."* So:
- **The moves land before msa2's move to 26.11**, in place of the amendment above's "the others after
  26.11" (*"order is ok."*): ntfy and vaultwarden onto their official images, and the estate's nix-built
  images onto a package set of their own, held to the hosts' revision until the hosts move — so that set
  no longer waits for the rebuilt press. Removing what a move leaves behind is not part of that.
- **obsidianai stays in lane 1, and its own code builds from the images' package set** (*"I agree,
  option 2 "replace it" it is."*, *"obsidianai does not become a docker lane."*). The release reaches it
  through its python app — on 26.11's parent python 3.14 and FastAPI 0.141 fail two of its tests — which
  builds as one environment its units call by store path; a pod would have given up its secrets, which
  only the container's own age key reads, and the tie of its api and worker that systemd holds (the
  agent's weighing). The container's NixOS stays on the hosts' release: a package from another package
  set inside a system on it, as ADR-0019's overlay already does with netbird and claude-code. So does its
  agent box's guest, beside the monitor that boots it (*"yes that should follow our nixpgks, so a 26.05
  sandbox under nix 26.11 cannot happen."*).
- **status, games, hub, claude and claude-usage stay in lane 1**, beside exit and, for now, dndlog and
  vault (Daniel, 2026-11-21): *"Id leave them out as well. They may be relevant later, but right now they
  are at low risk of breaking since its basically just nginx."*
- **The images' package set reaches a new release by one change by hand**, after the hosts have landed
  on it (*"yes we have to move the "pin" to nix 26.11 -> afterwards everything moves again. Am I wrong
  here? But its one change."*). Within its release the press moves it with no hand, as it does every
  input; it never moves an input onto another branch, the hosts' nixpkgs included, whose release is
  moved by hand too (`update-guide.md`, «Moved by hand»). The change carries the fixes the images need
  on the new release, apart from the hosts' move; after it both name one branch again.

**Amended 2026-10-23 ([ADR-0095](0095-obsidianai-agent-box.md) §1) — a small VM for a job, beside the
two lanes.** obsidianai's agent runs each run in a VM of its own under cloud-hypervisor (Daniel:
*"VM"*), for a kernel of its own and a launcher with no privilege. It is a job's sandbox, not a service,
so it takes neither lane: started for one request and gone after, its guest a NixOS system of the flake
that msa2's system carries and the press moves like an image (`app/obsidianai-box`,
`hosts/msa2/obsidianai-box.nix`). The gate builds it and cannot boot it ([[gate-boots-a-vm]]), so a
self-test on msa2 is its failure signal. A service keeps to the two lanes.

**Named lane-2 residents, decided now**: gitlab + gitlab-runner (Daniel — omnibus
buys upgrade machinery and support), kestra (its exec sandbox *is* a container
runtime), ytqueue, foundryvtt + minecraft (third-party-flake bodies plus the
instances/license/manual-start machinery, which is pod-mold-shaped — ADR-0016/0028/
0045/0052). The shared netbird-sidecar `pullImage` drv serves lane 2 indefinitely.

**Amended 2026-09-02 (Daniel) — factorio joins the residents ON THE MERITS, its recorded
blocker retired.** The 2026-08-26 audit carried "the Space Age expansion needs a factorio.com
token in the store"; measured false at pickup — the free headless tarball ships the expansion
content, and nixpkgs' `factorio-headless` fetches that very tarball at exact parity — so a nix
path EXISTS and lane 2 is a choice: the games-control pod contract, factorio.com's
stable-channel cadence, and uniformity across the three game servers ("all games docker").
The measurements and the rules are in the twentieth entry below.

**Amended 2026-09-02 (Daniel) — minecraft lands as designated, and the residents list gains
its one NO-UPDATE member.** The lane was never in question (the games-control pod contract and
"all games docker" carry over from factorio); what this landing records is the OTHER axis:
minecraft is the single service on the estate that takes no automated bumps of any kind
(Daniel 2026-07-05, restated at pickup: *"minecraft should NOT receive any automatic
updates"*; ADR-0075's posture amendment names it the one exception). The recipe is shape only
— a declared, readable pin at the byte-identical digest — and the decision moved into the
recipe header with the pin. The twenty-first entry below carries the rules.

**Amended 2026-08-29 (Daniel) — the two canaries join the list, for a different reason than
the rest.** `hello` and `meshcanary` stay lane-2 pods permanently *because lane 2 is
permanent*: with every remaining service's lane designated, the arc ends at 13 lane-1
containers and **14 pods**, so something has to keep proving the pod runtime healthy. Every
other pod also reds on a pod-layer breakage — with its own application's health mixed into the
verdict; hello is the trivial-200 **clean red** that never churns on deploys, and meshcanary
is the same argument for the brokering half (ADR-0072). They are named here rather than
argued per body because neither has a nix-path objection to lane 1 — they are canaries **of
the lane-2 runtime itself**, and migrating one would remove a signal rather than move a
service. Reasons and receipts: [[hello-shape-decision]], [[meshcanary-shape-exemption]].

**Amended 2026-09-01 (Daniel) — matrix joins the list, and it is the second designation
reversal, on new grounds.** tts flipped because its nix path did not exist; matrix flipped
with a first-class nix path PRESENT and measured (synapse module at 1.159.0 — ahead of the
pod; mautrix-whatsapp at exact calver parity; lk-jwt-service packaged, though at 0.4.4
against upstream 0.6.0). The grounds: migration risk on the estate's most user-visible,
most subtly-tuned pod (a musl→glibc postgres restore plus a ~470-line settings translation)
bought nothing the estate's posture requires, because the update axis is NOT a lane
property — once [[press-recipe-versions]] lands, a recipe tracks the vendor directly where
lane 1 waits on nixpkgs packaging (the lk-jwt lag above is the measured example). The full
weighing, including what lane 2 forgoes (gate-checked config, per-unit reds, two retirable
secrets) and the module fights a future lane-1 revisit would meet (the nixpkgs
mautrix-whatsapp module's `apply`-merged `permissions."*" = "relay"` default and its
runtime-minted registration tokens), is in [[service-shape-migrate-matrix]].

**Amended 2026-09-01 (Daniel) — nextcloud's designation is CONFIRMED at parity, and the
grounds on record are replaced.** The designation rested on a version blocker ("nixpkgs
tops out at 32; majors can't skip") that expired before the migration ran: at pickup the
pin shipped `nextcloud34 = 34.0.3` — exactly the running release (live `status.php`:
34.0.3.2) — with the first-class module present. Lane 2 was chosen anyway, on the matrix
grounds: a lane-1 move meant a musl→glibc postgres dump/restore (the two-recipes/libc
rule) plus a vendor-rsync-tree → module-store-layout translation — config.php with the
instance secrets, the apps split, the data-dir remap, three `occ files_external` mounts —
on the estate's heaviest and most user-visible state (every friend's sync client), buying
nothing the posture requires, because the update axis is not a lane property
([[press-recipe-versions]]; majors are path-ruled deliberate in BOTH lanes — a package-attr
edit vs a tag edit, with the ADR-0075 picker as nextcloud's known second customer either
way). What lane 2 forgoes stays named for a future revisit: gate-checked config, per-unit
reds, and store-served code — which would structurally end the entrypoint-rsync dance the
ADR-0064 runtime hook exists for (in lane 1 that patch becomes a build-time package
override). One correction a future reader needs: nixpkgs channels DROP old majors
(nextcloud31 is already a throw at this pin), so a lane-1 estate that lags >1 major must
walk intermediate hops via older nixpkgs revisions — the vendor registry keeps every major
forever. Weighing and receipts: [[service-shape-migrate-nextcloud]].

### The spike gate ([[nspawn-first-container]])

The spike **is** the first lane-1 migration — the smallest real one: **dndlog**
(static nginx, read-only content, no app state), deliberately *not* tts (a spike
proves one unproven thing; tts would stack three novelties — the unproven netbird
pair, new kokoro-shim code, and stateful media mounts). Five proofs, all required:

1. **Identity**: the container's netbird peer comes up and its identity persists
   across restarts — carried over from the docker pod's `nb-state` volume without
   re-enrollment if possible (the WG key lives in `config.json`; inferred, must be
   measured), else an enumerated IP change per ADR-0073 rule 1.
2. **Reachability**: an ACL'd mesh peer reaches the service via `wt0`, TLS
   terminated in-container by the bind-mounted wildcard cert (rules 2/3), Gatus row
   continuity (rule 8).
3. **Failure signal, fired once on purpose**: `container@dndlog` stays green while
   an inner unit fails — so the same change teaches msa2's health publisher to read
   inner units (`systemctl -M <name> --failed`), and the red is proven by breaking
   an inner unit deliberately. A lane-1 container without this is unshipped
   (the "replacement ships its failure signal" lesson, pre-paid).
4. **Cost**: eval/build delta on msa2 measured with `nixpkgs.pkgs = pkgs;` set.
5. **Rollback**: one generation switch restores the previous container config,
   measured, and the docker pod is deleted in the same MR only after 1–4 hold.

### Rules carried, revived, or added

- **ADR-0073 rule 4 returns, deliberately**: everything that enumerates services —
  the press's stop-all step, the deploy health gate, the reaper, estate-gc's
  docker keep-set scope, runbooks — speaks both `manamesh-pod-*` and
  `container@*` from the first migration on. Each enumeration is extended in the
  same MR that creates its first lane-1 consumer, never later.
- Rules 1–3, 6–8 of ADR-0073 apply to lane 1 verbatim (identity persistent or
  enumerated; host decrypts, container mounts; TLS host-issued, bind-mounted,
  reload path; `app/<svc>/` stays the unit of a service — lane-1 services keep
  their folder as the module-config home; version-holding is a pinned attribute;
  probe continuity).
- **Lane-1 hygiene, from the findings**: container names ≤ 11 chars; per-container
  `system.stateVersion`; resolved inside; `timeoutStartSec` sized per service;
  `nixpkgs.pkgs = pkgs;` always; veth egress NAT restricted to the netbird control
  plane's needs, honoring ADR-0068's no-LAN posture — and that NAT is **one shared unit
  per host, never a per-service copy** (amended 2026-08-23 at the second migration; the
  shared unit asserts subnet uniqueness, /12 containment, name length and that each
  member names a real container, so the next lane-1 service cannot reintroduce the
  collision). Veth /24s are allocated DOWNWARD from the top of ADR-0063's 172.16/12,
  away from docker's upward-growing pool.
- **A cable is not a local door** (added 2026-08-29 — ADR-0068 amendment #2). A lane-1
  container is reachable over the mesh ONLY: `MANAMESH-VETH` denies container-land into
  any `ve-+` and any `ve-+` into container-land, so a service's inbound consumers are
  exactly the peers `netbird/` grants. Measured before the rule: pod→cable and cable→cable
  were open for all four containers, and obsidianai ↔ claude-usage had gone P2P over it.
  Open service ports on `wt0` (`networking.firewall.interfaces.wt0.allowedTCPPorts`), never
  on every interface; a host-side consumer with no identity of its own (a CI job) borrows
  its runner's — [[ci-reach-via-runner]].
- **In a shared-netns pod, the lane is set by its LEAST nix-native member** (added
  2026-08-23 at tts's migration). One netns is one runtime: pod members cannot split
  lanes, so a single vendor-only member puts the WHOLE pod in lane 2, however
  module-ready its siblings are. Two corollaries, both paid for by tts:
  - **A library in the pin is not a nix path to a server.** The rung-1 question is
    whether nixpkgs packages *the thing the pod runs*. Where it packages a library the
    upstream also wraps in a server we would otherwise have to write ourselves, the
    honest answer is rung 5 — new code — and the member is vendor-only.
  - **Lane 2 is a destination, not a holding pen.** A service that lands there is
    finished, not waiting: its images are store artifacts, its build machinery is
    deleted, and the ADR-0075 body choice inside lane 2 is the remaining question.
- **Interim rule for [[service-shape-migrate-rest]]**: while the spike is open,
  image-migrate only services that are lane 2 in *both* worlds (sidecar drv,
  kestra, foundry, minecraft, ytqueue). Module-ready services hold — no image.nix
  gets written only to be deleted.

## Consequences

- **The press simplifies for lane 1**: `nix flake update` moves those services
  directly — no prefetch, no recipe, no picker (version policy = pinned package
  attribute, rule 7; path-ruled services would get picker rule functions writing
  nix attrs, but the known path-ruled ones — gitlab, nextcloud-major — sit in
  lane 2 or wait on the nixpkgs channel anyway).
- **The gate gets teeth**: lane-1 config errors fail `nix flake check` pre-merge
  instead of misbehaving post-deploy.
- **Vendor packaging is replaced by nixpkgs'** for lane-1 services (0073's recorded
  cost, now accepted per-service at migration time): different bugs, nixpkgs' pace.
- **Two dialects forever** — the named price. Bounded by: lane 2 shrinks toward
  gitlab+runner, kestra, ytqueue, foundry, minecraft; every enumeration extension
  ships with its first consumer.
- **docker's footprint shrinks** toward the lane-2 residue; estate-gc's docker
  keep-set covers less over time; msa2 host builds get heavier (lane-1 closures)
  while its docker image store lightens.
- **~17 real migrations instead of ~17 image swaps**: one per session, stateful
  ones with kopia continuity at cutover, spread over months at one-in-flight pace.
  vault was the second migration and is DONE (2026-08-23 — the mold extraction; it
  needed no new mechanism and produced the shared egress unit above). **tts was third and
  landed in LANE 2** (2026-08-23, [[service-shape-migrate-tts]]) — reversing this ADR's own
  designation, and the reversal is the point: the audit had read "`python3Packages.kokoro`
  is in the pin" as "the engine has a nix path", but that package is the *library*, while
  the pod runs remsky's Kokoro-FastAPI **server**, which ships only as an OCI image. Lane 1
  was measured and would have WORKED (2.6× realtime, 3.25 GiB closure, weights loadable
  straight from the store — all in the task); it was rejected because it meant authoring the
  upstream's missing server and trading a server released nine days earlier for a library
  dormant since 2025-08-06. The estate-code half still moved: the portal is a
  `streamLayeredImage` of repo source, and the CI lane, Dockerfile, registry image and
  deploy-token all died with it.
- **claude-usage was fourth and is the first lane-1 service running ESTATE code**
  (2026-08-26, [[service-shape-migrate-claude-usage]]) — the application mold, which
  claude and obsidianai copy next. What it adds to the static mold, as rules:
  - **The container name is not the peer name.** NixOS asserts ≤ 11 characters under
    `privateNetwork` (the veth is `ve-<name>`), and a mesh peer name need not fit: the
    container is `claudeusage`, the inner `networking.hostName` is `claude-usage`, and
    because the netbird client reports the system hostname the peer, its DNS label and
    the Gatus row keep their name. dndlog and vault never had to split the two.
  - **Estate code runs from the store, defined once.** `app/<svc>/app.nix` returns the
    Python env and the app root; the container's unit and the flake check import the
    same file, so the gate tests the env the unit runs (the lane-2 image.nix/flake-check
    pair, folded into one definition).
  - **A read-write state bind keeps the host path.** `/data` is the host's
    `/var/lib/claude-usage`, the pod's own bind; the inner user takes the host dir's uid
    (1000) explicitly — no `privateUsers` shift — so the pod era's file is the container's
    file and a generation rollback reads what the container wrote.
  - **Vendor CLIs come from nixpkgs, unstable where the channel lags** (ADR-0019
    amended): `pkgs.claude-code`, unfree, allowed by name on the host. The service's
    version-mirroring User-Agent is derived from the package rather than typed twice.
  - Still unpaid by this one, because it needed none of them: secrets into a container
    (its only sops key was a spent setup key), kopia continuity (exempt), and the
    backups orchestrator's `container@` dialect — vaultwarden's to pay.
- **claude was fifth** (2026-08-30, [[service-shape-migrate-claude]]) — the application
  mold plus vaultwarden's secret shape, and the first lane-1 service whose consumers have
  no mesh identity of their own. What it settled, as rules:
  - **A lane-1 door opens on `wt0` only**, and a consumer with no identity borrows one:
    CI jobs reach claude through their runner's forwarder over the mesh
    ([[ci-reach-via-runner]]) under a declared `srv_acc_claude` grant — the door's access
    list is exactly the two policies `netbird/` names. The docker-street alias, the one
    local path the pod era needed, is gone with the pod.
  - **Not every migration has state to carry.** `~/.claude` is session leftovers, so the
    container's own tree holds it and no bind mount — hence no uid lockstep — exists.
  - **A pin retired is a version that moves**: the CLI went 2.1.232 → 2.1.245 at cutover
    on the overlay alone; the startup selftest and `claude:gate` are the contract's proof.
- **obsidianai was sixth** (2026-08-30, [[service-shape-migrate-obsidianai]]) — the fullest
  copy of the mold so far, and the LAST `@anthropic-ai/claude-code` npm pin in the estate. What
  it settled, as rules:
  - **Count a pod's inbound grants and its secrets AT THE POD, never from prose.** Six files
    called obsidianai "identity-only" against a live Gatus grant (`:8100`, 2026-07-22), and
    the task said six secrets where the pod's template rendered nine values from three
    envelopes. A Gatus row IS an inbound door; the sops TEMPLATE is the secrets inventory.
  - **A value another PERMANENT pod also renders stays encrypted twice for good** (the mailmesh
    Google client pair: kestra + obsidianai) — said in both files' headers so a rotation edits
    both; a value only the migrating service reads MOVES (the digest refresh token).
  - **Two processes under one entrypoint become two units TIED both ways** — `Requires`/
    `After`/`BindsTo`/`PartOf` on the worker, `Wants`/`PartOf` on the api — because the api's
    startup sweep is what requeues a job the worker died inside. Measured in a VM test that
    kills each half: an auto-restart PROPAGATES through `PartOf`, so no hook script is needed;
    `After=` only orders the dispatch of a `Type=simple` unit, so the worker keeps the
    entrypoint's 30 s health wait as `ExecStartPre`.
  - **Carry `~/.claude` when it holds open work** (27 MB of resumable room sessions here, where
    claude's was leftovers) — a second one-shot beside the identity seed; Daniel's call.
  - **A guard script the agent may run but must not modify is a store program**, not a
    root-owned file: `safe-curl`/`todoist` moved onto the worker's PATH from `app.nix`.
- **exit was seventh** (2026-08-30, [[service-shape-migrate-exit]]) — the Mullvad exit node
  (ADR-0037), the estate's only FORWARDING peer, and the first lane-1 service whose task card had
  described a different service. What it settled, as rules:
  - **A card's shape sentence is a hypothesis until `app/<svc>/` and the service's ADR have been
    read.** "Nothing unusual — no state, one secret, no consumers, no new mechanism" stood against
    a second WireGuard tunnel, a kill switch, a second secret, two devices as consumers, and a
    Gatus row that did not exist (the goal's Briefing carries the corollary).
  - **A routing peer owns forwarding and a LOOSE reverse-path filter, explicitly.** NixOS's
    strict default walks the `iif wt0` steering rule into the tunnel's table and drops both
    directions — a check a docker netns never had. `services.netbird.useRoutingFeatures` sets the
    same pair but couples v4 and v6 forwarding into one switch; `egress.nix` owns both so the v6
    half is a visible decision.
  - **The egress is ONE module with two consumers.** `app/exit/egress.nix` — the tunnel
    (`networking.wireguard`, key from a sops file, routes confined to table 100), steering (an
    `ip rule` unit that waits for nothing), SNAT + the kill switch (`networking.nftables.tables`,
    the first lane-1 guest on the nftables backend), the watchdog (a timer that FAILS a unit) — is
    imported by the container and by `tests/exit-egress.nix`, which proves all of it on real
    WireGuard links across three VMs, the kill switch's leak detector included (proven by removing
    the kill switch once).
  - **A replacement's failure signal is an inner unit that fails.** The image's HEALTHCHECK had
    answered to nobody; `exit-tunnel-watch` reds `hosts_msa2` (`exit-inner-1-failed`), and the
    `exit` Gatus row (icmp, the estate's first) covers the peer being up at all.
  - **A container can forward IPv6 where the pod could not** — docker's read-only `/proc/sys`
    had silently kept devices' v6 dropped at the exit; enabled by Daniel's call, the `inet` kill
    switch covering both families.
- **status was eighth** (2026-08-30, [[service-shape-migrate-status]]) — the doorman in front of
  the estate's health dashboard (ADR-0033): nginx passing everything through to Gatus on the Pi,
  no content, no state, no secret — the vault mold minus its content plus one `proxyPass`, and
  the first container since claude-usage with no age identity at all. What it settled, as rules:
  - **A service that IS the window onto the monitor gets no row — the receipt is a read through
    the front door, the permanent signal is the inner-unit sweep.** A row cannot fire when Gatus
    is down (Gatus is what would fire it), only duplicates `hosts_msa2` when msa2 is down, and
    would have probed under the *monitor* grant, a door nobody uses. The doorman broken with
    Gatus fine is what the lane-1 sweep catches (`status-inner-N-failed`) — more than the pod
    ever had; the cutover is proven by the session's own workstation reading the statuses API
    through the front door at every tick across the switch. Known limit, shared by every
    container: the sweep sees a unit that STAYS failed, not one restarting forever.
  - **What a proxy must carry verbatim is DECLARED and pinned, not re-measured**: the
    frame-ancestors CSP the wall's frame depends on, the websocket upgrade Gatus's page rides,
    and the Pi upstream by IP — `checks.status-invariants` reads them back off the container
    config (the "assert the configuration exists" rule), which is why this migration needs no
    VM test: nothing here behaves in a way the live cutover does not prove better.
- **games was ninth** (2026-08-30, [[service-shape-migrate-games]]) — the friends' games dashboard
  (ADR-0045/0058): nginx serving a hand-rolled page, the BlueMap world map and the Minecraft pack,
  proxying two `/api` routes to games-control with a bearer stapled on server-side. Chosen on the
  merits against staying a pod (the docker lane was weighed and recorded in the task's Log — the
  pod was already image-complete): nginx moves with the press instead of by a hand-typed digest,
  the inner-unit sweep replaces no signal at all, and two docker-only tricks die. What it settled,
  as rules:
  - **A vendor entrypoint's substitution trick becomes a sops template rendered to an nginx
    `include`, owned by the web server's user.** `services.nginx` has no envsubst and needs none:
    the one secret line is rendered INSIDE the container (vaultwarden's shape), chowned to `nginx`
    (uid 60 — the NixOS unit's master, its `-t` pre-start and its reload all run as that user;
    `tests/sops-in-container.nix` S5 pins that an owner-set template is readable by its owner),
    and the vhost includes it by path, so the store holds the path and never the token, nginx's own
    `$variables` are substituted by nothing, and a rotation reloads nginx through sops-nix's
    `reloadUnits`. Build-time validation is gixy, not `nginx -t`, so a runtime-only include passes
    the gate (measured). hub inherits this verbatim for its two lines.
  - **Repo-held content and store paths are served straight from the store — a container sees
    `/nix/store`.** No bind for the site, no env-file hop for the pack (the pod needed one to reach
    a path outside its own app dir). ⚠ Served from the store is not moved by the press: minecraft's
    pack changes only by deliberate PR (CLAUDE.md's one exception), and the container file says so.
  - **A secret two permanent readers hold stays encrypted twice** — the daemon (host-side) and
    kestra keep `app/games/secrets.yaml`, the container gets its own envelope; both headers name
    the other (the obsidianai/kestra rule, applied to a value the HOST itself still reads).
  - **A container may hang off a master switch.** The whole `app/games/container.nix` config sits
    under `manamesh.games.enable`, like the game pods — the first conditional container; its tree
    (and the identity in it) survives an off flip, and `checks.games-invariants` asserts the
    off-mode shape when the switch is false rather than failing on an absent container.
  - **A pod whose nginx read as ROOT must have its host trees measured before a uid-60 nginx
    reads them** (the BlueMap dir: 154,888 entries, all world-readable — no group trick needed).

- **Amendment (2026-08-30, [[service-shape-migrate-hub]]): hub is the TENTH lane-1 service**
  (`app/hub/container.nix`) — the wall dashboard itself, the sidecar+nginx mold's last static
  resident. Games' include-template mechanism was applied twice over (two bearers, two sops
  templates, two `include`ing routes) and generalised by count with no new machinery. What it
  settled, as rules:
  - **A WRITABLE host contract crossing into lane 1 changes hands, in the same change.** The
    demand mechanism (README §demand) has nginx appending to host files whose mtimes the
    collectors read; the pod's vendor nginx wrote them as root and `hub-demand.nix`'s own
    comment predicted the breakage ("if that ever changes, this mode is the thing that
    breaks"). The lane-1 nginx is uid 60, and a bind mount carries raw numbers (the
    vaultwarden rule, now measured on the WRITE side) — so the dir and every log are owned by
    the static nginx uid on BOTH sides (`config.ids.uids.nginx`, the tls.nix precedent), and
    each declared feed's log is PRE-CREATED by tmpfiles so no root-side creator (`hub-demand
    poke` on a fresh box) can hand nginx a file it fails to open at start. Ask of every
    migration: *which of this pod's mounts does the service WRITE, and what uid does the
    replacement write as?* — the read-side measurement rule above is only half the question.
    **And the third half, measured the hard way at this cutover (2026-08-30, ~35 min dark —
    the arc's first failed landing): the write path must also be whitelisted in the INNER
    UNIT's sandbox.** nixpkgs units ship `ProtectSystem=strict`, which presents the whole
    tree read-only to exactly the service the bind exists for — ownership right, mount
    right, and nginx still red-looped on `open() … (30: Read-only file system)`. The fix is
    one additive `serviceConfig.ReadWritePaths` line, the invariant now pins it, and the
    question generalises: *a NixOS module's service is sandboxed by default where a vendor
    image's process was not — every path the pod's process touched needs an answer from the
    unit's sandbox, not just from the filesystem.*
  - **A dev harness that lifts config from the shape's old home moves with the shape.**
    `tools/preview.py` parsed the CSP out of `config/nginx.conf` precisely so preview could
    not drift from production; the migration deleted that file, so the lifter now reads
    `container.nix` — same regex, one source of truth kept. Grep the service's tools for its
    config paths before calling the file deletion done.
  - **A store-served page that must notice its own change cannot key on ETag** — nginx derives
    ETags from mtime+size and store mtimes are constant, so an edit preserving byte count
    would never trigger. Hub's `app.js` already hashes the CONTENT of the files it is made of
    (adapted 2026-08-22, when the pod first served from a store copy) — checked at pickup, not
    rebuilt. A future lane-1 page with a self-reload inherits that question.

- **jellyfin was ELEVENTH** (2026-08-31, [[service-shape-migrate-jellyfin]]) — the media
  server: the first network mount and the first device across the lane-1 boundary, both
  proven by a landed throwaway spike (`jfspike`) before the service was written — the task's
  own precondition, honored as an MR of its own. What it settled, as rules:
  - **A bind mount of a network filesystem is a UNIT relationship, not a namespace trick.**
    The containers module turns every bindMount source into `RequiresMountsFor`, so a
    `/tank/media` bind generates `Requires=tank.mount` + `After=tank.mount`. Measured both
    ways on the spike: a container start with the mount inactive PULLS IT UP (~3 s); a
    `tank.mount` stop takes the container down CLEANLY — so `Restart=on-failure` correctly
    does nothing, a converge starts only new/changed units, and the container stays down
    until started. The docker pod's namespace-held-superblock behavior does not exist in
    lane 1 — and the dependency is kept, because it enforces the storage-reboot rule
    ("storage reboots only under stopped consumers") by construction. Corollary, applied in
    the same MR: **an automount idle-expiry above a Required mount is a scheduled outage** —
    it never fired in production (measured), and its only possible effect had become a
    permanent quiet stop of the media server, so `storage.nix` dropped it; and the
    mount-timeout grew 30→120 s because a start job killed by a failed dependency does NOT
    retry (the mesh-warm-up boot race, measured 2026-08-30, killed the mount's own NFS retry
    loop at 30 s).
  - **A device door has two declared halves.** `container@` runs `DevicePolicy=closed`, so
    the host side is `allowedDevices` (the render node) + the `/dev/dri` bind — and the
    inner side is `hardware.graphics.enable`, because a node without the Mesa/VAAPI
    userspace behind `/run/opengl-driver` gives "no VA display" (measured). The render gid
    is the SAME static 303 on both sides (nixpkgs declares the group unconditionally), so
    group membership is the entire grant — ADR-0039's opt-in contract, lane-1 form.
  - **Config that was "enabled in the admin UI" is a hypothesis — read the live file.** The
    pod's `encoding.xml` said `HardwareAccelerationType=none`: the click was never made and
    the pod software-transcoded its whole life, invisibly (streams still played). The lane-1
    form declares the transcode config and FORCES it (`forceEncodingConfig`), capability-
    honest per the silicon (no AV1 encode; tone-mapping off until the OpenCL stack is proven
    — a follow-up, never a cutover rider). The class: every "set once in the UI" step a
    migration inherits gets its live artifact READ, not trusted.

- **ntfy was TWELFTH** (2026-08-31, [[service-shape-migrate-ntfy]]) — the pager, whose peer
  identity is load-bearing (its mesh IP is hard-pinned in five files, so "same peer, same
  IP" was the design, not a nicety) and whose cutover window is push-blind by construction
  (email stays; the watch ran workstation-side against Gatus's API). What it settled, as
  rules:
  - **A frozen release channel can make lane 1 a DOWNGRADE — the unstable overlay is the
    parity lane.** 26.05 froze `ntfy-sh` at 2.26.0 while the pod ran v2.27.0 (with
    schema-touching migrations between them), so "lane 1 from stable" meant downgrading the
    estate's pager against DBs the newer version wrote, and "wait for stable parity" meant
    ~26.11. The existing `fromUnstable` input (ADR-0019's permanent pattern) is the third
    answer: exact parity at the cutover, upstream cadence after it — and the subscribe CLI
    on every flake host moves in lockstep, so client and server stay matched. The check that
    makes it durable: `checks.ntfy-invariants` FLOORS the version at the pod's 2.27.0, so a
    lost overlay line reds the gate instead of silently downgrading. Ask of every remaining
    migration: *what does the pin's channel carry, and in which direction is the move?*
  - **`DynamicUser=true` meets the pinned-uid rule through systemd's static-user override —
    but the uid is only ONE of its effects, and the others don't yield.** The module's unit
    is DynamicUser with a uid-less user; per systemd.exec(5) a statically allocated user of
    that name wins, so pinning 1400 on both sides works unchanged (proven in
    `vmTests.…ntfy-state-ownership`, with the unit's full hardening, inside nspawn). Two
    non-uid effects re-route the migration: its **strict filesystem wall held even against
    the module's own explicit `ProtectSystem=full`** — measured on the test's first run,
    the unit dead in 184 ms with "attempt to write a readonly database" — so the
    bind-mounted state path needs an explicit `ReadWritePaths` door (hub's session-10 fix
    class, caught by the VM test this time, pre-merge; the invariants check now pins the
    line). And its `StateDirectory` points at `/var/lib/private/<name>`, which the
    migration ignores — so unlike vaultwarden, nothing unit-side re-owns the bind-mounted
    tree, and the host tmpfiles `Z` line is the ONE chown mechanism, firing in the cutover
    switch's activation between pod-stop and container-start. First migration whose tree
    actually changed owner at the switch.
  - **A module's `mkDefault` can silently ENABLE a feature the pod had OFF.** Upstream ntfy
    treats "attachment cache dir is set" as the attachments on-switch; the pod never set it;
    the nixpkgs module defaults one in. Parity therefore needed an explicit empty-string
    override — pinned by the invariants check, proven by a refused upload in the VM test.
    The class, for every settings-translation migration: diff the module's defaulted
    settings against the pod's config for what the module ADDS, not only what it renames.

- **matrix was THIRTEENTH and landed in LANE 2** (2026-09-01,
  [[service-shape-migrate-matrix]]) — the second designation reversal, with a nix path
  present (see the residents amendment above for the grounds). The shape: the pod
  unchanged, its three hand-typed pins now `pullImage` recipes
  (`app/matrix/{synapse,whatsapp,lk-jwt}-image.nix`) at byte-identical digests. What it
  settled, as rules:
  - **A lane flip is an update-machinery claim, and the claim must be checked against the
    press, not assumed.** "Lane 2 = frozen" was the state of the day (`prefetch_pins()` resolved
    the gitlab pair only until 2026-09-03), not the lane's structure; [[press-recipe-versions]]
    makes a recipe track its vendor directly (parts 1 and 2 live 2026-09-03). The matrix
    recipes follow their VERSION TAGS (shape `v*.*.*` / `*.*.*`): `latest` was measured and
    rejected on this pod's own registries — dock.mau.dev's is a moving commit build with no
    labels, ghcr's synapse `latest` a second build of the release with a different digest —
    superseding the `latest` + OCI-label note recorded here on 2026-09-01.
  - **A `:latest`-frozen digest resolves through the image's own OCI label** —
    `org.opencontainers.image.version` on the running image named 0.5.0 where the
    reference named nothing (the kokoro precedent, now proven on a second registry); the
    recipe's tag carries the resolved version, so the pin is readable from the repo.
  - **A module rejected on shape is recorded where the next reader will look**: the
    mautrix-whatsapp module's `apply`-merged wildcard-relay default and registration-token
    minting are in the residents amendment, so a future lane-1 revisit starts at the
    evidence instead of rediscovering it at translation time.

- **nextcloud was FOURTEENTH and landed in LANE 2** (2026-09-01,
  [[service-shape-migrate-nextcloud]]) — the designation CONFIRMED at parity after its
  recorded version blocker expired (the residents amendment above carries the weighing).
  The shape: the pod unchanged, the registry-built custom image now
  `app/nextcloud/image.nix` — ADR-0075's FIRST vendor-base + nix-layer body: the vendor
  `34-fpm` base at the byte-identical digest plus one customisation layer (ffmpeg-headless
  + the ADR-0064 hook), app and cron on ONE compose variable so the digest-lockstep rule
  is structural. What it settled, as rules:
  - **"Restate Entrypoint/Cmd" was HALF the Env-only-overlay rule — restate the base's
    ENTIRE non-Env config, and gate the equality.** The first landing dropped the base's
    `WorkingDir`; every host reconciler execs a relative `php occ`, so activation
    red-lined after a 600 s wait while the front door served green, and deploy-pull rolled
    back + quarantined `093d015` — the mold's failure signal end to end, fixed forward by
    MR. The sharpened rule is ADR-0075 §Config overlay is Env-only; the machinery is
    `checks.nextcloud-image-config-parity` (final `.config | del(.Env)` EQUAL to the base
    tar's — sad path forced once; a deliberate divergence edits the check in the same MR).
    craig's two vendor-base images are the intended second customer; generalize the check
    to a helper at that second use.
  - **A customisation layer must respect the base's usr-merge**: `/bin` is a SYMLINK to
    `usr/bin` in Debian bases, and a real `/bin` directory in an upper layer replaces it —
    hiding `/bin/sh` from every shebang. The layer lands in `/usr/local/bin` (first on the
    vendor PATH); measured from the base's layer 0 before the first build.
  - **A vantage needs a policy, not just a route**: the preview proof could not run from
    msa2's host identity (no grant to the pod's `:443` — exit 7); it ran from a
    workstation inside `acc_nextcloud`. "curl --resolve from the host" is a pattern that
    exists per-policy (kestra-stats), not a property of hosts.

- **craig was FIFTEENTH, in LANE 2 as designated** (2026-09-01,
  [[service-shape-migrate-craig]]) — the deepest build stack in the estate (a four-app
  yarn-workspaces monorepo at a git SHA, Node 18.18.2/yarn/pm2 in upstream lockstep, two
  grep-guarded NFS patches, gcc-compiled cook helpers) became `app/craig/image.nix` +
  `exporter/image.nix`, and the LAST two registry-built pod images died with their CI
  lane. The lane held on the merits: nixpkgs packages neither the bot nor its Node 18
  (EOL — dropped from the pin), so lane 1 meant the same rung-5 packaging PLUS a full
  runtime migration on a friends-visible stateful pod. What it settled, as rules:
  - **Pure `streamLayeredImage` beat the anticipated vendor-base + nix-layer, and the
    parity-helper's "second customer" never materialized** — a nix build cannot run apt,
    so an ubuntu base buys only its glibc, and THAT is a trap: native modules compiled in
    the sandbox link nix's newer glibc and would not load under the base's. A
    from-scratch image also writes its ENTIRE config explicitly — nothing inherited,
    nothing droppable, no parity check to need. The restate-everything rule remains
    vendor-base-only law.
  - **A toolchain pin the channel dropped is still honorable: fetch the vendor's exact
    artifact and patchelf it.** Node 18.18.2 is the SAME official dist tarball the
    Dockerfile fetched, rebound to nix's loader — the §5 lockstep survives nixpkgs' EOL
    removal, and the native modules it hosts compile against the same glibc they run on.
    Corollary, same family: prisma engines are pinned to the CLIENT's engine commit
    (`@prisma/engines-version` in upstream's lock) — nixpkgs' prisma-engines (7.x) can
    never serve a 5.12 client.
  - **The estate's first offline yarn-workspaces build, as a mold**: `fetchYarnDeps` +
    `yarnConfigHook` (1021 registry tarballs + one codeload fork, one hash); the hook
    patches only the ROOT `node_modules`, so each workspace's nested bins keep
    `#!/usr/bin/env node` — ENOENT in the sandbox, and **sh reports a missing
    INTERPRETER as "command not found"**, pointing at the wrong suspect. `patchShebangs
    apps/*/node_modules` in the build; gyp needs setuptools' distutils shim under
    python ≥ 3.12.
  - **A copied layer is reference-scanned, and nix's ld wrapper plants `-rpath $out/lib`
    in every binary it links — a SELF-reference that ships the whole tree TWICE.**
    Measured: 7 cook binaries + opus.node carried it, image closure 2.6 GiB;
    `patchelf --shrink-rpath` on the build products (and deleting gyp's `build-tmp`,
    which symlinked the build python into the image) took it to 1.69 GiB with the tree
    in the image exactly once. Ask of every from-source artifact copied into an image:
    *what did the linker write into it?*
  - **The vendor-image door OPENED mid-arc and was recorded, not taken**:
    `ghcr.io/craigchat/craig` exists since 2026-06-07 (after this estate's Dockerfile).
    Not for a migration (it moves the version and upstream's config contract mid-cutover,
    and the flock patches would target built artifacts) — but the next deliberate SHA
    bump weighs it against the nix build (`update-mechanism.md` §0).

- **livekit was SIXTEENTH, in LANE 2 as designated** (2026-09-01,
  [[service-shape-migrate-livekit]]) — the smallest lane-2 landing the arc has: the pod
  unchanged, its one remaining hand-typed pin now `app/livekit/image.nix` at the
  byte-identical digest (the kokoro/matrix `pullImage` mold; sidecar, config-render and
  nginx already rode the shared recipes). The designation ground was RE-MEASURED at
  pickup rather than inherited, and held: nixpkgs at this pin ships livekit **1.11.0**
  against the running **v1.13.5** — the arc's one case where lane 1 is a two-minor
  DOWNGRADE of a vendor-moving service (the task's 2026-08-26 audit line, still true at
  landing). Nothing new settled; one fact recorded where its consumer looks: the image
  carries `org.opencontainers.image.version: v1.13.5` (measured on the store tarball),
  so the recipe joined [[press-recipe-versions]]' exact-tag customer list with the
  OCI-label extraction route already proven for it.

- **kestra was SEVENTEENTH, in LANE 2 as designated** (2026-09-01,
  [[service-shape-migrate-kestra]]) — the residency this ADR decided at the start ("its
  exec sandbox *is* a container runtime"), re-verified at pickup: nixpkgs at this pin
  has **no kestra attribute at all** — one of the two genuinely vendor-only services of
  the 2026-08-22 audit, still true. Two recipes at byte-identical digests:
  `app/kestra/image.nix` (the engine) and `app/kestra/exec-image.nix` (the podman
  sandbox — digest-only since 2026-06-27, its version now readable for the first time:
  **podman 5.8.2** via the OCI label). The toolbox rule's question was asked for the
  exec seat and answered `pullImage` (Daniel): the seat runs a full rootless
  container-runtime daemon, not a shell — upstream's packaging (setuid uidmap shims,
  storage/policy defaults, the spike-proven seccomp posture) is the value; the rejected
  store-built lane was measured first (nixpkgs podman **5.8.6**, ahead of quay's
  `stable`) and declined for re-deriving that packaging inside the estate's security
  boundary with no byte-parity proof possible. What this landing SETTLED beyond the
  shape: the engine pin's **three hand-synced homes became one source + one copy** —
  compose and the flows-sync CLI now read the recipe itself (that pairing was
  comment-only once and missed once, v1.3.29/v1.3.28), and the gate job's registry ref
  is the single deliberate copy, held to the recipe by the re-pointed declared-pin
  lockstep (a runner pulls `image:` before repo code runs — a platform limit, so the
  copy is irreducible). kestra stays **attended** (ADR-0065) — the shape changed,
  the policy did not.

- **foundryvtt was EIGHTEENTH, in LANE 2 as designated** (2026-09-01,
  [[service-shape-migrate-foundryvtt]]) — the residency this ADR decided at the start
  ("third-party-flake bodies plus the instances/license/manual-start machinery"),
  re-verified at pickup: nixpkgs at this pin has **no foundryvtt attribute at all**
  (both spellings), and what the pod runs is felddy's LAUNCHER — the vendor's
  download-with-creds mechanism itself, which no package set can carry. One recipe at
  the byte-identical digest: `app/foundryvtt/image.nix` (the pod's ONLY hand-typed pin;
  sidecar and nginx already rode the shared recipes). What this landing made legible:
  the **14.x hold now sits where the pin lives** — a core major is a one-way world
  migration, said in the recipe header a bump MR must scroll past — and the version
  felddy installs was proven to ride the image CONFIG (`FOUNDRY_VERSION=14.365` in
  Config.Env, measured on the store tarball), so the local retag cannot move it. The
  estate's only multi-instance pod crossed with its machinery untouched: `podUnitsFor`,
  games-control's bridge-IP `/api/status`, `exclusiveInstances` — the pod contract held
  through the shape change, which is exactly why lane 2 was structural here rather than
  a preference. The recipe joined [[press-recipe-versions]]' customers in the CHEAP
  class (felddy publishes a floating major tag `14`, making the hold the resolver's own
  bound; OCI version label `14.365.0` measured present).

- **ytqueue was NINETEENTH, in LANE 2 as designated** (2026-09-01,
  [[service-shape-migrate-ytqueue]]) — the download portal (ADR-0042): the pod unchanged,
  its two remaining hand-typed pins now `pullImage` recipes at byte-identical digests.
  The residency re-measured at pickup, not inherited: nixpkgs at this pin has NO ytptube
  at all — package or module — and its `bgutil-ytdlp-pot-provider` attr builds the repo's
  `plugin/` sourceRoot: the yt-dlp PLUGIN, not the Node provider SERVER the pod's fourth
  container runs (the tts corollary proven on a second service — a same-named attr is not
  a nix path to the thing the pod runs). What it settled, as rules:
  - **A version-locked image pair takes ONE recipe file** (`app/ytqueue/image.nix`, the
    estate's first): the provider's major must match the bgutil plugin BUNDLED INSIDE the
    ytptube image, or the PO-token backstop silently degrades behind a live-log warning
    that fails nothing. The match is plugin↔provider — not version↔version, and the
    plugin's version is not readable at build time — so it cannot be asserted by the
    gate; the enforcement is the shared file, whose header carries the invariant and a
    pair-bump procedure ending in the live-log check (expect no mismatch line). A future
    pair whose contract IS build-time-readable should assert it instead of copying this.
  - **The estate's one self-updating thing stays self-updating, now as a recorded
    decision**: `YTP_YTDLP_AUTO_UPDATE=true` (yt-dlp inside the running container — ADR-0028's felddy precedent) was weighed at the migration and KEPT
    (Daniel 2026-09-01): downloader freshness is the service's functional core, and the
    recipes pin everything else. Recorded in the recipe header, compose, and the README —
    a reader of any pin home meets the exception beside it.

- **factorio was TWENTIETH, in LANE 2 as designated — and the first landing whose recorded
  blocker was RETIRED by measurement before the lane was chosen** (2026-09-02,
  [[service-shape-migrate-factorio]]). The task inherited "the Space Age expansion needs a
  factorio.com token that would land world-readable in the store" from the 2026-08-26 audit,
  honestly flagged unmeasured. Measured at pickup: the image is built from the FREE headless
  tarball only, its DLC script edits `mod-list.json` and downloads nothing, the server log
  reads `Factorio 2.0.77 (…, headless, space-age)`, and nixpkgs' `factorio-headless` at this
  pin fetches the byte-identical tarball (`needsAuth: false`, the same sha256) at exact
  version parity. So lane 1 was OPEN, and lane 2 is a choice with three measured grounds:
  the games-control pod contract (RCON at the sidecar's bridge IP, dials from docker, the
  unit allowlist by pod name — a second dialect inside the daemon for one member of a family
  Daniel wants uniform); cadence (friends' Steam clients follow factorio.com's stable within
  hours; factoriotools re-tagged `stable` the same day upstream published, while nixpkgs
  carried experimental 2.1.8 / 2.1.12 against upstream's 2.1.17 — and a stable channel can
  freeze a version, the ntfy precedent); and the module's shape (DynamicUser, mods only as
  store derivations, RCON only via `extraArgs` — a hand-rolled translation of the pod's
  file-fed rconpw and `mod-list.json` state, the ntfy settings-drift class). The shape: the
  pod unchanged, its one hand-typed pin now `app/factorio/image.nix` at the byte-identical
  digest (7/7 layer diff-IDs and the whole config proven equal against msa2's pulled image
  before cutover). What it settled, as rules:
  - **A recorded blocker is a hypothesis with a date on it — measure it at pickup before
    citing it, because "couldn't" and "chose" are different records.** Cited unmeasured,
    this one would have written a false impossibility into this ADR; the measurement (a log
    line, a Dockerfile, a 50-line script) took minutes.
  - **A vendor tag's DIGEST can move under a version that did not.** Docker Hub re-tagged
    `stable` / `stable-2.0.77` / `2.0.77` on 2026-08-26 to a rebuild of the same 2.0.77.
    Byte-identical means the digest compose CARRIED, never what the tag resolves to today;
    the rebuild is the follow-up bump MR by Daniel's call — exactly the "what digest is this
    tag now" move [[press-recipe-versions]] makes routine (tracked tag `stable`; version via
    `VERSION` in Config.Env or the vendor label `factorio.version`; the OCI version label is
    ABSENT here, a third extraction row).
  - **The pin rule moves with the pin.** ADR-0045's stable-channel-only rule now lives in
    the recipe header a bump MR must scroll past, not in a compose comment nothing reads at
    bump time — the foundryvtt 14.x-hold precedent, applied to a channel instead of a major.

- **minecraft was TWENTY-FIRST, in LANE 2 as designated — the last pod compose to lose its
  hand-typed pin, and the one recipe on the estate that must NEVER be moved by a machine**
  (2026-09-02, [[service-shape-migrate-minecraft]]). The pod unchanged, its one pin now
  `app/minecraft/image.nix` at the byte-identical manifest-list digest `968e3cd0…` (itzg's
  2026-06-22 build; 26/26 layer diff-IDs and the whole config — Env with
  `JAVA_VERSION=jdk-21.0.11+10`, Labels, Entrypoint, Volumes, ExposedPorts, StopSignal —
  proven equal against msa2's pulled image before cutover). The lane needed no new argument:
  the games-control pod contract and Daniel's "all games docker" carry over from the
  twentieth entry. The record here is the UPDATE axis, and what it settled, as rules:
  - **A recipe is a declared pin, not a promise of movement — and an exception to the
    posture is written where the PIN is, not only where the posture is.** minecraft takes no
    automated bumps of any kind (Daniel 2026-07-05, restated 2026-09-02); the recipe header,
    the compose seat, the services.nix block, the README and the update-guide row all say
    so, so whoever reads ANY pin home meets the opt-out — a resolver's author included.
  - **"Out" is recorded with its reason, and the capability is measured anyway.** The OCI
    label `org.opencontainers.image.version=2026.6.1-java21` on this tarball is a GOOD
    extraction route; it was measured and written down so the record says "out by
    decision", never "out because unreadable" — the same discipline as a retired blocker.
  - **An opt-out survives only the design that honours it.** [[press-recipe-versions]] is
    opt-in — a recipe DECLARES its tracked tag, and this one declares none, which is the
    whole opt-out today. If that design ever turns default-on, this recipe is the case that
    needs an explicit, machine-readable refusal; the header says so, so the flip cannot be
    made without meeting it.
  - **A shape migration on a frozen version is witnessed by what did NOT change.** The
    digest, the gVisor runtime, the 846 seat, the RCON path and the pack manifest all hold
    by construction; the live witness is the same three dashboard verbs plus a real client
    on the matching pack, with the boot clock of a modded server (packwiz sync + NeoForge)
    allowed for.
