# buildpi's health publisher until 2026-10-28 (box-publishers-green-on-unread), the shape wallpi,
# forgepi and probepi shared: a systemd that could not answer was pushed as no failed unit.
set -uo pipefail
err=""
nf=$(systemctl list-units --state=failed --no-legend --plain | wc -l) || nf=0
[ "$nf" -gt 0 ] && err="${err}${nf}-failed-units,"
curl -fsS "http://gatus.invalid/api/v1/endpoints/hosts_buildpi/external?success=$([ -z "$err" ] && echo true || echo false)&error=${err}"
