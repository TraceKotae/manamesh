# app/silverbullet/page-policy-check.nix — checks.silverbullet-page-policy: which answers of the pod leave
# with the policy that shows a page and runs nothing, held at build (ADR-0091 amended 2026-10-12;
# [[silverbullet-html-file-runs-as-page]]). The file API hands out an `.html` file from a space as a web page
# under the space's own name, where its script is the signed-in member; the pod's nginx sets
# `Content-Security-Policy: sandbox; …` on an answer that is a space's file and of a type a browser shows as
# a document — and must set it on nothing else, least of all on the app's own pages, which are text/html
# too. Like the two refusals beside it the rule is a few lines of nginx, so it is run, not read: the shapes
# in tools/page-policy-test.sh are fired at the config the pod mounts, on both nginx lines the estate runs,
# with two contrasts that must each change an answer. What a browser does with the policy is
# checks.silverbullet-code's to see. What it holds is in its test's header.
{ pkgs, conf, test }:
pkgs.runCommand "silverbullet-page-policy"
  {
    nativeBuildInputs = [ pkgs.curl pkgs.python3 ];
    inherit conf test;
    nginxMainline = "${pkgs.nginxMainline}/bin/nginx";
    nginxStable = "${pkgs.nginx}/bin/nginx";
  } ''
  fail() { echo "silverbullet-page-policy: $*" >&2; exit 1; }

  for ngx in "$nginxMainline" "$nginxStable"; do
    bash "$test" "$ngx" "$conf" > run.txt 2>&1 || { cat run.txt; fail "the page policy does not hold on $("$ngx" -v 2>&1)"; }
    cat run.txt
    tail -n 1 run.txt >> verdicts.txt
  done
  cat verdicts.txt > $out
''
