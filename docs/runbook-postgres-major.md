# Runbook — a PostgreSQL major in a pod

A pod's Postgres can move within its major by itself: the image recipe tracks the major's tag,
and a new minor opens the same data directory. A new MAJOR cannot: Postgres refuses to open a
data directory an older major wrote, so the pod would crash on the new image. The move is a dump
of the old cluster and a restore into a new one, done by hand around the merge that changes the
image. The same procedure moves a live cluster between libcs (glibc and musl sort text
differently — `modules/postgres-alpine-image.nix`).

It was written for craig's 15→18 on 2026-06-19 and moved here from craig's folder when Craig v3
retired the page that held it ([[craig-v3-hop]]). **Steps 2, 7 and 8 predate the forge's pokes**
(`modules/deploy-poke.nix`, ADR-0070) **and `tools/merge-watch.sh`**: today a merge anywhere pokes
every box into a deploy, and merge-watch waits for the boxes to apply what it merged, so pausing
a timer no longer holds a box still. Redesign those three with the session that runs the next
major; the data steps (3–6, 9, 10) are as measured.

The seats: `grep -n 'POSTGRES_.*IMAGE' app/*/compose.yaml`. Below, `<svc>` is the pod, `<dir>`
the host directory its compose mounts at `/var/lib/postgresql` (the parent — pg18 keeps its
cluster in `18/docker` under the image's VOLUME), `<uid>` the image's postgres user: **70** on
alpine, 999 on Debian.

1. **Author** the merge request (the recipe's new major, the parent mount) — do not merge yet.
2. **Hold the pod still** for the whole window: no deploy, and no backup — the nightly Kopia job
   stops and starts the pod itself (`kopia-backup-<svc>.timer`). *(Was: pause
   `manamesh-deploy-pull.timer` and the Kopia timer, and confirm neither has a next elapse —
   see the note above.)*
3. **Hot `pg_dumpall`** from the running `<svc>-db` into root's home on the host; record
   per-table row counts as the reference (`information_schema.tables` + `query_to_xml` count).
   Capture the live password too (`docker exec <svc>-db printenv POSTGRES_PASSWORD` → a
   root-only file, `shred` after) for the auth test in step 6 — no sops, no YubiKey.
4. **Stop the pod** (`systemctl stop manamesh-pod-<svc>.service`) and confirm none of its
   containers remain *before* touching the data directory.
5. **Move** `<dir>` aside (`<dir>.pg<old>.bak`) and recreate it empty, `0700 <uid>:<uid>`.
6. **Restore out of band** into a standalone container of the new image, with a throwaway
   bootstrap password (`openssl` is absent on msa2: `/dev/urandom` + `sha256sum`), mounting
   `<dir>:/var/lib/postgresql`. Restore with `psql -U postgres -v ON_ERROR_STOP=1` — without it
   a failed `CREATE DATABASE` exits 0. Verify: the owner uid, the locale, the table count, every
   per-table count against the reference, the app's role, and SCRAM auth as the app's role over
   TCP with step 3's password. Stop and remove the standalone (the data stays in the bind).
7. **Merge** → gate → `deploy` fast-forward. *(See the note above.)*
8. **Deploy once by hand** (`systemctl start manamesh-deploy-pull.service`): the switch starts
   the pod on the restored cluster, and the app's migrations find nothing to do. *(See the note
   above.)*
9. **Verify as the health check yourself:** the db container healthy on the new major, the
   app's own read of its migrations, its front door and its Gatus row green.
10. **Release the hold.** Keep the `.bak` and the dump (and Kopia) a few days as the rollback,
    then remove them. Rollback is by hand: the `.bak` moved back and the merge reverted, before
    anything deploys again.
