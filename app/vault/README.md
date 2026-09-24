# app/vault — Daniel's private vault sites

`vault.manamesh.org` (Phase 8 item 2, P4): the estate's **second lane-1 service
(ADR-0080)** — an nspawn NixOS container (`container.nix` here, imported by
msa2's configuration), not a docker pod. Inside one netns: nginx, the NetBird
client (the same mesh peer the pod carried — identity migrated, not
re-enrolled), and resolved. It serves `/var/lib/sites/vault` read-only — the
twin of app/dndlog with the same shape and a **disjoint audience**:

| path | source repo | written by |
|---|---|---|
| `/` + `/_assets/` | `sites/landing` (profiles-vault.yaml) | `landing:render` CI job |
| `/buddy/` | campaigns/obsidianbuddy `vault/` | `publish` job on its main |
| `/infra/` | campaigns/manamesh-vault `vault/` | `publish` job on its main |
| `/research-de/` | campaigns/research-de `vault/` | `publish` job on its main |
| `/avernus-dm/` | campaigns/avernus-dm-vault `vault/` | `publish` job on its main |
| `/meetings/` | campaigns/meeting-minutes `vault/` | `publish` job on its main |

This is the DM-/personal-side: session analyses + table dynamics, DM prep and
Lore, meeting summaries. `acc_vault` → `scar_vault:443` stays **Daniel's
devices only** — never players (the P4 gate proves an out-group peer
connect-fails). Player-facing content lives on app/dndlog.

**Content updates never touch this container** — the pipeline lane's rw mount
writes the files, nginx serves whatever is there; restarts happen only for
definition changes.

Ops: serves the in-house wildcard (RO bind from `/var/lib/acme/manamesh.org`,
read by a non-root inner nginx via the acme `group = "nginx"` pattern); a root
path-unit reloads nginx on renewal (`systemctl -M vault reload nginx`, in
`container.nix`). Inner logs: `journalctl -M vault`; inner failed units red
`hosts_msa2` via the health publisher's machine sweep. The veth's way out is
**not** in this file — `hosts/msa2/container-nat.nix` holds one egress unit for
every lane-1 container, and this service contributes one `members` entry
(`172.31.254.0/24`); read that file's header before adding the third container.
Sites are **backup-exempt** — pure derivations of the campaign repos (rebuild =
re-run the publish jobs).

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
