/*
  THE STATE HANDOVER + MODULE-UNIT PROOF for ntfy's lane-1 migration
  ([[service-shape-migrate-ntfy]]) — the vw-state-ownership questions, re-asked for the
  two variables that pod did not have:

  The pod ran ntfy as ROOT (image default) and leaves /var/lib/ntfy as `0700 root root`.
  The nixpkgs module instead runs `ntfy serve -c <store server.yml>` with
  DynamicUser=true PLUS a uid-less static `ntfy-sh` user, StateDirectory=ntfy-sh
  (pointing at /var/lib/ntfy-sh — NOT our tree), ProtectSystem=full and a hardening
  block. Unlike vaultwarden, StateDirectory will never chown our tree: the host tmpfiles
  `Z` line is the ONE re-own mechanism (hosts/msa2/services.nix), mirrored here verbatim.

    N1  does the tmpfiles d+Z pair re-own a root-owned live tree, files included —
        the real cutover mechanism, fired the way a switch fires it?
    N2  does the hardened unit start AT ALL inside nspawn with DynamicUser=true, and
        does the PINNED static 1400 win over the dynamic allocation
        (systemd.exec(5): a statically allocated user of the configured name is used)?
    N3  does the unit WRITE through the bind — session 10's three-halves question
        (ownership, mount, sandbox): the module's explicit ProtectSystem=full should
        keep /var writable where DynamicUser alone would imply strict; this test is
        the proof, the comment is not.
    N4  /v1/health answers healthy:true — the exact probe Gatus's row polls.
    N5  a publish/poll round trip works, and the POD's config survived translation:
        a 10K body publishes (the 4K default would 400 it — message-size-limit 128K is
        LIVE), a >128K body is refused, and an attachment upload is refused
        (attachment-cache-dir "" overrode the module's enabling mkDefault).
    N6  ROLLBACK: after the module has owned the tree, can ROOT still read it — i.e.
        is falling back to the pod generation safe?

  The container here carries the same ntfy-sh config as app/ntfy/container.nix minus
  nginx and netbird (the mold's proven members): privateNetwork=false so every probe
  runs host-side against the shared loopback, the vw pattern. The package is the
  UNSTABLE ntfy-sh passed in from flake.nix — the same 2.27.0 the estate ships
  (fromUnstable), not stable's 2.26.0.
*/
{ ntfySh }:
{ pkgs, lib, ... }:

{
  name = "ntfy-state-ownership";

  nodes.machine = { ... }: {
    virtualisation.memorySize = 2048;
    virtualisation.diskSize = 4096;
    environment.systemPackages = [ pkgs.curl ];

    # The REAL chown mechanism, verbatim shape from hosts/msa2/services.nix: `d`
    # pre-owns the top dir, `Z` re-owns the live tree (mode `-`, so it re-owns without
    # rewriting file modes).
    systemd.tmpfiles.rules = [
      "d /var/lib/ntfystate 0700 1400 1400 -"
      "Z /var/lib/ntfystate - 1400 1400 -"
    ];

    containers.ntfytest = {
      autoStart = false;
      privateNetwork = false;

      bindMounts."/var/lib/ntfy" = {
        hostPath = "/var/lib/ntfystate";
        isReadOnly = false;
      };

      config = { lib, ... }: {
        nixpkgs.pkgs = pkgs;
        system.stateVersion = "25.11";
        networking.useHostResolvConf = lib.mkForce false;

        # The pin under test — app/ntfy/container.nix declares exactly this, and
        # hosts/msa2/services.nix pre-owns the host tree to match. The module's own
        # user is uid-less and its unit is DynamicUser=true; the static number must win.
        users.groups.ntfy-sh.gid = 1400;
        users.users.ntfy-sh.uid = 1400;

        # The sandbox door, exactly as app/ntfy/container.nix declares it. The first run
        # of this test ran WITHOUT it and the unit died in 184 ms — "FATAL cannot create
        # schema version table: attempt to write a readonly database": DynamicUser's
        # strict wall held against the module's own explicit ProtectSystem=full. That
        # red IS this test's N3 sad path, forced by history; the line below is the fix
        # the production container ships (hub's session-10 class, caught pre-merge).
        systemd.services.ntfy-sh.serviceConfig.ReadWritePaths = [ "/var/lib/ntfy" ];

        services.ntfy-sh = {
          enable = true;
          package = ntfySh;
          # app/ntfy/container.nix's settings block, fixture base-url (no TLS/nginx
          # here — identity only).
          settings = {
            base-url = "https://ntfy.example.org";
            listen-http = "127.0.0.1:2586";
            behind-proxy = true;
            cache-file = "/var/lib/ntfy/cache.db";
            cache-duration = "12h";
            auth-file = "/var/lib/ntfy/user.db";
            auth-default-access = "read-write";
            attachment-cache-dir = "";
            message-size-limit = "128K";
            log-level = "info";
          };
        };
      };
    };
  };

  testScript = ''
    def sh(cmd):
        return machine.succeed(cmd).strip()


    def owners():
        return sh("find /var/lib/ntfystate -printf '%U:%G %M %p\\n' | sort")

    machine.wait_for_unit("default.target")
    print("=== package under test: " + sh("${ntfySh}/bin/ntfy --version") + " ===")

    # ---------------------------------------------------------------------- N1 setup
    # Exactly what the pod leaves behind: 0700 root:root dir, 0644 root:root files.
    # 0-byte db files: a valid "new" state for sqlite, so the unit must chown-then-open
    # them — content continuity is trivially safe (chown never touches bytes).
    with subtest("seed a ROOT-OWNED state tree, the pod's leftover shape"):
        machine.succeed(
            "mkdir -p /var/lib/ntfystate",
            "touch /var/lib/ntfystate/cache.db /var/lib/ntfystate/user.db",
            "chmod 0644 /var/lib/ntfystate/cache.db /var/lib/ntfystate/user.db",
            "chown -R 0:0 /var/lib/ntfystate",
            "chmod 0700 /var/lib/ntfystate",
        )
        print("=== BEFORE (pod shape) ===")
        print(owners())

    # ------------------------------------------------------------------------- N1
    with subtest("N1: the tmpfiles d+Z pair re-owns the live tree, files included"):
        machine.succeed("systemd-tmpfiles --create")
        after = owners()
        print("=== AFTER systemd-tmpfiles --create (the switch's activation) ===")
        print(after)
        for line in after.splitlines():
            ug = line.split()[0]
            assert ug == "1400:1400", (
                f"the Z line left {line!r} — the cutover would hand the unit a tree "
                f"it cannot write"
            )
        # mode `-` must NOT have rewritten file modes (0644 stays 0644).
        assert "-rw-r--r--" in after, f"file modes were rewritten:\n{after}"

    # ------------------------------------------------------------------- N2 + N3
    with subtest("N2: the hardened DynamicUser unit starts, and the static 1400 wins"):
        machine.succeed("systemctl start container@ntfytest.service")
        machine.wait_for_unit("container@ntfytest.service")
        machine.succeed(
            "timeout 120 bash -c 'until systemctl -M ntfytest list-units >/dev/null 2>&1; "
            "do sleep 2; done'"
        )
        rc, _ = machine.execute(
            "timeout 90 bash -c 'until systemctl -M ntfytest is-active --quiet "
            "ntfy-sh.service; do sleep 3; done'"
        )
        status = machine.execute(
            "systemctl -M ntfytest status ntfy-sh.service --no-pager -l 2>&1 | head -25"
        )[1]
        jrnl = machine.execute(
            "journalctl -M ntfytest -u ntfy-sh.service --no-pager -b 2>&1 | tail -40"
        )[1]
        print("=== N2 unit status ===")
        print(status)
        print("=== N2 journal ===")
        print(jrnl)
        assert rc == 0, "ntfy-sh.service never became active inside nspawn — see above"
        print("=== N2 unit user knobs as configured ===")
        print(machine.succeed(
            "systemctl -M ntfytest show ntfy-sh.service -p User -p DynamicUser -p UID -p GID"
        ).strip())
        pw = machine.execute(
            "grep '^ntfy-sh:' /var/lib/nixos-containers/ntfytest/etc/passwd"
        )[1].strip()
        print(f"=== N2 container passwd entry: {pw or '<not found>'} ===")
        assert ":1400:" in pw, f"static ntfy-sh is not uid 1400 in the container: {pw!r}"

    with subtest("READY: wait for /v1/health, not for is-active"):
        rc, _ = machine.execute(
            "timeout 120 bash -c 'until curl -fsS -m 5 http://127.0.0.1:2586/v1/health "
            ">/dev/null 2>&1; do sleep 2; done'"
        )
        assert rc == 0, "ntfy never became ready — see the journal above"

    # ------------------------------------------------------------------------- N4
    with subtest("N4: /v1/health says healthy — the Gatus row's exact probe"):
        out = sh("curl -fsS -m 10 http://127.0.0.1:2586/v1/health")
        print(f"=== N4 /v1/health: {out} ===")
        assert '"healthy":true' in out.replace(" ", ""), f"not healthy: {out!r}"

    # ------------------------------------------------------------------- N3 + N5
    with subtest("N5: publish/poll round trip — the unit WRITES through the bind"):
        sh("curl -fsS -m 10 -d hello-from-the-cutover http://127.0.0.1:2586/cutover")
        out = sh("curl -fsS -m 10 'http://127.0.0.1:2586/cutover/json?poll=1'")
        print(f"=== N5 poll: {out} ===")
        assert "hello-from-the-cutover" in out, f"published message not readable: {out!r}"
        tree = owners()
        print("=== N3 tree after a real write (host view) ===")
        print(tree)
        for line in tree.splitlines():
            ug = line.split()[0]
            assert ug == "1400:1400", (
                f"the unit's writes landed under a foreign uid: {line!r} — the "
                f"allocation trap, or a sandbox rewrote ownership"
            )

    with subtest("N5: message-size-limit 128K is LIVE (the 4K default would 400)"):
        machine.succeed(
            "head -c 10240 /dev/zero | tr '\\0' 'a' > /tmp/msg10k",
            "head -c 200000 /dev/zero | tr '\\0' 'a' > /tmp/msg200k",
        )
        code = sh(
            "curl -s -o /dev/null -w '%{http_code}' -m 10 "
            "--data-binary @/tmp/msg10k http://127.0.0.1:2586/cutover"
        )
        print(f"=== N5 10K publish -> {code} ===")
        assert code == "200", f"a 10K body was refused ({code}) — the 128K cap did not land"
        code = sh(
            "curl -s -o /dev/null -w '%{http_code}' -m 10 "
            "--data-binary @/tmp/msg200k http://127.0.0.1:2586/cutover"
        )
        print(f"=== N5 200K publish -> {code} ===")
        assert code != "200", "a 200K body passed — no size cap is active at all"

    with subtest("N5: attachments are OFF, as the pod had them"):
        rendered = sh(
            "cat $(systemctl -M ntfytest show ntfy-sh.service -p ExecStart --value "
            "| grep -o '/nix/store/[^ ;]*server.yml')"
        )
        print("=== N5 rendered server.yml ===")
        print(rendered)
        for line in rendered.splitlines():
            if line.startswith("attachment-cache-dir"):
                assert "/var/lib" not in line, (
                    f"the module's mkDefault survived — attachments would be ON: {line!r}"
                )
        rc, out = machine.execute(
            "curl -s -m 10 -T /tmp/msg10k "
            "'http://127.0.0.1:2586/cutover?filename=blob.bin'"
        )
        code = sh(
            "curl -s -o /dev/null -w '%{http_code}' -m 10 -T /tmp/msg10k "
            "'http://127.0.0.1:2586/cutover?filename=blob.bin'"
        )
        print(f"=== N5 attachment upload -> {code}: {out.strip()} ===")
        assert code != "200", f"an attachment upload was ACCEPTED ({code}) — attachments are on"

    # ------------------------------------------------------------------------- N6
    with subtest("N6: ROLLBACK — root still reads what the module owns"):
        machine.succeed("systemctl stop container@ntfytest.service")
        rc, out = machine.execute("head -c 16 /var/lib/ntfystate/cache.db | od -c | head -1")
        print(f"=== N6 root reads cache.db (rc={rc}): {out.strip()} ===")
        assert rc == 0, "ROOT COULD NOT READ THE CACHE — rollback to the pod is NOT safe"
        print("=== N6 final tree ===")
        print(owners())
  '';
}
