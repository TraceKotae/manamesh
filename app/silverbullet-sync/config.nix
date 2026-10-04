# silverbullet-sync's settings — the one place the list of vaults lives.
#
# Rendered to JSON (app.nix `configFile`), bound read-only into the pod, and read by the worker's
# own loader, which refuses the whole file on any key it does not know (src/sbsync/config.py).
# The gate reads the same file through the same loader.
#
# A vault is two repos on msa2's GitLab: `source`, which keeps the notes in a folder, and `twin`,
# whose root is that folder — the repo a SilverBullet space is a clone of. An entry:
#
#   { name = "research-de";
#     source = { url = "https://gitlab.manamesh.org/campaigns/research-de.git";
#                subdir = "vault"; label = "research-de"; };
#     twin = { url = "https://gitlab.manamesh.org/campaigns/research-de-sb.git";
#              label = "SilverBullet"; };
#   }
#
# `label` is the name a conflict's markers and the worker's commit messages give that side.
# `twin_only` (default: Library, CONFIG.md, .gitattributes) are the top-level names the twin keeps
# for itself. Before an entry lands here, three things exist: the twin repo, with a
# `.gitattributes` that routes what the source's routes; the worker's account as Maintainer on
# both repos (hosts/msa2/gitlab-users.nix); and a push webhook on both to `poke_url`.
{
  state_dir = "/data";
  identity = {
    name = "silverbullet-sync";
    email = "silverbullet-sync@manamesh.org";
  };
  # one topic for every vault: the message is never read, it only wakes a pass over all of them
  poke_url = "https://ntfy.manamesh.org/silverbullet-sync";
  # the look that catches a push no message announced
  sweep_seconds = 3600;
  # the token is offered to this origin and to no other; a vault's repos must sit under it
  credential = {
    origin = "https://gitlab.manamesh.org";
    username = "oauth2";
    token_env = "SILVERBULLET_SYNC_GITLAB_TOKEN";
  };
  # None yet: the worker holds its stream and syncs nothing. Research enters with its twin
  # ([[research-silverbullet]], session 4).
  vaults = [ ];
}
