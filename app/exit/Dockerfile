# app/exit — the Mullvad exit-node egress sidecar (ADR-0037). Minimal: it runs Mullvad as a RAW
# WireGuard interface (mlv0) inside the pod's shared netns (network_mode: service:sidecar) and
# chains the NetBird-forwarded traffic (iif wt0) out through it — per-netns forwarding + a
# dedicated routing table + own SNAT + a tunnel-down KILL-SWITCH (entrypoint.sh). No Mullvad
# app/daemon; the private key is the lone sops secret (MULLVAD_PRIVATE_KEY). Built rootless by the
# manamesh-ci runner per app/exit/.gitlab-ci.yml (ADR-0017).
FROM alpine:3.21@sha256:48b0309ca019d89d40f670aa1bc06e426dc0931948452e8491e3d65087abc07d

# wg (wireguard-tools); ip + ip-rule + ip-route (iproute2); nft (nftables) for SNAT + kill-switch;
# bash for the entrypoint's arrays.
RUN apk add --no-cache wireguard-tools iproute2 nftables bash

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY healthcheck.sh /usr/local/bin/healthcheck.sh
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/healthcheck.sh

# Healthy iff mlv0 had a WireGuard handshake in the last 3 min (the tunnel is live).
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD /usr/local/bin/healthcheck.sh

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
