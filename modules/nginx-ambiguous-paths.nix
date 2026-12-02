# modules/nginx-ambiguous-paths.nix — every estate nginx refuses a request whose path, as it was
# sent, nginx would read one way and the program behind it another ([[nginx-ambiguous-paths-refused]];
# ADR-0012's amendment of 2026-12-02).
#
# WHAT WENT WRONG (2026-11-30, [[nginx-path-rules-estate]]). nginx picks a location after decoding
# %XX, resolving `.` and `..` and merging `//`, then hands the request on as it was sent. So a `..`
# or a %2F got past three of the estate's doors: Synapse's admin API, which Matrix's door never
# routes; the model gateway's two allowed paths; SilverBullet's setup wizard. Each door was fixed on
# its own and keeps its own check (checks.matrix-route-refusal, checks.obsidianai-doors,
# checks.silverbullet-proxy-refusal). This rule sits under them, so that a door written later cannot
# fall to the same spellings.
#
# THE RULE (./nginx-ambiguous-paths/refuse-ambiguous-paths.conf): a path, as sent and up to its
# query, with a `.` or `..` segment, a backslash or an encoded slash is answered 400 before a
# location is chosen. The file says which spellings, and which are left alone on purpose.
#   ⚠ SERVER level, and first in each server. nginx takes neither `if` nor `return` at http level
#     (measured on 1.30.8, 2026-12-02), so this cannot load once per nginx the way the page rule
#     does: every server block includes it as its first line, ahead of any `return` of its own.
#
# THE TWO SEATS, each with its refusal:
#   * lane 2 — every server block in a config a pod binds into /etc/nginx opens with
#     `include refuse-ambiguous-paths.conf;`. nginx reads a relative include from the folder of its
#     main config, /etc/nginx, where compose mounts the file from ${NGINX_REFUSE_AMBIGUOUS_PATHS}.
#     modules/service-pod.nix hands the path to the pods that mount it, and refuses a pod with a
#     server that does not open with the line, or with one that does but no mount for the file.
#   * lane 1 — every virtual host of a container whose services.nginx is enabled opens its
#     extraConfig with `include <this rule>/refuse-ambiguous-paths.conf;`; the assertion below
#     refuses one that doesn't.
#
# A DOOR IS EXCUSED only where its own clients are measured to send a refused shape, only from that
# shape's line, and only here, in `excused`, with the measurement. Such a pod mounts the variant built
# below without the encoded-slash line, under the same name, so its config reads like every other.
#
# THE PROOF. The rule is a derivation that exists only if ./nginx-ambiguous-paths/test.sh passes on
# both nginx lines the estate runs (mainline for the lane-2 seats' vendor nginx:alpine, stable for
# lane 1): every walk-around refused, every real path handed on as sent, and an nginx without the
# rule letting every walk-around through. flake.nix's `nginx-ambiguous-paths-refusals` forces each
# seat's refusal.
{ config, lib, pkgs, imagePkgs, ... }:
let
  conf = ./nginx-ambiguous-paths/refuse-ambiguous-paths.conf;
  test = ./nginx-ambiguous-paths/test.sh;
  # Both files, built only once their proof has passed against both nginx lines of the set they are
  # built from. Two copies, one per set ([[images-own-pin]]), as the page rule: the hosts' for the
  # lane-1 containers, the images' for the pods' seats.
  ruleFrom = p: p.runCommand "nginx-refuse-ambiguous-paths"
    { nativeBuildInputs = [ p.curl ]; } ''
    mkdir "$out"
    cp ${conf} "$out/refuse-ambiguous-paths.conf"
    # the excused variant: the same file without its encoded-slash line, and only that line
    grep -v -E '# an encoded slash$' ${conf} > "$out/refuse-ambiguous-paths-but-encoded-slash.conf"
    [ "$(( $(wc -l < ${conf}) - $(wc -l < "$out/refuse-ambiguous-paths-but-encoded-slash.conf") ))" = 1 ] || {
      echo "the excused variant must lack exactly one line, the encoded slash's" >&2
      exit 1
    }
    bash ${test} ${p.nginxMainline}/bin/nginx "$out"
    bash ${test} ${p.nginx}/bin/nginx "$out"
  '';
  rule = ruleFrom pkgs;
  ruleLine = "include ${rule}/refuse-ambiguous-paths.conf;";
in
{
  options.manamesh.nginxAmbiguousPaths = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    default = rule;
    description = ''
      The estate's ambiguous-path rule, from the hosts' package set: a folder holding
      refuse-ambiguous-paths.conf, which every lane-1 virtual host includes first in its
      extraConfig, and its excused variant. Lane-2 pods take nginxAmbiguousPathsPods.
    '';
  };

  options.manamesh.nginxAmbiguousPathsPods = lib.mkOption {
    type = lib.types.package;
    readOnly = true;
    default = ruleFrom imagePkgs;
    description = ''
      The same rule built from the images' package set (`imagePkgs`, flake.nix): lane-2 pods
      receive one of its two files as NGINX_REFUSE_AMBIGUOUS_PATHS (modules/service-pod.nix), so a
      release bump of the hosts leaves their seats as they are.
    '';
  };

  options.manamesh.nginxAmbiguousPathsExcused = lib.mkOption {
    type = lib.types.attrsOf lib.types.str;
    readOnly = true;
    # pod name -> what was measured. Each mounts the variant without the encoded-slash line.
    default = {
      imagegen = ''
        ComfyUI's page writes a workflow's folder into one path segment as %2F on /api/userdata
        (GET, POST and DELETE): 194 requests, all from NixMain, 2026-11-23..2026-12-01 in msa2's
        journal, read 2026-12-02; no other door's clients sent one. The door has no path rule an
        encoded slash could walk past: one location hands every request on as sent.
      '';
    };
    description = ''
      The pods excused from the rule's encoded-slash line, each with what was measured; a door is
      excused only where its own clients are measured to send one (ADR-0012's amendment of
      2026-12-02). Every other line of the rule still holds there.
    '';
  };

  config.assertions = lib.concatLists (lib.mapAttrsToList
    (name: c:
      lib.optionals c.config.services.nginx.enable (lib.mapAttrsToList
        (vhost: v: {
          # Compared as text, as the page rule's assertion does: a regex may not carry a store
          # path's context, and a vhost that includes the rule already depends on it.
          assertion = lib.hasPrefix
            (builtins.unsafeDiscardStringContext ruleLine)
            (builtins.unsafeDiscardStringContext v.extraConfig);
          message = ''
            containers.${name}: its nginx virtual host "${vhost}" does not open with the estate's
            ambiguous-path rule (modules/nginx-ambiguous-paths.nix). Bind
            `pathRule = config.manamesh.nginxAmbiguousPaths;` from the HOST's config at the top of
            the container's file, and start that virtual host's extraConfig with:

                include ''${pathRule}/refuse-ambiguous-paths.conf;
          '';
        })
        c.config.services.nginx.virtualHosts))
    config.containers);
}
