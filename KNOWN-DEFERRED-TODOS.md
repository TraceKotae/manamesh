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

## Added functionality (lower tier — wishlist, not deferrals)

Capability the estate doesn't have yet; nothing here is broken, blocked, or urgent. Parked
from the 2026-07-22 ADR sweep (the quick-win rounds built the rest of that list). One at a
time, standard flow, when wanted.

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
- **Jellyfin non-root** (ADR-0040) — the pod runs as root with `/dev/dri`; drop to a
  dedicated uid + `render` group membership (the msa2-iGPU pattern). Hardening only, no
  functional change.
- **obsidianai voice replies** (ADR-0030/0043) — the bot answers voice messages with text;
  synthesize the reply back through the tts portal (the `srv_acc_tts` policy comment
  already anticipates "later: obsidianai voice replies").
- **Element Web at call.manamesh.org** (ADR-0029) — browsers currently have no first-party
  Matrix client on the estate (app-only). A static Element Web pod (the sites/nginx
  pattern) pointed at the homeserver.
- **Off-site Kopia target** (ADR-0011) — the backup 3-2-1 gap: everything lives on-estate.
  Needs a target decision first (cloud bucket vs a remote trusted box) consistent with the
  hard-P2P / no-third-party posture; the biggest item on this list.
