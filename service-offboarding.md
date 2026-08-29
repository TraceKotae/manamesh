# Service Offboarding

> ⚠ **This guide describes removing a POD.** A lane-1 nspawn container (ADR-0080) offboards
> differently — its `container.nix` import, its `manamesh.containerNat.members` line and
> `/var/lib/nixos-containers/<name>`, with no compose network or docker volume to sweep. The
> container half is unwritten: [[onboarding-guides-two-lanes]].

**Read this before removing any service.** It is the reverse of `new-service-onboarding.md` — the repeatable recipe for fully retiring a service pod, mesh identity, account, and live state. Worked example + every gotcha below comes from the **n8n** removal (2026-06-28, the estate's first full offboarding; n8n was replaced by Kestra — ADR-0041).

## 0. Before you start
- **Confirm there is nothing to keep.** Offboarding discards the service's `secrets.yaml` (including any pinned `*_ENCRYPTION_KEY` must-keep companion) *and* its backups. If any state must survive, export it first — this is the one irreversible decision.
- **Map the footprint:** `rg -i '<svc>' --glob '!.git/**'`. A service is the inverse of onboarding's checklist — up to nine places: `app/<svc>/`, `hosts/msa2/services.nix`, `hosts/msa2/<svc>-users.nix` (account), `netbird/*.tf` (identity), `control/watchpi/gatus/config.yaml` (probe), `modules/backup-jobs.nix` (backup), `README.md` + `docs/runbook-backups.md`, **plus live state** (the enrolled peer, `/var/lib/<svc>`, named volumes, Kopia snapshots).
- **Check nothing consumes it.** No other pod/policy depends on its DNS, `scar_<svc>`, or `srv_acc_<svc>`. If a replacement is landing in parallel, read §6 first.

## The order — reverse of the 3-cycle rollout
Onboarding runs identity → pod → DNS. Offboarding runs **pod/host → mesh identity → live-state**, each a reviewable PR or a verified manual act, **verifying between** (the deploy-loop rule). ⭐ **Removing declarative config only *stops managing* live state — it never destroys it** (the no-auto-delete rule, `docs/declarative-services.md`). Accounts, peers, data dirs, volumes, and snapshots all persist; destruction is a deliberate, manual act.

## 1. Cycle 1 — pod + host + repo surface (one PR, **no `netbird/`**)
- **Delete `app/<svc>/`** (compose, `config/`, README, `secrets.yaml`).
- `hosts/msa2/services.nix`: remove the tmpfiles rules, the `sops.secrets.*` + `sops.templates.*`, `manamesh.pods.<svc>`, and the `<svc>-cert-reload` path/service. **Remove secrets + templates + pod together** — a template references `sops.placeholder."<svc>_*"`; dropping the secret while keeping the template breaks `nix` eval.
- `hosts/msa2/<svc>-users.nix` (if any): **remove the account entry** — but the account is deactivated *after* this deploys (§2).
- `control/watchpi/gatus/config.yaml`: remove the probe. Drop it **before** the `scar_<svc>` monitor-policy destination (Cycle 2) — otherwise the probe fails closed and pages during the gap.
- `modules/backup-jobs.nix`: remove the job (the `backups.nix` / `backup-reporter.nix` consumers are generic and auto-drop).
- Docs: drop the service from `README.md`'s app list + `docs/runbook-backups.md`'s source table; re-point any worked example that used it. Leave historical measurement lines as a frozen record.
- **Verify:** `nix flake check` (CI gate); after the switch, `systemctl status manamesh-pod-<svc>` → not-found, no containers/network, estate green.

## 2. Deactivate the account — AFTER Cycle 1 deploys (the resurrection rule)
The `<svc>-users.nix` unit re-asserts `deactivated:false` / `enabled` on **every** run, so dropping the entry does **not** deactivate — and deactivating *while the entry is still present* is **resurrected on the next deploy** (the `yeet` precedent, `hosts/msa2/matrix-users.nix`). So: the entry-removal lands first (Cycle 1), **then** deactivate out-of-band via the app's admin path — Matrix `POST /_synapse/admin/v1/deactivate/@<svc>:matrix.manamesh.org` (svc-admin login), Nextcloud `occ user:delete`, GitLab `User#destroy`. Verify: deactivated/gone + a login probe refused.

## 3. Cycle 2 — mesh identity (one PR, `netbird/`)
Remove in **one commit** (config-coherence — `tofu plan` fails at graph-build if a cross-ref dangles): the `acc_<svc>` + `scar_<svc>` groups, the `acc_<svc>_<proto>` policy, the setup key, the DNS `data` source + record, the output — **and every cross-reference**: drop `scar_<svc>` from `srv_acc_monitor_tcp.destinations`, the peer from any `srv_acc_*` group, `acc_<svc>` from the DNS zone `distribution_groups`. Re-anchor comments that named the now-deleted `acc_<svc>`/`scar_<svc>` to a surviving sibling; leave `<svc>`-as-pattern lineage prose. **Verify locally:** `tofu fmt -check` + `tofu validate`.

⚠️ **The ordering trap (netbird provider 0.0.9).** A `scar_<svc>` that is a **policy destination** — every H2S service is, via `srv_acc_monitor_tcp` — **cannot be destroyed in the same apply that unlinks it** under tofu's default ordering: nothing orders the policy-update before the group-destroy (update-vs-delete is unordered upstream — terraform#32136), so NetBird refuses with *"group has been linked to policy: srv_acc_monitor_tcp"*, the apply partially fails, and the **auto-reconcile gets stuck looping** — and it can **never converge on its own**, because the unlink stays queued *behind* the failing destroys (the #595 foundry cleanup wedged the reconcile ~42h this way, 2026-07-23; a mesh-root failure also blocks the dns/ root behind it). `tofu validate`/`plan` cannot catch this — it only surfaces at apply.

**The structural guard (2026-07-25): every `netbird_group` carries `lifecycle { create_before_destroy = true }`** (blanket — see the `netbird/groups.tf` header). CBD inverts the destroy-vs-referrer-update edge, so ONE PR that unlinks + removes a group applies in the right order (policy updates first, destroys after). Provisos: a destroy obeys the flag **recorded in state by an earlier apply** — never add CBD and remove a group in the same PR, and give a brand-new group a reconcile tick before deleting it. When in doubt, the pre-CBD paths still work:
- **Fallback — split the PR.** PR-A drops `scar_<svc>` from `srv_acc_monitor_tcp` + every other policy (and the gatus probe) while **keeping the group**; reconcile green. PR-B then drops the now-unreferenced group + its setup key + DNS — its destroy succeeds.
- **Recover a stuck reconcile** (on the Pi, the applier): **stop BOTH** `manamesh-reconcile.timer` **and** `manamesh-drift-plan.timer` (the alert-only drift check holds the state lock too — leaving it on causes "Error acquiring the state lock"), wait for any in-flight tofu to release the lock, then `sudo manamesh-tofu apply -target=netbird_policy.srv_acc_monitor_tcp -auto-approve` (unlink), then `… -target=netbird_group.scar_<svc> -auto-approve` (destroy). Restart both timers; trigger one `manamesh-reconcile.service` and read its **journal** — `systemctl show <unit> -p Result` prints `success` for a unit that does NOT EXIST, so a renamed or mistyped unit reports green. (tofu itself sanctions `-target` here: *"recovering from errors."*)
- **Verify:** `manamesh-tofu state list | grep <svc>` empty; from a mesh peer `resolvectl flush-caches && resolvectl query <svc>.manamesh.org` → NXDOMAIN.

## 4. Cycle 3 — live-state (manual, irreversible)
The Cycle-1 switch ran `compose down`, which removed the containers + the compose network but **kept** the host data dir and named volumes; and the enrolled **peer** is a runtime object, never a tofu resource. So clean up by hand:
- **NetBird peer** — delete via the guarded API on the Pi, **last**, after its `data "netbird_peer"` source is gone (else the next plan errors resolving a vanished peer). Mechanics: `cd /var/lib/manamesh/repo`, `export SOPS_AGE_KEY_FILE=/var/lib/manamesh/age.key`, then `sops exec-env secrets/netbird-token.yaml '<curl …Authorization: Token $TF_VAR_netbird_token…>'`. **Guard:** GET the peer by id, confirm `name==<svc>` + `connected==false`, *then* `DELETE /api/peers/<id>` → expect 200.
- **msa2:** `rm -rf /var/lib/<svc>` (tmpfiles `d`-rules never delete on config removal) + `docker volume rm manamesh-<svc>_<vol>` (e.g. `_nb-state`; `down` without `-v` keeps it). `docker image rm` the app image only if it is not shared with another pod.
- **Kopia:** an orphaned source is **never auto-pruned** (no new snapshots ⇒ retention never re-evaluates it). Delete its manifests explicitly — `kopia-mesh snapshot delete <id> --delete` per id, run on the source's owning host (msa2 for NVMe sources); blobs reclaim on the next scheduled maintenance. *Or* keep them as a cold restore point — but that must be an explicit, recorded choice, not drift.
- **Verify:** `rg -i <svc>` shows only frozen history (ADRs, handovers, `implementation-checklist.md`) + any replacement's lineage prose.

## 5. Verify — the offboarding gates
1. Pod + units gone, no containers/network, estate green after the switch.
2. Account deactivated + login refused (if it had one).
3. `tofu state`/`plan` clean, `<svc>.manamesh.org` NXDOMAIN, the auto-reconcile back to `Result=success`.
4. Peer gone from the NetBird API; `/var/lib/<svc>` + volume + snapshots gone.
5. No other service regressed — a parallel replacement still resolves + serves.

## 6. If a replacement landed in parallel (the Kestra ↔ n8n case)
- **Rebase, don't merge-clobber.** Base each removal PR on the latest `main` so it sits *on top of* the replacement; prove it with `git diff main..HEAD` — the delta must touch only the retiree.
- The replacement *will* reference the retiree (it was written alongside it). **Re-anchor only the dangling live pointers** — a comment naming the deleted `<svc>-cert-reload` unit or the `acc_<svc>` group — to a surviving sibling. **Leave** lineage prose ("replaces <svc>", "the <svc> shape", "H2S like <svc>") and **every ADR** (immutable record).

## Hard rules (non-negotiable)
- **Confirm "nothing to keep" first** — offboarding discards secrets (incl. encryption-key companions) + backups — §0.
- **Removing declarative config ≠ destroying live state.** Accounts, peers, data dirs, volumes, snapshots persist; destruction is deliberate + manual — `docs/declarative-services.md`.
- **Account: remove the entry → deploy → *then* deactivate** — or the users unit resurrects it — §2.
- **A `scar_<svc>` that is a policy destination must be unlinked before its destroy reaches the API** — the blanket `create_before_destroy` on every group (2026-07-25) orders a single PR correctly once the flag is state-recorded; fallback: split the PR, or hand-unblock with targeted applies + both timers paused (provider 0.0.9) — §3.
- **Delete the persistent peer last**, after its tofu data-source is gone, via the guarded API — never the dashboard — ADR-0002/0013.
- **Orphaned Kopia sources never auto-prune** — delete explicitly or keep by recorded choice — ADR-0011.
- **Verify after every switch**, and **never SSH-nudge the reconcilers** — let msa2 (deploy-pull — poked within seconds, ≤30 min fallback) and watchpi (tofu, ~30 min) apply on their own cadence; read-only verification only — ADR-0018/0022.
