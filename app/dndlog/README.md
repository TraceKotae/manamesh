# app/dndlog — player-facing campaign sites

`dndlog.manamesh.org` (Phase 8 item 2, P4): one hello-class H2S pod serving
`/var/lib/sites/dndlog` read-only — the landing page at `/` plus the Quartz
builds of the **player-visible** campaign vaults:

| path | source repo | written by |
|---|---|---|
| `/` + `/_assets/` | `sites/landing` (profiles-dndlog.yaml) | `landing:render` CI job |
| `/avernus/` | campaigns/descent-into-avernus `vault/` | `publish` job on its main |
| `/pirates/` | campaigns/pirate-campaign `vault/` | `publish` job on its main |

**Content updates never touch this pod** — the pipeline lane's rw mount writes
the files, nginx serves whatever is there; deploys/restarts happen only for
pod-definition changes. Only the campaign repos' `vault/` trees render:
`recordings/` and `transcripts/` live outside `vault/` and are never published.

Audience = `acc_dndlog` → `scar_dndlog:443` (acc_baseline posture). Daniel-only
at birth; each player joins by one reviewed peer-append (the Robin/acc_nextcloud
onboarding pattern). Everything DM-private lives on the separate, Daniel-only
`vault.manamesh.org` (app/vault) — disjoint groups, no implicit overlap.

Ops: serves the in-house wildcard (RO bind from `/var/lib/acme/manamesh.org`);
a root path-unit reloads nginx on renewal (hosts/msa2/services.nix). Sites are
**backup-exempt** — pure derivations of the campaign repos (rebuild = re-run
the publish jobs).

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
