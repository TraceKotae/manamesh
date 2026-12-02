# modules/service-pod.nix — run an app/<svc>/compose.yaml as a managed systemd unit.
#
# ADR-0003/0007/0016/0018/0028:
#   * one systemd unit per pod; WHOLE-STACK lifecycle only (never per-container):
#       up   = `docker compose up -d`     down = `docker compose down`
#   * a changed compose/config triggers `down && up` on `nixos-rebuild switch`
#     via restartTriggers — no watcher, no codegen, NO reconcile timer (ADR-0018);
#     crashes self-heal via the compose `restart:` policy.
#   * declarative `enable` is the canonical on/off; a disabled pod has no unit.
#   * `instances` (ADR-0016, Phase 8): one folder, N env-parametrised copies —
#     one unit per ENABLED instance, each its own compose project + mesh peer;
#     `maxEnabledInstances` asserts the license bound (ADR-0028).
#   * `images` (ADR-0075): store-built images — dockerTools derivations loaded
#     into docker at start and handed to compose as <NAME>_IMAGE env vars; pods
#     sharing an image take turns loading it (a lock per image, see `loadImages`).
#   * the netbird SIDECAR rides that same seat, appended to EVERY pod here rather
#     than declared per pod (modules/netbird-sidecar-image.nix, [[netbird-sidecar-drv]]):
#     one drv, one bump, every pod — and a new pod cannot forget it. The one way out is
#     `sidecar = false`, for a pod with no mesh identity at all (`sidecarImage` below).
#   * the STOP LEASH: how long a container gets to stop before docker forces it.
#     One number for the estate, raised per pod by its own compose file, and the
#     unit's TimeoutStopSec derived from it — see `stopLeash` below.
#   * the SIDECAR'S STOP: every sidecar seat runs under docker's own init, which hands
#     docker's stop to every process of the seat — see `sidecarSeats` below.
#   * the SIDECAR'S LEVEL: every sidecar seat logs warnings and errors only, like every
#     NetBird client the estate runs — see `logsWarn` below.
#   * the PAGE RULE: every nginx seat that serves pages mounts the estate's page rule
#     (modules/nginx-page-revalidate.nix) — see `nginxSeats` below.
#   * the AMBIGUOUS-PATH RULE: every nginx server a pod binds into /etc/nginx opens with the
#     estate's refusal of a path read two ways (modules/nginx-ambiguous-paths.nix) — see
#     `ambiguousPathServers` below.
#   * the SOPS TRACE: a new value in any sops file a pod reads, its own folder's or
#     another's, restarts it, and what the trace cannot read is refused; a lane-1
#     container binds no sops path at all — see `outsideSopsFiles` below.
#
# Pod composition lives in the compose file, not here (ADR-0007), so this module
# is identical whether the pod is app+db+nginx+sidecar or just app+sidecar.
{ config, lib, pkgs, imagePkgs, ... }:

let
  cfg = config.manamesh;

  # compose v2 (the `docker-compose` binary in nixpkgs is the v2 Go plugin).
  compose = "${pkgs.docker-compose}/bin/docker-compose";

  # The mesh sidecar every pod runs (ADR-0003 pattern, ADR-0075 mechanism). It is
  # appended HERE rather than declared 24 times in services.nix, because 24 copies of
  # one line in nix is the same disease as 25 copies in compose — just relocated. Every
  # service pod has one; it is opted out of only by `sidecar = false`, which waited for
  # its first user (an option with no user is scaffolding) and got it on 2026-10-23: the
  # obsidianai agent's two doors (ADR-0095 §4), pods with no mesh identity at all, which
  # only msa2's own host reaches. The default keeps every other pod's unit as it was.
  sidecarImage = import ./netbird-sidecar-image.nix { pkgs = imagePkgs; };

  # A pod's images, and the <NAME>_IMAGE each renders: the name compose interpolates and the
  # estate GC reads its keep-set from. One rule for the unit's env (`imageEnv` in mkPod) and for
  # the assertion that no two images of one pod render the same name — the env is an attrset,
  # which keeps the first and says nothing (hosts/msa2/ci-images.nix met it, 2026-11-15).
  podImages = pod: pod.images ++ lib.optional pod.sidecar sidecarImage;
  imageEnvName = drv:
    "${lib.toUpper (builtins.replaceStrings [ "-" ] [ "_" ] drv.imageName)}_IMAGE";

  # Where every pod unit's loader takes its per-image lock (see `loadImages`). One path for
  # the whole host, because the lock only means something if every unit opens the same file.
  imageLockDir = "/run/manamesh-image-load";

  # ── a render node's KERNEL name, resolved before each start (2026-11-28, [[gpu-pods-kernel-name]];
  #    ADR-0083 §1 as amended that day) ──
  #
  # A pod maps a GPU in by its by-path name (ADR-0082 decision 4), but what opens it inside looks
  # the node up by the name sysfs gives it: libdrm takes a node for a render node only when
  # /dev/dri/<that name> exists (measured on Jellyfin's iGPU 2026-11-22, ADR-0039's amendment), and
  # ROCm opens /dev/dri/renderD<the minor KFD reports> (`renderD%d` in the tts engine's runtime,
  # read on msa2 2026-11-28). That name is probe order — the R9700 has been renderD128 and the iGPU
  # renderD129 on every boot since the card came, only because the card is found first — so it is
  # read here at each start and never written in compose. `renderNodes` names, per pod, the
  # variable compose interpolates and the by-path link it is read from; a `gpu = true` pod gets
  # GPU_RENDER_NODE for the declared card without naming it.
  #
  # The unit runs this before compose, with its env file and the pairs as arguments, so the same
  # store path can be run by hand against another link (`systemctl show -p ExecStartPre`). It
  # writes VAR=/dev/dri/renderD<n> per pair into the env file, which the unit lists with `-`
  # (absent until the first start since boot) and systemd reads again for ExecStart, after this
  # step (measured on msa2 2026-11-22 with Jellyfin's start step, this mechanism's first form). A
  # link that resolves to nothing, or to anything but a render node, stops the start with a line
  # that names it, and compose's `:?` refuses a start with the variable missing. The file is
  # written beside and moved, so no reader meets half of it. Not a RuntimeDirectory=: the directory
  # is every such pod's, and systemd deletes a RuntimeDirectory= when any unit naming it stops —
  # taking the other pods' files, which their compose `down` still reads at their own stop.
  # These notes live out here, never inside the '' text: a comment in there is part of the script,
  # so editing one restarts every pod that maps a render node.
  renderNodeDir = "/run/manamesh-render-nodes";
  renderNodeResolver = pkgs.writeShellScript "manamesh-render-nodes" ''
    set -euo pipefail
    if [ "$#" -lt 3 ] || [ $(( $# % 2 )) -ne 1 ]; then
      echo "usage: manamesh-render-nodes <env file> <VAR> <by-path link> [<VAR> <by-path link>]..." >&2
      exit 2
    fi
    out=$1
    shift
    ${pkgs.coreutils}/bin/mkdir -p -- "$(${pkgs.coreutils}/bin/dirname -- "$out")"
    : > "$out.new"
    while [ "$#" -gt 0 ]; do
      var=$1
      link=$2
      shift 2
      node=$(${pkgs.coreutils}/bin/readlink -e -- "$link") || {
        echo "$var: $link resolves to nothing — that GPU is not there this boot, or the link is misspelt" >&2
        exit 1
      }
      if [[ ! $node =~ ^/dev/dri/renderD[0-9]+$ ]] || [ ! -c "$node" ]; then
        echo "$var: $link resolves to $node, which is not a render node" >&2
        exit 1
      fi
      printf '%s=%s\n' "$var" "$node" >> "$out.new"
      echo "$var: $link is $node"
    done
    ${pkgs.coreutils}/bin/mv -f -- "$out.new" "$out"
  '';

  # ── the stop leash (2026-09-05, [[msa2-shutdown-no-dataloss]]; ADR-0007 amendment) ──
  #
  # WHAT WAS WRONG. Nothing here set a stop timeout, so every container got compose's
  # UNDECLARED DEFAULT of 10 s and was SIGKILLed at it. Measured across eight consecutive
  # stop passes: 4–7 containers force-killed EVERY time, without exception — and not only
  # at shutdown. The nightly backups stop a pod to snapshot it (ADR-0011), so 03:05
  # nextcloud, 03:20 gitlab and 03:50 craig were killed nightly, which makes "each service
  # is gracefully stopped -> snapshotted" false for exactly the service you restore from.
  # gitlab stops cleanly in 7.6 s idle (exit 0, `gitlab-ctl stop` walking gitaly -> nginx
  # -> postgresql -> redis -> registry -> sidekiq) but takes ~10.5 s under a whole-estate
  # stop pass: it lost the 10 s race 8 times out of 9.
  #
  # THE RULE (Daniel, 2026-09-05): a long leash, not a tight timer. Anything that WANTS to
  # stop gets to finish; anything that CANNOT is declared at its seat with a reason, and
  # is loud rather than silently truncated — under this leash an undeclared offender costs
  # a visible minute instead of an invisible 10 s.
  #
  # WHY `--timeout` AND WHY `max`. `docker compose down --timeout N` is a BLUNT override:
  # measured on this daemon 2026-09-05 with a three-service fixture, it replaces every
  # service's `stop_grace_period` in BOTH directions — `stop -t 5` stopped a service
  # declaring 30 s at 5.07 s, and `down --timeout 45` made a service declaring 3 s wait the
  # full 45.3 s. So the flag can only ever be the MAXIMUM of the floor and whatever this
  # pod declares, or landing it would silently void a declaration. The assertion below
  # refuses a declaration BELOW the floor for the same reason: a 5 s grace that the flag
  # then stretches to 60 s is a lie in the file, and `stop_signal` is the honest lever for
  # "kill this one now" (docker sends the stop signal to PID 1 only — a PID 1 with no
  # handler for it never receives it at all, so for those the leash buys nothing).
  #
  # WHY THE UNIT'S TimeoutStopSec IS DERIVED. They are two numbers that must agree and
  # nothing checked them: app/minecraft/compose.yaml declares `stop_grace_period: 120s`
  # with the comment "never clip the save (ADR-0045)", while its unit ran on systemd's 90 s
  # default — so the declared 120 s was UNREACHABLE, and systemd would have killed compose
  # mid-save. Deriving both from one expression makes that drift impossible.
  # ⚠ THE FLOOR WAS 60 s FOR ONE AFTERNOON, ON A NUMBER THAT TURNED OUT TO BE THE FAST
  # END OF A WIDE RANGE. The first probe put gitlab's clean stop at 7.6 s and a live stop
  # pass agreed at 7.66 s, so 60 s read as 8x headroom. Two `kopia-backup-gitlab` runs the
  # same hour measured the SAME container at 33 s and 36.1 s — and it did not track
  # uptime, since the longest-running instance gave the fastest stop. Four measurements,
  # 7.6-36.1 s, and no verified cause (sidekiq's drain depth is the suspect; `gitlab-ctl
  # stop` waits for it, and it took 2.5 s of the 7.6 s run — NOT established). Against a
  # range like that, 60 s is the same "mostly it does not get killed" posture the 10 s
  # default had, one scale up. The floor is what a pod gets WITHOUT asking, so it is sized
  # to the worst measured need with room for the tail nobody has seen yet, not to the
  # median. Note what it costs elsewhere: TimeoutStopSec becomes 180 s per pod, and
  # the estate's shutdown allows msa2 720 s to go dark (control/estate-off/order.json) — a whole-estate stop is parallel, so
  # the worst case is one leash, not 25.
  stopLeashFloor = 120;  # seconds — 3.3x gitlab's worst measured stop (36.1 s, 2026-09-05)
  stopLeashMargin = 60;  # seconds — compose's own network/volume teardown after the last
                         # container (measured 4.0 s for the gitlab pod: last container
                         # Stopped 20:01:08.85 -> unit Deactivated 20:01:09.07, plus the
                         # sidecar's own 3.6 s); generous on purpose

  # Every `stop_grace_period: <N>s` a pod's compose declares. The declaration count is
  # cross-checked against the PARSED count and a mismatch throws: compose also accepts
  # `2m` / `1m30s`, and a form this regex cannot read would silently drop out of the max
  # and clip exactly the save the declaration exists to protect. Anchored to line start so
  # a comment mentioning the key cannot trip it.
  declaredGraces = name: dir:
    let
      # `dir + "/compose.yaml"` (path concatenation), NEVER `"${dir}/compose.yaml"`:
      # interpolating the directory into a string asks Nix to copy the WHOLE pod folder
      # into the store as a fresh path, which `nix flake check`'s pure eval then rejects
      # (`error: path '…-craig' is not valid` — measured 2026-09-05). Concatenation reads
      # the one file out of the flake source that is already there.
      text = builtins.readFile (dir + "/compose.yaml");
      declared = builtins.filter (x: builtins.isList x)
        (builtins.split "\n[[:space:]]*stop_grace_period:" text);
      parsed = builtins.filter (x: builtins.isList x)
        (builtins.split "\n[[:space:]]*stop_grace_period:[[:space:]]*([0-9]+)s" text);
    in
    if builtins.length declared != builtins.length parsed
    then throw ("service-pod: app/${name}/compose.yaml declares a stop_grace_period "
      + "this module cannot parse — write it as plain seconds (`90s`), never `2m` or "
      + "`1m30s`, or the estate's stop leash silently drops it (modules/service-pod.nix)")
    else map (m: lib.toInt (builtins.elemAt m 0)) parsed;

  stopLeash = name: dir:
    let
      graces = declaredGraces name dir;
      below = builtins.filter (g: g < stopLeashFloor) graces;
    in
    if below != [ ]
    then throw ("service-pod: app/${name}/compose.yaml declares stop_grace_period "
      + "${toString (builtins.head below)}s, below the estate floor of "
      + "${toString stopLeashFloor}s — `docker compose down --timeout` overrides it "
      + "upward anyway, so the number would be a lie. Drop the line (the floor covers it) "
      + "or use `stop_signal:` if this container must be killed at once.")
    else lib.foldl' (a: b: if b > a then b else a) stopLeashFloor graces;

  mkPod = name: pod:
    let
      project = "manamesh-${name}";

      # The pod folder travels into the store — but NEVER a raw .env (secrets).
      # Real services ship only sops-ENCRYPTED files; the live NB_SETUP_KEY
      # arrives at runtime via EnvironmentFile (ADR-0009).
      src = lib.cleanSourceWith {
        name = "manamesh-pod-${name}";
        src = pod.dir;
        filter = path: type:
          (lib.cleanSourceFilter path type)
          # What is NOT filtered out: the pod's sops file (`secrets.yaml`, ciphertext). It is
          # an eval input like the `.nix` files below, yet it stays in, and that is
          # load-bearing: the rehash it causes is what restarts a pod when one of its secrets
          # changes; a value the pod reads from another folder's file restarts it through
          # `outsideSopsFiles` instead ([[lane2-sops-binds]]).
          # The price is that a re-key — new ciphertext, the same values — restarts every
          # running pod whose file it touched: fifteen in one landing on 2026-10-01
          # (docs/runbook-sops.md, "What a re-key restarts").
          && (! lib.hasPrefix ".env" (baseNameOf path))
          # docs (README.md, …) are human-facing, never read by compose — exclude them so a
          # doc edit can't rehash the pod src and trigger a needless stack down/up.
          && (! lib.hasSuffix ".md" (baseNameOf path))
          # `tools/` is the same rule generalised (2026-08-23): a dev tool is BY
          # DEFINITION never read by the running stack — app/hub/tools holds preview.py
          # and glide-probe.py, both run from a checkout — so editing one should not
          # bounce a live pod. Until now every preview.py tweak took the WALL down for
          # a restart. Verified before generalising: app/hub is the only `app/*/tools`
          # and no compose.yaml mounts or references such a path. 2026-09-09: the
          # whisper bake-off harness landed as app/whisper/bakeoff/ (519 files of dev
          # tooling) and bounced the whisper pod at converge — one red `services_whisper`
          # tick at 17:53:56Z — because nothing but this list knows what a pod reads.
          # Moved under app/whisper/tools/ the same evening: a folder of dev tooling in a
          # pod folder goes under `tools/`, nowhere else, until the src is an allow-list.
          && !(type == "directory" && baseNameOf path == "tools")
          # `blueprints/` is the same rule for DECLARATIONS a host unit pushes into a running service
          # (2026-09-27, [[authentik-setup]]): app/authentik/blueprints/ is read by
          # authentik-declarations and streamed into the worker, never mounted, so a declared user or
          # flow must not bounce the sign-in service — the kestra-flows reason (hosts/msa2/services.nix),
          # without a folder outside the pod's. Verified before adding: no other pod has a `blueprints`
          # directory, and no compose.yaml mounts one.
          && !(type == "directory" && baseNameOf path == "blueprints")
          # `workflows/` the same again (2026-10-19, [[imagegen-workflow-per-model]]): app/imagegen/workflows/
          # holds saved ComfyUI workflows and the scripts that build them, which reach the engine through
          # its door, by hand — never from the store — yet the folder rode in `src`, so adding fifteen
          # workflows would have cycled the pod, and any session live in it, at the converge. Verified
          # before adding: no other pod has a `workflows` directory, and no compose.yaml or supervisor
          # file names one.
          && !(type == "directory" && baseNameOf path == "workflows")
          # `.nix` is the same rule again (2026-09-04): a pod folder's nix files are
          # EVAL inputs — image.nix, container.nix — consumed when the system is built,
          # never by the running stack. They were in `src` only because they live in the
          # folder, so a COMMENT-ONLY edit rehashed it and cycled the pod: measured that
          # day, when session 33 rewrote craig's image.nix header and contract (its image
          # drvPath byte-identical, proven by building all three variants) and the converge
          # still took the whole craig stack down at 20:05:44Z — one red `services_craig`
          # tick at 20:05:12Z, green again at 20:07:12Z. Nothing is lost: a nix file that
          # changes the IMAGE changes the image derivation, and `allImages` below is
          # already a restart trigger, so a real move still bounces the pod while prose no
          # longer does. Verified before generalising: no compose.yaml mounts or reads a
          # `.nix` path, and no pod mounts its own folder wholesale (every bind mount names
          # a file under ./config/).
          && (type == "directory" || ! lib.hasSuffix ".nix" (baseNameOf path));
      };
      composeFile = "${src}/compose.yaml";

      # Read from pod.dir (the real folder), never from `src`: the store copy is filtered
      # and the two must not be able to disagree about what this pod declared.
      leash = stopLeash name pod.dir;

      # Store-built images (ADR-0075): each entry is a dockerTools stream script or a
      # docker-archive tar whose name:tag IS the pin — content-derived for a nix-built
      # image, vendor-version + the digest's first 12 hex for a pulled one (all 22 recipes,
      # and the press's own `recipe_label` refuses a tag without that suffix). So docker
      # already holding the tag means docker already holds that exact image, which is what
      # makes the skip below correct rather than merely fast.
      # Rendered as <NAME>_IMAGE=name:tag for compose to ''${VAR}-interpolate; a failed
      # load fails the unit loudly, which is the deploy health gate's signal.
      allImages = podImages pod;

      imageEnv = lib.listToAttrs (map
        (drv: lib.nameValuePair (imageEnvName drv) "${drv.imageName}:${drv.imageTag}")
        allImages);
      # The page rule's store path, only for a pod whose compose mounts it (`nginxSeats`).
      pageEnv = lib.optionalAttrs (pageRuleMounts pod > 0) {
        NGINX_PAGE_REVALIDATE = "${config.manamesh.nginxPageRevalidatePods}";
      };
      # The ambiguous-path rule's store path, only for a pod whose compose mounts it; a pod excused
      # from its encoded-slash line gets the variant without it (modules/nginx-ambiguous-paths.nix).
      pathEnv = lib.optionalAttrs (ambiguousRuleMounts pod > 0) {
        NGINX_REFUSE_AMBIGUOUS_PATHS = "${config.manamesh.nginxAmbiguousPathsPods}/${
          if config.manamesh.nginxAmbiguousPathsExcused ? ${name}
          then "refuse-ambiguous-paths-but-encoded-slash.conf"
          else "refuse-ambiguous-paths.conf"}";
      };
      podEnv = imageEnv // pageEnv // pathEnv;
      # The render nodes this pod maps in under their kernel name (`renderNodeResolver` above).
      renderNodes = podRenderNodes pod;
      # ⚠ loadImages SKIPS WHAT DOCKER ALREADY HAS. It used to load unconditionally, on the
      # belief that `docker load` of a present image is a fast no-op. It is not: docker reads
      # the WHOLE stream to find out, and [measured 2026-09-12 on msa2] that runs at ~400 MB/s
      # — 15.3 s for kokoro's 6.6 GB, and ~3.7 MINUTES for the tts engine's 89.4 GB image,
      # against the pod unit's TimeoutStartSec of 300 s, every converge and every restart. The
      # tag is the pin (above), so presence is a sound skip; a moved pin is a new tag and loads.
      # ⚠ WHAT A LOAD COSTS WHEN IT DOES RUN IS NOT MEASURED. The 2 m 33 s timed for the tts
      # engine's 58 GB store tar (2026-09-12) had every layer already in docker — the read,
      # not an unpack — so it says nothing about a moved pin, whose layers are new; and docker
      # on msa2 is the containerd image store, where a new image writes both its content and
      # its unpacked snapshots [read 2026-09-13]. A load that outlasts the 300 s start fails
      # the unit, and on a live switch deploy-pull rolls back and quarantines. The tts engine's
      # image moves by hand partly for this (ADR-0085 §3); its recipe header says what its first
      # move must decide. Two drv bodies share each seat (ADR-0075): streamLayeredImage outputs
      # an executable stream script, pullImage a plain docker-archive tar — the store mode bit
      # is the discriminator.
      # ⚠ ONE UNIT AT A TIME CHECKS AND LOADS AN IMAGE ([[pod-image-load-race]]). Pods that
      # share an image — the sidecar in all of them, busybox, nginx, postgres — start together
      # at boot and at a switch, and each checked and loaded on its own. At the 2026-09-13
      # boot four units found netbird:0.78.1 missing within 100 ms and all loaded it, and
      # manyfold's load died `AlreadyExists`: containerd's import writes each image record as
      # Update, then Create on NotFound, so two loads of one NAME can both miss and the second
      # Create fails [read in docker-v29.7.2's vendored client/import.go]. The pod stayed down
      # for hours, the press reds that at 6-pods, and on a live switch the same failure fails
      # the switch. So the check and the load run under a flock keyed by name:tag — the record
      # that collides — and a unit that finds another unit's load in flight waits, checks
      # again and finds the image. The check is inside the lock too: a name exists before its
      # load has finished unpacking, and a unit that trusted it there would start against a
      # half-loaded image.
      #   * Per image, never one lock for all: eleven different images loaded in parallel at
      #     that boot without an error, and one lock would have queued ~200 s of loads
      #     (whisper's alone took 58 s) against each pod's 300 s start.
      #   * The wait is bounded by that TimeoutStartSec, like the load it waits for. A holder
      #     that dies releases the lock with its file descriptor, so no lock outlives a unit.
      #   * One lock held at a time, taken in list order, so two pods cannot deadlock.
      #   * The directory is never a RuntimeDirectory=: systemd deletes that with the unit
      #     owning it, and a lock file unlinked under its holder lets the next unit lock a new
      #     file beside it. A `/` in a name becomes `_` in its file name; two names that
      #     collide that way only wait for each other.
      # tests/pod-image-load.nix forces the wait, a concurrent start and a failed load in a VM.
      # These notes live out here, never inside the '' text: a comment in there is part of the
      # script, so editing one rewrites every pod's ExecStartPre and restarts every running pod.
      loadImages = pkgs.writeShellScript "manamesh-${name}-load-images" ''
        set -euo pipefail
        ${pkgs.coreutils}/bin/mkdir -p ${imageLockDir}
        ${lib.concatMapStrings (drv:
          let ref = "${drv.imageName}:${drv.imageTag}"; in ''
          (
            if ! ${pkgs.util-linux}/bin/flock --nonblock 9; then
              echo "waiting for ${ref}: another unit holds its lock"
              ${pkgs.util-linux}/bin/flock 9
            fi
            if ${pkgs.docker}/bin/docker image inspect -- "${ref}" >/dev/null 2>&1; then
              echo "have ${ref}"
            else
              echo "loading ${ref}"
              if [ -x ${drv} ]; then
                ${drv} | ${pkgs.docker}/bin/docker load
              else
                ${pkgs.docker}/bin/docker load -i ${drv}
              fi
            fi
          ) 9>"${imageLockDir}/${builtins.replaceStrings [ "/" ] [ "_" ] ref}.lock"
        '') allImages}
      '';

      # One systemd unit running the stack. suffix = "" is the classic
      # single-unit pod (expression-identical to the pre-instances output, so
      # landing this refactor restarts NOTHING); "-<inst>" is one unit per
      # ENABLED instance (ADR-0016/0028 — first user: foundryvtt's two worlds).
      # `env` renders as systemd Environment= — the non-secret per-instance
      # parameters (e.g. INSTANCE=avernus) that compose ''${VAR}-interpolates.
      mkUnit = suffix: keyFile: envFiles: env:
        let
          # One env file per unit, so an instance never reads a sibling's (`renderNodeResolver`).
          renderEnv = "${renderNodeDir}/${name}${suffix}.env";
          resolveRenderNodes = lib.escapeShellArgs ([ "${renderNodeResolver}" renderEnv ]
            ++ lib.concatLists (lib.mapAttrsToList (var: link: [ var link ]) renderNodes));
        in
        {
          description = "manamesh pod: ${name}${suffix}";
          # autoStart=false (ADR-0045) drops the install edge: the unit EXISTS but nothing
          # starts it at boot/switch — runtime start/stop belongs to the games-control
          # daemon (dashboard clicks + the idle reaper). A stopped manual-start pod is the
          # DESIRED idle state, not drift; activation (and thus the deploy health gate)
          # never touches it. Everything else about the unit — restartTriggers on a
          # changed src (bounces it only if RUNNING), ExecStop on removal — is unchanged.
          wantedBy = lib.optional pod.autoStart "multi-user.target";
          after = [ "docker.service" "network-online.target" ];
          requires = [ "docker.service" ];
          wants = [ "network-online.target" ];
          path = [ pkgs.docker pkgs.docker-compose ];

          # ANY change under the pod folder rehashes `src`, so this single trigger
          # covers compose.yaml + everything in config/ → switch does down && up.
          # Store-built images join it belt-and-braces (the unit file already changes
          # with them via ExecStartPre/Environment).
          # The sidecar drv is in here too, so a bump of the ONE recipe file bounces
          # every pod — which is exactly the fleet move this shape exists to make cheap.
          # Last, each sops file the unit reads outside the pod folder (`outsideSopsFiles`),
          # so a value another folder holds restarts the pod as its own file's do; a pod that
          # reads none keeps the list, and its unit, as they were ([[lane2-sops-binds]]).
          restartTriggers = [ src ] ++ allImages
            ++ outsideSopsFiles pod (lib.optional (keyFile != null) keyFile ++ envFiles);

          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
            WorkingDirectory = "${src}";
            # NB_SETUP_KEY (+ any per-pod env) for the sidecar; a runtime path
            # (sops /run/secrets/… in prod), never a store path.
            EnvironmentFile =
              (lib.optional (keyFile != null) keyFile)
              ++ envFiles
              ++ lib.optional (renderNodes != { }) "-${renderEnv}";
            ExecStart = "${compose} -p ${project}${suffix} -f ${composeFile} up -d --remove-orphans";
            # `--timeout <leash>` and TimeoutStopSec come from ONE expression (stopLeash,
            # read from this pod's own compose.yaml) so the two numbers cannot drift.
            ExecStop = "${compose} -p ${project}${suffix} -f ${composeFile} down --timeout ${toString leash}";
            TimeoutStartSec = "300";
            TimeoutStopSec = toString (leash + stopLeashMargin);
            # Unconditional since the sidecar joined (was `optionalAttrs pod.images != []`):
            # every pod has at least one store image now. The script skips every image
            # docker already holds (see loadImages), so a converge that moved no pin costs
            # one `docker image inspect` per image. A pod that maps a render node resolves its
            # kernel name before its images are checked, the cheaper step and the one that can
            # refuse the start; every other pod keeps the one string, so its unit is unchanged.
            ExecStartPre =
              if renderNodes == { } then "${loadImages}"
              else [ resolveRenderNodes "${loadImages}" ];
          };
        }
        // lib.optionalAttrs (podEnv // env != { }) { environment = podEnv // env; };
    in
    if pod.instances == { } then {
      "manamesh-pod-${name}" =
        mkUnit "" pod.netbird.keyFile pod.environmentFiles (gpuEnv pod);
    } else
      # Per-instance units for the ENABLED instances only — a disabled
      # instance has no unit, and the switch stops the removed unit (its
      # ExecStop runs `compose down` from the OLD store path), which IS the
      # declarative world flip. Shared EnvironmentFiles (pod-level: e.g. the
      # one Foundry license) come first; the instance's own follow.
      #
      # exclusiveInstances (ADR-0052): every instance unit gets an ExecCondition
      # refusing start while a sibling instance is active — the systemd BACKSTOP
      # under games-control's friendly 409 (one Foundry license, runtime-tier
      # worlds). ExecCondition exit 1 = the unit is SKIPPED (condition failed),
      # never a red failure — and deliberately NOT Conflicts=, which would stop
      # the running sibling instead of refusing (a click must not kill a live
      # session).
      let
        enabled = lib.filterAttrs (_: i: i.enable) pod.instances;
        guard = iname:
          let siblings = lib.remove iname (lib.attrNames enabled);
          in lib.optionalAttrs (pod.exclusiveInstances && siblings != [ ]) {
            serviceConfig.ExecCondition = pkgs.writeShellScript
              "manamesh-${name}-${iname}-exclusive" ''
                for u in ${lib.concatMapStringsSep " "
                  (s: "manamesh-pod-${name}-${s}.service") siblings}; do
                  if ${pkgs.systemd}/bin/systemctl is-active --quiet "$u"; then
                    echo "refusing start: $u is active (exclusiveInstances — one license, one running instance)" >&2
                    exit 1
                  fi
                done
              '';
          };
      in
      lib.mapAttrs'
        (iname: inst:
          lib.nameValuePair "manamesh-pod-${name}-${iname}"
            (lib.recursiveUpdate
              (mkUnit "-${iname}" inst.netbird.keyFile
                (pod.environmentFiles ++ inst.environmentFiles)
                inst.environment)
              (guard iname)))
        enabled;

  enabledPods = lib.filterAttrs (_: p: p.enable) cfg.pods;

  # The lane-2 GPU grant (ADR-0083 §1, modules/gpu.nix): the facts a granted pod's compose
  # interpolates. The DEVICE itself is in the compose file, literally — the assertion
  # below is what makes that one name the declared one.
  dgpu = config.manamesh.gpu.dgpu;
  gpuEnv = pod:
    lib.optionalAttrs pod.gpu (
      {
        GPU_BDF = dgpu.bdf;
        GPU_ROOT_PORT = dgpu.rootPort;
        GPU_HOLD_MIN = toString dgpu.holdMinutes;
        GPU_QUEUE_DIR = dgpu.queueDir;
      }
      // dgpu.env
    );
  composeText = pod: builtins.readFile (pod.dir + "/compose.yaml");
  # The render nodes a pod's unit resolves before each start (`renderNodeResolver`): its own
  # `renderNodes`, and the declared card's for a `gpu = true` pod.
  podRenderNodes = pod:
    pod.renderNodes
    // lib.optionalAttrs (pod.gpu && dgpu != null) { GPU_RENDER_NODE = dgpu.renderNode; };
  # A long-syntax `source:` line naming exactly the declared node, and /dev/kfd granted.
  namesTheCard = pod:
    builtins.match ".*[[:space:]]source:[[:space:]]+${lib.escapeRegex dgpu.renderNode}[[:space:]].*" (composeText pod) != null;
  # The card mapped in under the kernel name its unit resolves, never a number ([[gpu-pods-kernel-name]]).
  targetsResolvedCard = pod:
    builtins.match ".*[[:space:]]target:[[:space:]]+${lib.escapeRegex "\${GPU_RENDER_NODE:?"}.*" (composeText pod) != null;
  grantsKfd = pod:
    builtins.match ".*-[[:space:]]+/dev/kfd[[:space:]].*" (composeText pod) != null;
  # The card queue's directory, bound at the SAME path inside ([[gpu-job-queue]], ADR-0083 §4
  # amended). One spelling only, `<dir>:<dir>` and nothing after it — which also refuses a
  # `:ro` mount, because a consumer writes its ticket there.
  mountsQueue = pod:
    builtins.match ".*-[[:space:]]+${lib.escapeRegex dgpu.queueDir}:${lib.escapeRegex dgpu.queueDir}[[:space:]].*" (composeText pod) != null;
  # Any OTHER /dev/dri source in a granted pod's compose is a second GPU or a number.
  otherDriSources = pod:
    lib.filter (l:
      builtins.match "[[:space:]]*-?[[:space:]]*source:[[:space:]]+/dev/dri/.*" l != null
      && builtins.match ".*${lib.escapeRegex dgpu.renderNode}.*" l == null
    ) (lib.splitString "\n" (composeText pod));

  # ── the page rule's lane-2 seat (modules/nginx-page-revalidate.nix, [[stale-page-shell]]) ──
  # Each nginx seat that serves pages mounts the rule into conf.d. The path reaches compose
  # as NGINX_PAGE_REVALIDATE, a store path in the unit's Environment, never a fixed host
  # path: a bind mount resolves its source once, so a moved rule would stay stale in a
  # running seat, while a new store path changes the unit and compose recreates the seat.
  # Only a pod that mounts the rule gets the variable, so no other pod's unit changes.
  # COUNTED, not parsed per seat: the seats (`image: ${NGINX_IMAGE…`), the rule mounts, and
  # the seats that replace nginx.conf with a file that declares no http block — a TCP
  # forwarder serves no pages (gitlab-runner's ci-forward). A pod passes when the first count
  # equals the other two together, so a spelling this cannot read fails closed.
  countMatches = re: text:
    builtins.length (builtins.filter builtins.isList (builtins.split re text));
  nginxSeats = pod:
    countMatches "image:[[:space:]]*\\$\\{NGINX_IMAGE[:}]" (composeText pod);
  pageRuleMounts = pod:
    countMatches ("-[[:space:]]+\\$\\{NGINX_PAGE_REVALIDATE(:\\?[^}]*)?}"
      + ":/etc/nginx/conf\\.d/page-revalidate\\.conf:ro") (composeText pod);
  declaresHttp = text:
    lib.any (l: builtins.match "[[:space:]]*http[[:space:]]*\\{.*" l != null)
      (lib.splitString "\n" text);
  streamOnlySeats = pod:
    lib.count
      # `pod.dir + "/…"` is path concatenation (see declaredGraces), never interpolation.
      (file: !(declaresHttp (builtins.readFile (pod.dir + "/${file}"))))
      (map builtins.head (builtins.filter builtins.isList (builtins.split
        "-[[:space:]]+\\./([^:[:space:]]+):/etc/nginx/nginx\\.conf" (composeText pod))));

  # ── the ambiguous-path rule's lane-2 seat (modules/nginx-ambiguous-paths.nix, [[nginx-ambiguous-paths-refused]]) ──
  # Every server block in a config a pod binds into /etc/nginx opens with
  # `include refuse-ambiguous-paths.conf;`, which nginx reads from the folder of its main config,
  # /etc/nginx, where compose mounts the rule from NGINX_REFUSE_AMBIGUOUS_PATHS: a store path in the
  # unit's Environment, as the page rule's, and only for a pod that mounts it. It cannot be loaded at
  # http level as the page rule is: nginx takes no `if` or `return` there.
  # READ, not counted: every file bound into /etc/nginx is read from pod.dir (a bound folder, every
  # file in it, so a config inside one is read too), whatever image the seat runs — the gateway's
  # nginx is its own image, which the page rule's count of NGINX_IMAGE seats never sees. Each line
  # that opens a server must stand alone, `server {`, and the first line after it that is not blank
  # or a comment must be the include; a server opened any other way (`server` and its `{` apart, or
  # more on the line) is refused, so a spelling this cannot read fails closed. A file with a stream
  # block and no http block is a TCP forwarder and has no paths (gitlab-runner's ci-forward).
  nginxBoundFiles = pod:
    lib.concatMap
      (rel:
        let p = pod.dir + "/${rel}";
        in if builtins.readFileType p == "directory"
        then map (f: { name = "${rel}/${lib.removePrefix "${toString p}/" (toString f)}"; path = f; })
          (lib.filesystem.listFilesRecursive p)
        else [{ name = rel; path = p; }])
      (map builtins.head (builtins.filter builtins.isList (builtins.split
        "-[[:space:]]+\\./([^:[:space:]]+):/etc/nginx[/:]" (composeText pod))));
  declaresStream = text:
    lib.any (l: builtins.match "[[:space:]]*stream[[:space:]]*\\{.*" l != null)
      (lib.splitString "\n" text);
  # Each server a pod's http configs open, as "file:line", with whether it opens with the rule.
  ambiguousPathServers = pod:
    lib.concatMap
      (file:
        let
          text = builtins.readFile file.path;
          lines = lib.splitString "\n" text;
          opens = l: builtins.match "[[:space:]]*server[[:space:]]*(\\{.*|#.*)?" l != null;
          alone = l: builtins.match "[[:space:]]*server[[:space:]]*\\{[[:space:]]*(#.*)?" l != null;
          ruled = l: builtins.match "[[:space:]]*include[[:space:]]+refuse-ambiguous-paths\\.conf;[[:space:]]*(#.*)?" l != null;
          said = l: builtins.match "[[:space:]]*(#.*)?" l == null;
          firstAfter = i: lib.findFirst said "" (lib.drop (i + 1) lines);
        in
        if declaresStream text && !(declaresHttp text) then [ ]
        else lib.concatLists (lib.imap0
          (i: l: lib.optional (opens l) {
            at = "${file.name}:${toString (i + 1)}";
            ok = alone l && ruled (firstAfter i);
          })
          lines))
      (nginxBoundFiles pod);
  ambiguousRuleMounts = pod:
    countMatches ("-[[:space:]]+\\$\\{NGINX_REFUSE_AMBIGUOUS_PATHS(:\\?[^}]*)?}"
      + ":/etc/nginx/refuse-ambiguous-paths\\.conf:ro") (composeText pod);

  # ── the sidecar's stop (2026-11-24, [[sidecar-stop-in-netbird-outage]]) ──
  #
  # WHAT WAS WRONG. The netbird image's entrypoint, PID 1 of every sidecar seat, runs `netbird up`
  # in the FOREGROUND, and bash runs its SIGTERM trap only once a foreground command has returned.
  # `netbird up` returns when the client has logged in at NetBird's management, so while that does
  # not answer, a sidecar that started in the meantime ignores docker's stop until its leash runs
  # out and docker forces it. On 2026-11-24, in NetBird's "Signal service instability" (msa2's
  # clients failed from 15:18Z, NetBird's incident 15:32–17:11Z), the mesh canary — restarted every
  # five minutes with 30 s to stop — was forced five times, and `hosts_msa2`'s
  # `container-force-killed` held that row red until the next switch; it did the same on 2026-10-12.
  # A pod whose sidecar starts in such an outage and is stopped before it ends (a landing, a backup,
  # a press) waits out its whole leash the same way. No leash can cover it: the wait lasts as long
  # as the outage.
  #
  # THE FIX IS DOCKER'S OWN. `init: true` puts docker's init (tini) in as PID 1, and
  # TINI_KILL_PROCESS_GROUP has it hand the stop to the seat's whole process group, so `netbird up`
  # gets the SIGTERM as well, ends, and the vendor's trap runs at once — its entrypoint runs as
  # shipped. Measured on msa2 with the image and `netbird up` waiting on a management that never
  # answers: `docker stop` in 2.15 s, against 20 s and a force-kill without the two lines.
  # ci/sidecar-stop.nix fires both branches in the gate: NetBird's entrypoint from the pinned image,
  # under the docker-init msa2's docker runs, stopped while a stand-in `netbird up` waits.
  #
  # Declared in each compose file, the runnable truth (ADR-0007), and refused below for a sidecar
  # seat that lacks either line. A seat is a service block that runs ${NETBIRD_IMAGE} with the
  # image's own entrypoint, read as text: what follows each two-space key, up to the next. A
  # service that borrows the image and runs a command of its own (`entrypoint:`) is no seat —
  # silverbullet-sync's fence takes it for its iptables and never runs `netbird up`. A pod with a
  # sidecar and no seat this can read fails too, so a spelling it cannot read is never a pass.
  sidecarSeats = pod:
    builtins.filter
      (block: builtins.match ".*\n    image:[[:space:]]*[$][{]NETBIRD_IMAGE.*" block != null
        && builtins.match ".*\n    entrypoint:.*" block == null)
      (builtins.filter builtins.isString
        (builtins.tail (builtins.split "\n  [A-Za-z0-9_.-]+:[^\n]*" (composeText pod))));
  stopsWhole = block:
    builtins.match ".*\n    init:[[:space:]]+true([[:space:]].*)?" block != null
    && builtins.match ".*\n      TINI_KILL_PROCESS_GROUP:[[:space:]]+\"1\"([[:space:]].*)?" block != null;

  # ── the sidecar's level (2026-11-25, [[reduce-log-noise]]) ──
  #
  # Every NetBird client the estate runs logs warnings and errors only: at INFO the sidecars alone
  # wrote about 30 % of msa2's journal text. Why, what warn gives up and how to read more from one
  # sidecar while debugging: estate-lib's netbird-level.nix. Declared in each compose file
  # like the stop above, one spelling, and refused below for a seat that declares anything else —
  # the image's own default is INFO, so a seat that declares nothing logs at INFO.
  logsWarn = block:
    builtins.match ".*\n      NB_LOG_LEVEL:[[:space:]]+[$][{]NB_LOG_LEVEL:-warn[}]([[:space:]].*)?" block != null;

  # ── what a pod reads from sops, and the restart that follows a rotation (2026-12-01,
  #    [[lane2-sops-binds]]; ADR-0073 rule 2 as amended that day) ──
  #
  # A CONTAINER READS A SECRET AS IT WAS WHEN DOCKER MADE THE CONTAINER: compose sets an env var
  # then, and a bind takes the file sops-nix had rendered then — on 2026-12-01 the runner's
  # config.toml was generation 1's copy, deleted, on a box at generation 59, equal to the live one
  # only because nothing had rotated. So a pod follows a rotation by restarting, and a switch
  # restarts a running pod whose unit changed. Its own folder's sops file rides in `src` and does
  # that. A value it read from ANOTHER folder's file changed nothing its unit held, and the pod kept
  # the old one with nothing red: livekit the LiveKit key in app/matrix, kestra fourteen values in
  # five folders, hello its setup key in secrets/ (an eval of msa2's 25 pods, 2026-12-01). So every
  # sops file a pod reads outside its folder is one of its restart triggers, traced from what it
  # reads: its env files, and each sops path its compose file names — a template by the secrets its
  # content's placeholders name.
  #
  # NOT sops-nix's `restartUnits`: on these hosts sops-nix runs in the activation script, where a
  # restart it asks for STARTS a unit that was not running — a manual-start game pod would boot at
  # a rotation — and 26.05's switch-to-configuration calls that way deprecated, to go in 26.11
  # (read in switch-to-configuration-ng, 2026-12-01; [[sops-restart-units-2611]]). A restart trigger
  # restarts only a running unit, as `src` does.
  #
  # WHAT THE TRACE CANNOT READ IS REFUSED (the assertions below), so nothing it misses passes:
  #   * an env file that is no sops secret or template this host declares — a store file, or a file
  #     some unit writes, holds what nothing here reads (factorio and minecraft handed compose their
  #     secret's PATH in a store file until 2026-12-01);
  #   * a template with no content: built from `file`, which the trace does not read;
  #   * a path under /run/secrets in the compose file that no secret or template declares — a
  #     directory there hands the container age-keys.txt or every rendered secret, and a name
  #     nothing renders is a directory docker makes in its place;
  #   * a bind source in a ''${VAR} the unit does not set itself (compose would take it from an env
  #     file, which holds secrets, never a path), or sets to a path sops renders: a seat binds a
  #     sops file by its literal path, so the trace reads it in the compose file.
  # A bind of ONE declared file is how a pod hands a seat a secret file — docker's own way (compose
  # delivers a secret "by bind-mounting a single file") — and it follows a rotation as an env var
  # does. A lane-1 container is the other case: nothing restarts it when a value changes, so it
  # decrypts its own file inside and binds no sops path at all (refused at the end of this file).
  sopsSecrets = config.sops.secrets;
  placeholderSecret = lib.listToAttrs
    (lib.mapAttrsToList (n: p: lib.nameValuePair (toString p) n) config.sops.placeholder);
  templateSecrets = t: lib.unique (lib.concatMap
    (m: lib.optional (placeholderSecret ? ${lib.head m}) placeholderSecret.${lib.head m})
    (lib.filter builtins.isList (builtins.split "(<SOPS:[0-9a-f]+:PLACEHOLDER>)" t.content)));
  # Every path sops-nix renders on this host, and the secrets each carries.
  sopsPathSecrets =
    lib.mapAttrs' (n: s: lib.nameValuePair s.path [ n ]) sopsSecrets
    // lib.mapAttrs' (n: t: lib.nameValuePair t.path (templateSecrets t)) config.sops.templates;
  sopsTemplateAt = lib.mapAttrs' (n: t: lib.nameValuePair t.path t) config.sops.templates;
  # The compose file as code: each line up to its comment, so prose that names a path is no use of it.
  composeCode = pod:
    map (l: lib.head (builtins.split "(^|[[:space:]])#" l)) (lib.splitString "\n" (composeText pod));
  # Each path under /run/secrets the compose file names, in any key — a volume, `source:`, `file:`.
  composeSopsPaths = pod: lib.unique (lib.concatMap
    (l: map lib.head (lib.filter builtins.isList (builtins.split "(/run/secrets[^[:space:]:\"',}]*)" l)))
    (composeCode pod));
  # Each ''${VAR} a bind source starts with: `- ''${VAR…}:target`, `source: ''${VAR…}`, `file: ''${VAR…}`.
  composeVarSources = pod: lib.unique (lib.concatMap
    (l:
      let
        short = builtins.match "[[:space:]]*-[[:space:]]+[\"']?[$][{]([A-Za-z_][A-Za-z0-9_]*)[^}]*[}]:.*" l;
        long = builtins.match "[[:space:]]*(-[[:space:]]+)?(source|file):[[:space:]]+[\"']?[$][{]([A-Za-z_][A-Za-z0-9_]*).*" l;
      in lib.optional (short != null) (lib.head short) ++ lib.optional (long != null) (lib.elemAt long 2))
    (composeCode pod));
  # Every env file a pod's units read, the setup key's included; a path's store context is dropped,
  # since it names no secret and an attribute name may not carry one.
  podEnvFiles = pod: map builtins.unsafeDiscardStringContext
    (lib.optional (pod.netbird.keyFile != null) pod.netbird.keyFile ++ pod.environmentFiles
      ++ lib.concatMap (i: lib.optional (i.netbird.keyFile != null) i.netbird.keyFile ++ i.environmentFiles)
        (lib.filter (i: i.enable) (lib.attrValues pod.instances)));
  # The sops files a unit reads that `src` does not carry: those outside the pod's folder.
  outsideSopsFiles = pod: envFiles:
    let
      files = map (s: sopsSecrets.${s}.sopsFile)
        (lib.concatMap (p: sopsPathSecrets.${p} or [ ])
          (map builtins.unsafeDiscardStringContext envFiles ++ composeSopsPaths pod));
    in lib.unique (lib.filter (f: !(lib.hasPrefix "${toString pod.dir}/" (toString f))) files);
  # The units a pod runs as (`mkPod`): one, or one per enabled instance.
  podUnits = name: pod:
    if pod.instances == { } then [ "manamesh-pod-${name}" ]
    else map (i: "manamesh-pod-${name}-${i}") (lib.attrNames (lib.filterAttrs (_: i: i.enable) pod.instances));
  # A lane-1 container's binds, as the host paths they read.
  containerBinds = lib.concatLists (lib.mapAttrsToList
    (cname: c: lib.mapAttrsToList
      (mountPoint: b: {
        inherit cname;
        host = builtins.unsafeDiscardStringContext (toString (if b.hostPath == null then mountPoint else b.hostPath));
      })
      c.bindMounts)
    config.containers);
in {
  imports = [ ./gpu.nix ./nginx-page-revalidate.nix ./nginx-ambiguous-paths.nix ];

  options.manamesh.pods = lib.mkOption {
    description = "Per-service container pods (ADR-0003/0016). One enable line per service.";
    default = { };
    type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
      options = {
        enable = lib.mkEnableOption "the ${name} pod";

        autoStart = lib.mkOption {
          type = lib.types.bool;
          default = true;
          description = ''
            Whether the pod's unit is wanted by multi-user.target. false = the
            ADR-0045 manual-start class (game servers): the unit exists and is
            startable/stoppable at runtime (games-control), but boot, deploy
            activation and the health gate never start it. Only game pods use
            false; every other service stays declarative-only.
          '';
        };

        dir = lib.mkOption {
          type = lib.types.path;
          description = ''
            Folder holding compose.yaml (+ optional config/). Copied into the
            Nix store (minus any .env). Relative compose paths resolve here.
          '';
        };

        images = lib.mkOption {
          type = lib.types.listOf lib.types.package;
          default = [ ];
          description = ''
            Store-built images for this pod (ADR-0075): dockerTools
            streamLayeredImage/pullImage derivations. THE POD'S OWN images — the
            netbird sidecar is appended to every pod by this module and must not be
            listed here (modules/netbird-sidecar-image.nix). Each is docker-load'ed in
            ExecStartPre and exposed to compose as <NAME>_IMAGE=name:tag
            (imageName uppercased, dashes to underscores) for ''${VAR}
            interpolation. The content-derived tag is the pin; rollback rides
            the NixOS generation, which carries the previous derivation.
          '';
        };

        sidecar = lib.mkOption {
          type = lib.types.bool;
          default = true;
          description = ''
            Whether the pod gets the estate's mesh sidecar — its own peer (ADR-0003), the
            shape of every service. false is for a pod with no mesh identity at all, which
            only msa2's own host reaches: the obsidianai agent's doors (ADR-0095 §4) are the
            first. The sidecar's image is then neither loaded nor a restart trigger, and an
            assertion refuses such a pod a setup key or a compose line naming that image.
          '';
        };

        gpu = lib.mkOption {
          type = lib.types.bool;
          default = false;
          description = ''
            The pod is a consumer of the host's discrete GPU (ADR-0083; the lane-2
            dialect). The compose file names the card's by-path render node LITERALLY
            in long syntax plus /dev/kfd — an assertion refuses a compose that names
            another node or none, so the name stays declared once (modules/gpu.nix)
            — and the unit's Environment carries the grant's facts for compose to
            ''${VAR}-interpolate: GPU_BDF, GPU_ROOT_PORT, GPU_HOLD_MIN and the card's
            env (CT2_CUDA_ALLOCATOR). Docker's device cgroup is the fence; the pod
            must add nothing else (never /dev/dri whole, never privileged). Inside,
            the card is mapped under its kernel name, `target: ''${GPU_RENDER_NODE:?…}`,
            which the unit resolves before each start (`renderNodes`) — asserted.
          '';
        };

        renderNodes = lib.mkOption {
          type = lib.types.attrsOf (lib.types.strMatching
            "/dev/dri/by-path/pci-[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7]-render");
          default = { };
          example = { JELLYFIN_RENDER_NODE = "/dev/dri/by-path/pci-0000:01:00.0-render"; };
          description = ''
            Render nodes the pod maps in under their KERNEL name, `{ VAR = <by-path link>; }`:
            before each start the unit follows each link and hands compose
            `VAR=/dev/dri/renderD<n>` for a long-syntax `target: ''${VAR:?…}`. libdrm and ROCm
            open a render node by the name sysfs gives it, which is probe order, so it is read
            at each start and never written in compose (ADR-0083 §1 as amended 2026-11-28). A
            `gpu = true` pod gets GPU_RENDER_NODE for the declared card without naming it here.
          '';
        };

        netbird.keyFile = lib.mkOption {
          type = lib.types.nullOr lib.types.str;
          default = null;
          description = ''
            Path to an EnvironmentFile providing NB_SETUP_KEY (and optional
            NB_MANAGEMENT_URL etc.) for the sidecar. A RUNTIME path — a sops
            secret at /run/secrets/… in production (ADR-0009), not a store path.
          '';
        };

        environmentFiles = lib.mkOption {
          type = lib.types.listOf lib.types.str;
          default = [ ];
          description = ''
            Additional EnvironmentFiles for the pod's compose (app secrets:
            DB/admin passwords, …), appended after netbird.keyFile. RUNTIME
            paths — sops secrets at /run/secrets/… (ADR-0009), never store
            paths. Keeps the mesh-identity key (netbird.keyFile) separate from
            app secrets instead of overloading one file (first used by Nextcloud,
            Phase 6).
          '';
        };

        maxEnabledInstances = lib.mkOption {
          type = lib.types.nullOr lib.types.ints.positive;
          default = null;
          description = ''
            Upper bound on simultaneously ENABLED instances, asserted at eval
            time — a violation fails `nix flake check` and never reaches
            `deploy`. Was the ADR-0028 license guard while the world flip was
            declarative; foundryvtt moved to runtime exclusion instead
            (`exclusiveInstances`, ADR-0052 — both worlds enabled, at most one
            RUNNING). Still the right tool for a bound on enabled-and-
            auto-started instances. null = unlimited.
          '';
        };

        exclusiveInstances = lib.mkOption {
          type = lib.types.bool;
          default = false;
          description = ''
            Runtime mutual exclusion across this pod's instances (ADR-0052):
            each instance unit gets an ExecCondition that refuses to start
            while any sibling instance is active. The systemd backstop under
            games-control's 409 — the license bound for manual-start
            (autoStart=false) worlds, where "which instance runs" is runtime
            state, not git state. Refuse-to-start by design, never
            Conflicts= (stop-the-other).
          '';
        };

        instances = lib.mkOption {
          default = { };
          description = ''
            Parametrised copies of this pod (ADR-0016, implemented Phase 8;
            first user: foundryvtt's two worlds — ADR-0028). Empty = the
            classic single-unit pod, byte-identical to before this option
            existed. Non-empty = one unit per ENABLED instance
            (manamesh-pod-<svc>-<inst>, compose project manamesh-<svc>-<inst>)
            sharing the same `dir`: ONE compose.yaml, parametrised purely by
            environment — compose interpolates ''${VAR} from the instance's
            `environment` (non-secret, e.g. INSTANCE=avernus) and from the
            EnvironmentFiles (pod-level `environmentFiles` first — shared
            secrets like the one Foundry license — then the instance's own).
            Pod-level `enable` stays the master switch; pod-level
            `netbird.keyFile` is UNUSED with instances (each instance is its
            own mesh peer). Named volumes are namespaced by the per-instance
            project, so nb-state (the mesh identity) survives disable/enable
            flips per instance.
          '';
          type = lib.types.attrsOf (lib.types.submodule ({ name, ... }: {
            options = {
              enable = lib.mkEnableOption "the ${name} instance";

              netbird.keyFile = lib.mkOption {
                type = lib.types.nullOr lib.types.str;
                default = null;
                description = ''
                  Per-instance NB_SETUP_KEY EnvironmentFile — each instance is
                  its own sidecar peer. A RUNTIME sops path (ADR-0009), never
                  a store path.
                '';
              };

              environmentFiles = lib.mkOption {
                type = lib.types.listOf lib.types.str;
                default = [ ];
                description = ''
                  Per-instance extra EnvironmentFiles, appended AFTER the
                  pod-level (shared) ones. RUNTIME sops paths (ADR-0009).
                '';
              };

              environment = lib.mkOption {
                type = lib.types.attrsOf lib.types.str;
                default = { };
                description = ''
                  Non-secret per-instance variables, rendered as systemd
                  Environment= and consumed by compose ''${VAR} interpolation
                  (container names, hostnames, data-dir paths — e.g.
                  INSTANCE=avernus). Secrets stay in EnvironmentFiles.
                '';
              };
            };
          }));
        };

        # NOTE — deliberately not implemented yet (test-first; ADR-0016):
        #   * hostMounts : NAS/NFS bind-mounts into the pod — pods bind-mount
        #                  host paths directly in compose for now; revisit if
        #                  a pod ever needs mount-unit ordering.
        # Lands with its own gate rather than as untested surface now.
      };
    }));
  };

  config = lib.mkMerge [
  (lib.mkIf (enabledPods != { }) {
    # The license guard (ADR-0028): counts ENABLED instances per pod against
    # maxEnabledInstances. Eval-time, so the flake-check gate catches a
    # both-worlds-on PR before it can ever reach `deploy`.
    assertions = lib.mapAttrsToList
      (name: pod:
        let n = lib.count (i: i.enable) (lib.attrValues pod.instances);
        in {
          assertion = pod.maxEnabledInstances == null || n <= pod.maxEnabledInstances;
          message = ''
            manamesh.pods.${name}: ${toString n} instances enabled, but
            maxEnabledInstances = ${toString pod.maxEnabledInstances} (Foundry: ONE
            license = ONE running world — ADR-0028; a second license bumps the bound).
          '';
        })
      enabledPods
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: lib.optionals pod.gpu [
        {
          assertion = dgpu != null;
          message = "manamesh.pods.${name}: gpu = true, but this host declares no manamesh.gpu.dgpu (modules/gpu.nix).";
        }
        {
          assertion = dgpu == null || namesTheCard pod;
          message = ''
            manamesh.pods.${name}: gpu = true, but its compose.yaml has no long-syntax
            `source: ${if dgpu == null then "<renderNode>" else dgpu.renderNode}` line.
            The card is named by PCI address, literally, in long syntax (ADR-0083 §1 —
            short syntax cannot carry the colons; a number moves between boots).
          '';
        }
        {
          assertion = dgpu == null || targetsResolvedCard pod;
          message = ''
            manamesh.pods.${name}: gpu = true, but its compose.yaml does not map the card in under
            `target: ''${GPU_RENDER_NODE:?…}`. ROCm opens the card as /dev/dri/renderD<the minor KFD
            reports>, which is probe order, so the name inside is the one the unit resolves from the
            by-path link before each start — a number written here holds only while the boot finds
            the card first ([[gpu-pods-kernel-name]], ADR-0083 §1 as amended 2026-11-28).
          '';
        }
        {
          assertion = dgpu == null || grantsKfd pod;
          message = "manamesh.pods.${name}: gpu = true, but its compose.yaml grants no `- /dev/kfd` (ADR-0083 §1: the two nodes, nothing else).";
        }
        {
          assertion = dgpu == null || mountsQueue pod;
          message = ''
            manamesh.pods.${name}: gpu = true, but its compose.yaml does not bind the card
            queue. Add, to the granted container's volumes, exactly:

                - ${if dgpu == null then "<queueDir>" else "${dgpu.queueDir}:${dgpu.queueDir}"}

            One job runs on this card at a time, in arrival order, and a consumer takes its
            turn through that directory ([[gpu-job-queue]], ADR-0083 §4 amended). A granted
            pod that cannot reach it is the second unmanaged model on the card that the queue
            exists to prevent — so this is an eval error rather than a runtime surprise.
          '';
        }
        {
          assertion = dgpu == null || otherDriSources pod == [ ];
          message = ''
            manamesh.pods.${name}: gpu = true, but its compose.yaml names another /dev/dri
            source than the declared card: ${lib.concatStringsSep " | " (otherDriSources pod)}
          '';
        }
      ])
      enabledPods)
    # Every image a pod loads, its sidecar's included, is built from the images' package set
    # (`imagePkgs`, flake.nix; [[images-own-pin]], ADR-0080's amendment of 2026-11-23), so a release
    # bump of the hosts leaves the pod where it is. The mark is modules/images-overlay.nix's: no store
    # path tells the two sets apart while they stand on one revision, so this is the only place a
    # recipe called with the hosts' set can be caught before their next release moves it.
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: map
        (drv: {
          assertion = (drv.packageSet or null) == "images";
          message = "manamesh.pods.${name}: image ${drv.imageName or drv.name} is not built from the images' package set — its recipe takes `{ pkgs = imagePkgs; }` (flake.nix, modules/images-overlay.nix; ADR-0080's amendment of 2026-11-23), or a release bump of the hosts moves the pod with them";
        })
        (podImages pod))
      enabledPods)
    # A pod with no sidecar (`sidecar = false`) is asked for nothing of a mesh identity.
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: lib.optionals (!pod.sidecar) [
        {
          assertion = pod.netbird.keyFile == null
            && lib.all (i: i.netbird.keyFile == null) (lib.attrValues pod.instances);
          message = "manamesh.pods.${name}: sidecar = false, but a netbird.keyFile is set — a pod with no sidecar has no mesh identity to enroll (modules/service-pod.nix).";
        }
        {
          assertion = builtins.match ".*[$][{]NETBIRD_IMAGE.*" (composeText pod) == null;
          message = "manamesh.pods.${name}: sidecar = false, but its compose.yaml names \${NETBIRD_IMAGE} — that image is not loaded for this pod, so the seat could never start (modules/service-pod.nix).";
        }
      ])
      enabledPods)
    # Every sidecar seat stops when docker asks, also while `netbird up` waits on NetBird
    # (`sidecarSeats` above).
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: lib.optionals pod.sidecar [
        {
          assertion = sidecarSeats pod != [ ] && lib.all stopsWhole (sidecarSeats pod);
          message = ''
            manamesh.pods.${name}: its compose.yaml has ${toString (builtins.length (sidecarSeats pod))} sidecar seat(s) (a service
            whose image is ''${NETBIRD_IMAGE…}, with the image's own entrypoint), and every one
            must declare, in that service:

                init: true
                environment:
                  TINI_KILL_PROCESS_GROUP: "1"

            Without them docker's stop reaches the image's entrypoint alone, which holds it while
            `netbird up` waits on NetBird's management — the whole leash, then a force-kill, in
            every NetBird outage (modules/service-pod.nix, "the sidecar's stop"). A pod with a
            sidecar and no seat read here fails too: write the image line as `image: ''${NETBIRD_IMAGE…}`.
          '';
        }
      ])
      enabledPods)
    # Every sidecar seat logs warnings and errors only (`logsWarn` above).
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: lib.optionals pod.sidecar [
        {
          assertion = sidecarSeats pod != [ ] && lib.all logsWarn (sidecarSeats pod);
          message = ''
            manamesh.pods.${name}: every sidecar seat in its compose.yaml must declare, in that
            service's environment:

                  NB_LOG_LEVEL: ''${NB_LOG_LEVEL:-warn}

            Every NetBird client the estate runs logs warnings and errors only; at INFO the sidecars
            alone wrote about 30 % of msa2's journal text (modules/service-pod.nix, "the sidecar's
            level"; estate-lib's netbird-level.nix says how to read more while debugging).
          '';
        }
      ])
      enabledPods)
    # The page rule (modules/nginx-page-revalidate.nix): every seat that serves pages loads it.
    ++ lib.mapAttrsToList
      (name: pod:
        let
          seats = nginxSeats pod;
          rules = pageRuleMounts pod;
          streams = streamOnlySeats pod;
        in {
          assertion = seats == rules + streams;
          message = ''
            manamesh.pods.${name}: compose.yaml has ${toString seats} nginx seat(s),
            ${toString rules} mounting the estate's page rule and ${toString streams} serving no
            HTTP. Every seat that serves pages mounts the rule (modules/nginx-page-revalidate.nix)
            in its volumes, exactly:

                - ''${NGINX_PAGE_REVALIDATE:?the page rule (modules/nginx-page-revalidate.nix -> service-pod.nix)}:/etc/nginx/conf.d/page-revalidate.conf:ro

            A seat that replaces /etc/nginx/nginx.conf passes only when that file has no http block.
          '';
        })
      enabledPods
    # The ambiguous-path rule (modules/nginx-ambiguous-paths.nix): every server opens with it.
    ++ lib.mapAttrsToList
      (name: pod:
        let
          servers = ambiguousPathServers pod;
          unruled = map (s: s.at) (lib.filter (s: !s.ok) servers);
          mounts = ambiguousRuleMounts pod;
        in {
          assertion = unruled == [ ] && (servers == [ ] || mounts > 0);
          message = ''
            manamesh.pods.${name}: ${toString (lib.length servers)} nginx server(s) in the configs it
            binds into /etc/nginx${lib.optionalString (unruled != [ ]) (", and these do not open with the estate's ambiguous-path rule: " + lib.concatStringsSep ", " unruled)}${lib.optionalString (servers != [ ] && mounts == 0) ", and its compose does not mount the rule"}.
            Every server opens, alone on its line, with the rule as its first directive
            (modules/nginx-ambiguous-paths.nix):

                server {
                    include refuse-ambiguous-paths.conf;

            and the seat mounts it in its volumes, exactly:

                - ''${NGINX_REFUSE_AMBIGUOUS_PATHS:?the ambiguous-path rule (modules/nginx-ambiguous-paths.nix -> service-pod.nix)}:/etc/nginx/refuse-ambiguous-paths.conf:ro
          '';
        })
      enabledPods
    # One <NAME>_IMAGE per image (`imageEnvName` above): a second image of one name would leave
    # compose and the estate GC's keep-set with the first alone.
    ++ lib.mapAttrsToList
      (name: pod:
        let
          names = map imageEnvName (podImages pod);
          shared = lib.unique (lib.filter (n: lib.count (x: x == n) names > 1) names);
        in {
          assertion = shared == [ ];
          message = "manamesh.pods.${name}: ${lib.concatStringsSep ", " shared} named by more than one image — the unit's env keeps the first, so compose and the estate GC's keep-set never see the others (modules/service-pod.nix).";
        })
      enabledPods
    # What a pod reads from sops is read whole here (`outsideSopsFiles` above), or refused: every env
    # file a declared sops secret or template, and a template one the trace can read.
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: map
        (p: {
          assertion = sopsPathSecrets ? ${p} && (sopsTemplateAt.${p}.content or "secret") != "";
          message = if !(sopsPathSecrets ? ${p}) then ''
            manamesh.pods.${name}: it reads the env file ${p}, which is no sops secret or template
            this host declares. A pod's env files are sops runtime files (ADR-0009), so the module can
            trace what each carries and restart the pod when it changes; a store file, or a file some
            unit writes, holds what nothing reads here. A path a seat binds is written in compose.yaml
            ([[lane2-sops-binds]], modules/service-pod.nix).
          '' else ''
            manamesh.pods.${name}: it reads the template ${p}, which has no content — built from
            `file`, which the module does not read, so a change to a secret it renders could not
            restart the pod. Write it as `content` ([[lane2-sops-binds]], modules/service-pod.nix).
          '';
        })
        (podEnvFiles pod))
      enabledPods)
    # Each path under /run/secrets a compose file names is one file sops renders: never a directory
    # of them, never a name nothing renders.
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: map
        (p: {
          assertion = sopsPathSecrets ? ${p};
          message = ''
            manamesh.pods.${name}: its compose.yaml names ${p}, which no sops secret or template
            on this host renders. A seat binds ONE declared file, by its literal path: a directory
            there hands the container age-keys.txt or every rendered secret, and a name nothing
            renders becomes a directory docker makes in its place ([[lane2-sops-binds]],
            modules/service-pod.nix).
          '';
        })
        (composeSopsPaths pod))
      enabledPods)
    # A bind source in a ''${VAR} is a path the unit sets itself, and never one sops renders.
    ++ lib.concatLists (lib.mapAttrsToList
      (name: pod: lib.concatMap
        (unit: map
          (var:
            let
              env = config.systemd.services.${unit}.environment;
              value = if env ? ${var} && env.${var} != null
                then builtins.unsafeDiscardStringContext (toString env.${var}) else null;
            in {
              assertion = value != null && !(lib.hasPrefix "/run/secrets" value || sopsPathSecrets ? ${value});
              message = if value == null then ''
                manamesh.pods.${name}: its compose.yaml binds ''${${var}}, which ${unit} does not set:
                compose would take it from an env file, and an env file holds secrets, never a path to
                bind. Set it in the unit's environment, or write the path ([[lane2-sops-binds]],
                modules/service-pod.nix).
              '' else ''
                manamesh.pods.${name}: ${unit} sets ''${${var}}, which its compose.yaml binds, to
                ${value}, a path sops renders. A seat binds a sops file by its literal path in
                compose.yaml, where the module traces it and restarts the pod when it changes
                ([[lane2-sops-binds]], modules/service-pod.nix).
              '';
            })
          (composeVarSources pod))
        (podUnits name pod))
      enabledPods);

    virtualisation.docker.enable = lib.mkDefault true;
    systemd.services = lib.mkMerge (lib.mapAttrsToList mkPod enabledPods);
  })
  # A lane-1 container binds no path sops manages, on every host, pods or none (the head of the
  # sops trace above says why).
  {
    assertions = map
      (b: {
        assertion = !(lib.hasPrefix "/run/secrets" b.host || sopsPathSecrets ? ${b.host});
        message = ''
          containers.${b.cname}: it binds ${b.host}, a path sops manages. Nothing restarts a lane-1
          container when a value changes, so the bind would hold the value from before a rotation for
          as long as the container runs, and a directory there holds every secret. The container
          decrypts its own file inside (new-service-onboarding.md §4, lane 1; [[lane2-sops-binds]]).
        '';
      })
      containerBinds;
  }
  ];
}
