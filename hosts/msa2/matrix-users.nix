{ lib, pkgs, config, ... }:
# Declarative Matrix ACCOUNTS (ADR-0029) — the nextcloud-users.nix contract ported.
# Mesh reach lives in netbird/groups.tf (acc_matrix.peers), account existence lives
# here — one PR answers both halves of the access matrix (new-user-onboarding.md §5;
# a caller additionally needs acc_livekit, A/V is per-person — ADR-0028).
#
# Boundaries (deliberate, the part that keeps this sane):
#   * ENSURE-EXISTS + ASSERT: creates missing users; re-asserts email-threepid /
#     locked / not-admin on every run. Nothing else.
#   * PASSWORDS ARE NEVER MANAGED. Creation sets a random throwaway; the invite is
#     synapse's own "Forgot password" flow against the asserted email (Mailgun reset
#     mail) — no account secret ever exists in git or sops. Display name is set at
#     creation and then USER-OWNED — never re-asserted.
#   * EMAILS MUST BE UNIQUE PER ACCOUNT (gate lesson 2026-06-12): the reset flow
#     resolves the user BY ADDRESS, so a shared email makes only one account
#     recoverable — the nextcloud-users "duplicates are fine" rule does NOT port.
#     The reset itself needs Element Web/Desktop once (Element X has no reset UI).
#   * NO AUTO-DELETE. Dropping a list entry does nothing; `enabled = false` flips
#     the admin-API `locked` flag — the NON-destructive login block (deactivation
#     strips threepids/tokens and is a manual act, like `occ user:delete`).
#   * Synapse admin = the @svc-admin service principal ONLY (sops password,
#     registered via the registration shared secret on first run, fresh login token
#     per run), declared nowhere in the list below. Every account the list declares,
#     human or bot, is asserted NOT admin on every run — app-admin actions flow
#     through this unit and ./matrix-room-delete.nix; box admin stays on hosts:22
#     (ADR-0013 role split).
#
# Failure posture: any create/assert failure is FATAL (python raises -> unit fails
# -> the deploy loop rolls back). Pod down/not-installed => SKIP, converge on the
# next activation (a failed unit at switch time would trip the rollback for a
# perfectly good deploy — the NC lesson).
let
  users = {
    # Daniel — the only HUMAN at birth (ratified 2026-06-12). Deliberately NOT a
    # synapse admin (the role split above).
    daniel = {
      displayName = "Daniel";
      email = "daniel@example.org";
      enabled = true;
    };
    # obsidianai — the vault-assistant BOT (ADR-0030). NOT an admin since 2026-12-03
    # (ADR-0030's amendment of that date): until then the one exception to the rule
    # above, for its ephemeral rooms' lifecycle, but it makes its rooms and Spaces
    # through the client API, which asks a room's creator for no server right, and
    # msa2 closes its ended rooms, and wipes them a day later, as @svc-admin (./matrix-room-delete.nix). It logs in
    # with a MINTED access token (sops: obsidianai_matrix_access_token, wired into the
    # container) that @svc-admin's admin login mints for it (app/obsidianai/runbook.md),
    # never password login — so its account password stays the standard throwaway and
    # the token is (re)minted out-of-band, not from this entry. Email is a unique
    # placeholder (threepid assert only; the bot never uses the reset flow).
    obsidianai = {
      displayName = "Obsidian AI";
      email = "obsidianai@manamesh.org";
      enabled = true;
    };
    # kestra — the workflow-orchestration BOT (ADR-0041; the n8n successor). A NON-admin service
    # account: kestra FLOWS post to / read estate rooms over the mesh (srv_acc_matrix -> scar_matrix:443),
    # but never touch the admin API, so least privilege. Like obsidianai it logs in with a MINTED access
    # token, never password — that token lands in sops (app/kestra/secrets.yaml: kestra_matrix_access_token)
    # and is surfaced to flows as the Kestra secret SECRET_MATRIX_TOKEN (services.nix), so the password
    # stays the throwaway and the token is minted out-of-band via the admin API. Email is a unique
    # placeholder (threepid assert only; the bot never uses the reset flow). The bot must be INVITED to
    # any room it posts in (a runtime act).
    kestra = {
      displayName = "Kestra";
      email = "kestra@manamesh.org";
      enabled = true;
    };
    # (n8n — workflow-automation bot — RETIRED 2026-06-27 with the n8n service: the entry is
    # dropped here FIRST so the unit's `deactivated:false` assert can't resurrect the account
    # (the yeet precedent below), then the account is deactivated out-of-band via the admin API.)
    # (yeet — the gate's second user — RETIRED 2026-06-12: locked-flip proven
    # live (login probe refused M_USER_LOCKED, the close-out deploy), entry
    # dropped here FIRST because the unit's deactivated:false assert would
    # resurrect a deactivated account, then deactivated manually via the admin
    # API — the destruction act the contract reserves for humans. The @svc-admin
    # principal remains the standing third member of Daniel's gate room: a
    # 2-member room makes classic Element Desktop start LEGACY 1:1 calls that
    # Element X refuses — see app/matrix/README.md §Rooms & calls.)
  };
in
{
  # The service principal's password (minted with the pod secrets, PR-1 provisioning).
  sops.secrets."matrix_svc_admin_password".sopsFile = ../../app/matrix/secrets.yaml;

  systemd.services.matrix-users = {
    description = "Declarative Matrix accounts (ensure-exists + assert; passwords never managed)";
    wantedBy = [ "multi-user.target" ];
    after = [ "docker.service" "manamesh-pod-matrix.service" ];
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true; # changed list => changed unit => re-runs on switch
    };
    script = ''
      # Pod disabled or down: converge on the next activation instead of failing
      # this one (a failed unit at switch time would trip the loop's rollback).
      if [ "$(${pkgs.docker}/bin/docker inspect -f '{{.State.Running}}' matrix-synapse 2>/dev/null)" != true ]; then
        echo "matrix-synapse not running; skipping (re-runs on next switch/boot)"
        exit 0
      fi
      # Wait for a HEALTHY synapse: the first boot runs the full schema migration
      # (~1 min; generous bound so a DR rebuild's first deploy isn't rolled back).
      for i in $(seq 1 150); do
        ${pkgs.docker}/bin/docker exec matrix-synapse python3 -c \
          'import urllib.request as u; u.urlopen("http://127.0.0.1:8008/health", timeout=5)' 2>/dev/null && break
        [ "$i" = 150 ] && { echo "synapse not healthy after 300s" >&2; exit 1; }
        sleep 2
      done
      # Everything below runs INSIDE the pod (loopback admin API — nginx never
      # routes /_synapse/admin; the gitlab-rails-runner shape: pipe a driver into
      # the container's interpreter, stdlib only).
      ${pkgs.docker}/bin/docker exec -i \
        -e MATRIX_SVC_ADMIN_PASSWORD="$(cat ${config.sops.secrets."matrix_svc_admin_password".path})" \
        matrix-synapse python3 - <<'PYEOF'
      import json, os, subprocess, sys, urllib.error, urllib.request

      BASE = "http://127.0.0.1:8008"
      SERVER = "matrix.manamesh.org"
      USERS = json.loads("""${builtins.toJSON users}""")
      SVC_USER = "svc-admin"
      SVC_PASS = os.environ["MATRIX_SVC_ADMIN_PASSWORD"]

      def req(method, path, token=None, body=None):
          r = urllib.request.Request(BASE + path, method=method)
          if token:
              r.add_header("Authorization", "Bearer " + token)
          data = None
          if body is not None:
              data = json.dumps(body).encode()
              r.add_header("Content-Type", "application/json")
          with urllib.request.urlopen(r, data, timeout=30) as resp:
              return json.loads(resp.read() or b"{}")

      def login():
          try:
              return req("POST", "/_matrix/client/v3/login", body={
                  "type": "m.login.password",
                  # m.id.user — the spec's identifier type ("m.user" is 400
                  # "Unknown login identifier type"; quarantined sha 988ee95)
                  "identifier": {"type": "m.id.user", "user": SVC_USER},
                  "password": SVC_PASS,
              })["access_token"]
          except urllib.error.HTTPError as e:
              if e.code in (401, 403):
                  return None
              raise

      tok = login()
      if tok is None:
          # First run: mint the service principal via the registration shared
          # secret (the file render.sh wrote). A later mismatch (sops password
          # drifted) fails register with M_USER_IN_USE -> loud, human fixes sops.
          print("+ svc-admin: registering via the shared secret (first run)")
          secret = open("/rendered/registration_shared_secret").read().strip()
          subprocess.run(
              ["register_new_matrix_user", "-u", SVC_USER, "-p", SVC_PASS,
               "--admin", "-k", secret, BASE],
              check=True, stdout=subprocess.DEVNULL)
          tok = login()
          if tok is None:
              sys.exit("svc-admin registered but login still fails")

      existing = {u["name"] for u in req(
          "GET", "/_synapse/admin/v2/users?from=0&limit=1000&guests=false",
          tok)["users"]}

      for uid, u in USERS.items():
          mxid = "@" + uid + ":" + SERVER
          # PUT v2 is a partial update: omitted fields stay untouched, threepids
          # REPLACE (declared email = the asserted truth). admin is asserted OFF
          # for every declared account on every run, with no per-account flag:
          # @svc-admin, the one admin, is not in USERS (ADR-0029), and the bot's
          # flag went 2026-12-03 (ADR-0030's amendment of that date).
          body = {
              "threepids": [{"medium": "email", "address": u["email"]}],
              "locked": not u["enabled"],
              "deactivated": False,
              "admin": False,
          }
          if mxid in existing:
              print("~ " + uid + " exists (asserting email/locked/not-admin)")
          else:
              print("+ " + uid + ": creating (throwaway password; the invite is "
                    + "the Forgot-password email flow)")
              body["password"] = os.urandom(24).hex()
              body["displayname"] = u["displayName"]
          req("PUT", "/_synapse/admin/v2/users/" + mxid, tok, body)

      req("POST", "/_matrix/client/v3/logout", tok, {})
      print("declared users converged")
      PYEOF
    '';
  };
}
