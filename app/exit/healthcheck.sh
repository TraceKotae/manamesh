#!/usr/bin/env bash
# Healthy iff mlv0 exists and had a WireGuard handshake within the last 3 minutes (the Mullvad
# tunnel is live). A dead tunnel -> unhealthy -> the pod's restart policy re-runs the entrypoint,
# and Gatus (a future mesh probe) can surface it. Liveness of the egress, not of the device path.
set -euo pipefail
ts="$(wg show mlv0 latest-handshakes 2>/dev/null | awk 'NR==1{print $2}')"
[ -n "${ts:-}" ] && [ "$ts" -gt 0 ] || exit 1
[ "$(($(date +%s) - ts))" -lt 180 ]
