{ ... }:
# Service pods that run on msa2 — one `enable` line per service (ADR-0016).
# The pod pattern is proven by app/hello (Phase 1 gate); real services land here
# from Phase 5 (GitLab) on. To add one, follow new-service-onboarding.md:
#   manamesh.pods.<svc> = {
#     enable = true;
#     dir = ../../app/<svc>;
#     netbird.keyFile = config.sops.secrets."netbird/<svc>".path;   # Phase 3+
#   };
{
  manamesh.pods = { };
}
