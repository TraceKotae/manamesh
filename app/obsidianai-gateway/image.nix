# The obsidianai-gateway image as a nix derivation (ADR-0075; ADR-0095 §4): nginx and a CA bundle —
# nothing else, no shell, in the one seat that holds the subscription token. streamLayeredImage: the
# store never holds the tar, the tag is content-derived (the tag IS the pin), and the pod's unit
# docker-loads it before it starts (modules/service-pod.nix `images`). nginx is nixpkgs' at the
# flake's pin — the build the rig measured — so every press moves it, and checks.obsidianai-doors
# runs the same build against the pod's own config before it lands.
#
# Not the estate's shared nginx seat (modules/nginx-alpine-image.nix): that one carries a shell and
# a package manager, and the page rule it is held to concerns pages, of which this serves none.
#
# What the image must name for itself:
#   * /bin/nginx, and the CA bundle at the path ./config/forward.conf verifies the API against;
#   * a passwd entry for uid 2000, the seat's own (compose.yaml);
#   * /tmp (a tmpfs in compose) and the mount points: /etc/nginx, /secret, /standins, /var/log/nginx.
{ pkgs }:
let
  etc = pkgs.runCommand "obsidianai-gateway-etc" { } ''
    mkdir -p $out/etc
    printf 'root:x:0:0:root:/root:/bin/false\ngateway:x:2000:2000:obsidianai-gateway:/var/empty:/bin/false\n' > $out/etc/passwd
    printf 'root:x:0:\ngateway:x:2000:\n' > $out/etc/group
  '';
in
pkgs.dockerTools.streamLayeredImage {
  name = "obsidianai-gateway";
  # tag: omitted on purpose — content-derived (ADR-0075).

  contents = [ pkgs.nginx pkgs.cacert etc ];

  extraCommands = ''
    mkdir -p tmp etc/nginx secret standins var/log/nginx
    chmod 1777 tmp
  '';

  config = {
    User = "2000:2000";
    Env = [ "PATH=/bin" ];
    # -e stderr: what nginx says before it has read its configuration goes to docker's log
    Entrypoint = [ "/bin/nginx" "-e" "stderr" "-c" "/etc/nginx/nginx.conf" "-g" "daemon off;" ];
  };
}
