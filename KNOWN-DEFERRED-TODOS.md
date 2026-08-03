# Known Deferred TODOs

Intentionally-deferred work — known issues we've **decided not to fix yet**, captured with
enough context to pick up cold in a fresh session. This is not a tracker for unknowns;
every entry is a deliberate deferral. Remove an entry once it's fixed (fold the detail
into the PR / runbook).

Two tiers since 2026-07-23: the entries below are the **real deferrals** (something is
known-imperfect and we chose to leave it); the **"Added functionality" section at the
bottom** is the lower tier — a wishlist of capability the estate simply doesn't have yet,
parked from the 2026-07-22 ADR sweep so future sessions don't re-derive it. Same removal
contract for both: build it, delete the line.

> **FROZEN 2026-08-03.** This register gains no new entries — the estate's forward queue
> is now `docs/tasks/` (board: `tools/tasks.sh list`), and new deferrals become task files
> there. Absorbing this file into that queue — entry by entry, each **re-verified** on the
> way in (several entries are old, and pointers citing `memory \`…\`` files are dead: the
> auto-memory store was deleted 2026-08-03) — is itself deferred work, tracked as
> [[absorb-deferral-register]] in `docs/tasks/`. Until an entry migrates, its removal
> contract stands unchanged.

---

## dnd-worker's python base image has no single-service refresh vehicle

- **Logged:** 2026-07-20
- **Severity:** low — image drift only; no functional issue. dnd-worker runs, just on an older
  python base than the other pipeline services that got refreshed.

**Why deferred.** Its base only refreshes when *something* touches `app/dnd-worker`'s build
inputs to trigger the GitLab rebuild + pin. There's no pending honest change to ride, and
manufacturing a filler commit to force the rebuild was **explicitly declined** (Daniel, no
scaffolding — memory `daniel-working-style`). Renovate can't propose it either: the running
image is a mesh-registry digest (pin-bot territory, not Renovate — ADR-0031), and the base
`FROM` bump needs a Dockerfile-touching change that isn't currently warranted on its own.

**The fix.** Fold the base refresh into the **next legitimate dnd-worker change** (any
Dockerfile/`app/**` edit rebuilds it and the pin-bot carries the new digest), or raise a
deliberate base-bump PR if/when the drift becomes worth a standalone rebuild. Do **not** create
a no-op commit purely to trigger it.

**Pointers.** `app/dnd-worker/Dockerfile` (the `FROM`) · ADR-0031 (rebuild/pin cadence) ·
memory `image-pinbot-and-opus`, `daniel-working-style`.

---

## Mullvad IPv6 exit fix (#514) is applied but not empirically verified

- **Logged:** 2026-07-20
- **Severity:** verification-pending, not a deferred fix. The change is **merged and applied**
  (`netbird/routes.tf`, `network_id … -v6` suffix so `::/0` counts as an independent exit node
  per netbird 0.74.2 `SetExclusiveExitNode` / PR #6640). What's outstanding is confirming it
  actually stops the leak.

**Why it needs Daniel, not a session.** Route *selection* is client-side and keyed to the old
network id, so each exit consumer must toggle the exit node **off then on once** to pick up the
renamed route: on the **phone** and on **nixsurfer** (the two `acc_exit` peers). ⚠️ not on the
phone *while* relying on that tunnel. Then `netbird status -d` on each should show the IPv6
default route going through the exit, with no clearnet IPv6 leak.

**Pointers.** `netbird/routes.tf` (the `-v6` route) · #514 · memory `mullvad-exit-node`
(⭐⭐ mesh pushes NO DNS; IPv6 exit is the open verification).

---

## msa2 ci-runner module + token cleanup awaits the nixci soak (ADR-0057)

- **Logged:** 2026-07-28
- **Severity:** low — dead code + one stale secret; no runtime effect. The runner is
  drained (#635: unit stopped, GitHub registration deleted by hand — a between-jobs stop
  does NOT trigger the module's graceful post-job deregistration).

**Why deferred.** `hosts/msa2/ci-runner.nix` is kept importable so `manamesh.ciRunner.enable
= true` remains a one-line PR rollback while nixci soaks as the sole runner (ADR-0057 is
hours old). Deleting the module the same day the replacement went live would trade the
estate's cheapest recovery path for tidiness.

**The fix.** After ~a week of green nixci operation: one PR deletes the import, the module,
and the `github_runner_pat` entry in `secrets/hosts/msa2-github-runner.yaml`; Daniel deletes
the now-unused **`MSA2_RUNNER_LIST_TOKEN`** repo secret (browser — the `pick` router that
read it died with #634) and may revoke the msa2 runner PAT itself. Break-glass then rests
solely on flake-check's `workflow_dispatch` runner override — which is the design.

**Pointers.** ADR-0057 · ADR-0024 (superseded) · #634/#635 · memory `nixci-runner`.

---

## nixci has no host-health push to Gatus

- **Logged:** 2026-07-28
- **Severity:** medium — the estate's only CI runner is unmonitored. A dead nixci looks
  like "quiet PR checks" until someone notices queued-forever jobs; no page fires. (The
  runner unit self-heals via `Restart=always`, and a wedged box still self-updates — but
  nothing watches the box itself.)

**Why deferred.** Commissioned the same day (ADR-0057); the mesh plumbing is already done —
`host_nixci` + the `hosts` aggregate (#632) inherit the `hosts → rpi5:8080` Gatus-push
policy — only the endpoints are missing. Kept out of the commissioning PRs to keep the flip
reviewable.

**The fix.** Port msa2's `health-publisher.nix` pattern into the standalone
**TraceKotae/nixci** repo (failed-units + disk push; ⭐ hosts have NO mesh DNS — pin the Pi
by raw IP/`--resolve`, the `hosts_githubpi` publisher precedent) + add the `hosts_nixci`
endpoint group to the Pi's Gatus config (manamesh `control/rpi5`, needs the config
path-watcher reload caveat). Two small PRs, one per repo.

**Pointers.** `hosts/msa2/health-publisher.nix` · `control/rpi5` (#602 self-watch
precedent) · memory `observability-monitoring` + `nixci-runner`.

---

## nixcache builder staleness is unwatched (serving is probed, building is not)

- **Logged:** 2026-07-31
- **Severity:** low — degraded-not-broken by construction (ADR-0060 invariant 1): a target
  whose builds silently stop (revoked deploy key, upstream flake breakage past the 6 h
  backoff) just returns its consumers to local builds — nixsurfer's kernel weeks get slow
  again with no page saying why. Gatus's `nixcache` endpoint watches harmonia's
  `/nix-cache-info` only.

**Why deferred.** V1 ships the smallest thing that kills the pain (ADR-0060; consumer =
nixsurfer only). Staleness needs a freshness *contract* (how far may `state/<name>.rev`
lag the repo tip before it's wrong?) that is better written after a few weeks of real
cadence data. The failure is visible attended: `journalctl -u nixcache-build` verdicts +
a lingering `state/<name>.attempt` file.

**The fix (when wanted).** Either a per-target push after each tick (the
`backup-reporter` shape: `nixcache_<target>` external endpoint, red when tip−built age
exceeds the contract) or a tiny `/status.json` the builder writes into a harmonia-served
path with a Gatus `[BODY]` condition. Push fits the estate's existing pattern better.

**Pointers.** `hosts/msa2/nixcache.nix` · `docs/runbook-nixcache.md` ·
`hosts/msa2/backup-reporter.nix` (the push shape) · ADR-0060.

---

## `tofu validate` fails to download — GitHub release CDN 503s

- **Logged:** 2026-08-02 (recurring; latest run 30754792419 on #757)
- **Severity:** low per occurrence, annoying in aggregate — a **red gate on a green
  commit**, and it silently parks the deploy until a human re-runs it.

**What it looks like.** The `tofu validate` job dies inside `opentofu/setup-opentofu`,
before a single `.tf` file is read:

```
##[warning]Failed to fetch published SHA256SUMS for OpenTofu 1.12.5: … (503).
##[error]Failed to download OpenTofu from
  https://github.com/opentofu/opentofu/releases/download/v1.12.5/tofu_1.12.5_linux_amd64.zip:
  Unexpected HTTP response: 503
```

The action retries twice (~19 s, ~14 s) and gives up. Nothing in `netbird/` or `dns/` is
wrong — the sibling gates (`nix flake check`, `gatus config shape`, `sops metadata guard`)
pass on the same commit.

**Why it matters more than a red tick.** `fast-forward deploy` needs every gate green, so
a 503 here means `deploy` does **not** advance and the merged change never rolls. That is
the FF-gate working exactly as designed (it fails CLOSED — memory `deploy-mechanism`), but
it turns an upstream CDN hiccup into a stalled estate that looks merged. On 2026-08-02 the
netbird fleet retag (#757) sat unrolled for ~4 min until the re-run; the same GitHub wobble
had already made a `gh pr merge` call fail with a GraphQL 5xx two minutes earlier.

**Recovery (30 seconds).** `gh run rerun <run-id> --failed` — it re-runs `tofu validate`
and then the dependent `fast-forward deploy`. Confirm with
`git fetch && git rev-parse origin/deploy`; do not assume the re-run FF'd.

**Why deferred.** Recovery is cheap and the failure mode is safe. The fix touches how a
**gate** job obtains its binary — that is the safety boundary, and it deserves its own
change with its own verification rather than riding along with unrelated work.

**The fix (when wanted).** Stop fetching a binary over the network mid-gate. The nixci
runner already has nix and the repo's flake, so `pkgs.opentofu` from a pinned nixpkgs
removes both the download and the `tofu_version: latest` float (the version would then move
by lockfile, visibly, like everything else). A smaller intermediate step is `cache: true` on
the action, which only helps once a cache entry exists and still 503s on a cold runner.

**Pointers.** `.github/workflows/flake-check.yml` (the `tofu-check` job, and the comment
above it explaining the static-binary download) · `modules/ci-runner.nix` (what the nixci
runner puts on the job PATH — `unzip` is already there for this action) · ADR-0022 (the Pi
auto-applies tofu, which is *why* this gate exists) · ADR-0057 (nixci) · memory
`deploy-mechanism` (⭐ the FF-gate IS the safety boundary).

---

## The hub's on-demand lanes have no workload probe (whisper, kokoro)

- **Logged:** 2026-08-03
- **Severity:** low — an information gap on one card, not a fault. The work still runs, and
  the load it makes is still visible (containers card, cpu ring); only its *identity* is
  missing from the workload card.

**Why deferred.** Until 2026-08-03 those lanes surfaced on the workload card through a
generic rule: any container over ≥50% of a core became a running row. That rule was removed
(Daniel: *"we want to show workloads and pipelines exactly, 100% is a measurement and not
the workload that caused it"*), because a percentage names load and never the job that
produced it — and because ≥50% is the *exact* threshold the containers card already uses to
colour a row hot, so it was duplication by construction. Removing it was the cheap, correct
half; writing honest probes is a separate piece of work and was deferred on purpose.

**The fix (when wanted).** One probe per lane, reporting the *job*, not the machine:
`whisper: transcribing <session>` and `kokoro: <what>` with elapsed-vs-typical the way the
GitLab CI rows already do it (`build-whisper · 4m of ~11m`, `jobProgress()` in `app.js`).
The renderer needs nothing new — `jobRows()` already consumes `running: [{label, impact}]`,
and the Kestra and CI feeds both landed **collector-side only** for exactly this reason.
So the work is in `hosts/msa2/hoststats/` (or a sibling collector, as `ci-stats` is): find
the state each lane already writes — whisper's is session-folder-is-the-job (memory
`phase7-whisper-reconstruction`) — and relay it under a new key on `/api/host`.

**Pointers.** `app/hub/site/app.js` (`jobRows()`, and the comment above `TIMERS` recording
this removal) · `app/hub/README.md` §"the work column" · `hosts/msa2/ci-stats/ci_stats.py`
(the shape to copy — a collector that only asks while something is live) · memory
`wallpi-hub-dashboard`, `phase7-whisper-reconstruction`.

---

## The router/controller/switch triangle is outside the containment model

- **Logged:** 2026-08-03
- **Severity:** medium — no known compromise; a *recovery* and *detection* gap, not a live
  hole. The remote attack surface on the triangle is genuinely small (see below); what's
  missing is the ability to prove it's clean and to restore it if it isn't.

**The gap Daniel named.** The estate's containment primitive is physical: cut power to the
mesh devices and an attacker stops moving. That works because those hosts are declarative —
wipe, rebuild from git, clean. The **OC200 + ER7412-M2 + SG2008P + EAP650** are neither
declarative nor covered by the power cut: they keep running, and they are what a rebuilt-clean
machine implicitly trusts the moment it reconnects. The feared shape is a *reinfection
reservoir* — hostile DHCP options / DNS redirection / port mirroring / VLAN collapse aimed at
a **new** machine that was never compromised.

**What the 2026-08-03 review established (don't re-derive).**
- **The Open API token cannot reprogram the fabric at any role.** Its entire write surface is
  device reboot/locate, **firmware install**, per-port PoE, LED, SSID/radio enable-disable,
  WLAN optimize, and client block/unblock/reconnect. DHCP options, DNS, NAT/port-forwarding,
  firewall rules, VLANs, port mirroring and controller-user creation are **not in it** — they
  live in the controller's internal web-UI API behind an admin login session.
- ⭐⭐ **The controller admin password is physically sealed next to the router with physical
  intrusion detection** — deliberately *not* in Vaultwarden, not digitally reachable. That is a
  strong control and it is what actually locks the reprogramming verbs.
- ⭐⭐⭐ **Consequence: the Open API token is the ONLY remote door into the triangle.** Not one
  door among several — the door. This *raises* the value of the role downgrade rather than
  lowering it, and makes "what can Viewer still do" the whole remaining question.
- **Residual remote surface after the downgrade** = whatever Viewer can do, plus the gear's
  **pre-auth web stacks**, which *every container on msa2 can reach* (plain docker MASQUERADE;
  verified `192.168.0.2:443` + `:8043` reachable from inside `hub-nginx`). #789 closed most of
  this; the switch's undocumented second leg is still open — see fix 4, and the LAN entry below.
- **Firmware is below the recovery line.** A config restore does not clean it, and whether the
  Open API's firmware-install verb accepts an *uploaded* image or only "apply the vendor update
  the controller already has" is **UNANSWERED** — it is the one question about the token that
  still matters. Residual risk to accept knowingly on consumer gear.
- **The declarative fleet is a poor victim**, which is the good news: nix substituters are
  ed25519 signature-verified (a MITM cannot inject store paths), inter-host traffic is
  mesh-encrypted, msa2 resolves via 1.1.1.1 directly rather than the router's resolver, and
  wallpi already treats the LAN as hostile with the mesh as its only door. A hostile triangle
  can **deny** and **observe metadata**; infecting a NixOS box is hard. The real victims are
  the things that *do* trust the LAN — phones, winmain, IoT.

**Why deferred.** No incident, and the highest-value piece is a **UI action behind the physical
seal**, not a repo change — so it can't ride a normal PR anyway. The pieces are also
independently shippable, so there's no reason to block on doing all of it at once.

**The fix**, in value order:
1. ⭐ **Give the triangle a known-good — via the controller's OWN Auto Backup, not the API.**
   Global View → Settings → Maintenance → Auto Backup, targeting a **file server** (or USB).
   Configured once from behind the seal, it needs **zero standing digital credential on the
   estate** — which is the whole point, because scripting the backup would require the sealed
   admin password on msa2 and would convert the best control into the weakest. Point it at a
   dedicated, narrowly-scoped share on the nas so kopia's existing GFS retention versions it.
   ⚠ The controller writes those files, so a compromised controller can rewrite/delete the
   live one — **the survivability comes from kopia's pre-incident snapshots, not the share.**
   The SMB credential lands *in the controller*, so scope it to that one share only.
2. **Write the playbook's missing step two.** Power-cut is step one; there is currently no
   step two. Restore *and verify the triangle from known-good* **before** any endpoint
   reconnects — otherwise the clean rebuild rejoins a hostile fabric, which is the exact
   failure this entry is about. Order matters more than any single control here.
3. **Detection: a Viewer-role config fingerprint** in the omada-stats snapshot (device set,
   firmware versions, client/VLAN counts — whatever Viewer can actually see), diffed against a
   committed baseline so a change is *visible* rather than merely *possible*. ⭐⭐⭐ This must
   **NOT** become a Gatus endpoint — §1 of the update train's gate reads `results`, so a new
   tile would hand the triangle a full veto over every estate update (the retired wallpi tile
   lesson).
4. **`DOCKER-USER` drop for containers → the gear** — ⚠️ **PARTIALLY DONE (#789), and the part
   that is missing is a gear address.** #789 shipped an *enumerated* rule: three management
   addresses (`.0.2` OC200, `.0.3` switch, `.0.4` AP) plus one u32 rule matching every
   `192.168.X.1` router leg. It works, it is live, and it is **incomplete** — the SG2008P holds a
   second management leg at `192.168.28.2` that the controller's device inventory never reports,
   so it was never in the list. With #789 active, `wget http://192.168.28.2/` from inside
   `hub-nginx` still returns `200 OK / Server: Web Switch`.
   **This is currently open.** The replacement (default-deny the LAN, carve out only what
   measurement says would break) is written and tested in **draft PR #792**, parked on purpose
   pending the wider look — see the entry **"The LAN is an unenforced boundary"** below, which
   is where the surveys, the option space and the bigger questions live.

**Pointers.** `hosts/msa2/omada-stats.nix` · `docs/runbook-omada-stats.md` §Security ·
`app/hub/compose.yaml` (the RO file-contract mounts) · memory `wallpi-hub-dashboard`
(the full 2026-08-03 review), `observability-monitoring`, `update-machinery-adr-0065-0066`
(the Gatus-veto rule), `kopia-backup-status`.

---

## The LAN is an unenforced boundary

- **Logged:** 2026-08-03
- **Severity:** medium, and *structural* rather than acute. Nothing is known-compromised. What
  the surveys below established is that the estate's LAN posture is largely **accidental** —
  it holds because of router config nobody wrote in this repo, not because of anything the repo
  enforces — and that one concrete gap (the switch's second management leg) is open today.
- **Parked deliberately.** Draft PR **#792** contains a working, tested fix for the narrow
  version of this. It is not merged because the narrow fix answers the small question while the
  interesting questions are the big ones below. Daniel's call, 2026-08-03: step back first.

### Why this is bigger than one firewall rule

Every pod on msa2 sits on a docker bridge in `172.16/12` (ADR-0063) behind an ordinary
MASQUERADE, so it **inherits msa2's entire LAN reach for free** — no container escape required.
Meanwhile the estate's *stated* access model is NetBird policy: pods get named peers and named
ports, and `netbird/policies.tf` reads like the boundary. For any peer that is also LAN-local,
it isn't. A container can take the LAN path and no ACL is consulted at all.

Concretely today: the hub pod is authorized for exactly `scar_hub → githubpi:8080` over the
mesh — and can reach githubpi's **ssh** over the LAN, because nothing stops it.

⭐ **So the real question is not "which addresses should we block". It is: do we want NetBird
policy to be the actual boundary, or an advisory one?** Everything below is downstream of that.

### ⭐⭐ The uncomfortable finding: our LAN safety is mostly the router's, and the router's config is invisible to us

A container can reach only **3 of the 508 addresses** swept across the two VLANs it can touch
(below). That is a good number — but *we did not build it*. It is produced by the OC200's
inter-VLAN ACLs, which are:

- **not declarative** — configured through the controller UI, behind the physical seal;
- **not backed up** — that is fix 1 of the triangle entry, still open;
- **not reviewable** — no PR ever showed them, no test asserts them, and they can change without
  a commit;
- **the thing a compromised controller edits first**, which closes the loop with the triangle
  entry: the gear we cannot rebuild from git is also the gear enforcing our segmentation.

A NixOS estate that is declarative end-to-end is relying, for its main lateral-movement control,
on a vendor appliance's UI state. That is worth a decision either way — accept it explicitly, or
put a floor under it locally (which is what #792 does) so the repo enforces its own minimum.

### The surveys (2026-08-03) — measured, so nobody re-derives them

**1. What a container can actually reach.** `ping` + `nc -z -w2` from inside `hub-nginx`,
sweeping `1-254` on both container-reachable VLANs (508 addresses), with #789 active:

```
192.168.0.5    githubpi     REACHABLE   (ping + tcp/22 open)
192.168.28.2   switch leg   REACHABLE   (tcp/80 + tcp/443 open)  <- the open gap
192.168.28.3   msa2 itself  REACHABLE
                            ...and nothing else answers.
```

`nas .25.3`, `kopia .27.3`, `wallpi .35.5`, `nixci .35.9`, the wifi VLANs — **already
unreachable** from containers, via the router ACLs described above, not via anything we wrote.
⚠️ Use `nc`/`wget`, not `/dev/tcp`: busybox lacks it and the test then reports everything
cleanly "blocked" — a check that fails closed looks like good news.

**2. The switch has an address the controller never mentions.** The controller's device
inventory lists the SG2008P only as `192.168.0.3`. It also answers on `192.168.28.2`, on msa2's
own subnet. Same device, confirmed three ways — ARP returns the switch's MAC
(`00-00-5E-00-53-07`, vs the controller's `00-00-5E-00-53-15`), the web root is byte-identical
to `.0.3`'s (sha256 `86a6d5c6…`, 2504 bytes, `Server: Web Switch`), and the controller at `.0.2`
fingerprints completely differently (`Server: nginx`, 301).
⭐⭐⭐ **The transferable lesson: a boundary derived from an inventory is only as complete as the
inventory, and network gear does not have to tell you all of its addresses.** #789 implemented
its list faithfully; the list was the bug. Worth asking where else the estate enumerates when it
could default-deny.

**3. Which mesh peers actually use the LAN.** `netbird status -d` from inside four sidecars
(hub, nextcloud, gitlab, jellyfin):

```
githubpi     P2P       172.16.x:51820 -> 192.168.0.5:51820    471µs   <- the only LAN-direct peer
msa2         P2P       172.16.x:51820 -> 172.16.x.1:51820     959µs   (docker bridge gw, not LAN)
meglaptop    P2P       92.216.x:41119 -> 188.101.x:51820              (across the WAN)
wallpi, nixmain, kestra, obsidianai, gitlab-runner, phones, iPad  -->  already Relayed
```

**4. ⭐⭐ Same-host pod-to-pod mesh traffic leaves the house.** `kestra` and `obsidianai` are pods
*on msa2*, and from `gitlab-sidecar` they show **Relayed** — i.e. two containers on the same
physical box talk to each other via a relay in Frankfurt. Expected given docker's inter-network
isolation (each pod's host candidate is a `172.16.x` the other cannot route to), and arguably
correct isolation-wise, but it means same-box traffic depends on the WAN and on a third party's
infrastructure. Nobody chose this; it fell out of ADR-0003 + ADR-0063. **Not measured for
volume** — if it is significant, it is both a performance and a dependency question.

**5. The real client map**, read off the controller rather than assumed (an earlier draft
guessed and was wrong):

```
192.168.0.x   management — OC200 .0.2, switch .0.3 AND .28.2, AP .0.4, githubpi .0.5
192.168.13.x  .13.2 unidentified wired device (00-00-5E-00-53-16)   <- worth identifying
192.168.22.x  nixmain .22.3      192.168.25.x  nas .25.3
192.168.27.x  kopia .27.3        192.168.28.x  msa2 .28.3
192.168.30.x  wifi — iPad .30.9, .30.3
192.168.35.x  wifi — wallpi .35.5, nixci .35.9, RobinsPC .35.10, phones
```

Invariant that holds across all thirteen clients: **hosts live at `.2`+, `.1` is always the
router** — which is what lets one u32 rule cover every router leg, present and future.

### The narrow decision, when we come back to it

If the answer is just "close the gap", the shape is default-deny the LAN with a precise
exception, and the only live question is **how much of githubpi to keep reachable**:

| | keeps P2P | residual container→LAN surface | cost |
|---|---|---|---|
| **A. all UDP to githubpi** | robustly | arbitrary UDP to one host | a permanent asterisk to re-verify |
| **B. UDP dport 51820 only** | in the observed config | UDP/51820 to one host | if ICE ever picks another port it silently relays |
| **C. no exception at all** | no | none — mesh becomes the only path | third-party relay + WAN dependency for a link inside the house |

Daniel, 2026-08-03: **speed to githubpi is not a concern** (it serves Gatus + mesh policy), which
removes B's downside — a silent demotion to relay stops being a failure. That points at B, with
C defensible if a zero-exception invariant is worth more than the resilience property.

⭐ **The axis that is NOT speed, and the reason C isn't obviously best:** a relayed link between
two machines in the same house **depends on the WAN**. Today hub→Gatus is P2P over the LAN and an
established session keeps passing traffic through a WAN outage; relayed, it dies in Frankfurt —
the wall goes blind about the estate exactly when you'd want to look at it, and
`wan-blips-break-mesh-backups` says WAN drops here are a pattern, not a hypothetical. (Caveat:
this protects *established* sessions; a sidecar restarting mid-outage cannot re-establish either
way.)

### The bigger questions to actually decide

1. **Should NetBird policy be the real boundary?** If yes, the LAN default-deny is not a
   nice-to-have — it is what makes `policies.tf` mean what it appears to mean.
2. **How much do we accept depending on the router's invisible ACLs?** Options: accept and
   document; put a local floor under it (#792); or pull segmentation into something declarative.
3. **Is "same-house traffic via Frankfurt" acceptable?** It is today's behaviour for most peers
   and for same-host pod pairs. Worth a deliberate answer rather than a default.
4. **Where else does the estate enumerate where it could default-deny?** The `.28.2` lesson is
   not about switches.
5. **What is `192.168.13.2`?** An unidentified wired device on its own VLAN. Probably benign,
   currently unknown — and "unknown device on the LAN" is a poor thing to leave in that state
   while writing a LAN trust model.

**Pointers.** `hosts/msa2/container-egress.nix` (live, enumerated form) · draft PR **#792**
(default-deny + the shape test, parked) · `netbird/policies.tf` · ADR-0003 (sidecar netns),
ADR-0063 (docker pools) · the triangle entry above · memory `wallpi-hub-dashboard`,
`observability-monitoring`, `wan-blips-break-mesh-backups`, `docker-pool-lan-collision`.

**Not the answer: a "door pod".** Considered and rejected 2026-08-03 — one pod acting as the
internet gateway for all others. Apps share their sidecar's netns (ADR-0003), so a door can only
sit in front of *sidecars*, where it becomes a mesh-wide SPOF and degrades NAT traversal for
every peer. It also solves a problem the surveys say we don't have: containers already cannot
reach the LAN beyond those three addresses.

---

## Added functionality (lower tier — wishlist, not deferrals)

Capability the estate doesn't have yet; nothing here is broken, blocked, or urgent. Parked
from the 2026-07-22 ADR sweep (the quick-win rounds built the rest of that list). One at a
time, standard flow, when wanted.

- **nixcache fleet rollout** (ADR-0060) — proving on TWO lanes since 2026-07-31:
  nixsurfer (manual-consent) + nixci (unattended self-update). After a few weeks' soak,
  onboard the rest serially per `docs/runbook-nixcache.md`: nas + kopia ("weak CPU"
  hosts; kopia's RTC-wake power window shrinks; consumers-only via raw IP — no host mesh
  DNS), then meglaptop. nixmain stays out as a target by decision (2026-07-31: `zcli
  rebuild` builds local working-tree states — pre-built main-tips would always miss);
  consumer block in zaneyos optional, marginal.
- **wallpi estate integration tail** (ADR-0062) — mostly CLOSED 2026-08-01: kiosk live
  (greetd→labwc→Chromium on hub.manamesh.org), Renovate lane wired (#720 + wallpi
  renovate.json). The originally-sketched `netbird-wallpi` mesh probe / `deploy_wallpi`
  push / gatus-push.yaml re-key were SUPERSEDED by Daniel's no-alert constraint (the wall
  may sleep for long stretches — absence must never page or go red). The `hosts_wallpi`
  tile that constraint produced is now RETIRED too (2026-08-02): a no-heartbeat tile
  freezes at its last state, and the update train's §1 gate reads `results` not `alerts`,
  so an alert-free tile still vetoed every estate update — unliftably, once the panel was
  powered off for the night. **wallpi now has NO estate health surface by decision**; the
  wall reports itself by being visible. Remaining:
  (1) `control/rpi3-reaper/reaper-mission.sh` TARGETS entry (dependency order: before
  githubpi) — SD-card-baked, lands at the next armed run's patch window;
  (2) optional `wallpi.manamesh.org` A-record in `netbird/dns.tf` — nothing serves HTTP
  on the box; add only if ssh-by-name ever matters.
- **mailmesh weather source** (ADR-0046) — a fourth producer for the morning TTS briefing
  (email / calendar-agenda / updates-briefing exist; todoist + news are the other planned
  siblings). The add-a-source contract is in the mailmesh docs; a keyless API (e.g.
  Open-Meteo) fits the no-third-party-credential posture.
- **Vaultwarden SMTP** (ADR-0035) — the vault sends no email today (no invites, no
  verification, no master-password-hint mail). Wire SMTP via a dedicated Mailgun credential
  (the per-purpose pattern, like `alerts@mg`).
- **Nextcloud PDF/office previews** (ADR-0036) — the custom ffmpeg image covers video/image
  previews; PDF and office documents still render no server-side previews. Needs preview
  providers (and possibly imagemagick/libreoffice weight) in the custom image.
- **obsidianai voice replies** (ADR-0030/0043) — the bot answers voice messages with text;
  synthesize the reply back through the tts portal (the `srv_acc_tts` policy comment
  already anticipates "later: obsidianai voice replies").
- **Element Web at call.manamesh.org** (ADR-0029) — browsers currently have no first-party
  Matrix client on the estate (app-only). A static Element Web pod (the sites/nginx
  pattern) pointed at the homeserver.
- **Off-site Kopia target** (ADR-0011) — the backup 3-2-1 gap: everything lives on-estate.
  Needs a target decision first (cloud bucket vs a remote trusted box) consistent with the
  hard-P2P / no-third-party posture; the biggest item on this list.
