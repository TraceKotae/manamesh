---
part-of: [kestra]
---

# app/kestra-flows — the estate's workflow definitions

One YAML file per Kestra flow. Git is the source of truth: on every msa2 deploy the
`manamesh-kestra-flows` oneshot upserts these files into the running server (details:
`app/kestra/README.md` "Flows"), and the forge gate validates them
(`kestra-validate` in `ci/forge-gate.yml`) before anything merges. Editing a flow is
an MR here — never a change in the Kestra UI, which the next deploy would overwrite.

## The task image — one line, and do not invent a second one

Every script task runs in **`localhost/kestra-task:exec`**, the estate's own build
(`app/kestra/task-images.nix`: python, a shell, wget, a CA store and a passwd/NSS stub).
The exec sandbox holds it because `manamesh-kestra-task-images.service` loads it from the store at
every converge — **nothing here is ever pulled**, which is not a preference but a limit:
Kestra's Docker task runner *cannot* pull a `tag@digest` reference (it sends
`…@sha256:latest`; the measurement is in the image file's header). A new
`containerImage:` naming anything else will work only until the day the sandbox does not
already hold it, and then it fails every run.

So: name that tag, mark the line `# loaded: app/kestra/task-images.nix` (the declared-pin
lint checks the marker against the recipe), and if a task needs a tool the image lacks,
**add the tool to the image** — that is the one-line change, and it moves with nixpkgs on
every press. One harmless line appears in every python task's log and is not a fault:
`Could not infer Python version from container image` — Kestra reads the version out of an
image *tag* (`python:3.13-alpine`), ours does not carry one, and its 3.13 fallback happens
to be right. Setting `pythonVersion:` in a flow would only create a second home for a
version nixpkgs already owns; it stays unset on purpose, and it affects nothing unless a
task declares `dependencies:` (none does).
