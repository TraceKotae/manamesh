# silverbullet-sync's settings.
#
# Rendered to JSON (app.nix `configFile`), bound read-only into the pod, and read by the worker's
# own loader, which refuses the whole file on any key it does not know (src/sbsync/config.py).
# The gate reads the same file through the same loader.
#
# The vaults are ./vaults.nix, the one list: it names each repo by its path on GitLab, because
# hosts/msa2/gitlab-users.nix gives the worker's account its access and each repo its push hook
# from the same list. Here a path becomes the address the worker fetches and pushes. `twin_only`
# (default: Library, CONFIG.md, .gitattributes) are the top-level names a twin keeps for itself.
let
  origin = "https://gitlab.manamesh.org";
  # a side of a vault as the worker reads it: its address in place of its path
  side = s: removeAttrs s [ "project" ] // { url = "${origin}/${s.project}.git"; };
in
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
    inherit origin;
    username = "oauth2";
    token_env = "SILVERBULLET_SYNC_GITLAB_TOKEN";
  };
  vaults = map (v: v // { source = side v.source; twin = side v.twin; }) (import ./vaults.nix);
}
