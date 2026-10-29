# ci/unit-path-fixture/seed.nix — services checks.unit-path-seeds builds into a system of their
# own and must read exactly as the comments say: six call a program their PATH does not reach, each
# in a shape the hosts use; five reach theirs only by a route the lint has to follow. Never a host's.
{ pkgs, ... }:
let
  image = pkgs.writeText "seed-image.tar" "not a program\n";
in
{
  boot.isContainer = true;
  system.stateVersion = "26.05";
  environment.systemPackages = [ pkgs.hello ];

  systemd.services = {
    # red: awk in a guarded read, no gawk on the PATH — msa2's health publisher until 2026-08-28
    seed-awk.script = ''
      n=$(printf 'a b\n' | awk '{print $2}') || n=unread
      echo "$n"
    '';
    # red: an ExecStart script of its own
    seed-execstart.serviceConfig.ExecStart = "${pkgs.writeShellScript "seed-execstart" "jq -n 1"}";
    # red: the command a wrapper runs
    seed-wrapped.script = "timeout 5 jq -n 1";
    # red: a function of a sourced file that the script calls
    seed-library.script = ''
      . ${./lib.sh}
      lib_tar
    '';
    # red: a shell's -c string — zpool-trim's shape
    seed-dash-c.serviceConfig.ExecStart = "${pkgs.bash}/bin/bash -c 'jq -n 1'";
    # red: a store path that is not there
    seed-store-path.script = "${pkgs.coreutils}/bin/no-such-tool";

    # clean: the script puts the program on PATH itself — netbird-mesh's shape
    seed-own-path.script = ''
      PATH="${pkgs.jq}/bin:$PATH"
      jq -n 1
    '';
    # clean: the system's own packages — deploy-pull's shape
    seed-system-path.script = ''
      export PATH=/run/current-system/sw/bin:$PATH
      hello
    '';
    # clean: a function of a sourced file, and one no seed names — forge_retry, and ls_remote_sha
    # in pibuilder-fetch
    seed-sourced.script = ''
      . ${./lib.sh}
      lib_echo hi
    '';
    # clean: an image run only when it is a program — the pod loaders' shape
    seed-image.script = ''
      if [ -x ${image} ]; then ${image} | cat; fi
    '';
    # clean: a -c string whose program the unit's path holds
    seed-dash-c-path = {
      path = [ pkgs.jq ];
      serviceConfig.ExecStart = "${pkgs.bash}/bin/bash -c 'jq -n 1'";
    };
  };
}
