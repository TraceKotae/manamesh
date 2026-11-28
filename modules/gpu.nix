# modules/gpu.nix — the discrete GPU as ONE declaration every consumer's grant is rendered
# from (ADR-0083 §1: the name declared once, three lane dialects; §2: the hold as one
# declared value; ADR-0083's 2026-09-07 consequence: the grant carries the allocator).
#
# WHY ONE PLACE. A `DeviceAllow` naming a path that does not exist is silently skipped —
# no grant, no failed unit, the consumer quietly on software — so a BDF typed per consumer
# is a class of invisible failure. And the CTranslate2 allocator pin is a fact about the
# CARD (gfx1201 faults or answers wrong under the async allocator, hosts/msa2/dgpu.md), so
# it rides with the card's grant rather than being remembered per consumer
# ([[gpu-grant-carries-allocator]]). Lane 2 renders this into a pod's environment
# (modules/service-pod.nix `gpu`); lanes 0 and 1 get their dialect with their first
# consumer.
{ config, lib, ... }:
let
  cfg = config.manamesh.gpu.dgpu;
in
{
  options.manamesh.gpu.dgpu = lib.mkOption {
    default = null;
    description = "The host's discrete GPU, declared once; null on hosts without one.";
    type = lib.types.nullOr (lib.types.submodule ({ config, ... }: {
      options = {
        bdf = lib.mkOption {
          type = lib.types.strMatching "[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7]";
          description = "The card's PCI address (0000:06:00.0 on msa2, ADR-0082).";
        };
        rootPort = lib.mkOption {
          type = lib.types.strMatching "[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\\.[0-7]";
          description = "The root port whose AER counters a consumer's receipt reads (ADR-0083 §5).";
        };
        renderNode = lib.mkOption {
          type = lib.types.str;
          readOnly = true;
          default = "/dev/dri/by-path/pci-${config.bdf}-render";
          description = "The by-path render node — the only spelling a grant may use (ADR-0082 decision 4); a pod maps it in under the kernel name its unit resolves from it at each start (GPU_RENDER_NODE, modules/service-pod.nix).";
        };
        holdMinutes = lib.mkOption {
          type = lib.types.ints.unsigned;
          default = 0;
          description = ''
            ADR-0083 §2 (amended 2026-09-12): a consumer's engine exits this many minutes
            after its last job. ZERO is the estate's posture — the model unloads when its
            job ends and jobs take turns instead (queueDir below), because the 30 minutes
            this used to be was measured paying 67:1: a 26.9 s render whose model loaded in
            7.5 s held the card for 1811 s afterwards, and no second job came. At 0 the
            engines still run their hold loop, as the BACKSTOP for any path that does not
            reach the end-of-job unload — a child orphaned by a crashing request is reaped
            within a tick rather than living until the pod restarts.
          '';
        };
        queueDir = lib.mkOption {
          type = lib.types.str;
          default = "/var/lib/gpu-queue";
          description = ''
            ONE JOB ON THE CARD AT A TIME, IN ARRIVAL ORDER ([[gpu-job-queue]], ADR-0083 §4
            amended). The directory every consumer takes its turn through: `turn.lock` is the
            mutual exclusion the kernel enforces, `seq` the ticket counter, `queue/` the
            waiting tickets. Each granted pod bind-mounts this path at the same path inside,
            spelled in its own compose.yaml the way the device is — modules/service-pod.nix
            asserts it, because a granted pod that cannot take a turn is exactly the second
            unmanaged model on the card the queue exists to prevent.

            Why a directory of files and not a daemon: no pod here shares a PID namespace, so
            nothing PID-based works across them, while an flock is held by an open file and
            released by the kernel when the holder dies — no reaper, no timeout, no sweeper.
          '';
        };

        session = lib.mkOption {
          default = null;
          description = ''
            THE ONE CONSUMER THAT HOLDS THE CARD WHILE A PERSON WORKS (ADR-0088, amending
            ADR-0083 §2/§4 for it): imagegen's ComfyUI opens the card when its process starts,
            so the unit that takes a turn there is a SESSION, not a job, and `holdMinutes = 0`
            above is not its rule. Its three numbers are declared here, once, because three
            readers must agree on them: the pod's supervisor (which enforces them), the
            imagegen lane check (which reds a session past them) and the tts lane check
            (which calls a wait behind a session healthy only while that session is inside
            them). null = no session-shaped consumer on this host.
          '';
          type = lib.types.nullOr (lib.types.submodule {
            options = {
              who = lib.mkOption {
                type = lib.types.str;
                description = "The name the session's tickets carry in the card queue — how a lane check tells a session from a job.";
              };
              idleMinutes = lib.mkOption {
                type = lib.types.ints.positive;
                description = "The session ends this long after its last prompt or the moment its queue drained — Daniel's number, declared in hosts/msa2/dgpu.nix.";
              };
              tabGraceSeconds = lib.mkOption {
                type = lib.types.ints.positive;
                description = "With no browser tab attached, the session ends after this grace — a reload re-attaches within a second.";
              };
              maxHours = lib.mkOption {
                type = lib.types.ints.positive;
                description = "The backstop: past this many hours of holding the card the session takes no new prompt and ends with the running one (Daniel: 12, the session's own clock).";
              };
            };
          });
        };

        env = lib.mkOption {
          type = lib.types.attrsOf lib.types.str;
          default = { CT2_CUDA_ALLOCATOR = "cub_caching"; };
          description = "Environment every consumer is handed WITH the card. The allocator pin: dgpu.md carries its removal condition.";
        };
      };
    }));
  };

  # THE QUEUE'S OWN FILES, created wherever a card is declared rather than remembered per
  # host: a granted pod whose queue directory is absent refuses to start, so the directory
  # is not something a host may forget to make.
  #
  # The modes are the whole permission story, and they are smaller than they look. `flock`
  # works on an fd opened O_RDONLY [measured 2026-09-12], so `turn.lock` is 0444 — nothing
  # writes the mutex, ever. `seq` and `queue/` are group `render`, which both granted
  # containers already join as belt-and-braces (`group_add: "303"`), so whisper's uid 1500
  # and the speech engine's uid 0 reach them the same way. `queue/` is STICKY: each consumer
  # creates and removes only its own ticket, and a ticket left by a killed consumer is
  # stepped over by everyone (unlocked = its owner is gone) and aged out here rather than
  # unlinked across uids. 7 days, not one: the age must not outlive a legitimately long job.
  config = lib.mkIf (cfg != null) {
    systemd.tmpfiles.rules = [
      "d ${cfg.queueDir} 0755 root root -"
      "d ${cfg.queueDir}/queue 1775 root render 7d"
      "f ${cfg.queueDir}/seq 0664 root render - 0"
      "f ${cfg.queueDir}/turn.lock 0444 root root -"
    ];
  };
}
