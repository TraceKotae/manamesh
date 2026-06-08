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

**Phases 0–4 done** — the NixOS baseline; the per-service **pod pattern** (`modules/service-pod.nix`, gate fixture [`app/hello/`](app/hello/)); the NetBird **mesh as Terraform** (`netbird/`, default-deny, P2P storage triangle); **secrets** via sops-nix + YubiKeys (`secrets/`); and **storage** — ZFS mirrors on nas/kopia (standalone disko), **NFSv4.2** of `/tank` to msa2 over the mesh (~105 MB/s, the WireGuard line rate), and a **Kopia** repo server msa2 backs up to. Next is **GitLab — the GitOps engine** (Phase 5), the last hand-deployed phase — see [`implementation-checklist.md`](implementation-checklist.md).
