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
  # hello — the canonical MINIMAL pod reference (sidecar + a *separate* nginx terminating
  # the wildcard) AND a live mesh/TLS canary. GitLab (Phase 5.2) is the monolith EXCEPTION
  # (bundled nginx), so hello stays the worked example of the standard H2S pattern that
  # Nextcloud (Phase 6) and friends copy. As a canary it serves a trivial 200 over the mesh,
  # isolating "mesh + split-DNS + wildcard-TLS + pod layer healthy" from any heavy app's
  # health — and is a stable Phase-9 synthetic-probe target that never churns on deploys.
  # Kept ON deliberately; reachable by admin via admin_hello_tcp (netbird/policies.tf).
  sops.secrets."hello_setup_key".sopsFile = ../../secrets/hello.yaml;
  sops.templates."hello-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."hello_setup_key"}";

  manamesh.pods.hello = {
    enable = true; # ON — intentional mesh/TLS canary + the standard-pattern reference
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

  # NVMe homes for the omnibus config/data/logs bind-mounts (Postgres + Gitaly live here), plus the
  # gitlab-runner's writable config dir (persists .runner_system_id across restarts — no UI churn).
  systemd.tmpfiles.rules = [
    "d /var/lib/gitlab 0750 root root -"
    "d /var/lib/gitlab/config 0750 root root -"
    "d /var/lib/gitlab/data 0750 root root -"
    "d /var/lib/gitlab/logs 0750 root root -"
    "d /var/lib/gitlab-runner 0750 root root -"
    "d /var/lib/gitlab-runner/config 0750 root root -"
  ];

  # Reload the pod's bundled nginx when the wildcard renews in place (~day 60) or when the
  # 26.05 minica placeholder is replaced by the real lego cert. A systemd.path watcher fires
  # as ROOT — the acme renew service runs as the unprivileged `acme` user (no docker-socket
  # access) and reloadServices/postRun can't reach into a container. Omnibus runs ONE nginx
  # (verified: `gitlab-ctl status` lists a single `nginx`) serving BOTH the gitlab and registry
  # server blocks, so one `gitlab-ctl hup nginx` reloads the cert for both names. The `registry`
  # runit service is the Go blob server on plaintext 127.0.0.1:5000 — it terminates no TLS and
  # needs no reload.
  systemd.paths.gitlab-cert-reload = {
    wantedBy = [ "multi-user.target" ];
    pathConfig.PathChanged = "/var/lib/acme/manamesh.org/fullchain.pem";
  };
  systemd.services.gitlab-cert-reload = {
    description = "Reload GitLab's bundled nginx (gitlab + registry vhosts) on *.manamesh.org renewal";
    serviceConfig.Type = "oneshot";
    script = ''
      ${pkgs.docker}/bin/docker exec gitlab gitlab-ctl hup nginx || true
    '';
  };

  # gitlab-runner — Phase 5.2b CI runner (ADR-0017/0020): builds custom-service images ROOTLESS
  # (moby/buildkit:rootless; no privileged/dind) and pushes to registry.manamesh.org. Image-build
  # ONLY — a pure GitOps consumer, never in the deploy path. Pod = gitlab-runner agent + sidecar
  # (peer `gitlab-runner`). The agent reaches gitlab.manamesh.org over the mesh (scar_gitlab_runner
  # -> scar_gitlab:443) and uses the docker executor: it mounts the host docker socket to spawn job
  # containers (CONTROL PLANE only — build jobs never get the socket; they build rootless). See
  # app/gitlab-runner/ + ADR-0017 (amended: no socket *in jobs*; runner control-plane socket accepted).
  sops.secrets."gitlab_runner_nb_setup_key".sopsFile = ../../app/gitlab-runner/secrets.yaml;
  sops.secrets."gitlab_runner_token".sopsFile = ../../app/gitlab-runner/secrets.yaml;

  # Sidecar NB_SETUP_KEY (the pod's EnvironmentFile via netbird.keyFile).
  sops.templates."gitlab-runner-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."gitlab_runner_nb_setup_key"}";

  # The runner config.toml with the glrt- auth token injected (replacing __RUNNER_TOKEN__ in the
  # git-tracked app/gitlab-runner/config.toml). Rendered to a FIXED path that the pod bind-mounts
  # READ-ONLY over /etc/gitlab-runner/config.toml — the token never touches git or the Nix store.
  sops.templates."gitlab-runner-config.toml" = {
    path = "/run/secrets/rendered/gitlab-runner-config.toml";
    content = builtins.replaceStrings
      [ "__RUNNER_TOKEN__" ] [ config.sops.placeholder."gitlab_runner_token" ]
      (builtins.readFile ../../app/gitlab-runner/config.toml);
  };

  manamesh.pods.gitlab-runner = {
    enable = true;
    dir = ../../app/gitlab-runner;
    netbird.keyFile = config.sops.templates."gitlab-runner-nb.env".path;
  };
}
