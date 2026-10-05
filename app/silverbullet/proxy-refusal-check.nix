# app/silverbullet/proxy-refusal-check.nix — checks.silverbullet-proxy-refusal: what a writer's /.proxy
# is never handed, held at build (ADR-0091; [[silverbullet-gitlab-route]]). The refusal is a few lines
# of nginx whose first form was walked past for a week with nothing red, so it is run, not read.
#
# What it holds, each with the run that shows the assertion can fail:
#   1. the shapes in tools/proxy-refusal-test.sh, fired at the config the pod mounts, on both nginx
#      lines the estate runs — the page rule's two (modules/nginx-page-revalidate.nix): mainline, which
#      the lane-2 seats' vendor image tracks, and stable. The same script fires them at the refusal of
#      2026-09-28 and requires the walk-arounds to get through there: a harness that stopped seeing the
#      hole would pass anything.
#   2. the names the refusal knows are not a second list kept by hand. Every service the pod reaches
#      over the mesh — its front door's `consumes:`, which tools/estate-graph.py holds to netbird/'s
#      grants both ways — is either one this file names as left open, with its reason, or has EVERY
#      name netbird/dns.tf points at its peer fired at the config and refused. A grant the refusal was
#      never told about, or a third name on GitLab's peer, is red here; a consumed service with no
#      name to fire is red too — unread is not fine.
{ pkgs, conf, test, readme, dns }:
pkgs.runCommand "silverbullet-proxy-refusal"
  {
    nativeBuildInputs = [ pkgs.curl pkgs.python3 ];
    inherit conf test readme dns;
    nginxMainline = "${pkgs.nginxMainline}/bin/nginx";
    nginxStable = "${pkgs.nginx}/bin/nginx";
  } ''
  fail() { echo "silverbullet-proxy-refusal: $*" >&2; exit 1; }

  # 2. The names: from the pod's own front door and the mesh's own records.
  python3 - "$readme" "$dns" > names.txt <<'PY' || fail "the names could not be read: see the line above"
  import re, sys

  # A service the pod reaches whose door stays open to a writer's /.proxy, and why.
  LEFT_OPEN = {
      "authentik": "its people's door: every writer opens it from their own device (ADR-0091, Consequences)",
  }

  readme, dns = (open(p, encoding="utf-8").read() for p in sys.argv[1:3])
  front = re.match(r"---\n(.*?)\n---\n", readme, re.S)
  if not front:
      sys.exit("app/silverbullet/README.md has no front matter")
  line = re.search(r"^consumes:\s*\[(.*)\]\s*$", front.group(1), re.M)
  if not line:
      sys.exit("app/silverbullet/README.md's front matter has no `consumes: [...]` line")
  # a bare entry is a mesh edge; `name (channel)` is not one
  consumed = [e.strip() for e in line.group(1).split(",") if e.strip() and "(" not in e]

  records = re.findall(
      r'resource\s+"netbird_dns_record"\s+"\w+"\s*\{[^}]*?\bname\s*=\s*"([^"]+)"[^}]*?\bcontent\s*=\s*data\.netbird_peer\.(\w+)\.ip',
      dns)
  if not records:
      sys.exit("netbird/dns.tf: no record whose address is a peer's was found — this reader no longer fits the file")

  for service in consumed:
      if service in LEFT_OPEN:
          print(f"left open: {service} — {LEFT_OPEN[service]}", file=sys.stderr)
          continue
      names = sorted(n for n, peer in records if peer == service.replace("-", "_"))
      if not names:
          sys.exit(f"the pod reaches `{service}` (its README's consumes:), and netbird/dns.tf points no name "
                   f"at a peer of that name: nothing to fire, so the refusal for it is unread")
      print("\n".join(names))
  PY
  PROXY_REFUSED_NAMES=$(tr '\n' ' ' < names.txt)
  export PROXY_REFUSED_NAMES

  # 1. The shapes, and the names from above, on both nginx lines.
  for ngx in "$nginxMainline" "$nginxStable"; do
    bash "$test" "$ngx" "$conf" > run.txt 2>&1 || { cat run.txt; fail "the refusal does not hold on $("$ngx" -v 2>&1)"; }
    grep -q 'PROXY_REFUSED_NAMES is not set' run.txt && fail "the names never reached the test"
    tail -n 1 run.txt >> verdicts.txt
  done
  { cat verdicts.txt; echo "names fired from netbird/dns.tf: ''${PROXY_REFUSED_NAMES:-none — the pod reaches nothing but what is left open}"; } > $out
''
