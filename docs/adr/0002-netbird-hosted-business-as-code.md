# 2. NetBird (hosted, Business tier) as the mesh, managed as code

> **Condensed for this public copy**: the decision, its reasons and its amendments as they stood
> when the copy was cut, on 2026-12-06. Its [full record](https://github.com/TraceKotae/manamesh/blob/121b74defaba161697dec8456f943da07b35c6fb/docs/adr/0002-netbird-hosted-business-as-code.md)
> adds the evidence and the calls as they were made.

- Status: Accepted; amended 2026-06-11, 2026-08-24 and 2026-11-03
- Date: 2026-06-06
- Deciders: Daniel

## Context

manamesh shares self-hosted services (Nextcloud, GitLab, Foundry VTT, Matrix, Python workers, later
game servers) with a small group of friends, and connects the three infrastructure hosts (msa2, nas,
kopia) to one another — all without exposing services to the public internet. The connectivity layer
must provide:

- a WireGuard overlay whose end-to-end encryption terminates only on our own machines;
- per-peer, per-port access control: each device reaches exactly the services and ports it should;
- onboarding of friends' devices without hand-distributing keys;
- a declarative, admin-light management model — no dashboard clicking, every change reviewable as
  code.

NetBird (WireGuard plus a coordination plane; open source and self-hostable) matches that model. Open
were a hosted or self-hosted control plane, and how its configuration is managed.

## Decision

Use **NetBird's hosted service on the Business tier** as the mesh control plane, and manage **all**
mesh configuration as code with the official `netbirdio/netbird` Terraform provider.

- **Hosted, Business tier.** NetBird operates management, signal, STUN and relay. Business adds the
  controls a friends-facing network wants — device posture checks, peer approval, MFA, connection and
  audit logs — with no practical peer ceiling at this scale.
- **All configuration declarative.** Groups, access policies, setup keys with auto-assigned groups,
  private DNS zones and records, nameserver groups and posture checks are Terraform resources. The
  repository, not the dashboard, is the source of truth. (Where Terraform runs, and how the dashboard
  is reverted: ADR-0022.)
- **Onboarding via setup keys and groups.** Every peer — hosts, per-service sidecars, friends'
  devices — joins with a setup key that assigns its groups. Friends' devices must also be approved and
  pass posture checks before any policy grants them access.

## Consequences

- **Admin-light.** NetBird runs the hard parts: a highly available control plane, distributed relays,
  approval, posture and audit.
- **Confidentiality by construction.** WireGuard keys are generated on each peer and never leave it;
  the control plane distributes public keys only, so NetBird never sees service plaintext. NetBird's
  reverse proxy is deliberately not used, since it would terminate TLS off our hardware (TLS is
  in-house, ADR-0006).
- **Security as reviewable code.** The whole access matrix and DNS show in `terraform plan` and apply
  on merge; access changes go through review, not a UI.
- **A third-party control plane, accepted.** Coordination metadata, and any traffic that falls back to
  a relay, pass through NetBird's infrastructure as encrypted, unreadable data. If keeping even the
  metadata in-house becomes a requirement, the exit is self-hosting the management plane: the code
  targets a configurable `management_url`, so that is a bounded migration, not a rewrite.
- API access uses a service-user token, rate-limited to 120 requests a minute — ample.

## Alternatives considered

- **A self-hosted control plane** — maximal control, nothing on third-party infrastructure. Deferred,
  not foreclosed: an HA management, signal, relay and auth stack with a public endpoint to run and
  secure works against admin-light, and the Business features in use would have to be rebuilt.
- **Tailscale or another managed mesh** — comparable connectivity, but NetBird wins on the
  combination: open source and self-hostable later, a first-class Terraform provider covering
  policies, keys, DNS and posture, split-horizon DNS built in, and posture and approval at a mid tier.
- **Managing NetBird by its dashboard** — rejected: not declarative, not reviewed.

## Amendments

### 2026-06-11 — approval is a git gate, and posture checks are a hygiene floor

With the first friend's devices, posture checks landed as the `acc_baseline` floor on every human
`acc_*` policy (`netbird/posture-checks.tf`). Manual approval is realized in git, not by the
dashboard's toggle: a friend's setup key gives a device only its identity group (`frd_*`), so under
default-deny an enrolled device reaches nothing — no policy, no DNS — until a reviewed change adds it
to the `acc_<svc>` group it may use. The account-wide `peer_approval_enabled` stays off on purpose: it
would put a dashboard click in front of every future service sidecar's enrollment. Revisited only if
setup-key delivery ever becomes less trusted than an out-of-band handoff to a known friend.

### 2026-08-24 — account-wide settings stay out of Terraform, on evidence

`netbird_account_settings` was adopted to pin `lazy_connection_enabled = false`: the estate stays a
full mesh, since lazy connections buy scale 48 peers do not need and cost exactly where the estate
looks — Gatus's black-box probes and the brokering canary (ADR-0072) both assert that a fresh
connection still brokers. It was withdrawn the same day. The resource models 22 of the account's ~25
settings and writes the whole object, so its first apply cleared an unmodeled one,
`ipv6_enabled_groups`: mesh IPv6 went off and every peer's v6 address was re-issued, with nothing red
anywhere, until it was restored by hand within about four minutes. The blocker is the provider, not
the design: the resource writes only when it enforces, so the pin's own success path — reverting a
dashboard change — is what would corrupt the account. Lazy connections stay off as an unmanaged
default, and until the provider models the whole object — or mesh IPv6 is deliberately retired —
account-wide toggles are the one corner where ADR-0022's "the dashboard is reverted on the next tick"
does not hold.

### 2026-11-03 — the posture floor drops its client-version check; clients stay current by forced update

NetBird fails a posture check it cannot evaluate closed and silently: the error counts as a failed
check and is logged only on its servers (read in its source that day). Its iOS app 0.4.1 reports its
version as `ci-cb7ca8ef` (netbirdio/ios-client#238), so a friend's iPad received no peers after that
update, with nothing red. The version check leaves `acc_baseline`, and the account's client
auto-update gains **Force**, which installs releases in the background on the only clients NetBird's updater reaches,
Windows and macOS PKG installs; phones keep their stores, the estate's boxes the press. Force is set
on the dashboard by hand — Daniel's choice over a writer in the reconcile — and a Gatus row,
`netbird-client-updates`, reds when the setting drifts; provider v0.0.11, the newest, models neither
it nor `ipv6_enabled_groups`. The
version check returns only once NetBird stops failing an unparseable version closed.
