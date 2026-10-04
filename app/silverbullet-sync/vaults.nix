# The vaults silverbullet-sync keeps equal with a SilverBullet twin — the one list (ADR-0092).
#
# A vault is two repos on msa2's GitLab, each named here by its path there: `source`, which keeps
# the notes in a folder (`subdir`), and `twin`, whose root is that folder — the repo a SilverBullet
# space is a clone of. `label` is the name a conflict's markers and the worker's commit messages
# give that side; `branch` is `main` unless said.
#
# Nothing else spells a vault's repos. hosts/msa2/gitlab-users.nix reads this list: the worker's
# account is Maintainer on both repos of every entry, and each repo gets a push webhook to the
# worker's topic. The worker's own settings (config.nix) do NOT read it yet — its list of vaults
# is empty until Research's access and hooks are proven from inside the pod.
#
# What has to be there BEFORE an entry lands is the twin repo itself, with a `.gitattributes`
# that routes what the source's routes: the accounts unit fails on a repo that does not exist,
# and that rolls msa2's landing back.
[
  {
    name = "research-de";
    source = {
      project = "campaigns/research-de";
      subdir = "vault";
      label = "research-de";
    };
    twin = {
      project = "campaigns/research-de-sb";
      label = "SilverBullet";
    };
  }
]
