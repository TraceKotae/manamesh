# Account-wide NetBird settings (ADR-0002, amended 2026-08-24). The last corner of the
# mesh control plane that was NOT declared: groups, keys, policies, posture and DNS have
# been terraform-managed since Phase 2, but the account object itself was whatever the
# dashboard last said — so ADR-0022's "the dashboard is break-glass, reverted on the next
# tick" was true of everything EXCEPT these toggles.
#
# WHAT THIS BLOCK DOES AND DOES NOT MANAGE — read before adding to it. Every attribute of
# netbird_account_settings is Optional+Computed, and the provider re-sends each UNSET one
# at its live value (`boolDefaultPointer(data.X, account.Settings.X)`, v0.0.9
# internal/provider/account_settings_resource.go). Two consequences:
#   - naming one attribute cannot stomp the other twenty-one — this is safe to keep small;
#   - an attribute NOT named here is not enforced either, so the reconcile will happily
#     leave a dashboard edit to it standing. Live-but-undeclared as of 2026-08-24:
#     user_approval_required=true, auto_update_version="latest", peer_login_expiration=86400,
#     regular_users_view_blocked=true, and the account's IPv6 enablement (`All` group,
#     fdeb:4d7e:6b00:7105::/64 — no provider attribute exists for it in 0.0.9 at all).
#     peer_approval_enabled=false is the ADR-0002 2026-06-11 decision and is a one-line
#     candidate to pin here next.
# UseStateForUnknown() on every attribute means unset ones do NOT render a permanent diff
# (the sort()/peers class of forever-reconcile noise) — verified in the same source file.
# Delete is a NO-OP in the provider: removing this block leaves the setting where it is,
# it does not restore the previous value.
#
# WHY lazy_connection_enabled = false. Lazy connections open a peer link only when traffic
# needs it (default 15-min inactivity threshold; DNS warm-up delays a first request by up
# to 2 s) instead of holding the full mesh up. That is a scaling feature, and the estate
# has 48 peers (measured 2026-08-24) — nothing to scale away from. It costs exactly where
# the estate looks: Gatus black-box-probes every service from watchpi, and the ADR-0072
# brokering canary restarts a sidecar every ~5 min to assert that a FRESH connection still
# brokers — a per-connection warm-up sits in front of precisely those measurements. The
# provider's own description still calls it experimental.
#
# It already read false when first inspected (2026-08-24, GET /api/accounts) — but off by
# INHERITANCE, not by decision: NetBird enables it by default for accounts created on
# v0.74.0+ and leaves older accounts off until an admin flips it. This account predates
# that cut, so "off" was a default that a future platform change could take back. Pinning
# it makes the reconcile the thing that decides.
#
# Per-client escape hatch, if one device ever needs to differ: NB_LAZY_CONN=on|off on that
# daemon (MDM key `lazyConnection`). The account setting stays the source of truth.
resource "netbird_account_settings" "manamesh" {
  lazy_connection_enabled = false
}
