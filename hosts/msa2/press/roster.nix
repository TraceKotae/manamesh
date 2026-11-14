# hosts/msa2/press/roster.nix — the press's repos and boxes, declared once (ADR-0102).
#
# Every part of the press reads this list and none spells a box: the old press named msa2, nas
# and kopia in its code and forgebee and wallbee nowhere (ADR-0102, Context), and one mechanism
# for every box (ADR-0101) starts with one list of them. A box that joins the press is an entry
# here, plus its repo's entry and that repo's read-only token when the repo is new.
#
# Data only: no path of a secret, no store path. `token` names the sops secret that holds the
# repo's read-only deploy token, and `<token>_user` the secret that holds its username; the
# module that reads this file (../press.nix) turns both into paths, so a token nobody declared
# fails the evaluation and not the run.
{
  # The repos part 1 reads, each at `main`: the branch a merge lands on, and the one part 2 will
  # put its own commit on. (msa2, nas and kopia deploy from `deploy`, which the forge's gate
  # moves to `main` after every green pipeline.)
  repos = {
    # msa2's own pull pair, `msa2-deploy-pull` on architecture/manamesh (hosts/msa2/configuration.nix).
    manamesh = {
      url = "https://forge.manamesh.org/architecture/manamesh.git";
      token = "forge_deploy_token";
    };
    # The cache builder's pair, `msa2-nixcache-pull` on manamesh/nixci (hosts/msa2/nixcache.nix,
    # which declares the secret for as long as it builds nixci — until part 1 has its timer).
    nixci = {
      url = "https://gitlab.manamesh.org/manamesh/nixci.git";
      token = "nixcache_token_nixci";
    };
    # `msa2-press-read` (deploy token 8) on manamesh/forgebee, msa2's GitLab — minted 2026-11-14.
    forgebee = {
      url = "https://gitlab.manamesh.org/manamesh/forgebee.git";
      token = "press_token_forgebee";
    };
    # `msa2-press-read` (deploy token 18) on architecture/wallbee, the forge — minted 2026-11-14.
    wallbee = {
      url = "https://forge.manamesh.org/architecture/wallbee.git";
      token = "press_token_wallbee";
    };
  };

  # The boxes, in the press's order (ADR-0102, decision 5): nas, kopia, msa2, then nixci, wallbee,
  # and the forge's box last. Part 1 builds them in this order and part 3 reboots them in it.
  # `attr` defaults to nixosConfigurations.<name>.config.system.build.toplevel.
  boxes = [
    { name = "nas"; repo = "manamesh"; }
    { name = "kopia"; repo = "manamesh"; }
    { name = "msa2"; repo = "manamesh"; }
    { name = "nixci"; repo = "nixci"; }
    { name = "wallbee"; repo = "wallbee"; }
    { name = "forgebee"; repo = "forgebee"; }
  ];
}
