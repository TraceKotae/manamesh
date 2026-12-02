# New-Service Onboarding

**Read this before adding any service.** It is the repeatable recipe that turns the ADRs (`docs/adr/`) into steps. Follow it top to bottom; every rule links to the ADR that owns it.

Since ADR-0080 the estate runs services in **two lanes**, and both are permanent destinations — roughly half the services end up in each. Sections below are marked **[both]**, **[lane 1]** or **[lane 2]**; the policy sections are shared and the mechanics fork.

## 0. Classify — the lane, then the class

### 0a. No mesh identity of its own? Weigh it anyway **[both]**
Until 2026-09-29 an app that needed no mesh identity of its own skipped the lanes and became a plain NixOS host service. That rung is retired (ADR-0080's amendment of that date): every app takes §0b. In docker it is a pod, and every pod gets a sidecar — its own peer (`modules/service-pod.nix`). Everything below assumes a service reachable as its own peer, with its own ACL. The one exception is a pod that is no service at all: something only msa2's own host calls, with no mesh identity and nothing for a policy to grant — `sidecar = false` on the pod, which also refuses it a setup key and a sidecar seat. obsidianai's two doors are the first (ADR-0095 §4, `app/obsidianai-squid`, `app/obsidianai-gateway`); a pod anyone else needs to reach is a service and keeps its sidecar.

### 0b. Which lane? — weigh both; lane 2 unless lane 1 has a big advantage

*"Nix pulls, docker runs"* is the preferred shape, even where a NixOS module exists (Daniel, ADR-0080's 2026-09-27 amendment). Look at both lanes for every new app. Lane 1 wins only on a big advantage over lane 2, named in the service's task and ADR; a module existing is not one by itself. Since 2026-11-14 the advantage that keeps a service in lane 1 is NixOS integration as the service's value — exit's networking — and the lane-1 services a NixOS release bump can break leave the hosts' release one at a time, so it changes the hosts and not them (ADR-0080's amendments of that date and of 2026-11-23): a third-party app on its official image, the estate's own code on a package set of its own.

| lane | test | what it is |
|---|---|---|
| **2** | the default — a vendor OCI image, or an image built from the package set | **docker + compose + netbird sidecar**, with the image as a **store-built derivation** (ADR-0075). |
| **1** | a first-class nix path exists (a NixOS **module**, or the code is ours) **and** it has a big advantage over lane 2 | **nspawn NixOS container** — `containers.<name>` with `privateNetwork + enableTun`; inside, ordinary systemd units: the service, `services.netbird.clients.<n>` (its mesh identity, kernel WireGuard on its own `wt0`) and resolved. No image, no sidecar container, no docker. Its versions are the package set's, so it moves on every press. |

⚠ **Ask the sharp question, not the easy one: does nixpkgs package THE THING THIS SERVICE RUNS?** A `pkgs.<name>` hit is a *hypothesis* — a NixOS **module** is evidence. tts cost the estate this lesson: `python3Packages.kokoro` is in the pin, but the pod runs remsky's FastAPI *server*, which ships only as an image, so lane 1 would have meant authoring the upstream's missing server (ADR-0080 Consequences).

⚠ **If it needs several processes in one netns, the LEAST nix-native member decides the lane.** One netns is one runtime; members cannot split lanes.

⚠ **What lane 1 could not do at first** — three mechanisms were stated but unbuilt, each owned by a scheduled session of [[estate-nix-native]]; all three are paid now:

| unproven | what it blocks | owner |
|---|---|---|
| ~~a **secret** reaching the inner units~~ **PAID** — sops-nix runs INSIDE the container with its own age identity (vaultwarden's container built it in session 4 and left lane 1 on 2026-11-25; `app/claude/container.nix` is the shape now; an nginx-owned include line: `app/games/container.nix`, session 9) | — | done |
| ~~**kopia continuity**~~ **PAID** — `serviceUnitsFor` (`hosts/msa2/backups.nix`) speaks both dialects and a build-time assertion refuses a job whose service is neither a pod nor a container (session 4) | — | done |
| ~~`/tank`'s **automount** bind, and `/dev/dri`~~ **PAID** — the jfspike spike, session 11 (`app/jellyfin/container.nix`; ADR-0080's jellyfin entry). ⚠ Know what you're getting: a `/tank` bind is a **unit-level** relationship (`Requires=tank.mount` auto-generated — a tank stop stops the container, nothing restarts it), and a device needs BOTH halves (`allowedDevices` + bind on the container, Mesa + render membership inside). | — | done |

So **lane 1 today is safe for**: static sites, stateless estate code, module services whose state is a plain read-write bind on msa2's NVMe — and, since session 11, NAS-resident reads and iGPU transcode on the jellyfin pattern.

⚠ **A brand-new lane-1 peer has never been enrolled.** Every lane-1 container so far *inherited* a peer identity from the pod it replaced (a seeded `config.json`); none has joined with a setup key — `grep -ln 'setupKeyFile =' app/*/container.nix` prints nothing while that holds. The nixpkgs module does support enrolling — `services.netbird.clients.<n>.login.setupKeyFile`, delivered via `LoadCredential` — and the key can now reach the container as sops inside it (the paid secrets row above), but the first new lane-1 service takes that path for the first time. Budget for it.

### 0c. Class — this decides the ACL prefix, nginx and DNS **[both]**

| If it is… | Class | Members | ACL prefix | DNS + TLS? |
|---|---|---|---|---|
| HTTP, used by humans | H2S | app (+db) + **nginx** | `acc_<svc>` | yes |
| an internal API other services call | S2S | app (+db) | `srv_acc_<svc>` | no |
| an outbound bot/client | egress | app | egress only | usually no |

In lane 2 each member is a container in the pod (plus the sidecar); in lane 1 each is a systemd unit inside the container (plus the netbird client). `app/claude-usage` is the S2S form with no nginx at all — consumers hit the mesh IP and WireGuard *is* the encryption.

## 1. Folder (ADR-0016, 0007)
- `app/<svc>/` is the unit of a service in **both** lanes (ADR-0073 rule 6) — it is the home of the service's definition, its `secrets.yaml` and its README.
- **[lane 1]** `app/<svc>/container.nix`, imported from `hosts/msa2/configuration.nix`. For estate code, add `app/<svc>/app.nix` returning the package/env — the container's unit **and** the flake check import the same file, so the gate tests what the unit runs.
- **[lane 2]** `app/<svc>/compose.yaml` — the real, runnable stack; `config/` for nginx/app config.
- **Never hand-pin an image.** `name:tag@sha256:…` in a compose file is an unwaived violation the declared-pin lint fails on. See §7. A CI job image, a runner floor or a Kestra task image is a digest line WITH a marker the press's image-line walk reads (`# tracked: <tag|shape>`; `# loaded: <recipe>` for a store-built tag; `# held: <reason>` only where a named mechanism limit blocks the move) — the lint reds a bare tag and an unmarked digest alike (`update-guide.md` §Vendor recipes).

## 2. Composition
### [lane 1] — the container (ADR-0080)
Molds to copy, in order of nearness: **static site** `app/vault/container.nix`; **application with estate code** `app/claude-usage/container.nix` + `app.nix` (read its header block first).
- `privateNetwork = true`, `enableTun = true` (`/dev/net/tun` + `CAP_NET_ADMIN` for the inner netbird client), and the netns-scoped `boot.kernel.sysctl."net.ipv4.conf.all.src_valid_mark" = 1` — these mirror the docker sidecar's requirements 1:1.
- **The inner netbird client logs at `warn`**: `logLevel = "warn";` in its `services.netbird.clients.<name>`, like every NetBird client the estate runs. The host refuses a container whose client logs at any other level; estate-lib's `netbird-level.nix` says why, and how to read more from one client while debugging.
- **`nixpkgs.pkgs = pkgs;`** captured from the outer scope — mandatory from container one (a naive container costs ~700 MB of eval RAM).
- **Per-container `system.stateVersion`** is mandatory (the nixpkgs data-loss trap). Match the host unless you know why not; never change it after first boot.
- **resolved inside**, with `networking.useHostResolvConf = lib.mkForce false` — nspawn copies in the host's resolv.conf, which is garbage inside `privateNetwork`, and netbird's DNS integration wants resolved anyway.
- **A resolver of its own**: `imports = [ "${estate-lib}/own-resolver.nix" ../../modules/own-resolver.nix ];` (estate-lib's module and this repo's addresses for it; `estate-lib` among the file's arguments) and `manamesh.ownResolver.enable = true;` inside the container — unbound on its loopback behind resolved, NetBird's names alone falling back to a public resolver, so its client draws its relay from the house's address (ADR-0105 and its amendment of 2026-11-30). msa2 refuses a container with a NetBird client and no resolver of its own; with it, msa2's deploy health check asks the container's resolver at every switch, and `mesh_relays` reads its lookup and its client's relay. **A unit that looks a name up as it starts orders itself `after = [ "nss-lookup.target" ]`** (systemd.special(7)): unbound answers only once it has started, a few seconds into the container's boot, and resolved has no public server to try meanwhile — claude-usage's meter, ordered after `network-online.target` alone, found none at the first landing and read it as an expired login (2026-11-30).
- **The container name is not the peer name.** NixOS asserts ≤ 11 characters under `privateNetwork` (the veth is `ve-<name>`). If the service's name is longer, name the container short and put the real name on the inner `networking.hostName` — the netbird client reports the system hostname, so the peer, its DNS label and the Gatus row keep it (`claudeusage` / `claude-usage`).
- **`timeoutStartSec`** sized per service — nspawn's default is 1 min and a first inner boot is often more.
- **The cable comes after READY.** `container@` is `Type=notify` and NixOS adds the host side of the veth in `ExecStartPost` — only once the inner boot's job queue is empty. Nothing in the start transaction (an `ExecStartPre`, a sibling unit's `Wants`) may wait for the mesh, or the container deadlocks into its start timeout; a wait for the network runs inside `ExecStart`, bounded by wall clock (measured on obsidianai's worker, 2026-08-30).
- **nginx (H2S)** is `services.nginx` inside the container, reading the host wildcard bind-mounted read-only at `/etc/tls`. A **non-root** nginx reads it via the acme `group = "nginx"` pattern (`hosts/msa2/tls.nix`; uid/gid 60 is static in nixpkgs, so the host group is every container's nginx group). It includes the estate's **page rule**: bind `pageRule = config.manamesh.nginxPageRevalidate;` from the host's config at the top of the file and add `appendHttpConfig = "include ${pageRule};";` — the host refuses a container whose nginx lacks it (`modules/nginx-page-revalidate.nix`). Every virtual host also opens with the estate's **refusal of a path read two ways**: bind `pathRule = config.manamesh.nginxAmbiguousPaths;` beside it and start each virtual host's `extraConfig` with `include ${pathRule}/refuse-ambiguous-paths.conf;` — the host refuses one that does not (`modules/nginx-ambiguous-paths.nix`).

### [lane 2] — the pod (ADR-0003, 0012)
- **Sidecar: always** for a service (the one exception, a pod only msa2's host calls, is §0a's). It is the pod's mesh identity; every other member joins its netns (`network_mode: "service:<sidecar>"`). Copy the sidecar block from `app/hello/compose.yaml` — the image line is `${NETBIRD_IMAGE:?…}` and **you do not declare it**: `modules/service-pod.nix` appends the shared recipe to every pod. Keep the block's `init: true` and `TINI_KILL_PROCESS_GROUP: "1"`: they let docker stop the sidecar while NetBird is down, and the module refuses a sidecar seat without them. Keep its `NB_LOG_LEVEL: ${NB_LOG_LEVEL:-warn}` too: the sidecar then logs warnings and errors only, and the module refuses a seat that declares any other level (why, and how to read more from one sidecar while debugging: estate-lib's `netbird-level.nix`).
- **Sidecar runs kernel-mode WireGuard.** `cap_add: [NET_ADMIN]`, `devices: [/dev/net/tun]`, `sysctls: { net.ipv4.conf.all.src_valid_mark: "1" }`, so a real `wt0` exists in the shared netns for the app/nginx to bind on. **Netstack/userspace mode does NOT serve a netns-sharing sibling** (ICMP only, TCP refused) — proven by `app/hello` (ADR-0003).
- **nginx: only if it serves HTTP to humans** — it terminates TLS with the wildcard (read-only mount of `/var/lib/acme/manamesh.org`, ADR-0006) and proxies to the app on loopback. nginx is the only proxy we use (ADR-0012). Every nginx seat also mounts the estate's **page rule** — copy the `NGINX_PAGE_REVALIDATE` volume line from `app/hello/compose.yaml`; `modules/service-pod.nix` supplies the path and refuses a seat without it (a seat that replaces the whole `nginx.conf` with a TCP-only forwarder is the one exception). Every `server {` in its config also opens with the estate's **refusal of a path read two ways**, `include refuse-ambiguous-paths.conf;` as its first line, and the seat mounts the file — copy the `NGINX_REFUSE_AMBIGUOUS_PATHS` volume line from `app/hello/compose.yaml`; the module refuses a server that does not open with it. A door whose own clients are measured to send an encoded slash is excused from that one line, with the measurement, in `modules/nginx-ambiguous-paths.nix` (ADR-0012).
- **db: on msa2 NVMe**, never on NFS (ADR-0014).
- **A seat that runs as a uid its image has no name for** (`user:` — e.g. to dodge a host uid it would share; msa2's 1000 owns other services' data) gets `USER`, and `HOME` if it writes one, in its environment: anything that asks who it is fails otherwise. Authentik's break-glass command did, the first time it was needed (`app/authentik/compose.yaml`); whisper and tts carry `HOME` for the same reason.
- The whole pod is **one compose stack**; lifecycle is **stack-level, never per-container** (shared netns — ADR-0003).

### The cert-renewal reload — mandatory for any long-lived service **[both]**
msa2 renews the wildcard *in place* (~day 60), and an nginx started before the renewal holds the old cert in memory. `security.acme.certs.<name>.reloadServices` restarts **host** units, so neither lane is covered by it: wire a root `systemd.path` watching `…/fullchain.pem` and reload from there (the acme renew service runs unprivileged, so it cannot drive docker or machinectl itself). The same hook covers the cold-start window where acme serves a self-signed placeholder until the real order completes.
- **[lane 1]** `systemctl -M <container> reload nginx` — worked example at the bottom of `app/vault/container.nix`.
- **[lane 2]** `docker exec <pod>-nginx nginx -s reload`, or restart the pod's unit.
- **[lane 2, omnibus]** one `gitlab-ctl hup nginx` covers app + registry — worked example `gitlab-cert-reload` in `hosts/msa2/services.nix`.

## 3. Data placement (ADR-0014, 0016) **[both — policy identical, mechanism forks]**
- **Bulk/blobs/media → a `tank/<svc>` dataset on the NAS**, surfaced to msa2 over NFS. To add one:
  1. `zfs create -o recordsize=1M tank/<svc>` on nas (1M suits bulk; override only for an unusual pattern), then declare it in `hosts/nas/tank.nix` (`zpool.tank.datasets.<svc>`) so a rebuild reproduces it.
  2. **No NFS export or msa2 mount change** — `/tank` is exported `crossmnt`, so msa2 auto-traverses into `/tank/<svc>` under the existing automount (verified).
  3. Surface it: **[lane 2]** a plain volume in `compose.yaml`. **[lane 1]** a `bindMounts` entry — proven on jellyfin (session 11). ⚠ The bind auto-generates `Requires=tank.mount` on the container: starting it mounts the tank, a deliberate tank stop stops it too, and nothing restarts it afterward (see §0b's table and `app/jellyfin/container.nix`'s header).
  - Live pool/dataset mechanics (scoped, version-matched disko): ADR-0014 → *Implementation notes*.
- DB + hot/latency-sensitive → msa2 NVMe. **Never a DB on NFS** (breaks locking/fsync — ADR-0014).
- **[lane 1] a read-write state bind keeps the host path.** `/var/lib/<svc>` on the host (declared as a tmpfiles rule in `hosts/msa2/services.nix`) is bound into the container; the inner user takes the host dir's uid explicitly — no `privateUsers` shift — so a generation rollback reads what the container wrote.

## 4. Secrets (ADR-0009) **[both]**
- Put **this service's** secrets (DB passwords, API tokens, license keys) in **`app/<svc>/secrets.yaml`** (sops-nix, age) — co-located with the service. (Host/shared-infra secrets go centrally instead.)
- Recipients come from the central root **`.sops.yaml`**; after adding one, `sops updatekeys` (a recipient that leaves is a different tool — `docs/runbook-sops.md`, "When a recipient changes"), and follow that runbook for any edit. **Never commit a plaintext secret** — a pre-commit/CI guard enforces it; raw `.env` for local testing is gitignored.
- **[lane 2]** the host decrypts to a `sops.templates."<svc>-nb.env"` and the pod reads it as its `EnvironmentFile`; compose expands `${VAR}` per container. A seat that needs a FILE binds the one secret or template it reads by its literal `/run/secrets/…` path, read-only — never a directory, never through a variable — which is how docker hands a container a secret. Either is a snapshot taken when the container is made, so a pod follows a rotation by restarting: a new value in any sops file it reads, its own folder's or another's, restarts it, and `modules/service-pod.nix` traces them and refuses what it cannot read ([[lane2-sops-binds]]).
- **[host]** a daemon on msa2 itself that reads a value once as it starts — a token in its config, a `LoadCredential` — takes the value's sops file as a `restartTriggers` entry (`games-control`, `harmonia`), or it keeps the old value after a rotation with nothing red. Not sops-nix's `restartUnits`: on these hosts it starts a unit that was not running (`modules/service-pod.nix` says why).
- **[lane 1]** the container becomes a sops RECIPIENT of its own: a fresh age identity whose private half lives in `secrets/hosts/msa2-<svc>-ctr.yaml` (staged by a `<svc>-age-seed` unit), a `.sops.yaml` rule granting it exactly ONE file (`app/<svc>/secrets-container.yaml`), and sops-nix INSIDE the container rendering templates the units read as plain paths (`app/claude/container.nix`; a non-root reader such as nginx takes `owner =` on the template — `app/games/container.nix`). ⚠ Never bind-mount anything under the host's `/run/secrets` (a stale-forever snapshot — `modules/service-pod.nix` refuses it since 2026-12-01), and never `--load-credential` into an `EnvironmentFile` (measured: cannot be read). A value another PERMANENT consumer also reads stays encrypted twice, both headers naming the other. (Historically: ADR-0073 rule 2 stated this and nothing had built it until session 4 of [[estate-nix-native]].)

## 5. Mesh identity + access (ADR-0013; Terraform in `netbird/`) **[both — identical]**
- Identity group `scar_<svc>` (the peer) — the **destination** of policies.
- Setup key: `auto_groups = [scar_<svc>]` (+ any `srv_acc_*` it consumes as a client).
- Capability group: `acc_<svc>` (human/mixed) or `srv_acc_<svc>` (server-only) — the **source**.
- Policy **per protocol**, named `<capgroup>_<proto>`: source = capability group, destination = `scar_<svc>`, `bidirectional = false`, action `accept`. Posture checks on `acc_`/human policies.
- If H2S: DNS record `<svc>.manamesh.org` → the peer's mesh IP in the `manamesh.org` zone (split-horizon, ADR-0005).
- Grant a consumer access by adding the capability group to *its* setup key (re-key to change tier).
- **What a service reaches is what this section grants, and nothing local.** Its container has no LAN path, no
  path to another workload on the box, and no door into msa2 itself but the mesh's own port (ADR-0068 and its
  amendments) — a service that needs something on msa2, a host API or the Nix cache, reaches it over the mesh
  like any other peer, through a policy, never through its bridge gateway.
- The only difference between lanes is *where the client runs* — a sidecar container, or a systemd unit inside the container. The peer name comes from the sidecar's `hostname:` in lane 2 and the inner `networking.hostName` in lane 1.
- ⚠ **A new H2S service lands in order, one landing at a time — never as one MR.** The DNS record reads the peer's mesh IP from a `netbird_peer` data source (`netbird/dns.tf`), which resolves only at APPLY, on the applier (forgebee): a record for a peer that has not enrolled fails the whole mesh apply, and `tofu validate` in the gate cannot see it. So: **(1) the mesh identity** — `scar_`/`acc_` groups, the one-off setup key and its output, the policy; after the applier's reconcile, read the key there (`sudo manamesh-tofu output -raw setup_key_<svc>`, redirected, never printed) into `app/<svc>/secrets.yaml` (a NEW sops file needs no YubiKey touch — encrypting takes public keys only; `docs/runbook-sops.md`). **(2) the pod** — the sidecar enrolls with the key. **(3) the name** — the DNS record, the capability group in the zone's `distribution_groups`, and `scar_<svc>` in `srv_acc_monitor_tcp`'s destinations. **(4) the Gatus row, one reconcile after the record** — see §9.6's warning. Verify each landing on the mesh before the next (`netbird/README.md`: dump the API before and after, diff every object). Worked examples: [[manyfold-library]], [[imagegen-pod]].

## 6. Run it
- **[lane 1]** import `app/<svc>/container.nix` from `hosts/msa2/configuration.nix`, and add **one** line of egress: `manamesh.containerNat.members = [{ name = "<svc>"; subnet = "172.31.<n>.0/24"; }]`. Allocate the /24 **downward** from the top of ADR-0063's `172.16.0.0/12` — dndlog `.255`, vault `.254`, claude-usage `.253` — while docker's pool grows upward. ⚠ **Never write your own NAT unit**: `hosts/msa2/container-nat.nix` is one unit for every member, and a per-service copy would flush the others' rules and drop their peers off the mesh (read its header).
- **[lane 2]** `manamesh.pods.<svc>.enable = true;` in `hosts/msa2/services.nix` (+ `netbird.keyFile`, `environmentFiles`, `images`; a NAS path is a plain volume in `compose.yaml` — `service-pod.nix` has no `hostMounts`).
- Multi-instance (e.g. Foundry worlds): one folder, parametrised `instances`, each with its own `enable` — **declarative on/off only**, no runtime toggling.

## 7. The image — store-built, never hand-pinned (ADR-0075) **[lane 2 only]**
Lane 1 has no image at all: the service is built into the host's toplevel, and the forge gate builds it pre-merge, config included.
- **Vendor image** → a `pullImage` recipe (`app/<svc>/image.nix`, or a shared module for a fleet-wide one). ⚠ **`finalImageName` is load-bearing**: the compose env var is derived from it (`<NAME>_IMAGE`), and it lands in the tarball's RepoTags, so it also changes the fixed-output hash. Run the prefetch **with** the final name and tag you intend to use — `app/tts/kokoro-image.nix` carries the corrected command.
- **Our code** → `dockerTools.streamLayeredImage` of repo source (`app/whisper/image.nix`, the tts portal).
- Name it in the pod's `images = [ … ]`; compose reads `${<NAME>_IMAGE:?…}`. **Never list the sidecar** — every pod gets it appended. nginx becomes the same kind of shared recipe ([[nginx-alpine-drv]]).
- **Call every recipe with the images' package set**: `(import ../../app/<svc>/image.nix { pkgs = imagePkgs; })`, never `{ inherit pkgs; }`. `imagePkgs` (`flake.nix`) is a NixOS release of the images' own, so a release bump of the hosts leaves the pod where it is; the pod module and the CI image loader refuse an image built from the hosts' set at eval, by name (`modules/images-overlay.nix`). What a pod binds from the store by its unit (`app/silverbullet/git-lfs.nix`'s shape) and the checks of the image's code take the same set (ADR-0080's amendment of 2026-11-23, ADR-0075's of 2026-11-24).
- **No new service uses the registry.** The ADR-0017 build-and-push lane built its last in-house image on 2026-09-03 — the two CI tool images are nix builds now — and its machinery retires as a chore ([[registry-machinery-retire]]); a new service that adds a `.gitlab-ci.yml` build lane is adding work someone must delete. A CI-only image needs no registry at all: the mold is `app/dnd-worker/image.nix` (and `app/quartz/image.nix`, the one with a real dependency closure) — a `streamLayeredImage` with a DECLARED tag, listed in `manamesh.ciImages` (`hosts/msa2/ci-images.nix` docker-loads it at every converge) and named by the job as `image: { name: <name>:<tag>, pull_policy: never }` with `# loaded: app/<svc>/image.nix` on the `name:` line — the declared-pin lint checks the recipe declares that name and tag ([[ci-tool-images-nix]], [[ci-image-quartz-builder]]).

## 8. Egress
- **[lane 2]** internet egress is **already available** to every pod — no action.
- **[lane 1]** it is the `containerNat` member line from §6, and nothing else. A container with no member has no path to the NetBird control plane and will never come up as a peer.
- Inbound stays mesh-only in both lanes (ADR-0016).

## 9. Verify — the vertical-slice gates
1. Up: **[lane 1]** `systemctl status container@<name>` **and** `systemctl -M <name> --failed` — the container unit stays green while inner units fail, so the second command is the real check. **[lane 2]** `systemctl status manamesh-pod-<svc>`; `docker compose ps`.
2. (H2S) TLS valid at `https://<svc>.manamesh.org` from a mesh peer. **If the app builds absolute links** — share links, mail, a link it hands another program — read one and fetch it: it must be `https://` with no port, because the mesh opens only :443 and an `http://` link just times out, with every row green. Many apps build `https` only when told to (Manyfold's `HTTPS_ONLY`, found 2026-10-30).
3. DB reachable; NAS data dir mounted.
4. A peer **in** the capability group reaches it; a peer **not** in it is **denied** (test both — ADR-0013).
5. (stateful) a **distinct, isolated** Kopia source is declared per §10 (or a justified exclusion is recorded).
6. (H2S) **monitored** — add the service to `control/watchpi/gatus/config.yaml` (a probe endpoint with its real status code) and to the `srv_acc_monitor_tcp` destinations in `netbird/policies.tf`, so it appears on `status.manamesh.org` (ADR-0033). An S2S service with no port at all takes an `icmp://` row (`[CONNECTED] == true`) under its own ICMP grant — the exit's `srv_acc_monitor_exit_icmp` (2026-08-30) is the mold; Gatus pings as root in its pod on wallbee, so no capability work is needed. ⚠ A row that lands in the same MR as its DNS record can probe before the record exists — wallbee fetches Gatus's config on its own 30 minutes and forgebee applies tofu on its own — and a resolver that cached the missing name keeps it for the zone's 1800 s negative TTL: expect the new row red, and paging, for up to 30 minutes on a healthy service (measured on watchpi, [[watchpi-negative-dns-cache]]).
7. **[lane 1]** fire a failure on purpose once: break an inner unit and watch `hosts_msa2` red through the health publisher's machine sweep. A failure branch that has never executed is unshipped code. **[lane 2]** docker's verdict is the signal inside the pod: a container its health check calls `unhealthy` — the compose file's check, or the image's own, which docker runs undeclared (`docker inspect -f '{{json .Config.Healthcheck}}' <container>`) — reds `hosts_msa2` as `<container>-unhealthy`, and a crash loop reds as `<container>-restarting` ([[container-unhealthy-red]], ADR-0033's 2026-09-27 amendment). Both page on the first red, so see every container healthy, or without a check, before the service ships: a check that fails while the service is well pages until it is fixed.

## 10. Backup (ADR-0011) — backup-by-default **[both]**
Decide this **before** the service ships:
- **Source(s):** the stable path(s) holding the service's state — its DB on **msa2 NVMe** and/or its **`tank/<svc>`** on the NAS. Each is a **distinct Kopia source** (`root@<host>:/<path>`). **Never reuse another service's path/source** — per-source retention would evict it (ADR-0011 source-isolation gate).
- **Retention:** inherit the global GFS default unless this service needs a different duration; a service's multiple sources share **one** policy.
- **Method:** stop → snapshot → start, msa2-orchestrated in the nightly window (RTC-wake 03:00 UTC). *Nextcloud's bulk is the exception* — a NAS-resident client snapshots `tank/nextcloud` directly, so it's a source on **nas**, not msa2.
- **[lane 1]** the orchestrator stops and starts `container@<svc>` as it does a pod's unit (`serviceUnitsFor`, `hosts/msa2/backups.nix`), so a stateful container is snapshotted stopped, like a pod.
- **Or exempt — explicitly:** stateless (whisper, livekit) or fully git-reconstructible services carry a one-line note in `app/<svc>/` recording the deliberate skip — never silent.

## Hard rules (non-negotiable)
- All encryption peer-to-peer; **no third-party TLS termination** — ADR-0002/0006.
- **nginx** is the only proxy / TLS terminator — ADR-0012.
- **DB never on NFS**; bulk on NAS, DB on NVMe — ADR-0014.
- **Images are store artifacts, never hand-pinned digests** — ADR-0075; a raw `tag@sha256:` fails the declared-pin lint unless waived, an image line in a CI, runner or Kestra home carries a marker the press's walk reads (`# tracked:` / `# lockstep:` / `# loaded:`), and the waiver list is empty.
- **[lane 2] stack-level restart only** — ADR-0003.
- **[lane 1] one shared egress unit, never a per-service NAT** — `hosts/msa2/container-nat.nix`.
- **Container and pod networks live in `172.16.0.0/12`, never a `192.168.*` docker subnet** — ADR-0063. NixOS asserts docker's own address pools on each box; a subnet a compose file names itself is checked by nothing.
- **A new runtime, interface or mount is probed from the sides `netbird/` does not name before its second instance ships** — policy is reachability (ADR-0068), and a path no policy declares is the one nobody looked at.
- Everything declarative + in git; **no dashboard clicking** (NetBird via Terraform) — ADR-0002/0013.
- Secrets only via sops + YubiKeys — ADR-0009.
- **Every stateful service has its own isolated Kopia source** — never a shared/reused path (last-writer eviction) — ADR-0011.
- **A service ships its failure signal**: a Gatus row and, in lane 1, a proven inner-unit red; in lane 2, docker's verdict on its containers reds `hosts_msa2`, so a health check is a paging contract.
