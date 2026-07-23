# 16. Repository and multi-host Nix layout

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-12 — `instances` implemented + Foundry worlds moved off the NAS (Phase 8 / ADR-0028); see the notes under *Multiple instances* and *Data placement*.
- Amended: 2026-07-03 — ADR-0045: the *human-facing raw-protocol* pod-variant row + the manual-start (`autoStart = false`) carve-out to declarative-only toggles; see the notes under *Pod variants* and *Consequences*.
- Amended: 2026-07-23 — ADR-0052: Foundry joined the manual-start class (the carve-out's "game servers only" boundary holds — Foundry IS a game); the world flip left git for the dashboard. See the note under *Consequences*.

## Context

One monorepo drives three NixOS hosts (msa2, nas, kopia) and every service. We need a layout that keeps "everything about a service in one place," lets each host declare only what it runs, and supports the pod model (ADR-0003) — including its variants — without per-service boilerplate. Services differ in shape: human-facing HTTP (Nextcloud, GitLab, Foundry, Matrix, LiveKit), internal server-to-server (Whisper, Python workers), and outbound bots (Craig). Several need internet egress; some need none.

## Decision

### Repository tree

```
manamesh/
├── flake.nix                  # nixosConfigurations.{msa2,nas,kopia}; inputs: nixpkgs, disko, sops-nix
├── hosts/<host>/              # per-host: hardware, disko, and the list of pods it runs
│   ├── configuration.nix
│   └── services.nix           # `manamesh.pods.<svc>.enable = true;` — one line per service
├── modules/                   # reusable NixOS modules
│   ├── base.nix               # the boot/ssh/nix baseline (today at repo root; moves here)
│   ├── service-pod.nix        # runs an app/<svc>/compose.yaml as a managed unit
│   ├── netbird-host.nix       # host-level NetBird agent (WG port pinned 51820)
│   └── storage/               # zfs (disko) + nfs export/mount modules
├── app/<svc>/                 # ⭐ everything for one service
│   ├── compose.yaml           # the real, runnable source of truth (ADR-0007)
│   ├── config/                # nginx.conf, app config, …
│   ├── secrets.yaml           # this service's sops-encrypted secrets (ADR-0009)
│   ├── Dockerfile + src/      # only for custom-built services (ADR-0017)
│   └── README.md
├── netbird/                   # Terraform: groups, keys, policies, DNS (ADR-0013)
├── .sops.yaml                 # central recipient policy: who decrypts what (ADR-0009)
├── secrets/                   # shared / infra-only secrets (Cloudflare token, NetBird API token, deploy key)
└── docs/adr/                  # decisions
```

### The `service-pod` module (thin by design)

`modules/service-pod.nix` exposes `manamesh.pods.<name>`:

```nix
manamesh.pods.<name> = {
  enable          = true;                                      # declarative on/off
  dir             = ../app/<name>;                             # folder holding compose.yaml + config
  hostMounts      = { "/srv/<name>" = "/tank/<name>"; };       # NAS paths (NFS-mounted by the host) bound into the pod
  netbird.keyFile = config.sops.secrets."netbird/<name>".path; # the sidecar enrolls with this
  instances       = { };                                       # optional parametrised copies (see Foundry)
};
```

It generates one systemd unit per pod that runs `docker compose … up`/`down` for the **whole stack** (ADR-0003/0007: stack-level lifecycle, never per-container), wires the host bind-mounts and the sidecar's setup key, and is `enable`-gated. **Pod composition lives in the compose file, not in Nix** — so the module is identical whether the pod is `app+db+nginx+sidecar` or just `app+sidecar`.

The unit lists the compose file + its config as **`restartTriggers`**, so a changed `compose.yaml` (e.g. a Renovate digest bump) makes `nixos-rebuild switch` re-run `down && up` automatically — no watcher, no codegen. There is **no per-pod reconcile timer** (ADR-0018): crashes self-heal via the compose `restart:` policy, config/image changes apply via `restartTriggers`, the host pull loop carries git changes, and a container unexpectedly down is an observability alert (ADR-0015), not an auto-revert.

### Pod variants (composition is per-service, in the compose)

| Class | compose contains | nginx? | ACL prefix (ADR-0013) | DNS name? |
|---|---|---|---|---|
| Human-facing HTTP | app (+db) + **nginx** + sidecar | yes (TLS, ADR-0006/0012) | `acc_<svc>` | yes |
| Server-to-server | app (+db) + sidecar | no | `srv_acc_<svc>` | no (callers use the mesh zone) |
| Egress bot (Craig) | app + sidecar | no | egress only | optional |
| Human-facing raw-protocol (games) | app + sidecar | no (raw UDP/TCP; WireGuard IS the transport encryption) | `acc_<svc>` | yes |

> **Amended 2026-07-03 (ADR-0045):** the *human-facing raw-protocol* row added — game servers
> (factorio udp/34197, minecraft tcp/25565) are reached by humans but speak no HTTP, so there is
> nothing for nginx to terminate; the LiveKit udp-7882 media port was the precedent.

### Multiple instances of one service (Foundry's two worlds)

One folder (`app/foundryvtt/`) parametrised by env (data dir, port, instance name). The module instantiates it per world with its own sidecar key + NAS mount + **independent `enable`**:

```nix
manamesh.pods.foundryvtt.instances = {
  worlda = { enable = true;  port = 30000; data = "/tank/foundry/worlda"; };
  worldb = { enable = false; port = 30001; data = "/tank/foundry/worldb"; };
};
```

A world is toggled by flipping `enable` and redeploying — **declarative only**, no runtime start/stop, so git is always the truth.

> **Amended 2026-06-12 (implemented, Phase 8 / ADR-0028):** the sketch's
> per-instance `port`/`data` options became a generic `environment` map —
> instances live in separate netns's behind their own sidecars, so the port
> never needs to differ (every world is :30000 behind its own peer), and
> compose interpolates `${INSTANCE}` into container names, the peer hostname
> and the data path. Per-instance `netbird.keyFile`/`environmentFiles` carry
> the identity and instance secrets; pod-level `environmentFiles` carry the
> SHARED secrets (the one Foundry license). New pod-level
> `maxEnabledInstances` (default unlimited) asserts the license bound at eval
> time — enabling both worlds fails `nix flake check` (ADR-0028). The
> implemented shape:
>
> ```nix
> manamesh.pods.foundryvtt = {
>   enable = true;                # master switch
>   dir = ../../app/foundryvtt;   # ONE folder, ONE compose.yaml
>   environmentFiles = [ /* shared: license, admin key */ ];
>   maxEnabledInstances = 1;      # one license, one running world
>   instances.avernus = { enable = true;  netbird.keyFile = /* sops */; environment.INSTANCE = "avernus"; };
>   instances.pirates = { enable = false; netbird.keyFile = /* sops */; environment.INSTANCE = "pirates"; };
> };
> ```

### Host selection

`hosts/msa2/services.nix` lists the service pods (all services run on msa2). `nas`/`kopia` run only their storage + host-NetBird modules. Adding a service to a host is one `enable = true` line.

### Egress stance (deliberate)

Every pod shares its sidecar's network namespace, and the sidecar needs the internet (NetBird signal/relay/STUN), so **every pod has open outbound internet egress by default**, direct via the host (not tunnelled). The security boundary is **inbound**: no docker port is published, so a pod is reachable only over the mesh, gated by NetBird ACLs. **Egress restriction is out of scope** — it can't be removed without breaking the sidecar, and most services need it (Craig→Discord, Foundry→modules, GitLab→deps, Python→APIs). If a specific pod ever needs an egress allowlist, that is future host/router-level firewalling.

### Data placement

| Data | Location | Why |
|---|---|---|
| Databases (Postgres/MariaDB), Git repos (Gitaly) | **msa2 NVMe** | NFS breaks DB locking/fsync; Gitaly unsupported on NFS |
| Hot/scratch, Whisper models | **msa2 NVMe** | latency |
| Bulk files: Nextcloud data, ~~Foundry worlds~~, Matrix media, GitLab registry/artifacts/LFS | **NAS `/tank` via NFS** (ADR-0014) | size; bind-mounted by the host into pods |
| Backups | **kopia `/tank`** | ADR-0011 |

> **Amended 2026-06-12 (Phase 8 / ADR-0028):** Foundry worlds struck from the
> bulk row — a world IS a LevelDB database, so ADR-0014's "never a DB on NFS"
> rule (the row above) prevails: the whole per-instance tree lives on **msa2
> NVMe** (`/var/lib/foundry/<inst>`, ~4.5 GB total — not bulk). The world dir
> is inseparable from its assets in Foundry's layout, so the entire `/data`
> stays local; revisit a worlds-local/assets-NAS split only if assets balloon.

## Consequences

- One folder per service, runnable standalone (`docker compose up`) for testing; the host config is a thin "what runs here" list.
- The pod module is generic; adding a service is mostly authoring a compose file + one enable line + its NetBird/Terraform entry (ADR-0013) + secrets (ADR-0009). Codified in `new-service-onboarding.md`.
- Declarative-only toggles mean git always reflects running state (no drift), at the cost of a redeploy to flip a Foundry world.

  > **Amended 2026-07-03 (ADR-0045):** one bounded carve-out — the *manual-start* pod class
  > (`autoStart = false`, game servers only). Git still owns what is OFFERED (the pod's
  > existence, version, grants, and the `manamesh.games.enable` master switch); whether an
  > offered server is UP right now is runtime state, driven by the games dashboard and the idle
  > reaper. A stopped game pod is the desired idle state, not drift; every other service stays
  > declarative-only.

  > **Amended 2026-07-23 (ADR-0052):** Foundry joined that class — the boundary sentence holds
  > (Foundry is a game), but the carve-out now also covers WHICH instance runs: both worlds are
  > enabled (offered) and the active one is runtime state, mutually excluded at start time
  > (games-control 409 + the `exclusiveInstances` ExecCondition). Git records that two worlds
  > exist and one may run — not which.

- Inbound-only isolation + open egress is a conscious trade — simple and matches real needs — not silent.

## Alternatives considered

- **Per-instance folders for Foundry worlds** — rejected: duplicates the compose; env-parametrised instances stay DRY.
- **Pod composition expressed in Nix** (oci-containers/arion) — rejected (ADR-0007): keeps the portable, testable compose file as the source of truth.
- **Splitting this into two ADRs** (folder vs flake) — rejected: tightly coupled; one ADR fits the monorepo.
