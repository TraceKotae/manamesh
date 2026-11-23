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
# Since 2026-10-05 the same settings carry the GitLab credential ([[silverbullet-gitlab-route]]):
#   5. the count is the number of settings. git reads GIT_CONFIG_KEY_n and _VALUE_n for n below
#      GIT_CONFIG_COUNT and nothing above it, so a setting added with the count left alone is
#      ignored without a word;
#   6. the token is named in the server seat's environment and in no other seat's, and the helper
#      hands it to git for https://gitlab.manamesh.org and for no other origin.
# Since 2026-10-11 the same block carries core.symlinks=false ([[silverbullet-file-api-write-fence]]):
#   7. a symlink entry in a tree is checked out through the settings as a plain file holding its target,
#      never a real link — so a link pushed into a twin cannot indirect a dotless file-API path onto
#      `.git` or outside the space, past the pod's nginx dot-path fence.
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
  # 5. the count and the settings beside it
  n = int(settings["GIT_CONFIG_COUNT"])
  want = {"GIT_CONFIG_COUNT"} | {f"GIT_CONFIG_{part}_{i}" for i in range(n) for part in ("KEY", "VALUE")}
  if set(settings) != want:
      sys.exit(f"GIT_CONFIG_COUNT is {n}, but the settings beside it are not exactly KEY_0..{n - 1} and "
               f"VALUE_0..{n - 1}: missing {sorted(want - set(settings))}, "
               f"past the count and ignored by git {sorted(set(settings) - want)}")
  # 6. the token is the server seat's alone
  for seat, service in services.items():
      names_it = "SILVERBULLET_GITLAB_TOKEN" in str(service.get("environment") or "")
      if names_it != (seat == "silverbullet"):
          sys.exit(f"the {seat} seat {'names' if names_it else 'does not name'} SILVERBULLET_GITLAB_TOKEN: "
                   f"the token is for the server seat and no other")
  for key, value in settings.items():
      # `$$` is compose's spelling of `$`; the seat gets the value with one
      print(f"export {key}={shlex.quote(value.replace('$$', '$'))}")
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
  [ "$(git -C with cat-file -p HEAD:a.zip | sed -n 1p)" = "$pointer" ] || fail "history holds no LFS pointer"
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

  # 6. The GitLab credential: the helper answers git from the environment for that one origin.
  ask() { printf 'protocol=%s\nhost=%s\n\n' "$1" "$2" | ( . ./lfs.env; export SILVERBULLET_GITLAB_TOKEN=check-token GIT_TERMINAL_PROMPT=0; git credential fill 2>/dev/null ); }
  got=$(ask https gitlab.manamesh.org) || fail "the settings give git no credential for https://gitlab.manamesh.org"
  { grep -qx 'username=oauth2' <<<"$got" && grep -qx 'password=check-token' <<<"$got"; } \
    || fail "the helper did not answer with the token from the environment"
  for other in "https forge.manamesh.org" "http gitlab.manamesh.org" "https gitlab.manamesh.org.example.org" "https example.org"; do
    # shellcheck disable=SC2086
    if got=$(ask $other); then fail "the helper answered for $other: $(grep -c . <<<"$got") lines"; fi
  done

  # 7. core.symlinks=false: a symlink entry is checked out as a plain file, not a real link. A link named
  #    to reach the repo's own .git is the exact indirection the dot-path fence cannot see.
  git init -q -b main linksrc
  ln -s .git linksrc/evil
  git -C linksrc add -A && git -C linksrc commit -q -m one
  [ "$(git -C linksrc cat-file -p HEAD:evil)" = .git ] \
    && [ "$(git -C linksrc ls-tree HEAD evil | cut -c1-6)" = 120000 ] \
    || fail "the test's own symlink entry is not a 120000 blob naming '.git'"
  ( . ./lfs.env; git clone -q linksrc linkclone ) || fail "a clone through the pod's settings failed"
  [ -L linkclone/evil ] && fail "core.symlinks=false did not hold: the clone checked out a real symlink"
  { [ -f linkclone/evil ] && [ "$(cat linkclone/evil)" = .git ]; } \
    || fail "the symlink entry was not checked out as a plain file holding its target"
  #    Without the setting: a real link, or this proves nothing.
  git clone -q linksrc linkclone2 || fail "the contrast clone failed"
  [ -L linkclone2/evil ] || fail "the contrast clone made no real symlink: this check lost its teeth"

  { cat version.txt; echo "settings: $(grep -c '^export ' lfs.env) from compose.yaml's server seat"
    echo "the GitLab credential: answered for https://gitlab.manamesh.org and for no other origin"
    echo "core.symlinks=false: a symlink entry is checked out as a plain file"; } > $out
''
