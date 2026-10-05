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
  # The loop asks nothing — not GitLab, not the stream — until both hosts are reached by a route
  # of the pod's own. The worker starts in the same second as the sidecar that makes the pod's
  # mesh interface; a request made before it exists leaves by the pod's street, where msa2 drops
  # it (ADR-0068 amendment #4), and the start then cost one and a half to nearly four minutes
  # (src/sbsync/route.py; README, "Reach"). The suite holds that this stays switched on.
  wait_for_interface = true;
  # Public addresses that must NOT accept a connection from the worker's seat. It is to reach the
  # mesh and nothing else (./fence.nix): before every pass the loop asks these, and while one of
  # them answers it syncs nothing and the row says `fence-open`. Addresses, never names — the
  # seat has no resolver — and two of them, run by two parties: a fence that is there refuses
  # both in the same millisecond, and one that is not is seen even when one of them is away.
  off_the_internet = [ "1.1.1.1:443" "9.9.9.9:443" ];
  # the token is offered to this origin and to no other; a vault's repos must sit under it
  credential = {
    inherit origin;
    username = "oauth2";
    token_env = "SILVERBULLET_SYNC_GITLAB_TOKEN";
  };
  vaults = map (v: v // { source = side v.source; twin = side v.twin; }) (import ./vaults.nix);
}
