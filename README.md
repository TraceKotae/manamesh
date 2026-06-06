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

**Phase 1 done** — the per-service pod pattern is proven and codified: a NetBird **kernel-mode** sidecar shares its netns with nginx and is reachable on its mesh IP, driven declaratively by `manamesh.pods.<svc>.enable` (`modules/service-pod.nix`). Gate fixture: [`app/hello/`](app/hello/). Next is the NetBird mesh + Terraform (Phase 2) — see the checklist.
