# app/obsidianai-box — the agent box's guest, as the folder a launcher boots (ADR-0095 §1; README.md).
#
# Built from the package set it is handed — msa2's own, the unstable overlay's CLI included — so the
# guest moves with every press and nothing in it is pinned by hand. hosts/msa2/obsidianai-box.nix
# builds it into msa2's system, so the gate builds it with msa2's toplevel; nothing boots it there
# ([[gate-boots-a-vm]]), which is why msa2 runs a self-test of its own (ADR-0095 §9).
#
# The folder: kernel, initrd, store.erofs (this system's closure alone, read-only), cmdline, and
# versions.json — what a run's record names. It keeps nothing else alive in msa2's store: the image
# holds the system, so neither it nor the cmdline that names its init holds a reference to it.
{ pkgs }:
let
  inherit (pkgs) lib;

  toolbox = import ./toolbox.nix { inherit pkgs; };

  # The box's ports on the host's side of the vsock: each door's, and the job's own stream.
  doorPorts = { squid = 3128; gateway = 8081; };
  streamPort = 9100;

  # ADR-0095 §3, read-only in the guest's /etc: the Bash sandbox required and whole — a command it
  # cannot sandbox does not run, and the weaker nested mode is never asked for; hooks and MCP servers
  # from this file alone (it names none); the file tools refused .claude/ and .mcp.json wherever the
  # agent can write — its run's folder, its tree and its conversation's storage. A deny rule holds in
  # every mode, bypassPermissions included, and an Edit rule refuses the Write tool as well (the rig's
  # session 8, T5). bypassPermissions itself stays the worker's flag, as today. The sandbox writes the
  # working folder, its own TMPDIR and /tmp: /tmp is the conversation's own storage (guest.nix), where
  # the rooms' commands kept their scratch files in the container — hundreds of them a month in daily
  # (Daniel, 2026-10-25: "D1 a) as recommended"). Once this file names a write path, no other settings
  # scope may add one, and the paths the CLI protects stay refused inside it.
  settings = {
    allowManagedHooksOnly = true;
    allowManagedMcpServersOnly = true;
    permissions.deny = lib.concatMap (p: [ "Edit(${p})" ]) [
      ".claude/**"
      "**/.claude/**"
      "//work/**/.claude/**"
      "//tree/**/.claude/**"
      "//conv/**/.claude/**"
      "~/.claude/**"
      "~/.claude.json"
      ".mcp.json"
      "**/.mcp.json"
      "//work/**/.mcp.json"
      "//tree/**/.mcp.json"
      "//conv/**/.mcp.json"
    ];
    sandbox = {
      enabled = true;
      failIfUnavailable = true;
      allowUnsandboxedCommands = false;
      filesystem.allowWrite = [ "/tmp" ];   # a plain absolute path here, not a permission rule's //
    };
  };
  managedSettings = pkgs.writeText "obsidianai-box-managed-settings.json" (builtins.toJSON settings);

  # The job: ./job/box_job.py on the guest's own python (not the toolbox's, which is the agent's).
  job = pkgs.runCommand "obsidianai-box-job" { } ''
    install -Dm755 ${./job/box_job.py} $out/bin/obsidianai-box-job
    substituteInPlace $out/bin/obsidianai-box-job \
      --replace-fail '#!/usr/bin/env python3' '#!${pkgs.python3}/bin/python3'
  '';

  # What the self-test holds this guest to: the CLI it was built with, the toolbox's commands and
  # modules, its settings as written above, and its ports.
  expect = pkgs.writeText "obsidianai-box-expect.json" (builtins.toJSON {
    cli = toolbox.cli.version;
    inherit (toolbox) commands modules;
    inherit settings streamPort doorPorts;
  });

  box = { inherit toolbox job managedSettings expect streamPort doorPorts; };

  system = import (pkgs.path + "/nixos/lib/eval-config.nix") {
    system = null;
    specialArgs = { inherit box; };
    modules = [ ./guest.nix { nixpkgs.pkgs = pkgs; } ];
  };
  cfg = system.config;
  toplevel = cfg.system.build.toplevel;

  # The guest's /nix/store: this system's closure and nothing else, one read-only erofs image —
  # nixpkgs' own recipe (nixos/modules/virtualisation/qemu-vm.nix, `useNixStoreImage`) without the
  # registration file, since the guest runs no nix. Uncompressed, as every start was measured. That
  # recipe makes its image at the VM's start; made at build, the image names every path it packs, and
  # msa2's store would keep the closure beside it (5.8 GiB a version where 2.9 is the image) — so its
  # references are dropped, as nixpkgs' own image builders drop theirs (nixos/lib/make-squashfs.nix).
  storeImage = pkgs.runCommand "obsidianai-box-store.erofs"
    {
      nativeBuildInputs = [ pkgs.gnutar pkgs.erofs-utils ];
      closure = pkgs.closureInfo { rootPaths = [ toplevel ]; };
      __structuredAttrs = true;
      unsafeDiscardReferences.out = true;
    } ''
    tar --create --absolute-names --verbatim-files-from \
        --transform 'flags=rSh;s|/nix/store/||' \
        --files-from $closure/store-paths \
      | mkfs.erofs --quiet --force-uid=0 --force-gid=0 \
          -L nix-store -U eb176051-bd15-49b7-9e6b-462e0b467019 -T 0 \
          --hard-dereference --tar=f $out
  '';

  # The guest's command line. Its init is in the image, so the line drops its reference as the image does.
  cmdline = pkgs.runCommand "obsidianai-box-cmdline"
    {
      text = "init=${toplevel}/init ${toString cfg.boot.kernelParams}";
      __structuredAttrs = true;
      unsafeDiscardReferences.out = true;
    } ''
    printf '%s\n' "$text" > $out
  '';

  versions = {
    cli = toolbox.cli.version;
    kernel = cfg.boot.kernelPackages.kernel.version;
    systemd = pkgs.systemd.version;
    monitor = pkgs.cloud-hypervisor.version;
    virtiofsd = pkgs.virtiofsd.version;
    bubblewrap = pkgs.bubblewrap.version;
    python = pkgs.python3.version;
    node = pkgs.nodejs.version;
  };
in
pkgs.runCommand "obsidianai-box-guest"
  {
    passthru = { inherit toplevel storeImage toolbox settings streamPort doorPorts versions; };
  } ''
  mkdir $out
  ln -s ${cfg.system.build.kernel}/${cfg.system.boot.loader.kernelFile} $out/kernel
  ln -s ${cfg.system.build.initialRamdisk}/${cfg.system.boot.loader.initrdFile} $out/initrd
  ln -s ${storeImage} $out/store.erofs
  ln -s ${cmdline} $out/cmdline
  printf '%s\n' ${lib.escapeShellArg (builtins.toJSON versions)} > $out/versions.json
''
