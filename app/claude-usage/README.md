# Runbook — claude-usage (the Claude subscription-usage meter)

A standalone mesh service (`app/claude-usage/`) that holds ONE `user:profile`
Claude OAuth login and serves the estate's **real account-wide** 5h/7d
subscription usage over the mesh — `GET http://<mesh-ip>:8080/usage`.
Consumers gate on it; today: obsidianai's worker usage-gate (queues jobs at
≥80% 5h / ≥95% 7d — `THRESHOLD_5H`/`THRESHOLD_7D` in
`app/obsidianai/src/worker/usage_gate.py`, set below the top of the window to
leave headroom for Daniel's own interactive work), obsidianai's model picker
(Fable rooms and floating jobs run `claude-fable-5` while `seven_day_fable`
is ≤95%, forced to opus above — ADR-0050/0051), and the `!usage` Matrix
command. The dnd transcription pipeline is a planned second consumer.

Why it exists: the estate's long-lived `claude setup-token` is **inference-only**
(no `user:profile` scope), so it cannot read `/api/oauth/usage`. This service
holds the one login that can — in one place, for the whole estate (the ADR-0030
usage-gate follow-up). **It does no reasoning**: the `claude` CLI is present only
to refresh that login. The pods that *run* Claude are `app/claude` (the API the
CI jobs call) and `app/obsidianai`.

Mesh IP: **`100.94.234.125`** (stable: the peer identity persists in the container's
state dir; it only changes on a re-enrollment — see "Mesh IP changed" below).

## The shape — a lane-1 container (since 2026-08-26)

The estate's **third lane-1 service (ADR-0080)** and the first running
estate-written code: an nspawn NixOS container (`container.nix` here, imported
by msa2's configuration), not a docker pod. Inside one netns: the meter (a
systemd unit running uvicorn from a nixpkgs Python env — `app.nix` is the one
definition of that env, shared with the forge gate's `claude-usage-tests`
check), the NetBird client (the same mesh peer the pod carried — identity
migrated, not re-enrolled), and resolved. No nginx, no TLS, no DNS: consumers
hit the mesh IP on `:8080`, WireGuard is the encryption,
`srv_acc_claude_usage -> scar_claude_usage:8080` is the access boundary.

Two names, on purpose: the **container** is `claudeusage` (NixOS caps
`privateNetwork` container names at 11 characters — the veth is `ve-<name>`),
the **peer** is `claude-usage` (the inner hostname, which is what the NetBird
client reports). `container@claudeusage`, `machinectl shell claudeusage`,
`journalctl -M claudeusage`; but `netbird status` says `claude-usage`.

The `claude` CLI is `pkgs.claude-code` from the flake's unstable overlay
(ADR-0019, amended for it) — the version moves with every press instead of a
hand-typed npm pin, and the meter's User-Agent is derived from the package. It
is unfree; `hosts/msa2/configuration.nix` allows exactly that name.

Ops, container form:

```bash
ssh root@msa2 'systemctl status container@claudeusage'          # the outer unit
ssh root@msa2 'systemctl -M claudeusage status claude-usage'     # the meter
ssh root@msa2 'systemctl -M claudeusage status netbird-claude-usage'
ssh root@msa2 'journalctl -M claudeusage -u claude-usage -n 50'
ssh root@msa2 'machinectl shell claudeusage /run/current-system/sw/bin/netbird status'
```

Inner failed units red `hosts_msa2` via the health publisher's machine sweep.
The veth's way out is **not** in this folder — `hosts/msa2/container-nat.nix`
holds one egress unit for every lane-1 container, and this service contributes
one `members` entry (`172.31.253.0/24`).

## The credential — and why it (eventually) needs re-auth

- Lives at **`/var/lib/claude-usage/usage-claude/.credentials.json`** on msa2
  (the container's `/data` bind, i.e. `CLAUDE_CONFIG_DIR`, uid 1000 on both
  sides). It is **NOT a sops secret** — refresh tokens rotate and must be
  written back, which sops can't do — and it is **Kopia-exempt** (re-seedable,
  so there's nothing to restore).
- Between logins it stays fresh on its own: the access token lasts ~8 h, and the
  official `claude` CLI auto-refreshes + rotates + writes it back whenever the
  service's fetch gets a 401 (verified in prod).
- **The login itself has a deadline about a month out, and refreshing does not
  move it.** The credential carries it as `claudeAiOauth.refreshTokenExpiresAt`
  (epoch ms; the check below prints it). Measured: the meter stayed green through
  September on its ~8-hourly refreshes, then the first refresh after the stamp
  (2026-09-25, 53 min past it) exited 1 and the CLI blanked every token field;
  the login seeded 2026-09-27 was stamped 29 d 22 h out. So the re-seed is a
  monthly chore, and the stamp says when it is due.
- It can also die early, if the refresh token is revoked — e.g. by reusing this
  same login interactively elsewhere, which rotates it out from under the meter.

## How you'll know (the alert)

- **Gatus** probes `/healthz` every 2 min (`control/watchpi/gatus/config.yaml`).
  Healthy = `200`; a dead credential = **`503`** → the standard **email
  (`alerts@`) + ntfy (`manamesh-alerts`)** alert for endpoint
  **`claude-usage-credential`** (renamed from `claude-usage` 2026-07-19 — the
  bare name read as "the Claude pod died", which it never means; the alert now
  also carries a `description` saying so).
- `!usage` in a channel replies *"Usage unavailable — the claude-usage
  credential needs re-auth …"*.
- **This is not an outage.** obsidianai's gate **fails open** (jobs keep
  running, just ungated) when the meter is unavailable. So re-seed at your
  convenience — there's no fire.
- **Confirm it is the credential, not the service.** `/livez` stays `200`
  while `/healthz` returns `503` — that split IS the diagnosis: the process is
  fine, the login is dead.
  ```bash
  ssh root@msa2 'curl -sS -w " %{http_code}\n" http://172.31.253.2:8080/livez; curl -sS -w " %{http_code}\n" http://172.31.253.2:8080/healthz'
  ```
  (`172.31.253.2` is the container's veth address, reachable from the host;
  from an ACL'd mesh peer use the mesh IP.)
  `/healthz` says the login is dead, not why: the fetch whose refresh fails
  answers **`reauth_required`**, and every read after the CLI blanked the file
  answers **`no_credential`**. The journal says why, in the CLI's own words:
  `ssh root@msa2 'TZ=UTC journalctl -M claudeusage -u claude-usage | grep "claude refresh" | tail -3'`.
  A dead login reads `claude refresh exited 1: Failed to authenticate: OAuth
  session expired and could not be refreshed` whether its deadline passed or its
  refresh token was revoked (both measured 2026-11-25), so the deadline below
  tells the two apart: past it, the monthly chore; before it, something revoked
  the login. Either way no refresh can succeed again; only a re-seed fixes it.
  To read the refresh token's length and the deadline without printing any
  secret (msa2 has no `python3`, so this borrows the meter's own):
  ```bash
  ssh root@msa2 'PY=$(systemctl -M claudeusage show claude-usage -p ExecStart --value | grep -o "/nix/store/[^ ]*-env" | head -1)/bin/python3
  "$PY" -c "import json, datetime as d; o = json.load(open(\"/var/lib/claude-usage/usage-claude/.credentials.json\"))[\"claudeAiOauth\"]
  print(\"refresh token chars:\", len(o.get(\"refreshToken\") or \"\"), \"| deadline:\", d.datetime.fromtimestamp((o.get(\"refreshTokenExpiresAt\") or 0) / 1000, d.timezone.utc))"'
  ```
  `0` chars = blanked → re-seed. A healthy refresh token is 108 chars.

## The fix — re-seed the login (the routine you'll do)

On a terminal where you can open a URL in a browser:

```bash
ssh root@msa2
machinectl shell claude@claudeusage      # a shell as the meter's user, INSIDE the container
CLAUDE_CONFIG_DIR=/data/usage-claude claude auth login --claudeai
exit
```

Follow the printed URL → approve → paste the code back (overwrites the dead
credential). The meter re-reads the file on its next `/usage` call — a dead
verdict is never served from cache — so one call recovers it, no restart
(measured 2026-09-27: `/healthz` went 503 → 200 on a single call). Until
something calls `/usage` (obsidianai, or the ~3 h baseline refresh),
`/healthz` stays `503`:

```bash
curl -fsS http://172.31.253.2:8080/usage | head -c 200; echo   # re-reads the login
curl -fsS http://172.31.253.2:8080/healthz; echo              # -> {"status":"ok",...}
```

`/usage` returning percentages + `/healthz` `200` with `"status":"ok"` =
recovered; Gatus clears the alert on its next probe (and obsidianai resumes
gating on real numbers). Read the new deadline with the check above — it is
when the next re-seed is due.

> Keep this login dedicated to the meter. Don't reuse this exact session
> interactively on another machine, or its rotating refresh token can be
> invalidated before its deadline.

## Less-common recovery

- **NetBird identity lost** (the container's state dir
  `/var/lib/nixos-containers/claudeusage/var/lib/netbird-claude-usage/` is
  gone — it is not backed up, exactly as the pod's `nb-state` volume was not).
  The one-off setup key is spent, so this is a fresh enrollment: on the applier (forgebee),
  `sudo manamesh-tofu taint netbird_setup_key.claude_usage && sudo manamesh-tofu apply`,
  then give the container the new key ONCE — the NixOS netbird module reads it from
  its `login.setupKeyFile`, a file the container decrypts itself by lane 1's recipe
  (`new-service-onboarding.md` §4: an age identity and a file of its own, as exit's and
  claude's containers have; the key never lands in the repo in plaintext). Never a
  host-rendered sops file bound in: nothing restarts a lane-1 container on a new value,
  and `modules/service-pod.nix` refuses the bind at the gate — and expect a **new mesh IP**.
- **Mesh IP changed** (only on a re-enrollment): update the pinned IP in **two**
  places — `claudeUsageUrl` in `app/obsidianai/container.nix` and the probe URL
  in `control/watchpi/gatus/config.yaml` — then redeploy both. Read the new IP with
  `ssh root@msa2 'machinectl shell claudeusage /run/current-system/sw/bin/netbird status | grep "NetBird IP"'`.
- **Quick health check any time:**
  `ssh root@msa2 'curl -fsS http://172.31.253.2:8080/usage'`.

## Notes

- The service serves **raw** usage (5h/7d utilization + `extra_usage` + the raw
  `limits`); each consumer applies its own thresholds.
- **`five_hour` is `null` on a plan without that limit, and that is normal.** Daniel's "ultra"
  plan dropped the limit in late October 2026, his "pro" plan has it, and he moves between the
  two, so the window comes and goes with the plan (`limits[]` then carries no `session` either;
  measured 2026-11-01). An idle window on a plan that has it reads `0.0`, not `null`. A consumer
  takes `null` as "no limit to gate on", never as a fault and never as 0
  ([[obsidianai-usage-empty-window]]).
- **`seven_day_fable`** (ADR-0050) is the scoped Fable weekly window. The
  upstream API shape changed with the 2026-07 Fable plan addition (verified
  live 2026-07-21): the flat per-model keys (`seven_day_opus`/`seven_day_sonnet`)
  went null, and per-model windows now live in `limits[]` as
  `kind: "weekly_scoped"` entries whose `scope.model.display_name` names the
  model (`id` is null). `normalize()` lifts the Fable one into
  `seven_day_fable` (a flat upstream key would take precedence if it ever
  appears); the account-wide `five_hour`/`seven_day` keys match `limits[]`'s
  `session`/`weekly_all`. If Fable ever vanishes from `limits[]`, `seven_day_fable` goes
  null and obsidianai's picker degrades to opus (safe) — re-verify the raw
  shape from the container before touching thresholds — as the meter's user, from
  the unit's own working directory and Python env:
  ```bash
  ssh root@msa2
  machinectl shell claude@claudeusage
  cd "$(systemctl show claude-usage -p WorkingDirectory --value)"
  PY="$(systemctl show claude-usage -p ExecStart --value | grep -o '/nix/store/[^ ]*-env' | head -1)/bin/python3"
  CLAUDE_CONFIG_DIR=/data/usage-claude "$PY" -c 'from app.usage import fetch_raw; import json
  s, d = fetch_raw(); print(s); print(json.dumps(d, indent=2))'
  ```
- `/usage` is cached ~5 min and force-refreshed at most every ~3 h; on a
  transient (non-auth) error it serves the last-good value with `stale:true`.
- `/livez` (always 200 while the process is up) is the liveness signal;
  `/healthz` (credential-aware) is the Gatus signal — a dead credential must not
  mark the service failed, only the meter.
- **`/healthz` returns JSON** (status codes unchanged — 200 healthy, 503 dead):

  ```json
  {"status": "reauth_required",
   "since": "2026-07-18T16:00:02Z",          // first observed dead BY THIS PROCESS (resets on restart)
   "for_s": 66322,
   "credential": {"refresh_token": "blank",  // present | blank | unreadable
                  "written_at": "2026-07-18T15:59:58Z"},   // file mtime — SURVIVES a restart
   "detail": "…one operator-facing sentence…"}
  ```

  Read `credential.written_at` as the durable forensic anchor for *when* the
  login died; `since` only dates back to the current process start. A
  `refresh_token` of `blank` means it cannot self-heal — only a re-seed fixes
  it. `detail` always states that Claude itself is unaffected, because the old
  bare `503` was misread as "the Claude pod is down".
- Versions: Python and its deps are nixpkgs' at the flake pin, the CLI is
  unstable's — both move with the press (`update-guide.md`). There is no
  Dockerfile, no CI lane and no registry image any more; the tests run in
  `nix flake check` (`claude-usage-tests`).

<!-- graph:begin -->
## Estate graph

- Consumed by: [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
