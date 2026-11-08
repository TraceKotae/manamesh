# The agent box's guest (ADR-0095 §1, §3): a small NixOS that boots, runs ONE job as the agent's
# user and powers off. Built from msa2's own package set (./default.nix), so its kernel is the one
# msa2 runs and its CLI the one the assistant's container runs; a press moves it like every image.
# The rig's guest (app/obsidianai/tools/rig/nix/guest.nix) is where every line below was measured.
#
# What the monitor gives it, and nothing else (hosts/msa2/obsidianai-box/launcher.py):
#   * a read-only disk, /dev/vda: an erofs image of this system's closure alone, mounted as
#     /nix/store — the guest never sees msa2's store;
#   * four shared folders: `work`, at /work — the run's own (its request, its doors' credentials, a
#     turn's prompt), in msa2's memory and gone with the run; `tree`, at /tree — the copy of the
#     vault the run works on (ADR-0095 §2), on msa2's disk, handed back to the worker as data when the
#     job runs to its end and parked otherwise; `conv`, at /conv — the conversation's storage
#     (Daniel, 2026-10-13: "only persistent storage in a conversation, /tmp included"), holding the
#     agent's home (/conv/home) and its /tmp (/conv/tmp, bound over the root's); and `ro`, at /ro —
#     the copy of a chat room's read-only mounts, which msa2's share daemon will not let the guest
#     write (empty for a profile with none). The root is memory; nothing else the agent writes outlives
#     the guest;
#   * before the job, root binds each of the run's mounts (/work/request.json's `mounts`) from /ro onto
#     the empty folder of the tree the launcher made for it — `vault/_infra`, say — read-only, so the
#     agent reads the room's second repository where its prompt says it is and writes none of it
#     ([[obsidianai-box-readonly-mounts]]). A mount that cannot be made powers the guest off before its
#     job starts, and the launcher calls that a box it could not give;
#   * a vsock. There is no network card. 127.0.0.1:3128 is handed to squid over it (the way out,
#     port 3128 of CID 2, the host) and 127.0.0.1:8081 to the gateway that holds the token (port
#     8081) — the shape Claude Code's deployment guide gives for a VM. A door the launcher gives no
#     end on the host refuses every connection: a headless lane's box has no way out.
#   * The job's own stream: it connects to the host's port `box.streamPort` itself, says it has
#     started, waits for the launcher's go (its doors' credentials are live) and writes its lines
#     there, which the launcher hands on to whoever asked for the run.
#
# The job is ./job/box_job.py, started as uid 1000 once the shares are up; when it ends, however
# it ends, the guest powers off, and the monitor's exit is the run's end. How the unit ended is
# written to /work/job.exit by the unit itself (ExecStopPost), so it is there when the job could
# not write it. The unit does not REQUIRE the shares (no WorkingDirectory=): a unit whose
# dependency failed is never started, so it never fails, and the guest would sit at its login
# target until the launcher's clock ended it (measured 2026-10-13). Ordered after the mounts and
# started regardless, it fails on a job that cannot connect, and the guest powers off.
#
# What makes its start short (the rig, NixMain and msa2, 2026-10-13 to 10-23): TERM=dumb — systemd
# asks a console for its size and waits for an answer a file never gives (5.4 s as first built);
# no mount unit between the basics and the job, the shares mounted in the initrd; no setuid
# wrappers, which bubblewrap does not need. 2.6–3.2 s from the monitor's exec to the job on msa2.
{ lib, pkgs, modulesPath, box, ... }:
{
  imports = [
    (modulesPath + "/profiles/minimal.nix")
    (modulesPath + "/profiles/headless.nix")
  ];

  system.stateVersion = "26.05";
  networking.hostName = "box";

  # ── boot: the monitor loads the kernel and the initrd itself, so there is no loader ──
  boot.loader.grub.enable = false;
  boot.initrd.systemd.enable = true;
  boot.initrd.includeDefaultModules = false;
  # virtiofs is both shares' filesystem: the systemd initrd loads it from this list when it mounts
  # them. Without it the initrd's mount of /work fails and stage 2 mounts it instead, silently —
  # measured at kernel 6.18.57 (the rig's session 9). erofs comes with the root device.
  boot.initrd.availableKernelModules = [ "virtio_pci" "virtio_blk" "virtiofs" ];
  boot.kernelModules = [ "vmw_vsock_virtio_transport" ];
  # panic=0, after the headless profile's panic=1: a guest that panics stays down with the reason
  # on its console, where rebooting would bring it back to shares whose daemons left with the first
  # boot; the launcher's start limit ends a guest that never starts its job.
  boot.kernelParams = [ "console=ttyS0" "TERM=dumb" "panic=0" ];

  fileSystems."/" = {
    device = "tmpfs";
    fsType = "tmpfs";
    options = [ "mode=0755" "size=50%" ];
  };
  fileSystems."/nix/store" = {
    device = "/dev/vda";
    fsType = "erofs";
    options = [ "ro" ];
  };
  # nofail: the release's initrd goes on without a share (the header says what then ends the guest)
  fileSystems."/work" = {
    device = "work";
    fsType = "virtiofs";
    options = [ "nofail" ];
    neededForBoot = true;
  };
  fileSystems."/conv" = {
    device = "conv";
    fsType = "virtiofs";
    options = [ "nofail" ];
    neededForBoot = true;
  };
  fileSystems."/tree" = {
    device = "tree";
    fsType = "virtiofs";
    options = [ "nofail" ];
    neededForBoot = true;
  };
  fileSystems."/ro" = {
    device = "ro";
    fsType = "virtiofs";
    options = [ "ro" "nofail" ];
    neededForBoot = true;
  };
  fileSystems."/tmp" = {
    device = "/conv/tmp";
    fsType = "none";
    options = [ "bind" "nofail" ];
    depends = [ "/conv" ];
    neededForBoot = true;
  };
  systemd.suppressedSystemUnits = [
    "dev-hugepages.mount"
    "dev-mqueue.mount"
    "sys-fs-fuse-connections.mount"
    "sys-kernel-config.mount"
    "sys-kernel-debug.mount"
    "sys-kernel-tracing.mount"
  ];
  security.enableWrappers = false;

  # ── no network: loopback and the vsock ──
  networking.useDHCP = false;
  networking.firewall.enable = false;
  services.timesyncd.enable = false;

  # The two doors, each a port on the guest's loopback handed to the same port of the host over
  # the vsock, one socat per connection, as nobody.
  systemd.sockets = lib.mapAttrs'
    (door: port: lib.nameValuePair "box-${door}" {
      description = "the box's ${door} door: 127.0.0.1:${toString port}, handed to the host over the vsock";
      wantedBy = [ "sockets.target" ];
      listenStreams = [ "127.0.0.1:${toString port}" ];
      socketConfig.Accept = true;
    })
    box.doorPorts;
  systemd.services = lib.mapAttrs'
    (door: port: lib.nameValuePair "box-${door}@" {
      description = "one connection to the host's ${door} door (vsock, CID 2 port ${toString port})";
      serviceConfig = {
        ExecStart = "${pkgs.socat}/bin/socat STDIO VSOCK-CONNECT:2:${toString port}";
        StandardInput = "socket";
        StandardError = "journal";
        User = "nobody";
        Group = "nogroup";
      };
    })
    box.doorPorts
  // {
    # The run's read-only mounts, bound into its tree by root before the job (the header). Ordered
    # after the shares without requiring them, as the job is: a mount it cannot make fails it, and its
    # failure powers the guest off at once — so the job may require it, and never starts without its
    # mounts.
    obsidianai-box-mounts = {
      description = "the run's read-only mounts, bound into its tree before its job (ADR-0095 §2)";
      wantedBy = [ "multi-user.target" ];
      before = [ "obsidianai-box-job.service" ];
      after = [ "work.mount" "tree.mount" "ro.mount" ];
      path = [ pkgs.util-linux ];
      unitConfig.FailureAction = "poweroff-force";
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${box.job}/bin/obsidianai-box-job mounts";
        StandardOutput = "journal+console";
        StandardError = "journal+console";
      };
    };
    obsidianai-box-job = {
      description = "the box's one job, as the agent's user; the guest powers off when it ends";
      wantedBy = [ "multi-user.target" ];
      after = [ "work.mount" "conv.mount" "tmp.mount" "tree.mount" "ro.mount" "obsidianai-box-mounts.service" ];
      requires = [ "obsidianai-box-mounts.service" ];
      unitConfig = {
        SuccessAction = "poweroff-force";
        FailureAction = "poweroff-force";
      };
      environment = {
        PATH = lib.mkForce "/run/current-system/sw/bin";
        HOME = "/conv/home";
        USER = "claude";
        SHELL = "/run/current-system/sw/bin/bash";
        LANG = "C.UTF-8";
        SSL_CERT_FILE = "/etc/ssl/certs/ca-certificates.crt";
        # ADR-0095 §3: no telemetry, from every CLI the job starts (squid passes every public host,
        # Datadog's intakes among them — [[claude-code-telemetry]]); and no auto-memory, as the
        # worker runs it ([[obsidianai-auto-memory-off]])
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
        CLAUDE_CODE_DISABLE_AUTO_MEMORY = "1";
        # and every agent a run starts on opus at max effort (./default.nix, [[obsidianai-box-agents]])
      } // box.agentEnv;
      serviceConfig = {
        Type = "oneshot";
        User = "claude";
        Group = "claude";
        # no WorkingDirectory=: it would make the mount a requirement again, by systemd's own rule
        ExecStart = "/bin/sh -c 'cd /work && exec ${box.job}/bin/obsidianai-box-job'";
        ExecStopPost = ''/bin/sh -c 'echo "$SERVICE_RESULT $EXIT_CODE $EXIT_STATUS" > /work/job.exit' '';
        StandardOutput = "journal+console";
        StandardError = "journal+console";
        TimeoutStartSec = "infinity"; # the launcher on the host holds the clock
      };
    };
  };

  # ── what the agent may not change about its own CLI (ADR-0095 §3) ──
  # Read-only, as /etc is the store's: the Bash sandbox required and whole, hooks and MCP servers
  # from this file alone, the file tools refused .claude/ and .mcp.json. ./default.nix writes it.
  environment.etc."claude-code/managed-settings.json".source = box.managedSettings;
  # What the self-test expects of this very guest (./job/box_job.py)
  environment.etc."obsidianai-box/expect.json".source = box.expect;

  # ── the agent's user and its tools ──
  users.mutableUsers = false;
  users.allowNoPasswordLogin = true;
  users.groups.claude.gid = 1000;
  users.users.claude = {
    isNormalUser = true;
    uid = 1000;
    group = "claude";
    home = "/conv/home";
    createHome = false;
  };
  environment.systemPackages = box.toolbox.paths;

  # ── what a job box does not need ──
  nix.enable = false;
  system.switch.enable = false;
  system.disableInstallerTools = true;
  services.nscd.enable = false;
  system.nssModules = lib.mkForce [ ];
  systemd.oomd.enable = false;
  security.sudo.enable = false;
  programs.nano.enable = false;
  programs.command-not-found.enable = false;
  environment.defaultPackages = lib.mkForce [ ];
}
