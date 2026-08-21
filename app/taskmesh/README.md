---
part-of: [kestra]
adr: [0044]
---

# app/taskmesh — task-sync secrets (ADR-0044)

The sops secret bundle for the taskmesh task-sync flows (`app/kestra-flows/
taskmesh-sync.yaml` and friends): Todoist / ClickUp / GitLab tokens plus the Gatus
push token, all base64. Consumed by the kestra pod's compose (`app/kestra/
compose.yaml`) and by msa2 host units (`hosts/msa2/services.nix`,
`agenda-control.nix`, `agenda-stats.nix`). There is no pod here — the folder exists
so the taskmesh secrets have one sops home with its own creation rule.
