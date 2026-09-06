# app/dnd-worker/image.nix — the recording pipeline's TOOL IMAGE as a nix build
# ([[ci-tool-images-nix]], ADR-0075's 2026-09-02 amendment): the estate's first CI image
# with no registry and no Dockerfile. dockerTools.streamLayeredImage, like
# app/whisper/image.nix — python, requests, git and git-lfs are the package set's at the
# flake.lock rev and move with every press; the code under ./app ships IN the image (CI
# jobs clone the CAMPAIGN repos, never this one); the forge gate builds it pre-merge as
# part of msa2's toplevel.
#
# How CI gets it (the whole point): hosts/msa2/ci-images.nix docker-loads it onto msa2's
# daemon at every converge under the FIXED tag below — the same daemon the runner's docker
# executor creates every mirror job container on — and the pipeline templates name it as
# `image: { name: dnd-worker:ci, pull_policy: never }` (ci/recording-*.yml; the lane admits
# `never` in app/gitlab-runner/config.toml). So, unlike whisper's, the tag here is NOT
# content-derived: the tag is a moving pointer in the daemon, the pin is the deployed
# generation, and rollback is the previous generation's loader.
#
# The Dockerfile it replaced (python:3.14-slim + apt git/git-lfs, 2026-06 → 2026-09-03)
# documented three semantics this recipe keeps, all measured against the runner — and a
# fourth it never had to name, found the hard way ([[dnd-worker-lfs-filter]]):
#   * `[filter "lfs"]` in /etc/gitconfig — apt's git-lfs post-install ran `git lfs install
#     --system`; a store image has to write it (see `etc` below). Without it git-lfs 3.x
#     calls the repository "not installed": `git lfs pull` fetches nothing, prints one
#     "Skipping object checkout" line and EXITS 0, so from 2026-09-03 to 09-06 whisper was
#     handed 131-byte pointer text for every track and every transcript came back empty.
#   * uid 1000, home /home/worker — the runner helper populates /builds as root (umask
#     0000, so the tree is writable) and the job runs as the image's User; git then refuses
#     the root-owned checkout as "dubious ownership", hence /etc/gitconfig's
#     `safe.directory = *` (nixpkgs' git is built with sysconfdir=/etc — the system file is
#     read; measured at the pin).
#   * PYTHONPATH=/app — stages run `python -m app.cli <stage>` from CI_PROJECT_DIR, the
#     campaign checkout, so the module must resolve from anywhere.
#   * a shell + coreutils — the runner's job prelude needs /bin/sh (bash preferred) and
#     mkdir/cd/printf; a debian base had them for free, a store image must name them.
# No Entrypoint (the runner supplies the command), no Healthcheck (nothing listens).
# Tests stay OUT of the image and run in `checks.dnd-worker-tests` against this same env.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.requests ]);   # app/requirements.txt: requests

  # /app/app/… — the runtime modules and corrections.json (read beside transcribe.py).
  # Per file on purpose: a test-only edit must not re-point the tag at an identical
  # image. test_*.py and requirements.txt are deliberately not shipped.
  appRoot = pkgs.runCommand "dnd-worker-app" { } ''
    install -Dm444 ${./app/__init__.py}      $out/app/app/__init__.py
    install -Dm444 ${./app/cli.py}           $out/app/app/cli.py
    install -Dm444 ${./app/config.py}        $out/app/app/config.py
    install -Dm444 ${./app/corrections.json} $out/app/app/corrections.json
    install -Dm444 ${./app/gitrepo.py}       $out/app/app/gitrepo.py
    install -Dm444 ${./app/glapi.py}         $out/app/app/glapi.py
    install -Dm444 ${./app/main.py}          $out/app/app/main.py
    install -Dm444 ${./app/transcribe.py}    $out/app/app/transcribe.py
    install -Dm444 ${./app/whisperclient.py} $out/app/app/whisperclient.py
  '';

  # /etc: the worker identity (uid 1000, the one the Dockerfile fixed — git-lfs and python
  # both resolve the running uid to a name) and git's system config. root stays so a
  # `docker exec -u 0` resolves too.
  etc = pkgs.runCommand "dnd-worker-etc" { } ''
    mkdir -p $out/etc
    printf 'root:x:0:0:root:/root:/bin/bash\nworker:x:1000:1000:pipeline worker:/home/worker:/bin/bash\n' > $out/etc/passwd
    printf 'root:x:0:\nworker:x:1000:\n' > $out/etc/group
    # `[filter "lfs"]` = what `git lfs install --system` writes (header). Measured 2026-09-06
    # in this image without it: `git lfs env` → `filter.lfs.process = ""`, `git lfs pull`
    # → "Skipping object checkout, Git LFS is not installed for this repository", exit 0.
    # app/gitrepo.py lfs_pull refuses a pointer after a pull; checks.dnd-worker-tests
    # (flake.nix) asserts THIS file against git-lfs, red on an empty config.
    printf '[safe]\n\tdirectory = *\n[filter "lfs"]\n\tclean = git-lfs clean -- %%f\n\tsmudge = git-lfs smudge -- %%f\n\tprocess = git-lfs filter-process\n\trequired = true\n' > $out/etc/gitconfig
  '';

in pkgs.dockerTools.streamLayeredImage {
  name = "dnd-worker";
  tag = "ci";   # FIXED on purpose — see the header; the loader re-points it at every converge

  # The pre-merge check reads the image's own /etc (flake.nix checks.dnd-worker-tests): the
  # LFS filter config is asserted against git-lfs, never assumed.
  passthru = { inherit etc; };

  contents = [
    python
    pkgs.gitMinimal        # no perl, no docs: the C subcommands are all the tool uses (fetch/checkout/commit/push/lfs)
    pkgs.git-lfs
    pkgs.cacert            # git + requests over https to gitlab.manamesh.org (Let's Encrypt)
    pkgs.bashInteractive   # the runner's job shell (and `docker exec` debugging)
    pkgs.coreutils         # the runner's job prelude
    pkgs.gnugrep           # already in git's closure — linked into /bin for the prelude and `docker exec`
    pkgs.gnused
    appRoot
    etc
  ];

  # /tmp for python's tempfile (land-enqueue clones into one) and a home the worker owns —
  # dockerTools images ship neither. fakeRootCommands so the chown sticks in the layer.
  fakeRootCommands = ''
    mkdir -p tmp home/worker root
    chmod 1777 tmp
    chown 1000:1000 home/worker
  '';

  config = {
    User = "1000";
    WorkingDir = "/app";
    Env = [
      "PATH=/bin"
      "HOME=/home/worker"
      "PYTHONPATH=/app"
      "SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"
      "NIX_SSL_CERT_FILE=/etc/ssl/certs/ca-bundle.crt"   # nixpkgs' certifi reads this one
      "GIT_SSL_CAINFO=/etc/ssl/certs/ca-bundle.crt"
    ];
    # A bare `docker run` prints the stage list; CI always supplies its own command.
    Cmd = [ "python" "-m" "app.cli" ];
  };
}
