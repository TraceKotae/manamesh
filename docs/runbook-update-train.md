# Runbook: operating the update train

**Scope: how to look at the train, stop it, restart it, and read what it says.** The
*policy* (tiers, who merges what, the button) is `update-guide.md`; the *decisions* are
ADR-0049/0056/0059/0061/0065/0066/0069/0070. This file is the third thing — the operational
knowledge that lived only in session context until 2026-08-10, when the first full drive on
the forge kept re-teaching it.

The train is the Kestra flow `manamesh.update-train`
(`app/kestra-flows/update-train.yaml`), one Python `decide` task in a podman exec sandbox
on **msa2**. It merges MRs on `forge.manamesh.org` (project 1), one at a time, and watches
each one land on the estate before taking the next.

## Reaching it

**Drive everything from msa2** — it is the one estate host with working mesh DNS.

```sh
ssh root@msa2
set -a; . /run/secrets/rendered/kestra-stats.env; set +a
printf 'user = "%s:%s"\n' "$KESTRA_USER" "$KESTRA_PASSWORD" > /tmp/k.cfg
K() { curl -sS -K /tmp/k.cfg --resolve "$KESTRA_RESOLVE" "https://kestra.manamesh.org/api/v1/main$1"; }

K /executions/search?namespace=manamesh'&'flowId=update-train'&'size=5'&'sort=state.startDate:desc
K /namespaces/manamesh/kv/update-train-state
K /flows/manamesh/update-train            # `revision` — see "is my change live?"
rm -f /tmp/k.cfg                          # do not leave credentials in /tmp
```

`main` in the path is the **tenant**, not a branch. Trigger a run by hand with
`curl -X POST …/executions/manamesh/update-train`.

⚠ **msa2 has no `python3` on the non-interactive PATH.** Pipe JSON back to your workstation
to parse it; do not try to process it on the host.

## The two KV keys

| key | type | meaning |
|---|---|---|
| `update-train-state` | STRING holding JSON | everything the train remembers |
| `update-train-draining` | STRING `"true"`/`"false"` | gates the 5-min drain trigger |

Cadence follows the flag: **anchors** `5,35` (always) and a **drain** poll `*/5` that only
fires while `update-train-draining` is `"true"`. The brain raises it whenever there is work
(`inflight`, `foreign`, pending eligible MRs, or a pin debt younger than 30 min) and drops
it when there is not. `concurrency: limit 1, CANCEL`, so an overrunning tick cancels the
next one — a CANCELLED execution in the list is normal, not a fault.

Fields inside `update-train-state` worth knowing:

- `stop` — **the remote stop button.** Present and truthy = the train does nothing.
- `inflight` — the item being chased (`pr`, `sha`, `at`, `soak`, `expect_pin`, `svc`).
- `foreign` — a `deploy` advance the train did not cause, being verified.
- `last_deploy` — the last `deploy` sha it has verified.
- `await_pins` — build-input landings owing a `pin/<svc>`.
- `held_since` / `held_paged` / `held_noted` — the §2e held-lane episode.
- `landed` — the last 20 receipts. `platform` — cutover stamp, leave alone.

## ⚠ Writing the KV: the trap that eats state

**Kestra infers a KV entry's type from the request body.** Send a raw JSON *object* with
`Content-Type: text/plain` and it stores as type **JSON** — then `{{ outputs.state.value }}`
renders something `json.loads` cannot parse, `decide` reads an **empty state**, and
silently re-baselines: stop flag gone, cache gone, `last_deploy` reset. `application/json`
is refused outright (415).

**Send a JSON _string literal_ with `text/plain`, then read it back and assert the type.**
Build the body as `json.dumps(json.dumps(state))` — the value is a *string that contains*
JSON:

```sh
# on your workstation: read, modify, and re-emit as a string literal
python3 -c "
import json
d = json.load(open('state.json'))          # the GET response
s = json.loads(d['value']); assert d['type'] == 'STRING'
s.pop('stop', None)                        # ← your edit
open('body.txt','w').write(json.dumps(json.dumps(s, separators=(',',':'))))"
# on msa2:
curl -sS -K /tmp/k.cfg --resolve "$KESTRA_RESOLVE" -X PUT -H 'Content-Type: text/plain' \
  --data-binary @body.txt ".../kv/update-train-state"
# then GET it again and assert type == STRING and your field actually changed
```

Take a backup of the GET response first. The read-back is not optional: this failed
silently once and cost a stop flag.

## Stopping and restarting

- **Stop:** set `"stop": true` in the state (procedure above), or let the train stop itself
  — a 90-min landing timeout, or an estate red, parks it and pages.
- **Restart:** remove `stop`. The next tick re-reads live state; if `deploy` moved while it
  was stopped, that reads as a foreign advance and the train verifies it before merging
  anything.
- **Stopping does not stop the estate.** Hosts still self-pull; only *merging* pauses.

## Is my change to the flow actually live?

A merge to `main` is not a deployed flow. `deploy` fast-forwards, msa2 pulls, and the flow
syncs into Kestra — **check the revision**, and check for a string only your change has:

```sh
K /flows/manamesh/update-train   # -> .revision, and grep the decide task's script
```

## ⭐ When a tick looks like it did NOTHING — read `last_exit` first

`emit()` is `sys.exit(0)` and a dozen sections call it, so a tick that stopped at the
foreign-landing chase and a tick that walked the entire merge loop look **identical from
outside**: both `SUCCESS`, both able to carry an empty `notify`, both leaving `draining`
true. Do not infer which one you got — since 2026-08-16 the tick records it:

```sh
K /namespaces/manamesh/kv/update-train-state    # -> the `last_exit` field inside the JSON
```

Values are section ids — `0-hard-stops`, `0b-residue-sweep`, `1-estate-gate`,
`2-landing-chase`, `2b-foreign-chase`, `2d-pin-watchdog`, `3-merge-window`,
`4-merge-loop:!227`, … The merge loop names **the MR it stopped on**, because "did the loop
run" is not the question; "which item ended it" is.

**The surprise this exists for**: merging *anything* by hand — a docs MR, a task-file
receipt — is a **foreign landing**, and the train holds its merge step until that landing
converges and is receipted. So during a babysitting session your own merges are what stop
the queue, ~20–40 min each, entirely correctly. On 2026-08-16 five such quiet ticks were
read as "the lockfile rebaser is broken"; the rebaser was fine and fired the moment the
landing cleared. `last_exit` would have said `2b-foreign-chase` and ended it in seconds.

## Reading the signals

Receipts go to Matrix (`notify`), pages to ntfy (`alarm`), plus a Gatus heartbeat every
tick. What you will see:

| signal | meaning |
|---|---|
| `🚂 merged !N …` | taken; now chasing the landing |
| `🚂✅ landed !N … (n min)` | verified on the estate, slot free |
| `🚂✅ landed (your merges): …` | a foreign advance it verified for you |
| `🚂⏸️ queue held … behind pin/<svc>` | §2e: nothing else merges until that pin lands |
| `🚂⚠️ no pin/<svc> N min after …` | the rebuild did not produce a pin — silent-drift risk |
| `🚂🔧 collected stranded pin pin/<svc> → !N` | §0c opened the MR the pin-bot failed to open. The queue heals itself; **the pin-bot is still broken** ([[pin-bot-mr-race]]) and this note is the only thing saying so |
| `🚂🔧 pin !N was behind main — rebased` | §0c un-stranded a pin that `main` moved past; it merges once the forge re-checks it |
| `🚂🔧 lockfile !N was stranded behind main — rebase queued, it rides when its cooldown and a press allow` | §4 rebased `flake-lock/` **itself** — Renovate does not manage that branch, and the residue sweep skips it once it is train-class, so this is its only rebaser ([[nixpkgs-lane]]). Deliberately promises no merge: the 24h cooldown + press gate still apply |
| `🚂🕒 lockfile !N cooling down — open Xh of 24h …` | parked on its clock, not refused. Said **once per MR**, not per tick. It also needs a press on the day it rides |
| `🚂⚠️ … off-shape … stranded pin not collected` | the branch's diff is not image-lines-in-compose for the owed service — fail-closed, left for your hands |
| `🚂🛑 STOPPED: !N not landed after N min` | stop flag raised, triage in the message |
| `🚂🔁 !N rebased onto current main (human lane…)` | the residue sweep kept a t2/human MR fresh — no discovery ran |
| `🚂🖐️ !N conflicts with main` | no rebase can fix it; the MR waits for your hands (once per episode) |
| `🚂⚠️ !N rebase refused (…)` | the sweep tried and the forge said no — the MR stays behind main until you act |
| ntfy: `my commit email … not in gitIgnoredAuthors` | residue sweep parked itself, fail-closed — usually a rotated train token; add the NEW bot's commit email to `renovate.json` `gitIgnoredAuthors` |

**A landing takes ~13–15 minutes end to end** and that is not the soak (a flat 5 since
ADR-0069). The real bar is `converged_state()` ([[train-landing-evidence]], ADR-0049
amendment 2026-08-12): every rostered host must **carry the item's sha** — applied,
ADR-0021-staged, or asleep-on-cache — read from msa2's hoststats snapshot (own state +
the nas/kopia fleet block), and the soak runs from `converged_at`, the tick that proved
the last host. The roster is KV-remembered (`fleet_hosts` in `update-train-state`):
every host the evidence has ever named. **Retiring a host** therefore needs one piece of
state surgery — remove its name from `fleet_hosts` (and stop its producer), or every
future landing parks unknown on it. Convergence is ~8–10 min physical, then the soak
measures real running time. Evidence that is unreadable or stale (>15 min) is
**unknown**: the landing holds its slot, a `🚂⚠️ … fleet evidence unknown` page fires
once per episode after 15 min, and the 90-min stop still hard-stops with per-host triage.
Foreign advances hold the same bar from their own convergence — the old
sighting-anchored wait ([[train-foreign-freshness-anchor]]) is gone with it.

## When the train merges kestra itself

Since the [[kestra-lane]] promotion (ADR-0065 amendment 2026-08-13) the train merges the
kestra three-pin MR — and that landing **bounces the pod the train runs on**. Expected
shape, not a fault: the tick chasing the landing dies at the pod restart (a
KILLED/CANCELLED execution in the list), the KV state survives, and the next anchor/drain
tick resumes the chase. The landing bar adds ≥2 fresh `services_exec-heartbeat` greens
after convergence (10-min probe cadence → ~20 extra minutes; the restarted engine must
re-prove script tasks). If kestra **doesn't** come back, no train signal will say so —
the page is the dead-man pair: `services_exec-heartbeat` pages within 25–50 min of the
last pre-restart tick (the heartbeat ticker fires once per interval and its phase resets
at a Gatus restart, so the honest bound is ≤2× interval; alert thresholds are pinned to 1
— the 2026-08-13 drill found the defaults would have paged hours late or never), and
`services_update-train` within 3h15m–6h30m. Triage then starts at
`journalctl -u manamesh-pod-kestra` on msa2, and the estate red parks all merging by
itself once Gatus sees it.

## When the train merges the netbird fleet

Since [[netbird-lane]] (ADR-0065 second amendment 2026-08-13) the train merges the fleet
MR — 26 sidecars in one landing. Expected shape:

- **Before the merge** you may see `🚂⏸️ fleet !N parked: hello@X soaking Yh of 24h` —
  normal queue state, once per reason change: the canary-ahead precondition holds the
  fleet until hello has carried the exact target `version@digest` for 24 h.
  `🚂⚠️ fleet !N parked` (with an ntfy page) is the image-ident hard stop — a digest-only
  refresh whose identity could not be resolved; resolve it, the next tick re-evaluates.
  `🚂🖐️ !N looks like the netbird fleet but is not machine-safe` = impure diff, yours.
- **The landing bounces every pod's sidecar, kestra's own included** — the kestra
  self-merge semantics apply whole: the chasing tick dies (KILLED/CANCELLED execution),
  KV state survives, the next anchor/drain tick resumes. During the restarts the mesh
  re-brokers every pod connection, which is exactly what the landing bar then proves:
  ≥2 fresh `mesh_handshake-canary` greens after convergence (~+10–15 min at the
  reporter's 5-min cadence).
- **If brokering is broken by the bump**, the canary reds (threshold 1, page within
  ~5–7 min of a failed tick's 120 s retry window) and §1 parks all merging — do NOT
  restart mesh-facing pods while it is red (ADR-0072: a restart trades a working tunnel
  for an unbrokerable one). Rollback is a revert MR; the estate's established tunnels
  keep it reachable.

## Credentials

`kestra_train_forge_merge` (Maintainer on project 1 — merges) and
`kestra_train_forge_trigger` (pipeline trigger — the rebase pump), both sops, both rendered
into the pod env. `secret()` returns **decoded** plaintext; the sops values are base64.
Project 1 deliberately holds almost no CI variables *because* this token could read them —
see `ci/forge-gate.yml`'s header for the one exception and why it is safe.

⚠️ **Rotating `kestra_train_forge_merge` creates a NEW project-bot user** (the username
carries the token id), so its commit email changes — update `renovate.json`
`gitIgnoredAuthors` with the new bot's email in the same change. Until you do, the residue
sweep parks itself and pages (fail-closed by design, ADR-0069 amendment 2026-08-12); it
never rebases with an unverified identity, because that would silently mark every bot
branch user-modified.
