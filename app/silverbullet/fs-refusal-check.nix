# app/silverbullet/fs-refusal-check.nix — checks.silverbullet-fs-refusal: what a member's file API is
# never handed, held at build (ADR-0091; [[silverbullet-file-api-write-fence]]). Like the /.proxy refusal
# it guards, the fence is a few lines of nginx read from the request as sent, so it is run, not read: the
# shapes in tools/fs-refusal-test.sh are fired at the config the pod mounts, on both nginx lines the
# estate runs — mainline (what the lane-2 seats' vendor image tracks) and stable — and once more at the
# same config with the fence removed, which must let every hidden path through, so a harness that stopped
# seeing the hole fails here. What it holds is in its file's header.
{ pkgs, conf, test }:
pkgs.runCommand "silverbullet-fs-refusal"
  {
    nativeBuildInputs = [ pkgs.curl ];
    inherit conf test;
    nginxMainline = "${pkgs.nginxMainline}/bin/nginx";
    nginxStable = "${pkgs.nginx}/bin/nginx";
  } ''
  fail() { echo "silverbullet-fs-refusal: $*" >&2; exit 1; }

  for ngx in "$nginxMainline" "$nginxStable"; do
    bash "$test" "$ngx" "$conf" > run.txt 2>&1 || { cat run.txt; fail "the refusal does not hold on $("$ngx" -v 2>&1)"; }
    tail -n 1 run.txt >> verdicts.txt
  done
  cat verdicts.txt > $out
''
