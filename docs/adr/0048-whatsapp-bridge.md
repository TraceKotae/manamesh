# 48. WhatsApp bridging: mautrix-whatsapp inside the matrix pod

- Status: Accepted
- Date: 2026-07-21
- Deciders: Daniel
- Amends: 0029 (which listed "Bridges / any federation" as out of scope — this
  ADR consciously reopens exactly the bridge half, for exactly one bridge;
  federation stays dead)

## Context

Daniel wants his WhatsApp conversations inside the estate's Matrix (ADR-0029) —
one client for friends-circle chat and WhatsApp, on estate hardware. ADR-0029
declared bridges out of scope together with federation ("*not federated* is the
feature"). Those are different animals: federation opens the homeserver to
foreign servers; an **appservice** is a local synapse API (`app_service_config_files`
+ a loopback push URL) with no listener, no port, and no trust extended to any
other homeserver. What a WhatsApp bridge *does* change is the egress/trust
posture — the estate initiates outbound connections to Meta's servers and holds
a WhatsApp session server-side — which is the craig-Discord / mailmesh-Gmail
class of third-party coupling, not a federation hole. Hence: amend, decide
consciously, build.

Upstream reality verified 2026-07-21: mautrix-whatsapp is calendar-versioned
now (v0.2607.0 = v26.07, 2026-07-16), bridgev2 architecture on mautrix-go
v0.29.0, image `dock.mau.dev/mautrix/whatsapp` (runs as uid 1337), whatsmeow
multidevice under the hood, `/_matrix/mau/live` + `/_matrix/mau/ready` health
endpoints on the appservice listener, and the appservice method as the only
surviving automatic double-puppeting mechanism. Synapse v1.156 reads the stable
`receive_ephemeral` registration flag with no experimental gate.

Ratified with Daniel at session start: **Daniel-only** at birth; **double
puppeting on**; **recent-only backfill** (no full-history sync); **portals
plaintext** (no end-to-bridge encryption).

## Decision

**One more netns sibling in `app/matrix/`, not a new service** — the lk-jwt
precedent. The bridge (`matrix-whatsapp`, loopback :29318) and synapse talk
loopback in both directions inside the sidecar's netns, so the shape needs no
new peer, no scar_/acc_ group, no policy, no DNS record, no IP pin — the
inbound surface stays exactly `acc_matrix -> scar_matrix:443`. The bridge is
conceptually a homeserver feature; ADR-0003's per-service pod is the matrix
pod.

**Database: a second database in the existing matrix postgres** (NVMe,
ADR-0014), `mautrix_whatsapp`, owned by the same `synapse` role — sharing
synapse's *database* is forbidden upstream, sharing the *instance* is the
documented shape, and the pod is single-tenant so a second role would add a
secret without adding a boundary. An idempotent `whatsapp-db-init` one-shot
(same postgres image = version-matched client) creates it; the bridge gates on
its completion, and a failure fails `compose up` loudly into the deploy-loop
rollback. All bridge state (WhatsApp session keys, portal mappings, message
map) lives in that database; WhatsApp media is re-uploaded into synapse's media
store on `tank/matrix`. **Backup consequence: zero new Kopia sources** — the
existing `msa2:/var/lib/matrix` + `nas:/tank/matrix` pair already covers
everything (same service, so no ADR-0011 source-isolation violation).

**Config is rendered, never generated.** Upstream's entrypoint wants to mutate
/data (chown, config generation, yq edits); the estate wants declarative. So:
static templates in git (`whatsapp-config.yaml` + two registration files), the
existing `config-render` one-shot substitutes four sops-fed hex tokens + the db
password, and the bridge runs the binary directly (`--no-update`, uid 1337)
against a read-only rendered config — upstream config-schema drift is filled
with defaults in memory, never written back. Synapse loads the two rendered
registrations via `app_service_config_files`. /data stays an empty named
volume that only satisfies the image's VOLUME declaration.

**Registration mirrors what `-g` would emit** (verified against the
mautrix-go generator): bot `@whatsappbot`, exclusive `@whatsapp_.*` ghost
namespace, `rate_limited: false`, `receive_ephemeral: true` (+ the legacy
alias) so read receipts and typing bridge Matrix→WhatsApp. **Double puppeting**
uses the appservice method: a second, push-less registration (`url:` empty,
non-exclusive `@.*` namespace) whose as_token the bridge exchanges for local-user
logins — phone-app-sent messages appear as `@daniel`, not the ghost.

**Deliberate deviations from upstream defaults** (all marked in the config):
`permissions` = `@daniel` admin and nothing else (no `*` entry — friends and
bots have no access); `backfill.enabled: true` (this is what turns the phone's
~3-month login-time history payload into visible rooms — "recent only" = 50
messages per portal, 500 catch-up); `matrix.federate_rooms: false` (portals
born non-federated — flipping it later would mean recreating rooms, and the
estate is federation-off everywhere); `provisioning.shared_secret: disable`
(login runs through the bot DM; nginx routes nothing there anyway);
`encryption.allow: false` (plaintext portals — the ADR-0029 E2EE-default-off
posture: WG + in-house TLS transport, owned hardware); stdout-only info
logging.

**Monitoring** (ADR-0033): nginx gains a `^~ /_matrix/mau/` health-only route
to the bridge (prefix beats the synapse regex; the appservice transaction push
is pod-loopback and never transits nginx), and Gatus probes
`/_matrix/mau/ready` (200 once the bridge is started against synapse, 500
otherwise) as a `whatsapp-bridge` endpoint — the Pi already reaches
matrix:443, so no netbird change. WhatsApp-*session* health is deliberately
out of Gatus's reach: session drops surface as `m.notice` in the bridge-bot
management room (`bridge_status_notices: errors`), which Daniel reads in the
same client the bridge serves.

**Accounts:** none declared — `matrix-users.nix` asserts only its own entries,
so the appservice bot and ghosts are invisible to it. Login is interactive by
nature (WhatsApp QR / pairing code from Daniel's phone to the bot DM) and is
the one non-declarative step, like every other external-credential seed in the
estate.

## Consequences

- **Daniel's WhatsApp session keys live server-side** in the bridge database —
  estate hardware, mesh-only, backed up nightly. **WhatsApp's E2E terminates at
  the bridge**: message content is plaintext-at-rest in synapse's DB/media
  store, which is the estate's standing posture for matrix content generally.
- **Meta ToS risk, accepted and unmitigable**: whatsmeow is an unofficial
  client; account bans of Daniel's number are rare in practice but possible.
  The phone must also come online at least every ~14 days or WhatsApp drops
  its linked devices (the bridge logs out; re-link = re-scan).
- **Every bridge update bounces the whole matrix pod** (ADR-0003 stack-level
  lifecycle) — seconds of chat downtime on mautrix's monthly release cadence,
  via the normal Renovate flow (dock.mau.dev is Renovate-reachable; no pin-bot,
  no custom build, no GitLab CI — and calendar tags parse as semver 0.YYMM.x).
- The friends-only trust story shifts slightly: WhatsApp *content* now transits
  the estate, but no WhatsApp party gains any reach into it — traffic is
  outbound-initiated TLS to Meta, the craig/mailmesh egress class.
- Adding a friend to the bridge later is a one-line `permissions` change + pod
  bounce — but it puts THEIR WhatsApp session on estate hardware, so it gets
  decided per person, not defaulted.
- First real login backfills up to 50 messages for every recent conversation —
  a burst of room creation in Daniel's client (the personal-space filter keeps
  it grouped), modest DB/media growth after.

## Field amendments (login day, 2026-07-21)

- **Backfill: from "recent only" to OFF entirely.** The ratified recent-only
  setting rode upstream's `max_initial_conversations: -1` default, which
  portal'd **every** history-sync conversation (≈ every contact) at login —
  technically "recent only" per room, but a full-contact room flood in the
  client. Amended: `history_sync.max_initial_conversations: 0` (verified in
  source: 0 = `LIMIT 0` = none; only *negative* means unlimited) +
  `backfill.enabled: false`. Portals now appear only on a chat's first NEW
  message, and open empty. Restarts lose nothing — WhatsApp's offline queue
  redelivers missed messages as live events; backfill was never what covered
  pod bounces.
- **Status broadcasts: off.** `enable_status_broadcast: false` — WhatsApp
  status updates bridge nowhere (the flag gates live events AND history sync).
- **Cleanup ordering is load-bearing**: the phone's history payloads are
  STORED in the bridge DB (`wa.Main.DB.Conversation`), so `delete-all-portals`
  must run only after the backfill-off config is live — otherwise any portal
  re-created by an incoming message refills with stored history. Config PR
  first, converge, then the bot command, then the synapse-side purge of the
  orphaned rooms (creator `@whatsappbot`, zero local members) + ghost media.

## Alternatives considered

- **Own pod (`app/whatsapp/`)** — rejected: appservice traffic would cross the
  mesh in both directions (two S2S policies, a new peer, IP pins, TLS or
  plaintext-on-mesh for the push URL) to gain isolation the shared-netns pod
  already provides at the process level; and its state would need its own
  postgres + Kopia source. The lk-jwt precedent answers this.
- **SQLite** — rejected: postgres is upstream's recommendation, the instance
  already exists in-pod, and one database engine per pod beats two.
- **Second postgres role for the bridge** — rejected: single-tenant pod; a
  role adds a sops secret and no real boundary. Revisit if a second *service*
  ever shares the instance (it shouldn't — ADR-0003).
- **element-hq/mautrix-whatsapp fork** — rejected: the fork exists for
  Element's hosted offering; upstream mautrix is the canonical, faster-moving
  source and AGPL is irrelevant for self-hosting.
- **E2BE on** — rejected (ratified): protects only against at-rest reads on
  Daniel's own disk, at the cost of crypto-state fragility (a `generate`
  pickle key under `--no-update` would orphan state on every restart — noted
  in-config for whoever enables it later, with a sops-fed static key).
- **Full-history sync** — declined (ratified): GBs into postgres + tank/matrix
  and a long first sync; the phone keeps the archive. Revisit trigger: Daniel
  actually wanting old history searchable in Matrix.
- **Relay mode / multi-user at birth** — declined (ratified): Daniel-only;
  no relaybot semantics wanted in portals.
- **Bridging more networks the same way** (mautrix-signal, -meta, …) — out of
  scope here, but this ADR is deliberately the template: each new bridge is
  its own ADR with the same in-pod shape, own tokens, own database, own
  permissions decision.
