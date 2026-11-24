# modules/nginx-page-revalidate.nix — every estate nginx makes a browser ask again before it
# reuses a PAGE, whatever the app behind it says ([[stale-page-shell]]; ADR-0012's 2026-09-17
# amendment).
#
# WHAT WENT WRONG (2026-09-17). ytqueue hung on its loader ("Getting the UI ready") in
# Daniel's browser. YTPTube v2.6.7 served its page with `Cache-Control: public,
# max-age=31536000`, so the browser held the copy it fetched on 2026-09-01 as fresh for a year
# and never asked for it again. The 2026-09-03 press moved the image to v2.7.2, whose build
# renamed every hashed script; the held page asked for scripts that no longer exist (404 in the
# pod's log) and the app never started. Upstream changed its header in v2.7.1, but nothing on
# our side stopped the next app doing the same, and every press can rename an app's scripts
# (update-guide.md: everything autoupdates).
# Measured the same day on the estate's pages: vaultwarden sends max-age=600; hello, kestra,
# status, dndlog, vault, ntfy and map send no Cache-Control at all, which lets a browser reuse
# a page for a tenth of its age since Last-Modified — for hello's store-served page (1970),
# years.
#
# THE RULE (./nginx-page-revalidate/page-revalidate.conf, http level). A navigation, or any
# text/html response, leaves with `Cache-Control: no-cache` unless the app already keeps it
# from reuse (no-store, no-cache, max-age=0) — then it leaves untouched. Hashed assets, API
# calls and media keep the app's own caching: an asset is named by its content, so a stale
# one cannot be asked for. That split is the conventional one (revalidate the page, cache the
# fingerprinted files hard).
#   ⚠ `expires` REPLACES the app's Cache-Control (measured on both nginx lines). The
#     already-strict branch exists for that: without it nextcloud's no-store would leave as
#     a plain no-cache, and its pages would be written to the disk cache.
#   ⚠ What the rule cannot reach: a copy a browser ALREADY holds as fresh is never asked for
#     again, so a page cached before this rule stays until its own lifetime ends or the page is
#     reloaded once. And a restored tab or a back/forward step may show a stored page without
#     asking even under no-cache; a reload fixes that too.
#
# THE TWO SEATS, each with its refusal:
#   * lane 2 — each nginx seat in a compose file mounts the rule into conf.d from
#     ${NGINX_PAGE_REVALIDATE}; modules/service-pod.nix hands the store path to the pods that
#     mount it and refuses a pod whose seats don't.
#   * lane 1 — each container whose services.nginx is enabled has `include <rule>;` in its
#     appendHttpConfig; the assertion below refuses one that doesn't.
#
# THE PROOF. The rule is a derivation that exists only if ./nginx-page-revalidate/test.sh
# passes on both nginx lines the estate runs: mainline (the lane-2 seats run the vendor
# nginx:alpine, which tracks mainline; nixpkgs' nginxMainline is the nearest build) and
# stable (lane 1's services.nginx.package default). flake.nix's
# `nginx-page-revalidate-refusals` forces both refusals.
{ config, lib, pkgs, imagePkgs, ... }:
let
  conf = ./nginx-page-revalidate/page-revalidate.conf;
  test = ./nginx-page-revalidate/test.sh;
  # The rule, built only once its proof has passed against both nginx lines of the set it is built
  # from. Two copies, one per set ([[images-own-pin]]): the hosts' for the lane-1 containers, whose
  # nginx is that set's, and the images' for the pods' seats — whose nginx is the vendor's either way —
  # so a release bump of the hosts recreates no pod's nginx seat for a file whose bytes it left alone.
  ruleFrom = p: p.runCommand "nginx-page-revalidate.conf"
    { nativeBuildInputs = [ p.curl ]; } ''
    bash ${test} ${p.nginxMainline}/bin/nginx ${conf}
    bash ${test} ${p.nginx}/bin/nginx ${conf}
    cp ${conf} $out
  '';
  rule = ruleFrom pkgs;
in
{
  options.manamesh.nginxPageRevalidate = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    default = rule;
    description = ''
      The estate's page rule: an http-level nginx include, built only once its proof has
      passed, from the hosts' package set. Lane-1 containers include it from
      services.nginx.appendHttpConfig; lane-2 pods take nginxPageRevalidatePods.
    '';
  };

  options.manamesh.nginxPageRevalidatePods = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    default = ruleFrom imagePkgs;
    description = ''
      The same page rule built from the images' package set (`imagePkgs`, flake.nix): lane-2
      pods receive it as NGINX_PAGE_REVALIDATE (modules/service-pod.nix), so a release bump of
      the hosts leaves their seats as they are.
    '';
  };

  config.assertions = lib.mapAttrsToList
    (name: c: {
      # Compared as text: hasInfix builds a regex, and a regex may not carry a store path's
      # context. Nothing is lost — a container that includes the rule already depends on it.
      assertion = !c.config.services.nginx.enable
        || lib.hasInfix
          (builtins.unsafeDiscardStringContext "include ${rule};")
          (builtins.unsafeDiscardStringContext c.config.services.nginx.appendHttpConfig);
      message = ''
        containers.${name}: its nginx does not load the estate's page rule
        (modules/nginx-page-revalidate.nix). Bind `pageRule = config.manamesh.nginxPageRevalidate;`
        from the HOST's config at the top of the container's file, and add to its services.nginx:

            appendHttpConfig = "include ''${pageRule};";
      '';
    })
    config.containers;
}
