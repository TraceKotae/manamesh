# app/vault — Daniel's private vault sites

`vault.manamesh.org` (Phase 8 item 2, P4): the twin of app/dndlog serving
`/var/lib/sites/vault` read-only — same pod shape, **disjoint audience**:

| path | source repo | written by |
|---|---|---|
| `/` + `/_assets/` | `sites/landing` (profiles-vault.yaml) | `landing:render` CI job |
| `/avernus-dm/` | campaigns/avernus-dm-vault `vault/` | `publish` job on its main |
| `/meetings/` | campaigns/meeting-minutes `vault/` | `publish` job on its main |

This is the DM-/personal-side: session analyses + table dynamics, DM prep and
Lore, meeting summaries. `acc_vault` → `scar_vault:443` stays **Daniel's
devices only** — never players (the P4 gate proves an out-group peer
connect-fails). Player-facing content lives on app/dndlog.

Same ops notes as app/dndlog: content updates never touch the pod, wildcard RO
bind + root path-unit reload on renewal, sites backup-exempt (derivations of
the repos).

<!-- graph:begin -->
## Estate graph

- Consumed by: [dnd-pipeline](../../docs/dnd-pipeline/README.md) (files)
<!-- graph:end -->
