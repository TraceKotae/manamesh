# 2. NetBird (hosted, Business tier) as the mesh, managed as code

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-11 — first-friend implementation (Robin; `new-user-onboarding.md`). **Posture checks** land as the `acc_baseline` hygiene floor on human `acc_*` policies (`netbird/posture-checks.tf`). **"Manual approval" is realized as a git gate, not the dashboard toggle**: friend setup keys seed identity (`frd_*`) only, so an enrolled device is inert under default-deny (no allowing policy, no DNS distribution) until a reviewed PR appends its peer to the target `acc_<svc>.peers` list — approval-as-code, in the audit trail. The account-wide `peer_approval_enabled` toggle stays **off** deliberately: it is account-global, so it would put a dashboard click in front of every future service-sidecar enrollment (anti admin-light, anti declarative). Revisit if setup-key delivery ever becomes less trusted than an out-of-band handoff to a known friend.
- Amended: 2026-08-24 — **account-wide settings stay OUT of Terraform, on evidence.** `netbird_account_settings` was adopted to pin `lazy_connection_enabled = false` (the estate stays full-mesh: lazy connections open a peer link only when traffic needs it — 15-min default inactivity threshold, up to 2 s DNS warm-up — which buys scale 48 peers do not need and costs exactly where the estate looks, Gatus black-box probes and the ADR-0072 brokering canary both asserting a *fresh* connection still brokers). It was **withdrawn the same day.** The resource models 22 of the account's ~25 settings and PUTs the whole object, so its first apply cleared the unmodeled `ipv6_enabled_groups` (`[All]` → `null`) — mesh IPv6 off, every peer's v6 address re-issued, nothing red anywhere. Restored by hand inside ~4 min; `network_range_v6` (also unmodeled, also non-zero) survived, so the clearing is per-field, not blanket. **The blocker is the provider, not the design:** neither 0.0.9 nor 0.0.10 models `ipv6_enabled_groups`, and the resource writes *only when it enforces* — so the pin's own success path, reverting a dashboard flip, is what would corrupt the account. Revisit when the provider models the full settings object, or if mesh IPv6 is ever deliberately retired (it appears in no ADR — it arrived as a platform default). Until then `lazy_connection_enabled` reads `false` (verified 2026-08-24) as an unmanaged default, and account-wide toggles remain the one corner where ADR-0022's "the dashboard is reverted on the next tick" does not hold.
- Amended: 2026-11-03 — **the `acc_baseline` floor drops its NetBird-client-version check, and clients stay current by forced update instead** (Daniel: *"lets proceed as recommended, removing the version check and enabling force"*; [[ipad-zero-peers]]). NetBird fails a posture check it cannot evaluate closed and silently — the error counts as a failed check and is logged only on its servers (read 2026-11-03 in NetBird's source: `version/compare.go`, `management/server/types/account.go`). Its iOS app 0.4.1, in the App Store since 2026-09-28, reports the client version `ci-cb7ca8ef` (netbirdio/ios-client#238; the fix merged 2026-09-30 and was still unreleased on 2026-11-03), so Robin's iPad received no peers from that update until this change, with nothing red; the 0.60.0 floor refused no other peer (the oldest gated client ran 0.71.4). The account's client auto-update (Settings » Clients, `latest` since 2026-06-18, prompting) gains **Force**, which installs releases in the background on the only clients NetBird's updater reaches, Windows and macOS PKG installs; phones keep their stores, the estate's boxes the press. Force is set **by hand on the dashboard** and declared by a Gatus row, `netbird-client-updates`, that reds when the setting drifts — Daniel's choice over a writer in watchpi's reconcile. The 2026-08-24 amendment still holds: provider v0.0.11, the newest, models neither `auto_update_always` nor `ipv6_enabled_groups`. Revisit the client-version check only once NetBird stops failing an unparseable version closed.

## Context

manamesh shares self-hosted services (Nextcloud, GitLab, Foundry VTT, Matrix, Python workers, later game servers) with a small group of friends, and connects the three infrastructure hosts (msa2, nas, kopia) to one another — all without exposing services to the public internet. The connectivity layer must provide:

- a WireGuard overlay with end-to-end encryption that terminates only on our own machines;
- per-peer, per-port access control (zero trust): each device reaches exactly the services and ports it should;
- onboarding of friends' devices without hand-distributing keys;
- a **declarative, admin-light** management model — no dashboard clicking, every change reviewable as code.

NetBird (WireGuard plus a coordination/control plane; open-source and self-hostable) matches the connectivity model. The open decisions were: hosted vs. self-hosted control plane, and how configuration is managed.

## Decision

Use **NetBird's hosted service on the Business tier** as the mesh control plane, and manage **all** mesh configuration as code with the official `netbirdio/netbird` Terraform provider.

- **Hosted, Business tier.** NetBird operates management, signal, STUN and relay. Business provides the controls a friends-facing network wants: **device posture checks**, **peer approval**, MFA, and connection/audit logging, with no practical peer ceiling at our scale.
- **All configuration declarative.** Groups, access policies (ACLs), setup keys (with auto-assigned groups), private DNS zones/records, nameserver groups, and posture checks are Terraform resources. The repository — not the dashboard — is the source of truth. (Where/how Terraform runs: ADR-0008.)
- **Onboarding via setup keys + groups.** Every peer (hosts, per-service sidecars, friends' devices) joins with a setup key that auto-assigns groups. Friends' devices additionally require **manual approval** and must pass posture checks before any policy grants access.

## Consequences

- **Admin-light and resilient.** NetBird runs the hard parts (HA control plane, distributed relays, approval/posture/audit), serving the "as simple as possible for the admin" goal.
- **Confidentiality by construction.** WireGuard keys are generated per-peer and never leave the device; the control plane distributes only public keys, so NetBird never sees service plaintext. (We deliberately do not use NetBird's reverse proxy, which would terminate TLS off our hardware — TLS is handled in-house, ADR-0006.)
- **GitOps-able security.** The entire access matrix and DNS appear in `terraform plan` and apply on merge; access changes go through code review, not a UI.
- **Third-party control plane (accepted).** Connection metadata/coordination — and any traffic that falls back to relay — pass through NetBird-operated infrastructure as encrypted, unreadable data; no plaintext ever leaves our hosts. If keeping even metadata in-house later becomes a hard requirement, the exit is self-hosting the management plane; our IaC stays portable (it targets a configurable `management_url`), making that a bounded migration, not a rewrite.
- API access uses a service-user token (rate-limited 120 req/min — ample).

## Alternatives considered

- **Self-hosted NetBird control plane** — maximal control, nothing on third-party infrastructure. Deferred, not foreclosed: it adds an HA management/signal/relay/auth stack with a public endpoint to run and secure, conflicting with "admin-light," and would require reimplementing the Business features we use. The migration path above keeps this open.
- **Tailscale / other managed meshes** — comparable connectivity, but NetBird wins on the combination we need: open-source and self-hostable later, a first-class Terraform provider covering policies/keys/DNS/posture, built-in split-horizon DNS, and posture/approval at a mid tier.
- **Hand-managing NetBird via the dashboard** — rejected: violates the declarative, no-click, code-reviewed-security principle.
