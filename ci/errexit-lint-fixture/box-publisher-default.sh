# watchpi's health publisher until 2026-10-28 (box-publishers-green-on-unread): the read's failure
# dropped with || true, and the default filled the empty count with a pass.
set -uo pipefail
err=""
nf=$(systemctl list-units --state=failed --no-legend --plain | wc -l) || true
[ "${nf:-0}" -gt 0 ] && err="${err}${nf}-failed-units,"
curl -fsS "http://gatus.invalid/api/v1/endpoints/hosts_watchpi/external?success=$([ -z "$err" ] && echo true || echo false)&error=${err}"
