/*
  MEASUREMENT 3 — the STATE HANDOVER for vaultwarden's lane-1 migration.

  The pod runs vaultwarden as ROOT (image default) and leaves /var/lib/vaultwarden as
  `0700 root root` with files `-rw-r--r-- root root`. The nixpkgs module instead runs it
  as `users.users.vaultwarden` (isSystemUser, NO uid pinned → dynamically allocated) with
  StateDirectory=vaultwarden, StateDirectoryMode=0700, UMask=0077, and a large hardening
  block including PrivateUsers=true (because USE_SENDMAIL is unset).

  Nothing about that handover is proven, and it is the vault's own data, so:

    A1  what uid/gid does the module actually run as, and is it stable?
    A2  does StateDirectory + a BIND MOUNT interact correctly — does systemd chown the
        host tree through the bind, and recursively or only the top dir?
    A3  does the unit start AT ALL inside nspawn with its full hardening block
        (PrivateUsers, ProtectSystem=strict, MemoryDenyWriteExecute, SystemCallFilter)?
    A4  handed a ROOT-OWNED tree (exactly what the pod leaves), does it start, or does
        the migration need an explicit chown?
    A5  ROLLBACK: after the module has owned the tree, can ROOT still read it — i.e. is
        falling back to the pod safe?
    A6  which version string does 1.37.2 record for upstream's odd
        `2024-03-13_170000_sso_userscascade` dir? (settles whether that migration is
        already applied on the live db, where a raw byte scan could only infer it)
    A7  does /alive answer — the endpoint Gatus' row polls?

  WEB_VAULT_ENABLED is off: the web assets are static files with no bearing on state
  ownership, and leaving them out keeps the measurement fast and focused.
*/
{ pkgs, lib, ... }:

{
  name = "vw-state-ownership";

  nodes.machine = { ... }: {
    virtualisation.memorySize = 4096;
    virtualisation.diskSize = 8192;
    # The container shares the host netns and the state tree is a host bind, so every
    # probe runs host-side — no systemd-run round trip to misread.
    environment.systemPackages = [ pkgs.sqlite pkgs.curl pkgs.openssl ];

    containers.vwtest = {
      autoStart = false;
      privateNetwork = false;

      bindMounts."/var/lib/vaultwarden" = {
        hostPath = "/var/lib/vwstate";
        isReadOnly = false;
      };

      config = { lib, ... }: {
        nixpkgs.pkgs = pkgs;
        system.stateVersion = "25.11";
        networking.useHostResolvConf = lib.mkForce false;

        # The pin under test. app/vaultwarden/container.nix declares exactly this, and
        # hosts/msa2/services.nix pre-owns the host tree to match; if either side moves
        # without the other, the vault's data silently lands under a different uid.
        users.groups.vaultwarden.gid = 1300;
        users.users.vaultwarden = {
          uid = 1300;
          group = "vaultwarden";
          isSystemUser = true;
        };

        services.vaultwarden = {
          enable = true;
          dbBackend = "sqlite";
          config = {
            DOMAIN = "https://vaultwarden.example.org";
            ROCKET_ADDRESS = "127.0.0.1";
            ROCKET_PORT = 8080;
            SIGNUPS_ALLOWED = false;
            WEB_VAULT_ENABLED = false;
          };
        };

        # sqlite for A6; curl for A7.
        environment.systemPackages = [ pkgs.sqlite pkgs.curl ];
      };
    };
  };

  testScript = ''
    def sh(cmd):
        return machine.succeed(cmd).strip()


    def stat_tree():
        return sh("find /var/lib/vwstate -maxdepth 1 -printf '%M %u:%g %f\\n' | sort")

    machine.wait_for_unit("default.target")

    # ---------------------------------------------------------------------- A4 setup
    # Exactly what the pod leaves behind: 0700 root:root, files 0644 root:root.
    with subtest("seed a ROOT-OWNED state tree, the pod's leftover shape"):
        machine.succeed(
            "mkdir -p /var/lib/vwstate",
            "chmod 0700 /var/lib/vwstate",
            "chown root:root /var/lib/vwstate",
            # A REAL key: vaultwarden DECODES rsa_key.pem at startup and exits 1 if it
            # cannot (measured — a text placeholder killed the first run of this test).
            # Mode 0644 root:root mirrors the live tree exactly.
            "openssl genrsa -out /var/lib/vwstate/rsa_key.pem 2048 2>/dev/null",
            "chmod 0644 /var/lib/vwstate/rsa_key.pem",
            "mkdir -p /var/lib/vwstate/icon_cache",
            "chown -R root:root /var/lib/vwstate",
        )
        print("=== BEFORE (pod shape) ===")
        print(stat_tree())

    # ------------------------------------------------------------------- A3 + A4
    with subtest("A3/A4: does the hardened unit start on a root-owned tree?"):
        machine.succeed("systemctl start container@vwtest.service")
        machine.wait_for_unit("container@vwtest.service")
        machine.succeed(
            "timeout 120 bash -c 'until systemctl -M vwtest list-units >/dev/null 2>&1; "
            "do sleep 2; done'"
        )
        rc, _ = machine.execute(
            "timeout 90 bash -c 'until systemctl -M vwtest is-active --quiet "
            "vaultwarden.service; do sleep 3; done'"
        )
        status = machine.execute(
            "systemctl -M vwtest status vaultwarden.service --no-pager -l 2>&1 | sed -n 1,25p"
        )[1]
        jrnl = machine.execute(
            "journalctl -M vwtest -u vaultwarden.service --no-pager -b 2>&1 | tail -40"
        )[1]
        print("=== A3/A4 unit status ===")
        print(status)
        print("=== A3/A4 journal ===")
        print(jrnl)
        if rc != 0:
            print("=== A3/A4 VERDICT: did NOT start on a root-owned tree ===")
        else:
            print("=== A3/A4 VERDICT: STARTED on a root-owned tree ===")

    # ------------------------------------------------------------------------- A1
    with subtest("A1: which uid/gid does the module run as?"):
        pw = machine.execute(
            "grep '^vaultwarden:' /var/lib/nixos-containers/vwtest/etc/passwd"
        )[1].strip()
        print(f"=== A1 container passwd entry: {pw or '<not found>'} ===")
        print("=== A1 unit User/Group as configured ===")
        print(machine.succeed(
            "systemctl -M vwtest show vaultwarden.service -p User -p Group"
        ).strip())
        # The answer that actually decides the migration: which NUMERIC owner ends up on
        # the host tree, since that is what the tmpfiles line must pre-own.
        owners = machine.succeed(
            "find /var/lib/vwstate -printf '%U:%G %p\\n' | sort"
        ).strip()
        print("=== A1 numeric owner of the state tree, host-side ===")
        print(owners)
        # THE assertion: a pinned uid, not an allocation. Unpinned, the container grabbed
        # 997/995 — which on msa2 is sshd/systemd-coredump (measured 2026-08-29).
        for line in owners.splitlines():
            ug = line.split()[0]
            assert ug == "1300:1300", (
                f"state is owned by {ug}, not the pinned 1300:1300 — an allocation "
                f"would land the vault inside another service's uid:\n{owners}"
            )
        print("=== A1 VERDICT: every path owned by the PINNED 1300:1300 ===")

    # ------------------------------------------------------------------------- A2
    with subtest("A2: what did StateDirectory do to the HOST tree through the bind?"):
        after = stat_tree()
        print("=== AFTER (host view) ===")
        print(after)
        deep = sh("find /var/lib/vwstate -printf '%M %u:%g %p\\n' | sort")
        print("=== AFTER (recursive, host view) ===")
        print(deep)

    # ------------------------------------------------------------------- A6 + A7
    with subtest("READY: wait for /alive, not for is-active"):
        rc, _ = machine.execute(
            "timeout 120 bash -c 'until curl -fsS -m 5 http://127.0.0.1:8080/alive "
            ">/dev/null 2>&1; do sleep 2; done'"
        )
        print(f"=== READY: /alive answering (rc={rc}) ===")
        assert rc == 0, "vaultwarden never became ready — see the journal above"

    with subtest("A6: which version does 1.37.2 record for the odd migration dir?"):
        rc, out = machine.execute(
            "sqlite3 -readonly /var/lib/vwstate/db.sqlite3 "
            "'select version from __diesel_schema_migrations order by version;'"
        )
        print(f"=== A6 applied migrations (rc={rc}), count={len(out.split())} ===")
        print(out)
        print("=== A6 the odd one: is 2024-03-13_170000 recorded, and how? ===")
        print(machine.execute(
            "sqlite3 -readonly /var/lib/vwstate/db.sqlite3 "
            "\"select version from __diesel_schema_migrations where version like '20240313%';\""
        )[1])

    with subtest("A7: does /alive answer?"):
        rc, out = machine.execute("curl -fsS -m 10 http://127.0.0.1:8080/alive")
        print(f"=== A7 /alive rc={rc}: {out.strip()} ===")
        assert rc == 0, "/alive did not answer — the Gatus row would red"

    # ------------------------------------------------------------------------- A5
    with subtest("A5: ROLLBACK — can root still read what the module owns?"):
        machine.succeed("systemctl stop container@vwtest.service")
        rc, out = machine.execute("head -c 16 /var/lib/vwstate/db.sqlite3 | od -c | sed -n 1p")
        print(f"=== A5 root reads the db (rc={rc}): {out.strip()} ===")
        assert rc == 0, "ROOT COULD NOT READ THE VAULT DB — rollback to the pod is NOT safe"
        rc2, out2 = machine.execute("cat /var/lib/vwstate/rsa_key.pem")
        print(f"=== A5 root reads rsa_key.pem (rc={rc2}): {out2.strip()} ===")
        assert rc2 == 0, "ROOT COULD NOT READ THE JWT KEY — rollback to the pod is NOT safe"
        print("=== A5 VERDICT: root reads everything — pod rollback is safe ===")
  '';
}
