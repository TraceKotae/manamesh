{ config, ... }:
# Service pods that run on msa2 — one `enable` line per service (ADR-0016).
# The pod pattern is proven by app/hello; real services land here from Phase 5.2 on.
# To add one, follow new-service-onboarding.md:
#   manamesh.pods.<svc> = {
#     enable = true;
#     dir = ../../app/<svc>;
#     netbird.keyFile = config.sops.templates."<svc>-nb.env".path;
#   };
{
  # hello — throwaway pod proving the DNS -> mesh -> nginx -> wildcard chain end to end
  # (Phase 5.1). Its sidecar's NB_SETUP_KEY is a sops secret (msa2 decrypts via its own
  # host key); a template renders it into the EnvironmentFile the pod's sidecar reads.
  sops.secrets."hello_setup_key".sopsFile = ../../secrets/hello.yaml;
  sops.templates."hello-nb.env".content =
    "NB_SETUP_KEY=${config.sops.placeholder."hello_setup_key"}";

  manamesh.pods.hello = {
    enable = true;
    dir = ../../app/hello;
    netbird.keyFile = config.sops.templates."hello-nb.env".path;
  };
}
