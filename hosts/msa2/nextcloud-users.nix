{ lib, pkgs, ... }:
# Declarative Nextcloud ACCOUNTS (first-friend decision, 2026-06-11). The user list is
# the other half of the access matrix: mesh reach lives in netbird/groups.tf
# (acc_nextcloud.peers), account existence lives here — one PR answers both
# (new-user-onboarding.md §5).
#
# Boundaries (deliberate, the part that keeps this sane):
#   * ENSURE-EXISTS + ASSERT: creates missing users; re-asserts email / groups /
#     enabled on every run. Nothing else.
#   * PASSWORDS ARE NEVER MANAGED. Creation uses a random throwaway via OC_PASS and
#     fires `occ user:welcome` once — the human sets their own password from the
#     invite link. No account secret ever exists in git or sops. Display name is set
#     at creation and then USER-OWNED (like avatar/password) — never re-asserted.
#   * NO AUTO-DELETE. Dropping a list entry does nothing; `enabled = false` is the
#     declarative kill switch (mirrors the mesh model: revocation declarative,
#     destruction human). `occ user:delete` destroys data and stays a manual act.
#
# Failure posture: create/email/group/enable failures are FATAL (the contract), so a
# broken convergence fails activation and the deploy loop rolls back. The welcome
# mail alone is NON-fatal — an SMTP hiccup must not quarantine a deploy (resend by
# hand: `occ user:welcome <uid>`). The email assert retries once: `occ user:setting`
# has flaked a pg savepoint error with the write persisting (nixmain memory,
# 2026-06-11) — a retry distinguishes flake from real failure.
let
  users = {
    # app-admin (installer-created) — ADOPTED in place: asserted, never recreated,
    # never welcomed (it exists, so the create+invite path is skipped).
    admin = {
      displayName = null; # pre-existing; left untouched
      email = "daniel@example.org";
      groups = [ "admin" ];
      enabled = true;
    };
    # Daniel — personal account. App-ADMIN stays on `admin`, box admin on hosts:22
    # (ADR-0013 role split): the personal account is deliberately unprivileged.
    daniel = {
      displayName = "Daniel";
      email = "daniel@example.org";
      groups = [ ];
      enabled = true;
    };
    # Robin — first friend (mesh side: frd_robin_* peers in acc_nextcloud.peers).
    roberta = {
      displayName = "Roberta";
      email = "roberta@example.org";
      groups = [ ];
      enabled = true;
    };
    # yeet — Daniel-requested secondary account (2026-06-12). Account only, no mesh
    # side: it has no frd_* devices of its own; reach comes from Daniel's existing
    # peers. Invite lands in Daniel's inbox (same address as admin/daniel — the
    # email field is contact, not identity, so duplicates are fine).
    yeet = {
      displayName = "Yeet";
      email = "daniel@example.org";
      groups = [ ];
      enabled = true;
    };
    # Margaret — Daniel's mum, fourth friend (2026-07-11). Mesh side: frd_mum_{phone,laptop}
    # peers in acc_nextcloud.peers (this same PR), two devices (Android phone + NixOS laptop)
    # sharing this one account. Mesh slug is "mum" but the account uid is "margaret" (group slug
    # ≠ account uid — the robin→roberta precedent). Invite → margaret@example.org; she sets her own
    # password from the link (no account secret in git/sops).
    margaret = {
      displayName = "Margaret";
      email = "margaret@example.org";
      groups = [ ];
      enabled = true;
    };
  };

  occ = "${pkgs.docker}/bin/docker exec -u 33 nextcloud-app php occ";
  waitReady = import ./nextcloud-ready.nix { inherit pkgs occ; unit = "nextcloud-users"; };

  ensureUser = uid: u: ''
    uid=${lib.escapeShellArg uid}
    if printf '%s\n' "$existing" | ${pkgs.jq}/bin/jq -e --arg u "$uid" 'has($u)' >/dev/null; then
      echo "~ $uid exists (asserting)"
      created=0
    else
      echo "+ $uid: creating (throwaway password; the invite link sets the real one)"
      pass="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
      ${pkgs.docker}/bin/docker exec -u 33 -e OC_PASS="$pass" nextcloud-app php occ \
        user:add --password-from-env ${
          lib.optionalString (u.displayName != null)
            "--display-name ${lib.escapeShellArg u.displayName}"
        } "$uid"
      created=1
    fi
    ${occ} user:setting "$uid" settings email ${lib.escapeShellArg u.email} \
      || { sleep 2; ${occ} user:setting "$uid" settings email ${lib.escapeShellArg u.email}; }
    ${lib.concatMapStrings (g: ''
      ${occ} group:adduser ${lib.escapeShellArg g} "$uid"
    '') u.groups}
    ${if u.enabled
      then ''${occ} user:enable "$uid" >/dev/null''
      else ''${occ} user:disable "$uid" >/dev/null''}
    if [ "$created" = 1 ]; then
      ${occ} user:welcome "$uid" \
        || echo "WARN: welcome mail for $uid failed — resend: occ user:welcome $uid" >&2
    fi
  '';
in
{
  systemd.services.nextcloud-users = {
    description = "Declarative Nextcloud accounts (ensure-exists + assert; passwords never managed)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" "manamesh-pod-nextcloud.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed list => changed unit => re-runs on switch
    };
    script = ''
      # Pod disabled or down: converge on the next activation instead of failing this
      # one (a failed unit at switch time would trip the deploy loop's rollback).
      if ! ${pkgs.docker}/bin/docker inspect -f '{{.State.Running}}' nextcloud-app 2>/dev/null | grep -q true; then
        echo "nextcloud-app not running; skipping (re-runs on next switch/boot)"
        exit 0
      fi
      # Wait for a READY Nextcloud — the shared predicate + defer posture of every nextcloud
      # reconciler (hosts/msa2/nextcloud-ready.nix): installed AND out of maintenance AND no DB
      # upgrade pending, 600 s (a DR rebuild's first boot runs `maintenance:install` for
      # minutes), and past the budget a DEFER with exit 0 — never a failed unit at switch time,
      # which is what rolled a version move back onto migrated data on 2026-08-17
      # ([[nextcloud-upgrade-rollback-door]]; this unit carried the same `installed == true` loop).
${waitReady}
      existing="$(${occ} user:list --output=json)"
      ${lib.concatStrings (lib.mapAttrsToList ensureUser users)}
      echo "declared users converged"
    '';
  };
}
