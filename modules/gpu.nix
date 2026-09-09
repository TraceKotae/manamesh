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
{ lib, ... }:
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
          description = "The by-path render node — the only spelling a grant may use (ADR-0082 decision 4).";
        };
        holdMinutes = lib.mkOption {
          type = lib.types.ints.positive;
          default = 30;
          description = "ADR-0083 §2: a consumer's engine exits this many minutes after its last job.";
        };
        env = lib.mkOption {
          type = lib.types.attrsOf lib.types.str;
          default = { CT2_CUDA_ALLOCATOR = "cub_caching"; };
          description = "Environment every consumer is handed WITH the card. The allocator pin: dgpu.md carries its removal condition.";
        };
      };
    }));
  };
}
