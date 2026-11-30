# app/matrix/route-refusal-check.nix — checks.matrix-route-refusal: Synapse's admin API stays off the mesh
# however its path is written ([[nginx-path-rules-estate]]). The door's routes are read from the request as
# it was sent (config/nginx.conf, the map at its top), because nginx picks a location from the tidied path
# and Synapse picks its resource from the path as sent. Run, not read: tools/route-refusal-test.sh fires
# the walk-arounds at the pod's own config on both nginx lines the estate runs — mainline, which the pod's
# nginx:alpine tracks, and stable — and requires the config without the refusal to let them through, so a
# harness that stopped seeing the hole fails instead of passing.
{ pkgs, conf, test }:
pkgs.runCommand "matrix-route-refusal"
  {
    nativeBuildInputs = [ pkgs.curl ];
    inherit conf test;
    nginxMainline = "${pkgs.nginxMainline}/bin/nginx";
    nginxStable = "${pkgs.nginx}/bin/nginx";
  } ''
  for ngx in "$nginxMainline" "$nginxStable"; do
    bash "$test" "$ngx" "$conf" > run.txt 2>&1 || {
      cat run.txt
      echo "matrix-route-refusal: the refusal does not hold on $("$ngx" -v 2>&1)" >&2
      exit 1
    }
    tail -n 1 run.txt >> verdicts.txt
  done
  cp verdicts.txt $out
''
