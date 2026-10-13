# The vaults silverbullet-sync keeps equal with a SilverBullet twin — the one list (ADR-0092).
#
# A vault is two repos on msa2's GitLab, each named here by its path there: `source`, which keeps
# the notes in a folder (`subdir`), and `twin`, whose root is that folder — the repo a SilverBullet
# space is a clone of. A TWIN LIVES IN THE GROUP `silverbullet-twins` AND NOWHERE ELSE: a push
# straight to a twin passes this worker and everything it turns away, so a twin sits where only
# the two SilverBullet accounts write — never beside its vault in `campaigns`, whose group tokens
# hold Maintainer on all of it. hosts/msa2/gitlab-users.nix fails the build on a twin outside
# that group ([[silverbullet-twins-own-group]], ADR-0092 amended 2026-10-13). `label` is the name a conflict's markers and the worker's commit messages
# give that side; `branch` is `main` unless said. `tree`, on a vault that has one, is its
# construction tree: a note, by its path from the vault's root, that the worker draws from the
# other notes in every pass and is the only one to commit (ADR-0092 decision 12). obsidianai
# draws the same note for its runs under the name its profile gives (`construction_tree`,
# app/obsidianai/config/vault-profiles.yaml), and the gate holds the two names to each other.
#
# Nothing else spells a vault's repos. Two files read this list:
#
#   * hosts/msa2/gitlab-users.nix — the worker's account is Maintainer on both repos of every
#     entry, and each repo gets a push webhook to the worker's topic;
#   * config.nix — the worker's own settings, where a path becomes the address it fetches.
#
# So one entry gives a vault its access, its wake-up and its sync in one landing. On msa2 the
# worker's seat may then start before the accounts unit has given it the access: its first pass
# fails, and is tried again a minute later (src/sbsync/service.py). Research was landed in two
# steps instead — access and hooks first, proven from inside the pod, then the sync — because
# it was the first.
#
# What has to be there BEFORE an entry lands is the twin repo itself, made in that group, with a
# `.gitattributes` that routes what the source's routes: the accounts unit fails on a repo that
# does not exist, and that rolls msa2's landing back. A twin without that file has every PDF
# turned away by name. A twin that MOVES is app/silverbullet/README.md, "When a twin moves".
[
  {
    name = "research-de";
    source = {
      project = "campaigns/research-de";
      subdir = "vault";
      label = "research-de";
    };
    twin = {
      project = "silverbullet-twins/research-de-sb";
      label = "SilverBullet";
    };
    tree = "construction-tree.md";
  }
]
