# manamesh

Single repository for the home estate — declarative **NixOS + Docker** services on a **hosted NetBird** mesh. Architecture and rationale live in [`docs/adr/`](docs/adr/) (start at [ADR-0001](docs/adr/0001-record-architecture-decisions.md)); the build runs through [`implementation-checklist.md`](implementation-checklist.md) and adding a service follows [`new-service-onboarding.md`](new-service-onboarding.md).

## Layout

```
flake.nix              # nixosConfigurations.{msa2,nas,kopia}
hosts/<host>/          # per-host hardware + the pods it runs (services.nix)
modules/               # base.nix, disko.nix, service-pod.nix (reusable)
app/<svc>/             # one self-contained pod per service (compose + config)
netbird/               # Terraform: mesh groups, keys, policies, DNS  (Phase 2)
secrets/               # sops infra secrets                           (Phase 3)
docs/adr/              # decisions
```

## Hosts

All three run the NixOS baseline (systemd-boot, key-only SSH, single-disk GPT ESP+ext4). Deploy:

```sh
nixos-rebuild switch --flake .#<host>                      # existing box
nixos-anywhere --flake .#<host> --target-host root@<ip>    # fresh box
```

## Status

**Phases 0–4 done** — the NixOS baseline; the per-service **pod pattern** (`modules/service-pod.nix`, gate fixture [`app/hello/`](app/hello/)); the NetBird **mesh as Terraform** (`netbird/`, default-deny, P2P storage triangle); **secrets** via sops-nix + YubiKeys (`secrets/`); and **storage** — ZFS mirrors on nas/kopia (standalone disko), **NFSv4.2** of `/tank` to msa2 over the mesh (~105 MB/s, the WireGuard line rate), and a **Kopia** repo server msa2 backs up to. **Phase 5 (GitOps engine) done** — and **decoupled from the deployed estate** (ADR-0020): a GitHub-Actions build-gate that fast-forwards a `deploy` branch, a per-host pull loop (`modules/deploy-pull.nix` — detached apply, storage-aware health-check + auto-rollback), the always-on **Pi control node** running terraform off-estate (`control/rpi5/`), and self-hosted Renovate. The loop is live and the fleet now runs **NixOS 26.05** (reboot-required updates are staged + orchestrated, ADR-0021). Next is **Phase 5.1** — `*.manamesh.org` wildcard TLS + the NetBird DNS zone — see [`implementation-checklist.md`](implementation-checklist.md).
