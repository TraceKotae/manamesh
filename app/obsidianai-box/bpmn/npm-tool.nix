# The build the layout command's two npm tools share (./bpmnlint, ./bpmn-auto-layout): a release's own
# source tree, with the runtime packages of the lock its tag carries installed beside it. The published
# sites' BPMN viewer is built from it too (app/quartz/bpmn-js/), a library with no command — a package
# that names no `bin` gets no wrapper.
#
# The vendored package.json and package-lock.json are the tag's, byte for byte — the press refreshes
# them from the tag's tree in the same write that moves the tag (its source walk's `coupledFiles`), and
# the build refuses a pair that differs from the tree it fetched, as Quartz's does. What is installed
# is the lock's runtime half, cut at evaluation: the root without its dev dependencies or workspaces,
# and every package npm marks neither `dev` nor a link — so the tools' test and build kit (eslint,
# mocha, rollup, puppeteer, …) is never fetched, and no package's install script runs (the hook
# installs with --ignore-scripts, offline).
{ pkgs, nodejs }:
{ pname, version, src, lockDir, files ? null, postPatch ? "" }:
let
  inherit (pkgs) lib;

  package = lib.importJSON (lockDir + "/package.json");
  lock = lib.importJSON (lockDir + "/package-lock.json");

  runtimeLock = lock // {
    packages = lib.filterAttrs
      (path: entry: lib.hasPrefix "node_modules/" path && !(entry.dev or false) && !(entry.link or false))
      lock.packages
    // { "" = removeAttrs lock.packages."" [ "devDependencies" "workspaces" "dev" "peer" ]; };
  };
  runtimePackage = removeAttrs package [ "devDependencies" "workspaces" ];
  npmDeps = pkgs.importNpmLock { package = runtimePackage; packageLock = runtimeLock; };
  installed = if files == null then package.files else files;   # the package.json's own `files` by default
in
pkgs.stdenv.mkDerivation {
  inherit pname version src npmDeps;

  npmInstallFlags = [ "--omit=dev" ];
  nativeBuildInputs = [ nodejs pkgs.importNpmLock.npmConfigHook ];

  postPatch = ''
    if ! cmp -s ${lockDir + "/package.json"} package.json || ! cmp -s ${lockDir + "/package-lock.json"} package-lock.json; then
      echo "${pname}: the vendored package.json / package-lock.json differ from v${version}'s — refresh them with the tag (the press does it in the same write)" >&2
      exit 1
    fi
  '' + postPatch;

  dontBuild = true;

  installPhase = ''
    runHook preInstall
    rm -f node_modules/.package-lock.json   # npm's own copy names every tarball by its store path
    dest=$out/lib/node_modules/${pname}
    mkdir -p $dest $out/bin
    cp -r package.json node_modules ${lib.escapeShellArgs installed} $dest/
    ${lib.concatStrings (lib.mapAttrsToList (cmd: script: ''
      printf '#!%s\nexec %s %s "$@"\n' ${pkgs.runtimeShell} ${nodejs}/bin/node $dest/${script} > $out/bin/${cmd}
      chmod 555 $out/bin/${cmd}
    '') (package.bin or { }))}
    runHook postInstall
  '';

  # Neither the tree it was installed from nor the patched pair naming every tarball stays in what a
  # box carries: the installed packages are copies.
  disallowedReferences = [ src npmDeps ];

  passthru = { inherit package; };
}
