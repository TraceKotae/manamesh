# 29. Matrix: friends-only Synapse + Element X, calls on the estate SFU

- Status: Accepted
- Date: 2026-06-12
- Deciders: Daniel
- Amended by: 0030, from 2026-06-13 to 2026-12-03 (@obsidianai a second Synapse admin, for its
  ephemeral rooms' lifecycle); since then @svc-admin is the only admin again, as this ADR has it —
  nothing of the bot needed the right (0030's amendment of 2026-12-03)
- Amended by: 0048 (the "Bridges / any federation — out of scope" alternative is
  half-reopened: mautrix-whatsapp joins this pod as a LOCAL appservice; federation
  itself stays off, all three belts intact)

## Context

The last comms-stack Phase-8 item: a Matrix homeserver for the friend circle — friends-only, **never federated** — with voice/video riding the ADR-0028 LiveKit SFU, later unlocking obsidianai (the Phase-7 handover's Whisper-pipeline consumer). The constraints that shape it: the estate is mesh-only with split-horizon DNS (ADR-0004/0005); nginx is the only TLS terminator (ADR-0012); **pods have no mesh DNS** (ADR-0025 put split-DNS on the *host* only); DBs never ride NFS (ADR-0014); everything is declarative through the loop (ADR-0002/0016/0018/0020); and the SFU pod (built in parallel) reserved exactly one integration hook for us — *"a future Synapse consumer gets its OWN line appended to LIVEKIT_KEYS"* (ADR-0028, `app/livekit/README.md`).

Upstream reality verified 2026-06-12: **Element X only makes calls against a self-hosted MatrixRTC backend** (Element retired its hosted courtesy backend) = LiveKit SFU + `lk-jwt-service` + Synapse MSC flags + focus discovery. The estate happens to be building exactly that stack for Foundry anyway — Matrix gets calls almost for free.

Ratified with Daniel at session start: `server_name = matrix.manamesh.org` (permanent IDs `@x:matrix.manamesh.org`; the apex-vanity alternative was declined); **E2EE default-off, opt-in**; **apps-only** (no hosted Element Web / Element Call SPA); **Daniel-only at birth**.

## Decision

**One H2S pod, `app/matrix/`** (the nextcloud shape): `sidecar` (peer `matrix`) + `db` (postgres, msa2 NVMe, `--locale=C` — Synapse hard-requires C collation) + `synapse` (ghcr.io/element-hq/synapse, digest-pinned) + `lk-jwt` (ghcr.io/element-hq/lk-jwt-service) + `nginx` (wildcard on :443) + a `config-render` one-shot (the app/livekit precedent) that injects sops-fed secrets into `homeserver.yaml` at every pod start — Synapse cannot read env vars natively, and the rendered file lives on a volume, never in the store or git.

**Federation off, three belts.** The synapse listener carries `client` + `openid` resources only (no `federation` resource — `openid` is the standalone resource that exists precisely so lk-jwt can verify OpenID tokens without federation); `federation_domain_whitelist: []` kills the application layer; nginx proxies only `/_matrix/`, `/_synapse/client/` and the two well-knowns (the admin API stays loopback-only inside the pod). No federation port exists on the mesh, and `acc_matrix → scar_matrix:443` (posture-floored) is the entire inbound surface.

**Calls = MatrixRTC against the estate SFU.** lk-jwt-service lives in OUR pod with its own LiveKit keypair (`LIVEKIT_FULL_ACCESS_HOMESERVERS = matrix.manamesh.org`), exposed at `https://matrix.manamesh.org/livekit/jwt`; the SFU's `LIVEKIT_KEYS` gains the matrix line — revocable per consumer, exactly the ADR-0028 hook. Discovery is **dual**: `.well-known/matrix/client` `org.matrix.msc4143.rtc_foci` (the GA path) AND `homeserver.yaml` `matrix_rtc.transports` serving the newer `/rtc/transports` endpoint that current Element X queries (`msc4143_enabled`); plus `msc3266`/`msc4140` (+ `max_event_delay_duration`)/`msc4222` and the Element-Call rate-limit bumps. A mesh consequence is load-bearing here: **legacy 1:1 P2P calls cannot work** — default-deny has no friend-device↔friend-device policy and there is no TURN — so the SFU path is not an optimization but the only call path. Element X uses it natively; that is what "apps-only" buys.

**Pods have no mesh DNS → pin, don't resolve.** lk-jwt gets `extra_hosts`: `matrix.manamesh.org → 127.0.0.1` (OpenID verification loops pod-locally through nginx; `/.well-known/matrix/server` = `{"m.server": "matrix.manamesh.org:443"}` keeps server discovery off :8448) and `livekit.manamesh.org → <the SFU sidecar's stable mesh IP>` (room-service API; by-IP S2S wiring is the dnd-worker precedent, and TLS still verifies the *name* against the wildcard).

**One new machine grant: `srv_acc_livekit → scar_livekit:443`.** lk-jwt's server-side room-service calls are not human traffic; `acc_livekit` stays per-person (ADR-0028). The group is attribute-less and seeded by the scar-matrix key's `auto_groups` (the reaper pattern — the srv_acc_whisper reconcile lesson). The SFU→lk-jwt *webhook* (delegated leave) is deliberately **skipped**: lk-jwt's sanity-check polling covers it, and we avoid a reverse policy + touching the SFU pod's config. Revisit trigger: ghost call-members annoying enough to care.

**Storage split (ADR-0014):** DB + synapse config/signing key on NVMe (`/var/lib/matrix/{db,synapse}`); media blobs on a new `tank/matrix` dataset over NFS. Stateful → **two isolated Kopia sources** (`msa2:/var/lib/matrix`, `nas:/tank/matrix` — the nextcloud-bulk nas-client pattern), wired in Phase 9.

**Accounts are declarative** (`hosts/msa2/matrix-users.nix`, the nextcloud-users contract verbatim): ensure-exists + assert on every switch; **human passwords never managed** — creation uses a throwaway and the invite is Synapse's own "forgot password" mail (Mailgun, dedicated `matrix@mg.manamesh.org` credential — ADR-0023/the nextcloud precedent); `locked: true` is the declarative kill switch (non-destructive, unlike deactivation, which strips threepids/tokens); no auto-delete. Driver: synapse has no occ/rails-runner equivalent, so ONE sops service credential (`@svc-admin`, created via `registration_shared_secret`) logs in per-run for an ephemeral admin token — a service principal in sops, not a managed human password.

**E2EE default-off, opt-in:** the `io.element.e2ee {"default": false}` well-known hint + `encryption_enabled_by_default_for_room_type: "off"`. Friends chat unencrypted *at the Matrix layer* by default (transport is already WireGuard + in-house TLS to Daniel's own hardware); any room can still opt in. This keeps key-backup support burden away from non-technical friends and leaves obsidianai/server-side features unobstructed.

**Egress:** push notifications ride Synapse→vendor push gateways (plain egress, like craig's Discord); `url_preview` is enabled with `100.64.0.0/10` explicitly in the IP blacklist — the previewer must never SSRF into the mesh.

## Consequences

- Friend onboarding = the Robin two-PR flow + one `matrix-users.nix` entry; the invite is a password-reset mail. Chat membership (`acc_matrix`) and call membership (`acc_livekit`) are deliberately separate per-person grants.
- The homeserver clings to the SFU's availability for calls but to nothing else; chat works with the LiveKit pod down.
- Version churn risk: the MatrixRTC client/server seam is actively moving (the msc4143 transports era) — images are digest-pinned, both discovery paths served, and the gate verifies a real Element X call end-to-end.
- obsidianai inherits a ready surface: `registration_shared_secret` + admin API exist; the bot lands as its own account/appservice PR when its phase comes.
- Apps-only contingency: if Element Desktop's bundled Element Call disappoints at the gate, a `call.manamesh.org` static SPA on this pod is a small follow-up — recorded here so it isn't re-litigated.
- No MAS/OIDC: password login for ~8 friends. Revisit trigger: Element X dropping legacy login.

## Field amendments (gate day, 2026-06-12)

- **Rooms are born call-capable by server policy**: client-created plain rooms seed no
  power-level entry for the MatrixRTC membership state events, so `state_default: 50`
  denies every non-creator's call join. `default_power_level_content_override` now bakes
  `org.matrix.msc3401.call.member` + `m.rtc.member` at 0 into every creation preset
  (restating the full default events map — the override replaces, not merges).
- **Classic-Desktop DM-call caveat**: Element Web/Desktop starts *legacy 1:1* calls in
  2-member rooms, which Element X refuses and the mesh cannot carry. Documented posture:
  DM calls start from the phone; shared rooms run 3+ members. Element-X↔Element-X DMs are
  unaffected (and `trusted_private_chat` promotes the invitee to PL 100 regardless).
- **Email threepids are identity**: password reset resolves users by address — one unique
  email per account (the nextcloud duplicate-email habit does not port).
- **Element X has no password set/reset UI** (element-meta#3176): the invite flow runs
  through Element Web/Desktop once per person. Strengthens the recorded
  `element.manamesh.org` contingency (a hosted web client would double as permanent
  password self-service for mobile-only friends).
- **Desktop client floor**: the Element Desktop 1.12.18-stable bundled Element Call
  crashes against Element X participants; newer builds verified working.

## Alternatives considered

- **Dendrite / conduwuit-family** — rejected: Synapse is the reference implementation and the only first-class target of the Element X + MatrixRTC stream this design depends on; the estate optimizes for compatibility, not RAM.
- **`server_name = manamesh.org`** (apex vanity IDs) — declined by Daniel: apex well-known/record machinery forever, for prettier IDs.
- **Hosting Element Web / standalone Element Call** — declined (apps-only); the call.manamesh.org contingency stays in the back pocket.
- **E2EE on by default** — rejected: WG+TLS to owned hardware already covers transport; Matrix-layer E2EE adds key-loss support burden and starves obsidianai/search. Opt-in survives for rooms that want it.
- **SFU→lk-jwt webhook for delegated leave** — deferred (sanity-check polling suffices; avoids a reverse mesh policy).
- **MAS (matrix-authentication-service)** — deferred with an explicit trigger; a third auth daemon earns nothing at this scale today.
- **Bridges / any federation** — out of scope; *not federated* is the feature, same as craig's mesh-only downloads.
