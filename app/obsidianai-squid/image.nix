# The obsidianai-squid image as a nix derivation (ADR-0075; ADR-0095 §4): squid and its helpers, and
# nothing on PATH besides — though squid's own closure carries bash and perl into the image's store,
# for helper scripts it ships and this seat never runs (the gateway, which holds the token, has no
# shell at all). dockerTools.streamLayeredImage: the store never holds the tar, the tag is
# content-derived (the tag IS the pin), and the pod's unit docker-loads it before it starts
# (modules/service-pod.nix `images`). squid is nixpkgs' at the flake's pin, so every press moves it,
# and checks.obsidianai-doors runs the same build against the pod's own config before it lands.
#
# What the image must name for itself, because a dockerTools image ships none of it:
#   * /bin/squid and /libexec/basic_ncsa_auth — the paths ./config/squid.conf names;
#   * a passwd entry for uid 1900, the seat's own (compose.yaml), so nothing that asks who is
#     running is answered "nobody knows";
#   * /tmp (a tmpfs in compose) and the mount points: /etc/squid, /logins, /router, /var/log/squid.
# No CA bundle: squid reads no TLS here — a tunnel is bytes, and a plain request is to port 80.
{ pkgs }:
let
  etc = pkgs.runCommand "obsidianai-squid-etc" { } ''
    mkdir -p $out/etc
    printf 'root:x:0:0:root:/root:/bin/false\nsquid:x:1900:1900:obsidianai-squid:/var/empty:/bin/false\n' > $out/etc/passwd
    printf 'root:x:0:\nsquid:x:1900:\n' > $out/etc/group
  '';
in
pkgs.dockerTools.streamLayeredImage {
  name = "obsidianai-squid";
  # tag: omitted on purpose — content-derived (ADR-0075).

  contents = [ pkgs.squid etc ];

  extraCommands = ''
    mkdir -p tmp etc/squid logins router var/log/squid
    chmod 1777 tmp
  '';

  config = {
    User = "1900:1900";
    Env = [ "PATH=/bin" ];
    # -N: the master runs in the foreground and is the worker, no kids
    Entrypoint = [ "/bin/squid" "-N" "-f" "/etc/squid/squid.conf" ];
  };
}
