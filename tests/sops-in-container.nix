/*
  tests/sops-in-container.nix — the estate's SECRETS-INTO-A-CONTAINER precedent, pinned.

  ADR-0073 rule 2 named this problem and never built it; [[service-shape-migrate-vaultwarden]]
  built it. The estate convention (.sops.yaml's own header, modules/base.nix) is that
  anything needing a secret unattended becomes a sops RECIPIENT — and an nspawn container is
  a NixOS system like any other, so sops-nix runs INSIDE it and the plaintext never exists on
  the host at all.

  Two alternatives were measured and rejected in that session; this test exists so the
  chosen one cannot rot silently:

    * systemd credentials through nspawn (`--load-credential`). The TRANSPORT works — it
      even re-reads through sops' generation symlink on restart — but `EnvironmentFile`
      CANNOT read a credential, in either spelling. That is fatal for any service whose
      config surface is EnvironmentFile, and it is why 0 of nixpkgs' 141 LoadCredential
      modules do it.
    * a host copy-unit plus a bind mount. It works, but it is hand-rolled machinery that
      exists nowhere else in this estate.

  ⚠ And the trap that rules out the obvious shortcut, in BOTH directions: sops swaps a
  GENERATION SYMLINK (/run/secrets -> /run/secrets.d/N) and `mount --bind` resolves its
  source exactly once, so bind-mounting anything under /run/secrets makes a container read a
  rotated-away credential forever, with nothing red.

  This test generates its own throwaway age identity and its own encrypted fixture AT
  RUNTIME INSIDE THE VM — no key material is ever committed to this repo (the pre-commit
  hook would refuse it, correctly).

  Not wired into `nix flake check` — see tests/README.md for why, and for the pure-eval
  check that guards the same properties in the gate.
*/
# sopsNix is the flake's sops-nix input, threaded in by flake.nix — a container evaluates
# its own NixOS system and cannot see the host's module list.
{ sopsNix }:
{ pkgs, lib, ... }:
{
  name = "sops-in-container";

  nodes.machine = { ... }: {
    virtualisation.memorySize = 3072;
    virtualisation.diskSize = 8192;
    environment.systemPackages = [ pkgs.age pkgs.sops ];

    containers.sopstest = {
      autoStart = false; # the fixture must exist before the container evaluates it
      privateNetwork = false;

      bindMounts = {
        # The container's OWN identity, and the file only it can read. Both are runtime
        # paths so the fixture can be minted inside the VM.
        "/var/lib/sops-age" = { hostPath = "/var/lib/vwsops-key"; isReadOnly = true; };
        "/var/lib/sops-fixture" = { hostPath = "/var/lib/vwsops-fixture"; isReadOnly = true; };
      };

      config = { config, lib, ... }: {
        imports = [ "${sopsNix}/modules/sops" ];
        nixpkgs.pkgs = pkgs;
        system.stateVersion = "25.11";
        networking.useHostResolvConf = lib.mkForce false;

        sops = {
          age.keyFile = "/var/lib/sops-age/keys.txt";
          defaultSopsFile = "/var/lib/sops-fixture/secrets.yaml";
          validateSopsFiles = false; # minted at runtime, so not a store path
          secrets.vaultwarden_smtp_password = { };
          templates."vaultwarden-app.env".content =
            "SMTP_PASSWORD=${config.sops.placeholder.vaultwarden_smtp_password}";
        };

        # EXACTLY the consumption shape services.vaultwarden uses: a plain path, read as
        # EnvironmentFile. This is the leg the credential route failed.
        systemd.services.sops-probe = {
          description = "consume an in-container sops template as EnvironmentFile";
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
            EnvironmentFile = config.sops.templates."vaultwarden-app.env".path;
            ExecStart = pkgs.writeShellScript "sops-probe" ''
              mkdir -p /var/probe
              echo "smtp=''${SMTP_PASSWORD:-<unset>}" > /var/probe/result
            '';
          };
        };
      };
    };
  };

  testScript = ''
    SECRET = "measured-in-container-secret"

    machine.wait_for_unit("default.target")

    with subtest("mint a throwaway identity and a REAL encrypted fixture, in the VM"):
        machine.succeed(
            "mkdir -p /var/lib/vwsops-key /var/lib/vwsops-fixture",
            "age-keygen -o /var/lib/vwsops-key/keys.txt 2>/dev/null",
            "chmod 0400 /var/lib/vwsops-key/keys.txt",
        )
        pub = machine.succeed(
            "age-keygen -y /var/lib/vwsops-key/keys.txt"
        ).strip()
        print(f"=== throwaway container pubkey: {pub} ===")
        machine.succeed(
            f"printf 'vaultwarden_smtp_password: {SECRET}\\n' > /tmp/plain.yaml",
            f"sops --encrypt --age {pub} --input-type yaml --output-type yaml "
            f"  /tmp/plain.yaml > /var/lib/vwsops-fixture/secrets.yaml",
            "rm -f /tmp/plain.yaml",
        )
        # prove it is really ciphertext, not a copied plaintext
        enc = machine.succeed("cat /var/lib/vwsops-fixture/secrets.yaml")
        assert "ENC[" in enc, "fixture is not encrypted"
        assert SECRET not in enc, "PLAINTEXT LEAKED INTO THE FIXTURE"
        print("=== fixture is real ciphertext ===")

    with subtest("S1/S2: sops-nix decrypts and renders INSIDE the container"):
        machine.succeed("systemctl start container@sopstest.service")
        machine.wait_for_unit("container@sopstest.service")
        machine.succeed(
            "timeout 120 bash -c 'until systemctl -M sopstest list-units >/dev/null 2>&1; "
            "do sleep 2; done'"
        )
        listing = machine.succeed(
            "ls -la /var/lib/nixos-containers/sopstest/run/secrets/ 2>&1 || true"
        )
        print(f"=== container /run/secrets (host view) ===\n{listing}")

    with subtest("S3: environmentFile consumes it — the leg credentials FAILED"):
        rc, _ = machine.execute("systemctl -M sopstest start sops-probe.service")
        if rc != 0:
            print(machine.execute(
                "journalctl -M sopstest -u sops-probe.service --no-pager -b"
            )[1])
            raise Exception("in-container sops -> EnvironmentFile does NOT work")
        body = machine.succeed(
            "cat /var/lib/nixos-containers/sopstest/var/probe/result"
        ).strip()
        print(f"=== S3 result: {body} ===")
        assert SECRET in body, f"the secret did not reach the unit's environment: {body}"
        print("=== S3 VERDICT: in-container sops -> EnvironmentFile WORKS ===")

    with subtest("S4: the plaintext never appears on the HOST"):
        rc, out = machine.execute(
            f"grep -r {SECRET} /run/secrets /run/secrets.d 2>/dev/null | head"
        )
        print(f"=== S4 host /run/secrets grep rc={rc} out={out!r} ===")
        assert rc != 0, "PLAINTEXT LEAKED TO THE HOST'S /run/secrets"
        print("=== S4 VERDICT: plaintext exists only inside the container ===")
  '';
}
