# app/silverbullet/git-lfs-check.nix — checks.silverbullet-git-lfs: Git LFS as the SilverBullet pod is
# given it ([[silverbullet-git-lfs]], ADR-0091 amended 2026-10-04), run at build because the pod has no
# space that uses LFS until the Research one lands — and because the way it goes wrong is silent: git
# with no LFS filter set commits a file `.gitattributes` routes to LFS raw, and exits 0.
#
# `gitLfs` is the file the pod's unit binds, handed in by flake.nix FROM THE UNIT's own environment, so
# what is tested here is what msa2 runs, and a unit that stops setting the variable fails evaluation
# there. The filter's settings are read from compose.yaml's server seat, never spelled a second time.
#
# What it holds, each with the run that shows the assertion can fail:
#   1. both seats bind the file read-only at /usr/local/bin/git-lfs, and the server seat's settings are
#      strings compose passes through as written;
#   2. with those settings a routed file is committed as a pointer, and a fresh clone gets the file
#      back — and the SAME commit made without them is raw, or this check has lost its teeth;
#   3. with the settings and no git-lfs to run, `git add` fails — nothing is stored raw behind them;
#   4. a repo with no `.gitattributes` — the Notes space's shape — commits as before and gets no
#      `.git/lfs`.
{ pkgs, gitLfs, compose }:
pkgs.runCommand "silverbullet-git-lfs"
  {
    nativeBuildInputs = [ pkgs.git (pkgs.python3.withPackages (ps: [ ps.pyyaml ])) ];
    inherit gitLfs compose;
  } ''
  fail() { echo "silverbullet-git-lfs: $*" >&2; exit 1; }
  export HOME=$TMPDIR GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
  export GIT_AUTHOR_NAME=check GIT_AUTHOR_EMAIL=check@example.invalid
  export GIT_COMMITTER_NAME=check GIT_COMMITTER_EMAIL=check@example.invalid

  # The pod's git finds git-lfs on its PATH at /usr/local/bin; here it is the same file under that name.
  mkdir bin && ln -s "$gitLfs" bin/git-lfs
  with_lfs=$PWD/bin:$PATH
  PATH=$with_lfs git lfs version > version.txt || fail "the bound file does not run: $gitLfs"

  # 1. What compose.yaml declares, read from the file itself.
  python3 - "$compose" > lfs.env <<'PY' || fail "compose.yaml: see the line above"
  import shlex, sys, yaml

  services = yaml.safe_load(open(sys.argv[1]))["services"]
  variable = "$" "{SILVERBULLET_GIT_LFS:?"
  target = ":/usr/local/bin/git-lfs:ro"
  for seat in ("setup", "silverbullet"):
      binds = [v for v in services[seat].get("volumes", []) if isinstance(v, str) and v.endswith(target)]
      if len(binds) != 1 or not binds[0].startswith(variable):
          sys.exit(f"the {seat} seat does not bind SILVERBULLET_GIT_LFS read-only at /usr/local/bin/git-lfs")
  env = services["silverbullet"].get("environment")
  if not isinstance(env, dict):
      sys.exit("the server seat's environment is not a mapping, the one form this check reads")
  settings = {k: v for k, v in env.items() if k.startswith("GIT_CONFIG_")}
  if "GIT_CONFIG_COUNT" not in settings:
      sys.exit("the server seat sets no GIT_CONFIG_COUNT: the LFS filter is off")
  for key, value in settings.items():
      if not isinstance(value, str):
          sys.exit(f"{key} is {value!r} in compose.yaml, not a string: quote it")
      print(f"export {key}={shlex.quote(value)}")
  PY

  # A repo whose .gitattributes routes *.zip to LFS, one 200 kB file committed; prints what history holds.
  routed_commit() {
    git init -q -b main "$1"
    printf '*.zip filter=lfs diff=lfs merge=lfs -text\n' > "$1/.gitattributes"
    head -c 200000 /dev/urandom > "$1/a.zip"
    git -C "$1" add -A && git -C "$1" commit -q -m one && git -C "$1" cat-file -s HEAD:a.zip
  }
  pointer='version https://git-lfs.github.com/spec/v1'

  # 2. With the settings: a pointer in history, the file back in a fresh clone.
  size=$( . ./lfs.env; PATH=$with_lfs; routed_commit with ) || fail "the commit through the pod's settings failed"
  [ "$size" -lt 1000 ] || fail "with the pod's settings a routed file was committed raw ($size bytes)"
  [ "$(git -C with cat-file -p HEAD:a.zip | head -1)" = "$pointer" ] || fail "history holds no LFS pointer"
  ( . ./lfs.env; PATH=$with_lfs; git clone -q with clone ) || fail "a fresh clone through the pod's settings failed"
  cmp -s with/a.zip clone/a.zip || fail "a fresh clone did not get the file back"
  #    Without them: raw. A pointer here means the settings above decide nothing.
  size=$( PATH=$with_lfs; routed_commit without ) || fail "the commit without settings failed"
  [ "$size" = 200000 ] || fail "a commit made WITHOUT the settings is not raw ($size bytes): this check lost its teeth"

  # 3. The settings, and no git-lfs on the PATH: the add must fail.
  git init -q -b main nolfs && printf '*.zip filter=lfs diff=lfs merge=lfs -text\n' > nolfs/.gitattributes
  head -c 200000 /dev/urandom > nolfs/a.zip
  if ( . ./lfs.env; git -C nolfs add -A ) 2> nolfs.err; then
    fail "git added a routed file with no git-lfs to run: it would be stored raw"
  fi
  grep -q 'git-lfs' nolfs.err || fail "the add failed, but not for the missing git-lfs: $(head -2 nolfs.err)"

  # 4. No .gitattributes, the settings on: as before, and git-lfs was never called.
  git init -q -b main plain && printf 'page\n' > plain/index.md && head -c 5000 /dev/urandom > plain/b.zip
  ( . ./lfs.env; PATH=$with_lfs; git -C plain add -A && git -C plain commit -q -m one ) || fail "a plain commit failed"
  [ "$(git -C plain cat-file -s HEAD:b.zip)" = 5000 ] || fail "a repo with no .gitattributes did not commit its file as it is"
  [ ! -e plain/.git/lfs ] || fail "a repo with no .gitattributes was touched by git-lfs"

  { cat version.txt; echo "settings: $(grep -c '^export ' lfs.env) from compose.yaml's server seat"; } > $out
''
