# Runbook — obsidianai (agentic Matrix→Claude-Code vault assistant)

**Record:** ADR-0030 · **Plan:** `docs/plan-phase8-obsidianai.md` · **Code:** `app/obsidianai/` · **Live since:** 2026-06-13 (#135–#163).

obsidianai is the bee1-era personal assistant, re-platformed onto the estate. You
chat (text + **voice**) into Matrix; it drives **Claude Code as an agent** over
your Obsidian vaults (read/write notes with `[[wikilinks]]`, web research, plan
mode, Todoist), commits, and publishes a Quartz site to `vault.manamesh.org`.

## The loop

1. Message in an **orchestrator room** (`#obsidianai-<profile id>` — daily, dnd, infra, research_de)
   → `create_room` job → Claude extracts `{title, context}` → the bot
   **creates a private ephemeral room** under that profile's Space and
   invites you (you **auto-join** — `auto_accept_invites`).
2. Message in an **ephemeral room** → `ask_claude` job → the worker `git pull`s
   the vault, builds context (FTS5 search + the entity index for dnd), runs the
   **Claude Code CLI** (the clone's `vault/` as cwd — `content_subdir`, README
   §The vault inside the repo — full tools, plan mode, fable-first/max — see
   "Model policy" below, `--resume` per room), then **commits & pushes**
   (a push that loses the race for `main` is put on top of it and pushed again;
   `ai/conflict-*` on a real conflict or GitLab's own refusal; a push that cannot
   reach GitLab keeps the commit and the next request or worker start pushes it —
   README §A push that does not land), reindexes, and replies with footers
   (`📝/✏️ [[note]]`, `🔗 url`).
3. Voice → whisper (mesh, by-IP) → app-side anti-hallucination + Haiku
   display-cleanup → same flow.
4. Ephemeral rooms older than 30 days (`ROOM_STALE_DAYS`) are deleted and purged
   by msa2 (`hosts/msa2/matrix-room-delete.nix`); `!end` ends one immediately. A
   workspace ends only once its room is gone (README, «A workspace ends when its
   room is gone») — §A room that stands, under Ops.

## Model policy (ADR-0050/0051, 2026-07-22)

- **Chat rooms choose their model** (`!model` family — `!model fable`,
  `!model opus`, short forms `!model-fable`/`!model-opus`/`!fable`/`!opus`,
  bare `!model` shows state):
  - In an **orchestrator room**: flips that profile's sticky **spawn
    default** (persisted, `worker_state` key `spawn_model:<vault>`, default
    fable). Each new workspace is **stamped at creation**
    (`conversations.model`) — later flips never touch existing rooms.
  - In an **ephemeral workspace**: switches **that room only**, in place;
    `!new` keeps it. Legacy rooms (NULL) count as Fable.
- **The 95% Fable guard is absolute** (`FABLE_7D_THRESHOLD`,
  `UsageGate.pick_model`): above 95% of the meter's `seven_day_fable`,
  Fable rooms are FORCED to opus (one Matrix notification each way);
  below it, room choice governs. Fable-usage **unknown** (meter down at
  boot, or a meter predating `seven_day_fable`) → opus, log-only; Gatus
  owns the meter-down alert.
- **Every reply in a Fable room footers the Fable week**: `⚡ Fable week:
  N%` (plus `— running on Opus until the window resets` when forced).
  Opus rooms get no footer.
- An explicit `model:` in `config/vault-profiles.yaml` is a **PIN** — the
  recording-pipeline profiles (avernus/pirates/dm_analysis/meetings) AND
  the briefing lane (Daniel 2026-07-22) stay `opus`; no headless profile
  floats.
- The **pause gates are separate and unchanged**: ≥80% 5h / ≥95% 7d
  account-wide (fail-open, `!unpause` overrides for 6h); the 5h gate binds
  only on a plan with that limit, and a plan without it reports no window
  (`app/claude-usage/README.md`), so the wall's verdict then reads `u5h: null`,
  not a number. The gate itself failing also lets jobs through. The Fable guard
  only switches models, it never pauses. The gates pause the **claude lane
  only** — the transcription lane (`transcribe`+`create_room`: whisper +
  the haiku/opus one-shots, ADR-0055) keeps draining, so voice messages
  still echo and workspaces still open while paused.
- Per-job verification: the worker logs
  `Running claude (vault=… model=… [room|pin|floating] effort=…)`.

## Answers read aloud (ADR-0087, 2026-09-15)

`!tts on` in a workspace reads each answer aloud as a voice message after its text; in a main
room it sets the default for new workspaces (README §Answers read aloud has the shape).

- **Is the lane running?** The worker's start line names it:
  `ssh root@msa2 'journalctl -M obsidianai -u obsidianai-worker -b | grep "speech lane"'` →
  `… | speech lane: speak_reply)`.
- **One answer's trail:** the worker logs `Claude Code offered (one-shot opus): no tools; no
  memory; model …` when the listening version is back (the model turn of ADR-0087's amendment),
  `Reading job <id> aloud: N chars (listening version, the answer has M), language=…, voice=…`
  when it submits, and `tts job <portal id> done (N bytes, target=ephemeral)` when the audio is
  back. The job row keeps the receipt — `read` (`listening version` or `as written`),
  `language`, `voice`, `chars`, `bytes`, and `spoken`, the text that was rendered — or the error.
  msa2 has no `sqlite3`, so read the queue with the app's own interpreter, read-only:
  ```
  ssh root@msa2 'PY=$(systemctl -M obsidianai show obsidianai-api -p ExecStart --value | grep -o "/nix/store/[^ ;]*/bin/python" | head -1)
  "$PY" - <<"EOF"
  import sqlite3
  db = sqlite3.connect("file:/var/lib/obsidianai/assistant.db?mode=ro", uri=True)
  q = ("select created_at, status, json_extract(result, ?), json_extract(result, ?), "
       "json_extract(result, ?), error from jobs where type = ? order by created_at desc limit 5")
  for row in db.execute(q, ("$.read", "$.chars", "$.listening_error", "speak_reply")):
      print(*row, sep=" | ")
  EOF'
  ```
  Nothing checks that a listening version kept every fact, so the way to hold one against its
  answer is to read both from the same row, in the same script: `select json_extract(payload,
  ?), json_extract(result, ?) from jobs where id = ?` with `("$.text", "$.spoken", "<job id>")`.
  The portal's side of the same render — `engine`, `fault`, `error` — is its job row, asked from
  inside the container (the one peer here in `srv_acc_tts`; the IP is `ttsUrl` in `container.nix`):
  `ssh root@msa2 "systemd-run -M obsidianai --collect --wait -P /run/current-system/sw/bin/curl -s http://100.94.23.126:8000/jobs/<portal id>"`.
- **A `🔈 Read as written` line under a voice message:** the model turn that rewrites the answer
  for listening failed, and the answer was read with its markup stripped by rule instead. The
  line carries the reason; the journal has it in full (`No listening version for job <id>
  (<reason>)`) and the job row as `listening_error`. Under one answer it needs nothing. Under every
  answer, the CLI or its login is failing, and the rooms' own answers fail on the same CLI.
- **A `🔇 Couldn't read that answer aloud` line** is a failed `speak_reply` job, its reason cut to
  one line. An `engine` fault on the portal also reds `services_tts-lane` (card refusals, a dead
  engine). A poll or audio fetch that loses its connection is tried five more times over 30 s
  first (`POLL_RETRY` in `src/worker/tts_client.py`); one that still fails is only in the room and
  the job row, its reason naming `Max retries exceeded`. A try that worked the second time is only
  in the worker's journal:
  `ssh root@msa2 'TZ=UTC journalctl -M obsidianai -u obsidianai-worker | grep "Retrying ("'`.
- **A voice message arrives long after its text:** the render waited for the card behind
  whisper — expected while a recording transcribes. The reverse holds too: a voice message's
  🎤 echo can wait behind a long render. The wall's GPU lanes show who holds the card.

## Layout

| Thing | Where |
|---|---|
| Container | `app/obsidianai/container.nix` — an nspawn NixOS container (ADR-0080, since 2026-08-30): `obsidianai-api` (FastAPI on two sockets: the backend on loopback `:8101`, the worker's, and the probe on `:8100`, `/api/health` alone, Gatus's; the bot acts for `MATRIX_OWNER_ID` alone) + `obsidianai-worker` (the three serial lanes, ADR-0055/0087) tied by `units-tie.nix`, the NetBird client inside, resolved; inbound = the `:8100` probe grant only (`srv_acc_monitor_obsidianai_tcp`), on `wt0` only. msa2. |
| Host wiring | `hosts/msa2/configuration.nix` imports the container; `hosts/msa2/services.nix` keeps the `/var/lib/obsidianai` tmpfiles line (uid 1000, bound as `/data`). The seed units (age identity, netbird identity, `~/.claude`) live in `container.nix`. |
| Vault profiles | `app/obsidianai/config/vault-profiles.yaml` (MOUNTED, not baked) — `daily`→obsidianbuddy (+ manamesh/manamesh ro at `_infra/`, ADR-0034), `dnd`→avernus-dm-vault + descent-into-avernus ro at `_player/`, `infra`→**manamesh-vault** (writable notes; + manamesh/manamesh ro at `_config/`, ADR-0034), `research_de`→**research-de** (writable notes; the laws as PDFs + `.txt` copies in `vault/laws/`). The chat profiles carry `content_subdir: vault` — the agent's cwd, where the mounts hang (`<clone>/vault/_infra` …) and what the links are relative to; schema-required on every rendered profile. |
| Matrix account | `hosts/msa2/matrix-users.nix` — `@obsidianai`, no admin right (since 2026-12-03, ADR-0030), password unmanaged (uses a minted token). |
| Mesh | `scar_obsidianai` (identity) + `srv_acc_matrix` (→matrix:443) + `srv_acc_whisper` (→whisper:8000), seeded by the pod-era one-off setup key — the identity was CARRIED into the container (never re-enrolled), so those memberships survive; **`srv_acc_gitlab`** (→gitlab:443), `srv_acc_claude_usage`, `srv_acc_tts`, `srv_acc_ntfy` are **`.peers` entries** in `netbird/groups.tf` holding the peer by NAME. |
| State | `/var/lib/obsidianai` (msa2 NVMe, uid 1000 both sides of the bind, `/data` inside): SQLite job queue, FTS5 index, audio/attachments, the vault clones under `vaults/<id>/`. Backup-exempt (vaults live in git). `~/.claude` (resume sessions) and the netbird identity in the container tree `/var/lib/nixos-containers/obsidianai/`. |

## Secrets (`app/obsidianai/secrets-container.yaml`, sops INSIDE the container; rendered as `/run/secrets/rendered/obsidianai-app.env` in the container, never on msa2)

Edit with `docs/runbook-sops.md`'s procedure (the file's recipients are the container key +
the admin set — NOT msa2; verify after every write). A re-encrypt restarts both units by
itself (`restartUnits`). `sops set app/obsidianai/secrets-container.yaml '["<key>"]' '"<v>"'`.

| Key | Use | Rotate |
|---|---|---|
| `obsidianai_matrix_access_token` | the bot's Matrix login (static token) | re-mint via the **synapse admin "login as user"** API as `svc-admin` (see below), `sops set`. |
| `obsidianai_gitlab_token` | git clone/pull/push the vaults | **dedicated `obsidianai-bot` group-9 token** (read+write_repository, Maintainer). Rotate CREATE-FIRST (2026-08-30): `glab api --hostname gitlab.manamesh.org -X POST groups/9/access_tokens -f name=obsidianai-bot -f 'scopes[]=read_repository' -f 'scopes[]=write_repository' -f access_level=40 -f expires_at=<date>` → into the envelope (the container key may re-encrypt it: `SOPS_AGE_KEY_FILE=<its key> sops decrypt --output-type json`, edit, `sops encrypt --input-type json … --filename-override`) → land → prove a pull → `-X DELETE groups/9/access_tokens/<old id>`. ⚠ Not `…/<id>/rotate`: it revokes at once and its successor expires in ONE WEEK unless `expires_at` is passed. |
| `obsidianai_infra_read_token` | clone/pull the `manamesh/manamesh` config mirror for the read-only `_config`/`_infra` mounts (the infra + daily vaults, ADR-0034) | **project** access token on `manamesh/manamesh`, `read_repository` + Reporter (access_level 20) — the read sibling of `gitlab_mirror_token`. Re-mint per §Infra vault + read-only config mount, `sops set`. Expires ~2027-06. |
| `claude_code_oauth_token` | the agent credential — **SHARED** with app/claude, which holds its OWN copy in `app/claude/secrets-container.yaml`, and with the agent box's gateway, which holds a third in `app/obsidianai-gateway/secrets.yaml` (ADR-0095 §4) | renew once (~2027-06), re-encrypt ALL THREE files; the gateway's pod restarts on its file's change and copies the new line in (`app/obsidianai-gateway/README.md`). |
| `mailmesh_google_client_id`, `mailmesh_google_client_secret` | the Google OAuth client for the email digest (base64) | **also in `app/mailmesh/secrets.yaml` for kestra** — rotate in both files. |
| `mailmesh_digest_refresh_token` | gmail.readonly for the `email_digest` handler (base64) | `app/mailmesh/README.md` §2 mints it; lives ONLY here since 2026-08-30. |

No setup key: the mesh identity lives in the container tree. If it is ever lost, the
fallback is a fresh enrolment (taint `netbird_setup_key.obsidianai` in `netbird/setup-keys.tf`,
apply, hand the container the new key once via `services.netbird.clients`), after which the
NEW peer must be re-pinned by hand where the old one is held by value — `control/watchpi/gatus/config.yaml`
— and tofu's six `data.netbird_peer.obsidianai` memberships re-applied.

**Mint/re-mint the matrix access token** (the mint itself runs on msa2 with no YubiKey; writing it into the container envelope needs one):
```
ssh root@msa2 'docker exec -i -e SVC_PASS="$(cat /run/secrets/matrix_svc_admin_password)" matrix-synapse python3 -' <<'PY'
import json,os,urllib.request
B="http://127.0.0.1:8008"; mx="@obsidianai:matrix.manamesh.org"
def r(m,p,t=None,b=None):
    q=urllib.request.Request(B+p,method=m)
    if t: q.add_header("Authorization","Bearer "+t)
    d=json.dumps(b).encode() if b is not None else None
    if d: q.add_header("Content-Type","application/json")
    return json.loads(urllib.request.urlopen(q,d,timeout=30).read() or b"{}")
tok=r("POST","/_matrix/client/v3/login",b={"type":"m.login.password","identifier":{"type":"m.id.user","user":"svc-admin"},"password":os.environ["SVC_PASS"]})["access_token"]
print(r("POST","/_synapse/admin/v1/users/"+mx+"/login",tok,{})["access_token"])
PY
```
Capture stdout → `nix develop -c sops set app/obsidianai/secrets-container.yaml '["obsidianai_matrix_access_token"]' '"<token>"'` (the container envelope; the YubiKey opens it). (Each re-mint leaves an orphan device; prune with the admin `delete_devices` API when they pile up.)

## Infra vault + read-only config mount (ADR-0034)

`infra` is a WRITABLE notes vault (`campaigns/manamesh-vault`, the default campaigns write token — like daily/dnd) where you brainstorm and capture architecture notes in `#obsidianai-infra`; they commit, push, and publish to `vault.manamesh.org/infra`. The live manamesh config is mounted READ-ONLY at `_config/` (a `read_only_mounts` entry — the SAME secret-free view as the daily `_infra` mount): authenticated with `obsidianai_infra_read_token` (a dedicated least-privilege READ token, NOT the write token), sparse-excluding secret files (`secrets/`, `*secrets.yaml`, `.sops.yaml`); each run's box gets a copy of the mirror cut by those rules, read-only (ADR-0095 §2), so it is never committed/pushed/published. The config is never written from the bot — proposed changes are captured as notes for you to apply via GitOps.

**Mint / re-mint the read token** — a project access token on `manamesh/manamesh`, the read-only sibling of `gitlab_mirror_token` (same pattern as `app/gitlab/README.md` §Monorepo mirror, but `read_repository` + Reporter). Run from a mesh peer:
```
# short-lived admin PAT (rails on msa2) → create the read-only project token (API) → revoke the PAT
PAT=$(ssh root@msa2 'docker exec -i gitlab gitlab-rails runner -' <<'RB'
u=User.find_by(username:"root")
puts u.personal_access_tokens.create!(scopes:["api"],name:"infra-ro-mint",expires_at:1.day.from_now).token
RB
)
TOKEN=$(curl -s --header "PRIVATE-TOKEN: $PAT" \
  --data "name=obsidianai-infra-ro&scopes[]=read_repository&access_level=20&expires_at=2027-06-01" \
  "https://gitlab.manamesh.org/api/v4/projects/manamesh%2Fmanamesh/access_tokens" | jq -r .token)
nix develop -c sops set app/obsidianai/secrets-container.yaml '["obsidianai_infra_read_token"]' "\"$TOKEN\""
ssh root@msa2 'docker exec -i gitlab gitlab-rails runner -' <<'RB'
User.find_by(username:"root").personal_access_tokens.find_by(name:"infra-ro-mint")&.revoke!
RB
```

**Verify after deploy** (the profile flip wipes + re-clones `/data/vaults/infra/work`; `/data` is the host's `/var/lib/obsidianai`, so every file probe runs host-side):
- `ssh root@msa2 'journalctl -M obsidianai -u obsidianai-api -u obsidianai-worker -b'` | `grep -E 'infra|read-only mount|rooms=\[None'` — the manamesh-vault clone + the `_config` mount set up, `#obsidianai-infra` provisioned, no `None` room IDs.
- `ssh root@msa2 'D=/var/lib/obsidianai; ls -d $D/vaults/infra/work/vault && ! test -e $D/vaults/infra/work/vault/_config && ! find $D/vaults/infra/ro/manamesh-config -path "*/.git" -prune -o \( -name "*secrets.yaml" -o -name .sops.yaml \) -print | grep .'` — the notes `vault/` present and **nothing linked at `vault/_config`** (since the cutover, 2026-10-25, each run's box gets a copy of the mirror there, read-only — ADR-0095 §2), and **no secret files** in the mirror the copy is cut from.
- In `#obsidianai-infra`: ask "how is the backup system structured?" → cited from `_config/docs/runbook-backups.md` + `_config/hosts/kopia/`; ask it to jot a note → it lands under the repo's `vault/` (the agent's cwd) and publishes to `vault.manamesh.org/infra`.

### Read-only config mount in the daily vault

`daily` also reads the **same** secret-free config view read-only at `_infra/` (a `read_only_mounts` entry on the daily profile), so the daily assistant can **proactively cross-reference** how the estate is configured while working on notes. It reuses `obsidianai_infra_read_token` (no new secret), `ensure_vault` clones/refreshes the mirror with the same sparse-exclusion + scrub, and each run's box gets a copy of the mirror at `vault/_infra`, read-only, cut by those rules (ADR-0095 §2) — never committed, pushed, or Quartz-published (daily stays a normal writable + published vault for the user's own notes; the backend FTS indexer clones `index_path` separately so it isn't indexed either).

**Verify after deploy** (host-side, over `/var/lib/obsidianai` — the container's `/data`):
- `ssh root@msa2 'D=/var/lib/obsidianai; ! test -e $D/vaults/daily/work/vault/_infra && ! find $D/vaults/daily/ro/manamesh-config -path "*/.git" -prune -o \( -name "*secrets.yaml" -o -name .sops.yaml \) -print | grep . && ! test -e $D/vaults/daily/ro/manamesh-config/secrets'` — nothing linked into the clone, **no secret files** in the mirror.
- In `#obsidianai-daily`, ask something that touches infra (e.g. "how is my backup system set up?") → it cross-references `_infra/…` and cites it; it never edits `_infra/`.

## Research DE vault — the laws (since 2026-09-24)

`research_de` is a writable notes vault (`campaigns/research-de`, the default campaigns write token) for research notes; it publishes to `vault.manamesh.org/research-de`. Its laws live in `vault/laws/`: each one's official PDF, a `pdftotext -layout` copy beside it (`hgb.pdf` + `hgb.txt`), and a row in `laws/index.md` with its source and its `Stand:` line. The prompt (`research_de.md`) has the agent download a law with curl from `www.gesetze-im-internet.de` through its box's way out (squid; no list to authorize — ADR-0095 §4), make the copy, and search the copies; a long PDF is read by page range, which needs the box's `poppler-utils` (README §PDFs).

**Verify after deploy** (host-side, over `/var/lib/obsidianai`):
- `ssh root@msa2 'journalctl -M obsidianai -u obsidianai-api -u obsidianai-worker -b | grep -E "research|rooms=\[None"'` — the clone, `Bootstrapped profile research_de`, `Vault index refreshed for profile research_de`, no `None` room IDs.
- `ssh root@msa2 'systemctl -M obsidianai show obsidianai-worker -p Environment --value | tr " " "\n" | grep ^PATH= | tr ":" "\n" | grep poppler'` — poppler on the worker's PATH.
- In `#obsidianai-research_de`, ask for a law and a provision in it (e.g. the HGB and `§ 238 HGB`) → `laws/hgb.pdf` + `laws/hgb.txt` + its `laws/index.md` row land in the repo, the answer quotes the provision with its PDF page, and `vault.manamesh.org/research-de/laws/hgb.txt` serves the text.

## Versions (no image, no cadence)

Since 2026-08-30 nothing is pinned by hand: the Python env is nixpkgs' at the flake pin and
the `claude` CLI is unstable's `claude-code` (ADR-0019) — both move with `nix flake update`
on every press (`update-guide.md`). A code change under `src/` merges and lands like any
host change (the forge gate runs the hermetic suite against the env the box runs —
`obsidianai-tests`). Drift check inside: `machinectl shell claude@obsidianai` →
`claude --version`.

## Ops

- **Logs:** `ssh root@msa2 'journalctl -M obsidianai -u obsidianai-api -u obsidianai-worker -b'`
  (`-b` — a reused unit name would otherwise show an older boot's tidy tail). Healthy startup:
  `Indexed N notes for vault daily/dnd`, `Bootstrapped profile …`, `Initial sync complete, now
  listening`, and the worker's `Worker started, polling …`. A request the api answered well leaves
  no line there, only one that failed — a status of 400 or more (README, «Build & ops»).
- **Off-host monitor (since 2026-07-22):** Gatus on the Pi probes `http://100.94.253.88:8100/api/health` every 2m (`services/obsidianai`; grant `srv_acc_monitor_obsidianai_tcp`) and asserts `status == ok` **and `worker_online == true`** — a dead/wedged agentic worker (jobs queueing silently) pages within ~10 min, not on the next unanswered Matrix message. Since 2026-11-01 that includes a lane that is alive but cannot take jobs: its looks at the queue have all failed for two minutes, the journal says `Lane(s) … cannot take jobs` with each failure's traceback above it, and the row clears by itself on the lane's next answer.
- **Restart (re-index, recover stale clones):** `ssh root@msa2 systemctl restart container@obsidianai.service`
  (the whole container — the pod-era `down && up`), or inside it `systemctl -M obsidianai restart obsidianai-api`
  (the tie restarts the worker with it). A one-off command inside is `systemd-run -M obsidianai --collect -p User=claude <absolute path> …`
  — never a bare `systemctl -M … start` of an ad-hoc unit ([[health-publisher-transient-units]]).
- **A room that stands (since 2026-12-02, [[obsidianai-room-delete-refused]]).** msa2 closes an ended
  workspace's room — every member leaves at once — and wipes it a day later (`hosts/msa2/matrix-room-delete.nix`;
  two steps since 2026-12-04, [[obsidianai-ended-room-in-client]]). A room it could not close keeps its workspace
  open, the room or the main room says why, and msa2's row reds `N-failed-units` for the handler instance. Read
  `ssh root@msa2 'TZ=UTC journalctl -u "matrix-room-delete@*" --since -1d'` (one line per room: `closed`,
  `gone`, `refused` or `failed: <why>`); once understood, `systemctl reset-failed 'matrix-room-delete@*'`.
  The cleanup asks again the next day, and `!end` can be sent again.
- **The day-later wipe.** `matrix-room-wipe.timer` runs daily at 10:15 UTC: every room Synapse lists as
  `@obsidianai`'s with no member joined is purged once its last event — the close's leaves — is a day old.
  `ssh root@msa2 'TZ=UTC journalctl -u matrix-room-wipe -b'` — a line per room (`wiped`, `waiting`, `gone`,
  `refused`, `failed: <why>`) and a count. A failed room or an unread room list fails the unit (msa2's row);
  once understood, `systemctl reset-failed matrix-room-wipe.service`, and the next day's run takes the room
  again — or `systemctl start matrix-room-wipe.service` now, which still wipes only rooms closed a day ago.
  A room `refused` there is a Space or a main room nobody is in: the bot holds its own, so look before
  anything goes. A device of Daniel's that still lists a closed room did not fetch within the day: clearing
  the app's cache drops it (Element Desktop: Settings → Help & About → Clear cache and reload).
- **Rooms left behind by hand** — the rooms the bot made, in its Spaces, with no alias and no conversation
  naming them: what every ended workspace left before 2026-12-02. Count them read-only (Synapse's tables
  beside the worker's `assistant.db`), have Daniel confirm the number, then hand them to the same socket as
  root, at most 50 a request — the handler refuses anything else; each is closed at once and the wipe takes
  it a day later:
  ```
  ssh root@msa2 'PY=$(systemctl cat matrix-room-delete@.service | grep -o "/nix/store/[^ ]*/bin/python3" | head -1)
  "$PY" -I -c "import json,socket,sys; s=socket.socket(socket.AF_UNIX); s.connect(\"/run/matrix-room-delete-socket/room-delete.sock\")
  s.sendall((json.dumps({\"rooms\": sys.argv[1:]})+\"\n\").encode()); print(s.makefile().readline())" <room id> …'
  ```
- **Enqueue poke ([[recording-pipeline-pokes]]):** `ssh root@msa2 cat /var/lib/obsidianai/recording-scan/poke.json`
  — `connected: true` with a fresh `updated` is the fast path alive; `last_poke` is the last
  message heard. Fire one by hand: `curl -d poke https://ntfy.manamesh.org/obsidianai-scan`
  from a mesh peer → the worker's journal shows `Recording scanner: poked — scanning
  now` within a second. A GitLab test delivery does the same end to end: `glab api
  --hostname gitlab.manamesh.org -X POST projects/campaigns%2Fmeeting-minutes/hooks/<id>/test/push_events`.
  Down/stale/missed all surface as `recordings: …` notes on the hub's degraded list.
- **Stranded commits (2026-09-04):** a push that could not reach GitLab leaves its commit on
  local `main` and the reply says so; the next request or the worker's next start pushes it
  (`push_pending`, worker journal `holds N unpushed commit(s); pushing`). Read the clone's
  own record host-side (clones are uid 1000 — override the ownership check for a read):
  `ssh root@msa2 'cd /var/lib/obsidianai/vaults/daily/work && git -c safe.directory="*" rev-list --count refs/remotes/origin/main..HEAD; git -c safe.directory="*" branch --show-current'`
  — `0` and `main` is the healthy shape; a non-zero count with GitLab up means the worker has
  not run since (restart it, or send a message); any branch but `main` is the pre-fix
  parking state, which the next pull puts back on `main` by itself.
- **A push that lost a race (2026-10-03):** the worker's journal has one line per rebase —
  `Push to main lost a race (attempt N); the work is on top of the new main, pushing again`
  — and the reply an `ℹ️ Pushed to main, on top of …` line. A branch instead says why in the
  line before it: `… the work does not apply to the new main (<the notes>)`, `… lost the race
  4 times in a row`, `… refused by GitLab itself: <its words>`, `… the rebase failed: <git>`
  or `… is not clean`. Count the lost races since a date:
  `ssh root@msa2 'TZ=UTC journalctl -M obsidianai -u obsidianai-worker --since <date> | grep -c "lost a race (attempt"'`.
  The branches left for a human are on the forge:
  `glab api --hostname gitlab.manamesh.org "projects/campaigns%2F<repo>/repository/branches?search=ai/"`.
- **A branch kept in a worker's clone alone** — the briefing's `… never reached GitLab; the
  worker's clone keeps it, on ai/conflict-…`: its push failed, and no code pushes it again or drops
  it, so it stays in the list until a hand deletes it. The clone is the profile's
  `worker_vault_path` (`/data/vaults/<folder>/work`, `/var/lib/obsidianai/vaults/<folder>/work` on
  the host — research_de's folder is `research-de`). Read what it holds from the host:
  `ssh root@msa2 'git -c safe.directory="*" -C /var/lib/obsidianai/vaults/<folder>/work log -p main..<branch>'`.
  Its work is kept by bringing it into a note by hand — the clone holds no credential to push it,
  the worker hands its token in per call. Delete it as the worker's user, so no file in the
  clone's `.git` turns root's:
  `ssh root@msa2 'systemd-run -M obsidianai --uid=claude --collect --wait --quiet -P --setenv=PATH=/run/current-system/sw/bin --setenv=HOME=/tmp /run/current-system/sw/bin/git -C /data/vaults/<folder>/work branch -D <branch>'`
  (run 2026-12-01 for research-de's test branch of 2026-10-03, [[obsidianai-merge-list-readback]]).
- **Is a clone clean? Ask inside the container.** `git status` run on the host dies in a clone
  where git has to re-read an LFS file — msa2's root has no `git-lfs`, and the clone's filter is
  required — and a `| wc -l` behind it then says `0` (met 2026-10-03, right after a rebased
  push). As the worker's user, without touching the index:
  `ssh root@msa2 'systemd-run -M obsidianai --uid=claude --collect --wait --quiet -P --setenv=PATH=/run/current-system/sw/bin --setenv=GIT_OPTIONAL_LOCKS=0 --setenv=HOME=/tmp /run/current-system/sw/bin/git -C /data/vaults/<vault>/work status --porcelain'`.
  The `rev-list` and `branch` reads above run no filter and are fine from the host.
- **A sync that failed:** the reply's `⚠️ The vault could not be synced before this run (…)`
  line carries git's last line, and the journal the whole error under `Failed to pull vault
  for profile <id>`. `the files kept in Git LFS could not be fetched` means the notes are
  current and a file kept in LFS is still its pointer — the forge lacks the object, or the
  fetch could not reach it.
- **VERIFY AFTER EVERY DEPLOY** (the deploy-loop lesson — rollback covers *activation* failures, not post-start breakage): check the two units' journal for room creation, the worker polling `/api/jobs/pending` (→ `204`, never `404`), git pushes landing as `ObsidianAI`-authored commits, and `grep -ciE 'error|traceback|glpat-|syt_'` → 0. `systemctl -M obsidianai --failed` must be empty (msa2's health publisher reads it the same way).
- **Reach checks from inside the container** (absolute paths, `--collect`): `ssh root@msa2 "systemd-run -M obsidianai --collect --wait -P /run/current-system/sw/bin/curl -sk -o /dev/null -w '%{http_code}' https://gitlab.manamesh.org/"` (expect `302`); whisper `http://<whisper-ip>:8000/health` (`200`); matrix `https://matrix.manamesh.org/` (`404` is fine — a response). `netbird status -d` the same way shows the peers (same-host peers show as Relayed since ADR-0068 #2 — expected).

## DR

The vaults live in GitLab; `/var/lib/obsidianai` is reconstructible (re-clone + reindex on next start). A full rebuild needs: the container's age identity (`secrets/hosts/msa2-obsidianai-ctr.yaml`, staged by `obsidianai-age-seed`), the netbird identity (or a fresh enrolment — §Secrets above), and the eight secrets in `secrets-container.yaml`. `@obsidianai` + its rooms self-heal on boot (the bootstrap resolves the stable aliases; rooms reused).

## Field lessons (2026-06-13 bring-up)

- **Tokens leak through git URLs.** Two incidents: (1) `git lfs push` echoed a token-in-URL remote on the obsidianbuddy seed; (2) a **timed-out ro-mount clone** left origin authed → the next pull **double-injected** the token → malformed URL + leak (single-pass scrub missed the 2nd cred). Fixes: use a credential helper / call-time injection, reset origin to clean, **clean up partial clones**, and `sanitize_git_error` scrubs the **literal token + any `glpat-` pattern**. Both leaked tokens were **rotated**.
- **The `_player/` ro-mount skips LFS.** descent-into-avernus is 28 MB git + **466 MB LFS** (maps the text agent never reads). Smudging it on clone blew past the 60s default; the ro-mount now sets `GIT_LFS_SKIP_SMUDGE=1` and skips `git lfs pull` (writable vaults keep LFS). `CLONE_TIMEOUT=900` as a backstop.
- **Verify after deploy caught 3 bugs hermetic tests can't:** synapse rejects a `power_level_content_override` without the creator (rooms didn't create); `BEE1_API_URL` needed the `/api` router prefix (worker 404s); the FTS5 indexer cloned without the token (401). All now tested + fixed.
- **The bot uses a static access token, not password login** (matrix-nio, no device churn). The matrix-users.nix entry sets only the admin flag; the token is minted out-of-band (above).

## Field lessons (2026-06-20)

- **"Healthy" pod, silently deaf in the orchestrator rooms (text AND voice).** A broad restart brought the app up *before* its NetBird sidecar had finished peering. Orchestrator-room provisioning was a **one-shot best-effort call in `main.lifespan` that ran before any mesh connectivity** — the gitlab clone failed `after 1 ms`, and matrix `room_resolve`/`sync` returned unvalidatable responses (`'room_id' is a required property`, `SyncError`). So `ensure_orchestrator_rooms` left **every `profile.matrix_room_id == None`** for the container's whole life. The sync loop then retried and succeeded (`now listening`), the FastAPI healthcheck passed, and the pod read **`Up (healthy)`** — but `_profile_for()` matched nothing, so `_on_room_message*` hit the silent `return` on every orchestrator-room event (the audio handler never even reached `client.download`). Two voice messages into `#obsidianai-daily` went unanswered with zero error logs. **Fix:** provisioning moved into `sync_forever` **after the first successful sync** (proven reachability) and **retried until every profile resolves** (`MatrixBot._provision_orchestrator_rooms`); a not-yet-peered sidecar — or a matrix restart mid-backup-window — can no longer strand the bot. **Tell:** the api unit's journal, `grep -E 'rooms=\[None|room=None'` — `None` room IDs mean the bot is deaf in the orchestrator rooms no matter what "healthy" says. The startup race also staled the FTS index (same failed clone); since 2026-07-22 that sibling is fixed the same way — the clone+reindex waits on the bot's first successful sync (`main.index_vaults_after_first_sync`, bounded retries for gitlab itself still starting), so a pod (re)start no longer logs the two `clone_or_pull` tracebacks and the index refreshes every boot. Tell for the fix working: `Vault index refreshed for profile <id>` once per chat profile after `now listening`.

## Field lessons (2026-09-04)

- **A push that cannot reach the forge is not a race, and a recovery path's own failure
  must land the clone somewhere sane.** A message arrived as gitlab went down for a press;
  `commit_and_push` read the connection failure as "someone pushed first", branched the
  work off, the branch push failed the same way, and the job died with HEAD on
  `ai/conflict-*`. The next request pulled nothing (already up to date from its own
  point of view), found the note on disk, committed nothing and reported success — the
  note never reached the forge and the site never rendered it. Fixed by telling the two
  failures apart (`_is_rejected`), by keeping the commit on `main` when GitLab is
  unreachable and pushing it later (`push_pending` at worker start, `origin/main..HEAD`
  at every job), and by a pull that puts a parked clone back on `main`. The real-repo
  tests for all of it run in the forge gate now — it had been skipping every git-backed
  test for want of a `git` binary in the sandbox.
- **The agent stood at the clone root while every prompt named vault-root folders**, so
  obsidianbuddy grew a second tree beside `vault/` (root `hobbies/`, `attachments/`,
  `_plans/`; three months, invisible to the publish job, visible in Obsidian as two of
  everything) and every reply link carried a spurious `vault/` segment. One field
  (`content_subdir`) now places the cwd, the staging dir, the mounts, the index and the
  links; a rendered profile without it fails to load.

## Field lessons (2026-10-03)

- **A path that has only ever handled its own work is unproven for anyone else's.** The worker
  had committed every LFS file of the chat vaults itself, so its clones never had to fetch one
  — and could not have: the download git-lfs starts inside a checkout has no credential here.
  Nothing was red, because nothing had asked. It was found by asking what a rebase would check
  out when someone else had pushed a PDF, and fired in a rig before it was fixed. The rule now
  sits where every git call passes (`_run_git`), not at the call sites that had already wedged
  once.
- **git exits 0 on a sparse-checkout that left files behind.** A file it believes modified
  stays on disk with a warning on stderr, and a caller that reads only the exit code is told
  the isolation was set. `set_sparse` refreshes the index first, which settles every file that
  only *looked* modified (an LFS file written behind git's back); a file that really is
  modified is still left, silently ([[obsidianai-isolation-left-files]]).
- **A rebase computed outside the clone cannot leave the clone half-rebased.** Both September
  wedges were multi-step moves of a clone that died between steps. The push-time rebase
  touches the clone once, after everything that can fail has succeeded.
