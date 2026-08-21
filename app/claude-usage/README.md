# Runbook — claude-usage (the Claude subscription-usage meter)

A standalone mesh service (`app/claude-usage/`, pod on msa2) that holds ONE
`user:profile` Claude OAuth login and serves the estate's **real account-wide**
5h/7d subscription usage over the mesh — `GET http://<mesh-ip>:8080/usage`.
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
usage-gate follow-up).

Mesh IP: **`100.94.234.125`** (stable via the sidecar's `nb-state`; only changes
on a re-enrollment — see "Mesh IP changed" below).

## The credential — and why it (eventually) needs re-auth

- Lives at **`/var/lib/claude-usage/usage-claude/.credentials.json`** on msa2
  (the pod's `/data`, i.e. `CLAUDE_CONFIG_DIR`, uid 1000). It is **NOT a sops
  secret** — refresh tokens rotate and must be written back, which sops can't
  do — and it is **Kopia-exempt** (re-seedable, so there's nothing to restore).
- It stays fresh on its own: the access token lasts ~8 h, and the official
  `claude` CLI auto-refreshes + rotates + writes it back whenever the service's
  fetch gets a 401 (verified in prod). So there is **no routine maintenance** —
  it runs for as long as the long-lived **refresh** token stays valid
  (weeks–months).
- It eventually dies when the **refresh token** expires or is revoked — most
  likely if the *same* Claude account login is used interactively elsewhere and
  rotates the token out from under this one (the rotating-refresh-token
  conflict). Then the CLI can no longer refresh and usage reads fail.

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
- **Confirm it is the credential, not the pod.** `/livez` stays `200` (the
  Docker healthcheck) while `/healthz` returns `503` — that split IS the
  diagnosis: the process is fine, the login is dead.
  ```bash
  ssh root@msa2 'docker exec claude-usage-api sh -c "curl -sS -w \" %{http_code}\n\" localhost:8080/livez; curl -sS -w \" %{http_code}\n\" localhost:8080/healthz"'
  ```
  The observed **2026-07-18** failure signature was a **blanked refresh
  token** — the CLI rewrote `.credentials.json` with `refreshToken: ""` (not
  merely an expired *access* token), so no refresh could ever succeed again.
  Check it without printing any secret:
  ```bash
  ssh root@msa2 'docker exec claude-usage-api python3 -c "
  import json; o=json.load(open(\"/data/usage-claude/.credentials.json\"))[\"claudeAiOauth\"]
  print(\"refreshToken chars:\", len(o.get(\"refreshToken\") or \"\"))"'
  ```
  `0` = blanked → re-seed. A healthy credential is ~108 chars.

## The fix — re-seed the login (the routine you'll do)

On a terminal where you can open a URL in a browser:

```bash
ssh root@msa2
# The pod has NO setup-token env, and CLAUDE_CONFIG_DIR=/data/usage-claude is
# baked into the image, so the new login lands in the right place automatically.
docker exec -it claude-usage-api claude auth login --claudeai
```

Follow the printed URL → approve → paste the code back (overwrites the dead
credential). Then force the service to pick it up immediately — otherwise it
recovers only on the next `/usage` call or the ~3 h baseline refresh, and
`/healthz` stays `503` until a refresh actually runs:

```bash
docker restart claude-usage-api
docker exec claude-usage-api curl -fsS http://localhost:8080/healthz; echo      # -> {"status":"ok",...}
docker exec claude-usage-api curl -fsS http://localhost:8080/usage | head -c 200; echo
```

`/healthz` `200` with `"status":"ok"` + `/usage` returning percentages =
recovered; Gatus clears the alert on its next probe (and obsidianai resumes
gating on real numbers).

> Keep this login dedicated to the pod. Don't reuse this exact session
> interactively on another machine, or its rotating refresh token can be
> invalidated (which is the most likely cause of an expiry in the first place).

## Less-common recovery

- **Pod re-created / NetBird identity wiped** (the one-off setup key is spent —
  rare, since identity persists in the `nb-state` volume across restarts). On
  the Pi: re-mint and redeploy —
  `sudo manamesh-tofu taint netbird_setup_key.claude_usage && sudo manamesh-tofu apply`,
  then `sops app/claude-usage/secrets.yaml` with the new
  `setup_key_claude_usage` output, then deploy. (sops to a yubikey recipient
  needs `age-plugin-yubikey` on `$PATH`.)
- **Mesh IP changed** (only on a re-enrollment): update the pinned IP in **two**
  places — `CLAUDE_USAGE_URL` in `app/obsidianai/compose.yaml` and the probe URL
  in `control/watchpi/gatus/config.yaml` — then redeploy both. Read the new IP with
  `ssh root@msa2 'docker exec claude-usage-sidecar netbird status | grep "NetBird IP"'`.
- **Quick health check any time:**
  `ssh root@msa2 'docker exec claude-usage-api curl -fsS localhost:8080/usage'`.

## Notes

- The service serves **raw** usage (5h/7d utilization + `extra_usage` + the raw
  `limits`); each consumer applies its own thresholds.
- **`seven_day_fable`** (ADR-0050) is the scoped Fable weekly window. The
  upstream API shape changed with the 2026-07 Fable plan addition (verified
  live 2026-07-21): the flat per-model keys (`seven_day_opus`/`seven_day_sonnet`)
  went null, and per-model windows now live in `limits[]` as
  `kind: "weekly_scoped"` entries whose `scope.model.display_name` names the
  model (`id` is null). `normalize()` lifts the Fable one into
  `seven_day_fable` (a flat upstream key would take precedence if it ever
  appears); the account-wide `five_hour`/`seven_day` keys still exist upstream
  and match `limits[]`'s `session`/`weekly_all`, so the old gate fields are
  unaffected. If Fable ever vanishes from `limits[]`, `seven_day_fable` goes
  null and obsidianai's picker degrades to opus (safe) — re-verify the raw
  shape from the pod (the `fetch_raw` snippet below) before touching thresholds.
  ```bash
  ssh root@msa2 'docker exec claude-usage-api python -c "
  from app.usage import fetch_raw; import json
  s, d = fetch_raw(); print(s); print(json.dumps(d, indent=2))"'
  ```
- `/usage` is cached ~5 min and force-refreshed at most every ~3 h; on a
  transient (non-auth) error it serves the last-good value with `stale:true`.
- `/livez` (always 200 while the process is up) is the Docker healthcheck;
  `/healthz` (credential-aware) is the Gatus signal — a dead credential must not
  mark the container unhealthy, only the meter.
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
- Image, CI, and the digest pin follow the standard pipeline (`app/claude-usage/
  .gitlab-ci.yml` + the pin-bot); the pinned `claude` CLI version must stay in
  lockstep with `app/claude` (the OAuth refresh rides on it).

<!-- graph:begin -->
## Estate graph

- Consumed by: [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
