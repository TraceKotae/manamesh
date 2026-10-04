# silverbullet-sync, defined once: the program the pod's image carries and the gate's check tests
# (obsidianai's "one definition, two consumers" — image.nix and check.nix both import this file).
#
# The worker imports nothing but Python's standard library; what it runs is git and git-lfs. So
# its environment is three packages from the package set, and its versions are nixpkgs' at this
# flake's pin: they move with every press and nothing here is pinned (ADR-0075).
{ pkgs }:
let
  python = pkgs.python3;

  # src/sbsync, WHOLESALE. A list of file names would leave out the next module someone adds, and
  # the gate could not see it as long as it tested the source folder — whisper's pod crash-looped
  # on exactly that (app/whisper/image.nix). Here the check imports the package from THIS path,
  # the one the image ships, so a module missing from it fails before anything lands.
  package = pkgs.runCommand "silverbullet-sync-package" { } ''
    mkdir -p $out/lib/sbsync
    cp ${./src/sbsync}/*.py $out/lib/sbsync/
    for required in __init__.py __main__.py sync.py git.py; do
      test -s $out/lib/sbsync/$required || { echo "silverbullet-sync: $required missing or empty"; exit 1; }
    done
  '';

  # `silverbullet-sync <command>`, with the interpreter and the package named by store path: the
  # command is the same file whether the image runs it or a person does from the store.
  appRoot = pkgs.runCommand "silverbullet-sync-app" { } ''
    mkdir -p $out/bin
    cat > $out/bin/silverbullet-sync <<EOF
    #!${python}/bin/python3 -I
    import sys
    sys.path.insert(0, "${package}/lib")
    from sbsync.__main__ import main
    sys.exit(main())
    EOF
    sed -i 's/^    //' $out/bin/silverbullet-sync
    chmod 555 $out/bin/silverbullet-sync
    ${python}/bin/python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' $out/bin/silverbullet-sync
  '';
in
{
  inherit python package appRoot;

  # git without perl and docs — the worker uses its C commands alone — and the git-lfs it shells
  # out to. Both links are dynamic against the store's glibc, which this image carries: the
  # static git-lfs of app/silverbullet/git-lfs.nix exists only because that one is bound into
  # someone else's image.
  tools = [ pkgs.gitMinimal pkgs.git-lfs ];

  # what only the tests import
  testEnv = python.withPackages (ps: [ ps.pytest ]);

  # The settings as the worker reads them: config.nix rendered to JSON. msa2's unit hands this
  # path to the pod, and checks.silverbullet-sync reads the unit's own value back through the
  # worker's loader.
  configFile = pkgs.writeText "silverbullet-sync-config.json"
    (builtins.toJSON (import ./config.nix));
}
