# 2. NetBird (hosted, Business tier) as the mesh, managed as code

- Status: Accepted
- Date: 2026-06-06
- Deciders: Daniel
- Amended: 2026-06-11 — first-friend implementation (Robin; `new-user-onboarding.md`). **Posture checks** land as the `acc_baseline` hygiene floor on human `acc_*` policies (`netbird/posture-checks.tf`). **"Manual approval" is realized as a git gate, not the dashboard toggle**: friend setup keys seed identity (`frd_*`) only, so an enrolled device is inert under default-deny (no allowing policy, no DNS distribution) until a reviewed PR appends its peer to the target `acc_<svc>.peers` list — approval-as-code, in the audit trail. The account-wide `peer_approval_enabled` toggle stays **off** deliberately: it is account-global, so it would put a dashboard click in front of every future service-sidecar enrollment (anti admin-light, anti declarative). Revisit if setup-key delivery ever becomes less trusted than an out-of-band handoff to a known friend.
- Amended: 2026-08-24 — **account-wide settings join the declarative surface** (`netbird/account-settings.tf`), closing the one corner ADR-0022's "the dashboard is break-glass, reverted on the next tick" never covered. First pin: `lazy_connection_enabled = false` — the estate stays full-mesh. Lazy connections open a peer link only when traffic needs it (15-min default inactivity threshold; DNS warm-up delays a first request up to 2 s), which is a scaling feature for a size this estate does not have (48 peers, measured 2026-08-24) and a cost exactly where it looks: Gatus black-box probes and the ADR-0072 brokering canary both assert that a *fresh* connection still brokers. It already read `false` when first inspected — but off by INHERITANCE, not decision (NetBird enables it by default for accounts created on v0.74.0+ and leaves older ones off), so the pin is what makes it a decision. **What this does not buy:** the resource enforces only the attributes it names — the provider re-sends every unset one at its live value — so `peer_approval_enabled` (kept off per the amendment above), `user_approval_required`, `auto_update_version` and the account's IPv6 enablement stay live-but-undeclared, and a dashboard edit to those still survives the reconcile. Each is a one-line follow-up.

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
