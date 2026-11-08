# tools/installer-stick.nix — the stick a new x86 box is installed from, with NixMain doing
# the work.
#
# A box booted from it runs NixOS's minimal installer at this repo's nixpkgs pin. It asks for
# an address on every cable (DHCP), and root takes the two admin stations' keys over ssh and
# nothing else (modules/admin-keys.nix) — no password, nothing typed at the box. The install
# itself runs from NixMain against it, with nixos-anywhere (nixci's README, "Install"). The
# image holds no secret, so it is not kept: it is built from the pin the day it is needed.
#
# `parts-read` on the stick is ADR-0100's arrival check, read over ssh: drive and memory
# makers and part numbers, the network chips and their own MACs, the firmware
# (tools/parts-read.sh says how it answers).
#
#   nix build -f tools/installer-stick.nix -o "$SCRATCH/stick"          # from the repo root
#   sudo dd if="$(echo "$SCRATCH"/stick/iso/*.iso)" of=/dev/<the stick> bs=4M conv=fsync status=progress
#
# Wi-Fi, where no cable reaches: two lines, `SSID=…` and `PSK=…`, in a file kept in the
# session scratchpad (0600), added to a COPY of the image there — never to this build, whose
# output lands in the Nix store every local user can read — and that copy is what goes to
# the stick:
#
#   nix shell -f tools/installer-stick.nix xorriso --command xorriso \
#     -indev "$(echo "$SCRATCH"/stick/iso/*.iso)" -outdev "$SCRATCH/stick.iso" \
#     -map "$SCRATCH/wifi.env" /stick/wifi.env -boot_image any replay
#
# xorriso keeps the image's volume label, which is how the booted system finds its own
# medium (`/iso`, nixpkgs' iso-image.nix), and `replay` keeps both boot paths. At boot,
# `stick-wifi` turns the file into a NetworkManager profile (root only) before NetworkManager
# starts; without the file it does not run. The stick then carries the key in the clear, so
# it is wiped once the install is done.
#
# Not a flake output, on purpose: tools/breakglass-stick.nix says why.
let
  lock = builtins.fromJSON (builtins.readFile ../flake.lock);
  nixpkgs = builtins.fetchTree lock.nodes.${lock.nodes.root.inputs.nixpkgs}.locked;

  stick = import "${nixpkgs}/nixos/lib/eval-config.nix" {
    system = "x86_64-linux";
    modules = [
      "${nixpkgs}/nixos/modules/installer/cd-dvd/installation-cd-minimal.nix"
      (
        { pkgs, lib, ... }:
        let
          # writeShellApplication runs shellcheck at build time: a stick cannot be built
          # with a script that does not pass it.
          partsRead = pkgs.writeShellApplication {
            name = "parts-read";
            runtimeInputs = with pkgs; [
              coreutils
              dmidecode
              gawk
              gnugrep
              iproute2
              pciutils
              util-linux
            ];
            text = builtins.readFile ./parts-read.sh;
          };

          stickWifi = pkgs.writeShellApplication {
            name = "stick-wifi";
            runtimeInputs = [ pkgs.coreutils ];
            text = ''
              env=/iso/stick/wifi.env
              dir=/run/NetworkManager/system-connections
              umask 077
              ssid=""
              psk=""
              # Read, never sourced: the file is data. No line of it is ever printed, so a
              # mistyped key does not land in the journal.
              while IFS= read -r line || [ -n "$line" ]; do
                line=''${line%$'\r'}
                case $line in
                  "" | "#"*) ;;
                  SSID=*) ssid=''${line#SSID=} ;;
                  PSK=*) psk=''${line#PSK=} ;;
                  *)
                    echo "stick-wifi: $env has a line that is neither SSID= nor PSK= — no profile written" >&2
                    exit 1
                    ;;
                esac
              done < "$env"
              if [ -z "$ssid" ] || [ -z "$psk" ]; then
                echo "stick-wifi: $env needs both SSID= and PSK= — no profile written" >&2
                exit 1
              fi
              if [ "''${#psk}" -lt 8 ] || [ "''${#psk}" -gt 64 ]; then
                echo "stick-wifi: the PSK is ''${#psk} characters, WPA takes 8 to 63 (or 64 hex) — no profile written" >&2
                exit 1
              fi
              # In a NetworkManager keyfile a backslash starts an escape.
              esc() {
                local s=''${1//\\/\\\\}
                printf '%s' "$s"
              }
              mkdir -p "$dir"
              f=$dir/stick-wifi.nmconnection
              {
                printf '[connection]\nid=stick-wifi\ntype=wifi\nautoconnect=true\n\n'
                printf '[wifi]\nmode=infrastructure\nssid=%s\n\n' "$(esc "$ssid")"
                printf '[wifi-security]\nkey-mgmt=wpa-psk\npsk=%s\n\n' "$(esc "$psk")"
                printf '[ipv4]\nmethod=auto\n\n[ipv6]\nmethod=auto\n'
              } > "$f"
              chmod 600 "$f"
              echo "stick-wifi: a profile for the network '$ssid' is in $f"
            '';
          };
        in
        {
          # What the bench router's lease list shows.
          networking.hostName = "installer";

          users.users.root.openssh.authorizedKeys.keys = import ../modules/admin-keys.nix;
          # The installer starts sshd and lets root in once a password or key exists; root
          # and `nixos` have empty passwords for the console. Over ssh: keys only.
          services.openssh.settings = {
            PermitRootLogin = "prohibit-password";
            PasswordAuthentication = false;
            KbdInteractiveAuthentication = false;
          };

          systemd.services.stick-wifi = {
            description = "A Wi-Fi profile from the stick's /stick/wifi.env, when one was added";
            wantedBy = [ "NetworkManager.service" ];
            before = [ "NetworkManager.service" ];
            unitConfig = {
              ConditionPathExists = "/iso/stick/wifi.env";
              RequiresMountsFor = "/iso";
            };
            serviceConfig = {
              Type = "oneshot";
              RemainAfterExit = true;
              ExecStart = lib.getExe stickWifi;
            };
          };

          environment.systemPackages = [ partsRead ] ++ (with pkgs; [
            nvme-cli
            smartmontools
            dmidecode
            pciutils
            usbutils
            ethtool
            iw
          ]);

          # The keyboards it is typed on, as on the break-glass stick.
          console.keyMap = "de";

          services.getty.helpLine = lib.mkForce ''

            This is the installer stick (manamesh, tools/installer-stick.nix). Every cable asks
            for an address; over ssh, root takes the two admin stations' keys and nothing else.

                ip -br addr          the address to reach this box at (now: \4)
                sudo parts-read      ADR-0100's arrival check: who made the drives and memory
                nmtui                join a Wi-Fi network by hand

            Keyboard layout: German. For another keyboard:  sudo loadkeys us
          '';

          # zstd instead of the default xz: the image is built the day it is used.
          isoImage.squashfsCompression = "zstd -Xcompression-level 6";
        }
      )
    ];
  };
in
# The config rides along so the claims above can be read back from the build itself, and
# xorriso at the pin for the Wi-Fi copy:
#   nix eval -f tools/installer-stick.nix config.services.openssh.settings.PasswordAuthentication
stick.config.system.build.isoImage // {
  inherit (stick) config;
  inherit (stick.pkgs) xorriso;
}
