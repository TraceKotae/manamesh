# modules/own-resolver.nix — what this repo hands estate-lib's own-resolver.nix: the addresses, since
# estate-lib holds none (its README, «The rules»; ADR-0096). The resolver itself — unbound behind
# resolved, NetBird's names alone keeping a public fallback, the line in the deploy health check, the
# refusals — is estate-lib's own-resolver.nix, and its header says how it works (ADR-0105). Imported
# beside it on every host (flake.nix) and in every lane-1 container (app/<svc>/container.nix); each
# turns it on with `manamesh.ownResolver.enable` (modules/base.nix for the hosts).
{
  manamesh.ownResolver = {
    # unbound listens on the box's own loopback alone, and resolved asks it there; no container
    # reaches it (ADR-0068).
    loopback = "127.0.0.1";
    loopbackBlock = "127.0.0.0/8";
    # NetBird's names, when unbound does not answer: Google and Quad9's filtered resolver, which pass
    # the house's /24 on, so a relay drawn through them is Frankfurt too (Daniel, 2026-11-29:
    # "as recommended."; ADR-0105, decision 2).
    netbirdFallback = [ "8.8.8.8" "9.9.9.11" ];
  };
}
