# The silverbullet-sync image as a nix derivation (ADR-0075; lane 2 per ADR-0080, ADR-0092): the
# worker, git, git-lfs and a certificate bundle — nothing else. dockerTools.streamLayeredImage: the
# store never holds the tar, the tag is content-derived (the tag IS the pin), and the pod's unit
# docker-loads it before it starts (modules/service-pod.nix `images`). Its versions are nixpkgs' at
# the flake's pin, so every press moves them and nothing here is hand-pinned.
#
# What the image must name for itself, because a dockerTools image ships none of it:
#   * a passwd entry for uid 1800 — git and git-lfs both ask who is running them;
#   * /tmp (a tmpfs in compose) and the two mount points, /data and /etc/silverbullet-sync;
#   * the CA bundle's path, for git, git-lfs and Python alike — GitLab and ntfy present the
#     estate's Let's Encrypt wildcard;
#   * where a name is looked up: /etc/hosts and nowhere else (`nsswitch.conf`, `hosts: files`).
#     The seat has no resolver — its fence refuses it the pod's own (./fence.nix), which answers
#     public names too — and GitLab's and ntfy's addresses are pinned into the pod's hosts file
#     (compose.yaml). With no nsswitch.conf glibc asks DNS first and reads the file only when
#     DNS is unavailable, which a refused query is not: every lookup would fail.
# git needs no config file here: the worker hands every command its settings in the environment
# (src/sbsync/git.py), so the image, the gate's sandbox and a workstation run the same git.
{ pkgs }:
let
  app = import ./app.nix { inherit pkgs; };

  etc = pkgs.runCommand "silverbullet-sync-etc" { } ''
    mkdir -p $out/etc
    printf 'root:x:0:0:root:/root:/bin/sh\nsync:x:1800:1800:silverbullet-sync:/data/home:/bin/sh\n' > $out/etc/passwd
    printf 'root:x:0:\nsync:x:1800:\n' > $out/etc/group
    printf 'passwd: files\ngroup: files\nhosts: files\n' > $out/etc/nsswitch.conf
  '';
in
pkgs.dockerTools.streamLayeredImage {
  name = "silverbullet-sync";
  # tag: omitted on purpose — content-derived (ADR-0075).

  # the files this image names for itself, for checks.silverbullet-sync to read
  passthru = { inherit etc; };

  contents = [
    app.appRoot
    app.python
    pkgs.cacert
    pkgs.bashInteractive # `docker exec` for a person; git runs its credential helper through its own shell
    etc
  ] ++ app.tools;

  extraCommands = ''
    mkdir -p tmp data etc/silverbullet-sync
    chmod 1777 tmp
  '';

  config = {
    User = "1800:1800";
    WorkingDir = "/data";
    Env = [
      "PATH=/bin"
      "HOME=/data/home"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "GIT_SSL_CAINFO=/etc/ssl/certs/ca-bundle.crt"
      "PYTHONUNBUFFERED=1"
      "PYTHONDONTWRITEBYTECODE=1"
    ];
    Cmd = [ "silverbullet-sync" "run" ];
    # The loop's own sign of life: `health` reads the stamp the loop writes into status.json and
    # fails when it is older than twenty minutes (src/sbsync/service.py HEALTH_MAX_AGE). docker's
    # mark from this turns hosts_msa2 red and pages (ADR-0033), so it says one thing only — the
    # loop has stopped moving — and nothing about GitLab or ntfy being reachable. Durations in
    # nanoseconds.
    Healthcheck = {
      Test = [ "CMD" "silverbullet-sync" "health" ];
      Interval = 60000000000;
      Timeout = 15000000000;
      StartPeriod = 120000000000;
      Retries = 3;
    };
  };
}
