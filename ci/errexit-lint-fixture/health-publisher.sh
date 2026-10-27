# nas's health publisher until 2026-10-27: with the pool gone, the capacity read ended the run
# before its push, so tank-MISSING could not be said.
set -uo pipefail
err=""
health=$(zpool list -H -o health tank 2>/dev/null || echo MISSING)
[ "$health" != "ONLINE" ] && err="${err}tank-${health},"
cap=$(zpool list -H -o capacity tank 2>/dev/null | tr -dc '0-9')
[ "${cap:-0}" -ge 85 ] && err="${err}tank-${cap}pct,"
curl -fsS "http://gatus.invalid/api/v1/endpoints/hosts_nas/external?error=${err}"
