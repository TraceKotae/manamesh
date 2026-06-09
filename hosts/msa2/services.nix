{ config, pkgs, ... }:
# Service pods that run on msa2 — one `enable` line per service (ADR-0016).
# The pod pattern is proven by app/hello; real services land here from Phase 5.2 on.
# To add one, follow new-service-onboarding.md:
#   manamesh.pods.<svc> = {
#     enable = true;
#     dir = ../../app/<svc>;
#     netbird.keyFile = config.sops.templates."<svc>-nb.env".path;
#   };
{
  # hello — the Phase-1/5.1 spike + reference pod (DNS -> mesh -> nginx -> wildcard).
  # OFF / standby via the canonical pod switch (ADR-0016: a disabled pod has no unit).
  # Flip `enable` to true to re-run it; the sidecar keeps its identity in its nb-state
  # volume, so it reconnects on the same mesh IP without re-enrollment. Its mesh
  # footprint (scar_hello, the setup key, admin_hello_tcp, hello.manamesh.org) stays in
  # netbird/ as standby scaffolding — tear it down once GitLab is the 5.2 baseline.
  sops.secrets."hello_setup_key".sopsFile = ../../secrets/hello.yaml;
  sops.templates."hello-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."hello_setup_key"}";

  manamesh.pods.hello = {
    enable = false; # OFF — flip to true to re-run the spike (see the note above)
    dir = ../../app/hello;
    netbird.keyFile = config.sops.templates."hello-nb.env".path;
  };

  # gitlab — Phase 5.2 image-build + registry engine (ADR-0017/0020). Omnibus monolith
  # (bundled nginx terminates the wildcard; no separate nginx/db container). DB + git repos
  # on NVMe; registry/artifacts/LFS on tank/gitlab NFS; tuned for ~8 users (app/gitlab/).
  #
  # ONE combined env file carries the sidecar's NB_SETUP_KEY *and* the omnibus
  # GITLAB_ROOT_PASSWORD; docker-compose expands ${VAR} per container. This slightly
  # overloads netbird.keyFile (documented as the pod's EnvironmentFile) — a general
  # pods.<svc>.environmentFiles option is the clean refactor once Nextcloud needs it (Phase 6).
  sops.secrets."gitlab_nb_setup_key".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.secrets."gitlab_root_password".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.secrets."gitlab_smtp_password".sopsFile = ../../app/gitlab/secrets.yaml;
  sops.templates."gitlab-pod.env".content = ''
    NB_SETUP_KEY=${config.sops.placeholder."gitlab_nb_setup_key"}
    GITLAB_ROOT_PASSWORD=${config.sops.placeholder."gitlab_root_password"}
    GITLAB_SMTP_PASSWORD=${config.sops.placeholder."gitlab_smtp_password"}
  '';

  manamesh.pods.gitlab = {
    enable = true;
    dir = ../../app/gitlab;
    netbird.keyFile = config.sops.templates."gitlab-pod.env".path;
  };

  # NVMe homes for the omnibus config/data/logs bind-mounts (Postgres + Gitaly live here).
  systemd.tmpfiles.rules = [
    "d /var/lib/gitlab 0750 root root -"
    "d /var/lib/gitlab/config 0750 root root -"
    "d /var/lib/gitlab/data 0750 root root -"
    "d /var/lib/gitlab/logs 0750 root root -"
  ];

  # Reload the pod's bundled nginx (web + registry) when the wildcard renews in place
  # (~day 60) or when the 26.05 minica placeholder is replaced by the real lego cert. A
  # systemd.path watcher fires as ROOT — the acme renew service runs as the unprivileged
  # `acme` user (no docker-socket access) and reloadServices/postRun can't reach into a
  # container. `gitlab-ctl hup nginx` does NOT reload the registry nginx, so do both.
  systemd.paths.gitlab-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.gitlab-cert-reload = {
    description = "Reload GitLab bundled nginx + registry on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec gitlab gitlab-ctl hup nginx || true
      ${pkgs.docker}/bin/docker exec gitlab gitlab-ctl hup registry || true
    '';
  };
}
