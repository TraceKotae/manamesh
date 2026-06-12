#!/bin/sh
# config-render one-shot (ADR-0028): wait for the sidecar's wt0, inject its
# IPv4 as rtc.node_ip. Fails loudly after ~120s -> `compose up` fails -> the
# pod unit fails -> the deploy loop rolls back. busybox ip/awk/sed only.
set -eu
ip=""
for _ in $(seq 1 60); do
  ip="$(ip addr show dev wt0 2>/dev/null | awk '/inet /{sub("/.*","",$2); print $2; exit}')"
  [ -n "$ip" ] && break
  sleep 2
done
[ -n "$ip" ] || { echo "render: wt0 never got an IPv4 (sidecar enrollment failed?)" >&2; exit 1; }
sed "s/__NODE_IP__/$ip/" /template/livekit.yaml > /out/livekit.yaml
echo "render: node_ip=$ip"
