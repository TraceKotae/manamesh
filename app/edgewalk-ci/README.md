# app/edgewalk-ci — edgewalk CI build archive (ADR-0047)

Mirror edgewalk's GitLab CI build artifacts into Nextcloud for durable, browsable history.

edgewalk (`gitlab.manamesh.org/edgewalk/edgewalk`) builds three binaries per pipeline; GitLab keeps only
each ref's **latest** + a **4-week** expiry. The Kestra flow **`app/kestra-flows/edgewalk-artifacts.yaml`**
polls the GitLab API and archives each new successful pipeline into
`/var/lib/edgewalk-ci/Pipeline <id> <ref> <YYYY-MM-DD> (<short-sha>)/` on msa2 NVMe. Nextcloud surfaces
that folder **read-only** to `daniel` as the external storage **"Edgewalk CI"**. A daily host timer
prunes folders older than **180 days**.

This directory holds only the **sops secret** + this README; the moving parts live elsewhere:

| Piece | Where |
|---|---|
| The flow (poll → dedup → fan out) | `app/kestra-flows/edgewalk-artifacts.yaml` |
| Per-pipeline archive (jobs → download → write) subflow | `app/kestra-flows/edgewalk-archive-one.yaml` |
| Host mount into Kestra (`/artifacts`, rw) + `allowed-paths` | `app/kestra/compose.yaml` |
| Host mount into Nextcloud (`/mnt/edgewalk-ci`, ro) | `app/nextcloud/compose.yaml` (app + cron) |
| The dir (`2775 33 33`), the secret wiring, the retention timer | `hosts/msa2/services.nix` |
| The token | `app/edgewalk-ci/secrets.yaml` (this dir) |

**edgewalk is never edited** — collection is pull-based from here. No NetBird change: Kestra already
reaches GitLab (`srv_acc_gitlab`), and Nextcloud reads a local folder, not the mesh.

## The token (one-time, out-of-band)

The flow authenticates to the edgewalk project API with a **project access token**:

1. In GitLab: **edgewalk/edgewalk → Settings → Access Tokens → Add new token**. Role **Reporter**,
   scope **`read_api`**, a long expiry (renew before it lapses — the flow will start failing loudly via
   matrix-notify if it does).
2. Base64 it and put it in sops under `edgewalk_gitlab_token` (plaintext goes to the session scratchpad,
   **never the repo working tree** — [the sops runbook](../../docs/runbook-sops.md) says why):

   ```sh
   printf '%s' '<the-token>' | base64 -w0        # copy the output
   # new file, encrypt-only (matches app/*/secrets.yaml → no YubiKey touch):
   nix develop --command sops app/edgewalk-ci/secrets.yaml   # add: edgewalk_gitlab_token: <base64>
   ```

Rotation/revocation is one click in GitLab + re-running the encrypt step (or deleting the key).

## One-time Nextcloud wiring (post-deploy)

There is no `files_external` automation in the estate (Media & Recordings were wired by hand); run once
after `/var/lib/edgewalk-ci` and the NC mount are live (`docker exec -u 33 nextcloud-app php occ …`):

```sh
occ files_external:create "/Edgewalk CI" local null::null -c datadir=/mnt/edgewalk-ci
occ files_external:option <id> filesystem_check_changes 1   # re-scan on access (inotify is dead on host mounts)
occ files_external:applicable <id> --add-user daniel        # daniel-only (add --add-user admin if wanted)
```

`filesystem_check_changes 1` is why new/removed pipeline folders show up when daniel opens "Edgewalk CI"
— nothing indexes it proactively.

## How it works (see the flow header for detail)

- **Poll:** every 15 min, 07:00–00:45 Europe/Berlin (no polls 01:00–07:00, which brackets the 03–04 UTC
  kopia/WAN window). `select` only evaluates pipelines active in the last 7 days (caps re-checking
  artifact-less pipelines), and dedups by folder existence — stateless, self-heals after a Kestra outage.
- **Native worker-JVM tasks only:** `http.Request`/`Download` (mesh, `PRIVATE-TOKEN`) + `fs.local.List`/
  `Upload` (host folder). The `select`/`map` Python steps are pure logic in the `--network none` sandbox.
- **Permissions:** the dir is `33:33 2775` (setgid); Kestra's worker (uid 1001) writes via `group_add:
  33`, so files land gid-33 and www-data reads them. NC mounts it read-only.
- **Retention:** `systemctl start edgewalk-ci-retention` runs the prune manually; the timer runs it daily.

## Verify

```sh
# on msa2 (read-only): the flow wrote a pipeline folder, owned 1001:33
ls -la /var/lib/edgewalk-ci/
# in Nextcloud as daniel: "Edgewalk CI" → the pipeline folder → download a binary; check it's intact
#   e.g.  tar tzf edgewalk-linux-x86_64.tar.gz   (should list the game tree, not error)
# the retention timer is armed
systemctl list-timers edgewalk-ci-retention
```

Trigger a run without waiting for the cron from the Kestra UI (Flows → `edgewalk-artifacts` → Execute).
A second run must **skip** an already-archived pipeline (idempotency).
