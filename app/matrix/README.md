---
consumes: [livekit]
---

# matrix — the friends-only homeserver (Phase 8, ADR-0029)

Synapse + lk-jwt-service + the mautrix-whatsapp bridge (ADR-0048) behind one
nginx: chat for the friend circle, **never federated**, with calls riding the
estate LiveKit SFU (ADR-0028). Apps-only by decision: friends use Element X
(mobile) / Element Desktop pointed at `matrix.manamesh.org`; nothing web is
hosted here.

## Contract

- **Name / IDs**: `matrix.manamesh.org` is the server_name — user IDs are
  `@<name>:matrix.manamesh.org`, **permanent** (a server_name change resets the
  homeserver). `acc_matrix -> scar_matrix:443` is the entire inbound surface.
- **Federation: off, three belts** — listener resources `client`+`openid` only
  (`openid` exists so lk-jwt can verify OpenID tokens federation-free), empty
  `federation_domain_whitelist`, and nginx routes only `/_matrix/`,
  `/_synapse/client/`, `/livekit/jwt/` + the two well-knowns. `/_synapse/admin`
  stays loopback-only (the matrix-users unit drives it via `docker exec`, and so
  do msa2's room-delete handler and its daily wipe, for obsidianai's ended
  workspaces: `hosts/msa2/matrix-room-delete.nix`) —
  however its path is written: nginx reads the door's routes from the request as
  it was sent, because Synapse picks its resource from the path as sent and nginx
  picks a location from the tidied one, and until 2026-11-30 an encoded `..`
  carried an admin call through (`config/nginx.conf`, its map;
  `checks.matrix-route-refusal` fires the walk-arounds at it).
- **Calls (MatrixRTC)**: Element X discovers the auth service via the well-known
  `org.matrix.msc4143.rtc_foci` AND synapse's `matrix_rtc.transports`
  (`/rtc/transports`); lk-jwt swaps the user's OpenID token for a LiveKit JWT
  (matrix-scoped `LIVEKIT_KEYS` pair) and the client connects to
  `wss://livekit.manamesh.org` — so a caller needs **both** `acc_matrix` (chat)
  and `acc_livekit` (A/V; per-person, shared with Foundry). Legacy 1:1 P2P calls
  are structurally dead on the mesh (default-deny has no device↔device policy,
  no TURN) — the SFU path is THE call path.
  - **SFU dependency** (lands with the wiring PR): the matrix keypair appended to
    the SFU's `LIVEKIT_KEYS`. The upstream README's second hardening —
    `room.auto_create: false` — is **waived deliberately**: it defends against
    *foreign-homeserver* users triggering room creation, which is structurally
    impossible here (mesh-only, federation off, `LIVEKIT_FULL_ACCESS_HOMESERVERS`
    = the only homeserver that can reach lk-jwt at all), while flipping it would
    break Foundry's avclient join-time room creation on the shared SFU.
  - **Pods have no mesh DNS** (ADR-0025): lk-jwt pins `matrix.manamesh.org ->
    127.0.0.1` (OpenID verify loops through our own nginx; the server well-known
    pins discovery to :443, never :8448) and `livekit.manamesh.org ->
    100.94.249.247` (the SFU sidecar's stable mesh IP; a re-enrollment changes
    it — update `compose.yaml` extra_hosts).
- **E2EE default-off, opt-in** (ratified 2026-06-12): the `io.element.e2ee
  {"default": false}` well-known hint + `encryption_enabled_by_default_for_room_type:
  "off"`. Any room can still opt in — opted-in history is lost with lost keys,
  which is the member's trade to make.
- **Accounts**: declarative via `hosts/msa2/matrix-users.nix` (the
  nextcloud-users contract): ensure-exists + assert, human passwords never
  managed (the invite = "Forgot password" -> Mailgun reset mail to the declared
  email), `locked: true` = the kill switch, no auto-delete. Friend onboarding =
  the Robin two-PR flow (peer -> `acc_matrix.peers`, + `acc_livekit` for calls)
  plus one users-entry.
- **Mail**: Mailgun EU submission as `matrix@mg.manamesh.org` (dedicated
  credential, ADR-0023 / the nextcloud shape). Password-reset mail only;
  notification mail off.
- **Push privacy**: `push.include_content: false` — mobile push rides FCM/APNs
  (unavoidable metadata), but message content never transits a third party.
- **Storage** (ADR-0014): postgres + synapse state on NVMe
  (`/var/lib/matrix/{db,synapse}`); media blobs on `tank/matrix` over NFS
  (`/tank/matrix -> /media`). Local media UNACCESSED for 365d is purged by
  synapse's built-in hourly retention task (ADR-0053) — last-access based,
  avatars exempt, text/events never touched; Kopia GFS keeps purged blobs
  recoverable for their snapshot window.
- **Secrets**: `app/matrix/secrets.yaml` (sops) -> pod EnvironmentFiles -> the
  `config-render` one-shot writes synapse's `*_path` secret files + substitutes
  the two non-path values (db/smtp) into `/rendered/homeserver.yaml` at every
  pod up. The **signing key lives in sops**, not only on disk — DR of the
  homeserver identity is a secrets restore, not a file rescue.

## Rooms & calls (the 2026-06-12 gate lessons)

- **New rooms are call-capable at birth**: `default_power_level_content_override`
  (homeserver.yaml) grants `org.matrix.msc3401.call.member` + `m.rtc.member` at
  PL 0 for every preset — without it, plain client-created rooms deny every
  non-creator's call membership (`state_default: 50` -> 403 -> Element Call
  "Connection lost"). Rooms created BEFORE this override (or imported) need a
  one-shot retrofit: any room admin's session PUTs `m.room.power_levels` with
  the two event types added at 0 (the gate room was instead fixed by promoting
  the member — both work; the PL-entry route avoids handing out moderator).
- **Classic Element Desktop starts LEGACY 1:1 calls in 2-member rooms** — which
  Element X refuses ("ask the caller to use the new Element X app") and the
  mesh could not carry anyway (no device↔device policy, no TURN). Caveats that
  make calls "just work": start DM calls FROM the phone (Element X always
  speaks MatrixRTC), or keep shared rooms at 3+ members (forces Desktop onto
  the Element Call path). Element-X↔Element-X DMs are unaffected — and DMs use
  the `trusted_private_chat` preset, which promotes the invitee to PL 100
  anyway.
- **Element Desktop minimum**: the 1.12.18-stable bundled Element Call CRASHES
  (React boundary in `useReactionsSender`) when an Element X participant is in
  the call — use a newer Desktop (nixpkgs-unstable build verified working
  2026-06-12). Element X bundles its own call UI and needs nothing.
- **Email threepids are identity here, not contact**: password reset resolves
  the USER BY ADDRESS, so every account needs a UNIQUE email — the
  nextcloud-users "duplicate emails are fine" rule does NOT port to Matrix.
- **Element X cannot set/reset passwords** (upstream gap, element-meta#3176):
  the invite flow's "Forgot password" runs through Element Web/Desktop once;
  after that Element X logs in normally. Mobile-only friends need a desktop
  browser/app for that single step (or revisit the element.manamesh.org
  contingency, ADR-0029).

## WhatsApp bridge (ADR-0048)

mautrix-whatsapp as one more netns sibling — **Daniel-only**, double-puppeted,
**no backfill, no status broadcasts** (login-day amendment — the initial
"recent only" plan portal'd every contact), plaintext portals. An appservice
is a LOCAL synapse API: federation stays off, the inbound surface is
unchanged.

- **Login (the one interactive step)**: DM `@whatsappbot:matrix.manamesh.org`,
  send `login qr`, scan from the phone (WhatsApp → Linked devices) — or
  `login phone <number>` for a pairing code. Login creates NO rooms: a portal
  appears (empty) the first time a chat gets a new message, inside a personal
  "WhatsApp" space. Pod bounces lose nothing — WhatsApp's offline queue
  delivers missed messages as live events on reconnect. `help` in the bot DM
  lists everything else; `delete-all-portals` (admin) wipes every portal — run
  it only with backfill OFF in the live config, or re-created portals refill
  from the history payloads stored in the bridge DB.
- **Session health**: drops surface as `m.notice` in the bot DM
  (`bridge_status_notices: errors`); the phone must come online every ~14 days
  or WhatsApp unlinks the bridge (re-link = re-scan). Moving WhatsApp to a new
  phone unlinks it at once — the bridge logs `Got 403: primary device was logged
  out … sending LoggedOut event and deleting session` — and the re-link is
  `login qr` scanned from the new phone (2026-12-01, [[pixel11pro-on-mesh]]:
  unlinked 16:22:22Z, paired again 16:30:09Z). Gatus watches the
  *process* half at `/_matrix/mau/ready` (the `whatsapp-bridge` endpoint).
- **State**: everything in the `mautrix_whatsapp` database in the pod's
  postgres (created by the `whatsapp-db-init` one-shot); media re-uploads into
  synapse's store — the 365d media retention (ADR-0053) is what bounds that
  stream. Both are inside the existing Kopia sources below — zero new
  backup surface. The bridge's /data volume is deliberately empty.
- **Secrets**: four self-minted hex tokens in `app/matrix/secrets.yaml`
  (`matrix_whatsapp_{as,hs}_token`, `matrix_doublepuppet_{as,hs}_token`),
  rendered into the bridge config + the two registrations synapse loads.
  Rotating either appservice pair is config-only (no WhatsApp re-link);
  re-linking is never secret-driven.
- **Adding a user later**: one `permissions:` line in
  `config/whatsapp-config.yaml` + pod bounce — but their WhatsApp session then
  lives on estate hardware, so it's a per-person decision (ADR-0048).
- **Meta ToS risk (accepted)**: whatsmeow is an unofficial client; bans are
  rare but real, and they hit Daniel's number.

Debug snippets:

    # from a mesh peer in acc_matrix (or the Pi): bridge readiness
    curl -sS -o /dev/null -w '%{http_code}\n' https://matrix.manamesh.org/_matrix/mau/ready
    # on msa2: bridge logs / db presence
    docker logs matrix-whatsapp --tail 50
    docker exec matrix-db psql -U synapse -d mautrix_whatsapp -c '\dt' | head

## Updates (ADR-0080 — lane 2 by decision, 2026-09-01)

The pod is the shape; the three service images are store-loaded `pullImage` recipes —
`synapse-image.nix`, `whatsapp-image.nix`, `lk-jwt-image.nix` in this folder (the other
members ride the shared estate recipes). Each recipe header carries its exact hand-bump
command, and the press moves all three on every run by their version tags
([[press-recipe-versions]] part 2, 2026-09-03 — `update-guide.md` §Vendor recipes). The lane
decision and its evidence: `docs/tasks/service-shape-migrate-matrix.md` and ADR-0080's
matrix entry.

## Backup decision (onboarding §10) — LIVE 2026-06-14 (#185, `docs/runbook-backups.md`)

Stateful — **two isolated Kopia sources** (never reuse another service's path):

| Source | Holds | Method |
|---|---|---|
| `root@msa2:/var/lib/matrix` | postgres cluster + synapse residual state | stop -> snapshot -> start, msa2-orchestrated (Phase 9) |
| `root@nas:/tank/matrix` | media store | NAS-resident client (the nextcloud-bulk pattern) |

Config/keys are sops+git; the `rendered` volume is derived — both exempt.

## Gate / debug snippets

    # from a mesh peer in acc_matrix
    curl -sS https://matrix.manamesh.org/_matrix/client/versions | head -c 200
    curl -sS https://matrix.manamesh.org/.well-known/matrix/client
    curl -sS https://matrix.manamesh.org/livekit/jwt/healthz   # lk-jwt liveness

    # on msa2 — admin API stays pod-internal
    docker exec matrix-synapse python -c \
      'import urllib.request as u; print(u.urlopen("http://127.0.0.1:8008/health").read())'

    # media-path proof during a two-party call (gate): SFU media on the mesh
    tcpdump -i wt0 udp port 7882

First boot runs the full schema migration (~1 min); nginx may 5xx briefly —
self-heals (the nextcloud first-boot shape). Verify the peer enrolled:
`matrix` must appear in the NetBird peer list with the scar_matrix +
srv_acc_livekit groups.

<!-- graph:begin -->
## Estate graph

- Consumed by: [kestra](../kestra/README.md), [obsidianai](../obsidianai/README.md)
<!-- graph:end -->
