---
part-of: [kestra]
---

# app/kestra-flows — the estate's workflow definitions

One YAML file per Kestra flow. Git is the source of truth: on every msa2 deploy the
`manamesh-kestra-flows` oneshot upserts these files into the running server (details:
`app/kestra/README.md` "Flows"), and the forge gate validates them
(`kestra-validate` in `ci/forge-gate.yml`) before anything merges. Editing a flow is
an MR here — never a change in the Kestra UI, which the next deploy would overwrite.
