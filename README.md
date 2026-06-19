# manamesh

Single repository for the home estate — declarative **NixOS + Docker** services on a **hosted NetBird** mesh. Architecture and rationale live in [`docs/adr/`](docs/adr/) (start at [ADR-0001](docs/adr/0001-record-architecture-decisions.md)); the build runs through [`implementation-checklist.md`](implementation-checklist.md); adding a service follows [`new-service-onboarding.md`](new-service-onboarding.md) and onboarding a friend's devices follows [`new-user-onboarding.md`](new-user-onboarding.md).

## Layout

```
flake.nix              # nixosConfigurations.{msa2,nas,kopia}
hosts/<host>/          # per-host hardware + the pods it runs (services.nix)
modules/               # base.nix, disko.nix, service-pod.nix (reusable)
app/<svc>/             # one self-contained pod per service (compose + config)
netbird/               # Terraform: mesh groups, keys, policies, DNS  (Phase 2)
control/<device>/      # off-estate control Pis: rpi5 (tofu applier, ADR-0020/0022), rpi3-reaper (kill switch, ADR-0026)
secrets/               # sops infra secrets                           (Phase 3)
docs/adr/              # decisions
```

## Hosts

All three run the NixOS baseline (systemd-boot, key-only SSH, single-disk GPT ESP+ext4). Deploy:

```sh
nixos-rebuild switch --flake .#<host>                      # existing box
nixos-anywhere --flake .#<host> --target-host root@<ip>    # fresh box
```

## Secrets (sops + YubiKey)

Secrets are sops-encrypted to the host age keys + **both YubiKeys** + the offline break-glass key (ADR-0009). ⚠️ **On an admin workstation, run every `sops` command inside the flake devShell** — `age-plugin-yubikey` isn't on the base `PATH`, so a bare `sops …` fails (*"age-plugin-yubikey: executable file not found"*; the local `~/.config/sops/age/keys.txt` is **not** a recipient of the service files). **Touch the YubiKey when it blinks** — decrypt/edit/set/updatekeys all need a touch; pure encrypt does not:

```sh
nix develop --command sops app/<svc>/secrets.yaml                     # edit interactively
nix develop --command sops set app/<svc>/secrets.yaml '["k"]' '"v"'  # set one key (value is JSON)
nix develop --command sops updatekeys app/<svc>/secrets.yaml          # re-key after .sops.yaml change
```

The devShell also brings `age` / `ssh-to-age` / `jq`; system-level `pcscd` must be up for the YubiKey (see `flake.nix`).

## Status

**Phases 0–4 done** — the NixOS baseline; the per-service **pod pattern** (`modules/service-pod.nix`, gate fixture [`app/hello/`](app/hello/)); the NetBird **mesh as Terraform** (`netbird/`, default-deny, P2P storage triangle); **secrets** via sops-nix + YubiKeys (`secrets/`); and **storage** — ZFS mirrors on nas/kopia (standalone disko), **NFSv4.2** of `/tank` to msa2 over the mesh (~105 MB/s, the WireGuard line rate), and a **Kopia** repo server msa2 backs up to. **Phase 5 (GitOps engine) done** — and **decoupled from the deployed estate** (ADR-0020): a GitHub-Actions build-gate that fast-forwards a `deploy` branch, a per-host pull loop (`modules/deploy-pull.nix` — detached apply, storage-aware health-check + auto-rollback), the always-on **Pi control node** running terraform off-estate (`control/rpi5/`), and self-hosted Renovate. The loop is live and the fleet runs **NixOS 26.05** (reboot-required updates staged + orchestrated, ADR-0021). **Phase 5.1/5.2 done** — in-house `*.manamesh.org` wildcard TLS (ACME DNS-01) + the NetBird split-horizon DNS zone, and GitLab as an image-build + registry engine. **Phase 6 done** — **Nextcloud** is live at `nextcloud.manamesh.org`: the first service deployed *entirely through the loop* (no hand-deploy) and the first multi-container shared-netns pod (`sidecar + postgres + redis + nextcloud-fpm + nginx + cron`), with browser-trusted TLS and ACL-enforced access via `acc_nextcloud`. Next is **Phase 7** (custom, pipeline-built services) — see [`implementation-checklist.md`](implementation-checklist.md).
