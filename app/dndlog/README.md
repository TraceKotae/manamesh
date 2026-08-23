# app/dndlog — player-facing campaign sites

`dndlog.manamesh.org` (Phase 8 item 2, P4): the estate's **first lane-1 service
(ADR-0080)** — an nspawn NixOS container (`container.nix` here, imported by
msa2's configuration), not a docker pod. Inside one netns: nginx, the NetBird
client (the same mesh peer the pod carried — identity migrated, not
re-enrolled), and resolved. It serves `/var/lib/sites/dndlog` read-only — the
landing page at `/` plus the Quartz builds of the **player-visible** campaign
vaults:

| path | source repo | written by |
|---|---|---|
| `/` + `/_assets/` | `sites/landing` (profiles-dndlog.yaml) | `landing:render` CI job |
| `/avernus/` | campaigns/descent-into-avernus `vault/` | `publish` job on its main |
| `/pirates/` | campaigns/pirate-campaign `vault/` | `publish` job on its main |

**Content updates never touch this container** — the pipeline lane's rw mount
writes the files, nginx serves whatever is there; restarts happen only for
definition changes. Only the campaign repos' `vault/` trees render:
`recordings/` and `transcripts/` live outside `vault/` and are never published.

Audience = `acc_dndlog` → `scar_dndlog:443` (acc_baseline posture). Daniel-only
at birth; each player joins by one reviewed peer-append (the Robin/acc_nextcloud
onboarding pattern). Everything DM-private lives on the separate, Daniel-only
`vault.manamesh.org` (app/vault) — disjoint groups, no implicit overlap.

Ops: serves the in-house wildcard (RO bind from `/var/lib/acme/manamesh.org`);
a root path-unit reloads nginx on renewal (`systemctl -M dndlog reload nginx`,
in `container.nix`). Inner logs: `journalctl -M dndlog`; inner failed units red
`hosts_msa2` via the health publisher's machine sweep. The veth's way out is
**not** in this file — `hosts/msa2/container-nat.nix` holds one egress unit for
every lane-1 container, and this service contributes one `members` entry
(`172.31.255.0/24`). Sites are
**backup-exempt** — pure derivations of the campaign repos (rebuild = re-run
the publish jobs).

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
