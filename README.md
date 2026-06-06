# manamesh

Single repository for the home estate — declarative **NixOS + Docker** services on a **hosted NetBird** mesh. Architecture and rationale live in [`docs/adr/`](docs/adr/) (start at [ADR-0001](docs/adr/0001-record-architecture-decisions.md)).

## Live baseline

`flake.nix`, `base.nix`, `disko.nix` are the current blank-NixOS baseline running on **`msa2`**, **`nas`**, and **`kopia`** — systemd-boot, SSH-key entry, single-disk GPT (ESP + ext4). Deploy/redeploy a host:

```sh
nixos-rebuild switch --flake .#<host>                      # existing box
nixos-anywhere --flake .#<host> --target-host root@<ip>    # fresh box
```

The baseline is being evolved toward the ADRs: ZFS/NFS storage (ADR-0014), the NetBird mesh, per-service pods, secrets (sops-nix + YubiKeys), and GitOps deploy.
