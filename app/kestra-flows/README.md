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

## `wall-probe` — the one flow that exists to be run by hand

Most flows here do the estate's work on a schedule. `wall-probe` does nothing: it waits
for as long as it is told and then passes or fails as it is told. It is the drill for the
wall's kestra lane, which draws a flow only once a run has lasted a minute and holds it
three minutes after it ends, green or red (`app/hub/README.md`, *a kestra flow ends where
Kestra says it did*).

It has **no schedule and no `errors:` block, on purpose**: every other flow's failure tells
Matrix and reds a Gatus heartbeat, so none of them can be failed for a look. A red
`wall-probe` reaches nobody — keep it that way. Start it with **Execute** in the UI, or
through the API from msa2 the way `agenda-control` rings taskmesh
(`hosts/msa2/agenda-control/agenda_control.py`, `ring_taskmesh`). Its inputs: `seconds`
(default 75; about 150 to see the lane while it runs) and `verdict` (`pass` or `fail`).
