# app/craig/exporter/image.nix — the universal recording archiver as a store-built
# image (ADR-0075; the toolbox rule — this container runs ONE estate bash script
# over stock tools, so streamLayeredImage is the finished option, and every tool
# moves on every press with the package set). Replaces exporter/Dockerfile
# (debian-slim + apt, registry-built; retired with this file —
# [[service-shape-migrate-craig]]).
#
# The script IS the service: export-recordings.sh polls Craig's postgres, cooks
# via the pod-local download API, unpacks onto the recordings share. It runs as
# uid 33 (compose `user:`), so /etc/passwd carries the www-data entry debian
# provided implicitly — psql and HOME-resolving callers need the lookup to
# succeed.
{ pkgs }:

pkgs.dockerTools.streamLayeredImage {
  name = "craig-export";
  # tag: omitted on purpose — content-derived (ADR-0075). Renders CRAIG_EXPORT_IMAGE.

  contents = [
    pkgs.bashInteractive # the script's own interpreter (ENTRYPOINT names it)
    pkgs.coreutils # date/tr/head/tail/mkdir/mv/touch/sleep/…
    pkgs.gnugrep # is_marked
    pkgs.curl # cook API + download (127.0.0.1 — no TLS in play)
    pkgs.cacert
    pkgs.unzip
    pkgs.jq # .ogg.info reads (guild/channel names)
    pkgs.postgresql_18 # psql, matched to the pod's postgres major
    pkgs.tzdata # parity with the debian base (date rendering is UTC anyway)
  ];

  extraCommands = ''
    install -Dm755 ${./export-recordings.sh} export-recordings.sh
    mkdir -p tmp
    chmod 1777 tmp
    # uid 33 has no NSS entry in a from-scratch image; debian shipped www-data.
    mkdir -p etc
    cat > etc/passwd <<'EOF'
    root:x:0:0:root:/root:/bin/bash
    www-data:x:33:33:www-data:/var/www:/bin/false
    nobody:x:65534:65534:nobody:/:/bin/false
    EOF
    cat > etc/group <<'EOF'
    root:x:0:
    www-data:x:33:
    nobody:x:65534:
    EOF
  '';

  config = {
    Entrypoint = [ "/bin/bash" "/export-recordings.sh" ];
    Env = [
      "PATH=/bin:/usr/bin"
      "TZ=UTC"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
    ];
  };
}
