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
}
