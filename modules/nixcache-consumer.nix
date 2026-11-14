# modules/nixcache-consumer.nix — nas and kopia ask msa2's cache first (ADR-0102, decision 2;
# [[harmonia-store]]). msa2's store already holds most of each box's system — of nas's 1.69 GiB it
# lacked 84 MiB, of kopia's 1.68 GiB 70 MiB (2026-11-10) — and harmonia serves it over the wire
# between them, where the same files from cache.nixos.org can crawl. Measured 2026-11-14, one
# 206.8 MB file from harmonia: kopia 107 MB/s, nas 51 MB/s.
#
# The settings are estate-lib's nix-cache.nix, the copy every x86 box of the estate imports; this
# file hands it the cache's address and is imported by the hosts that take from it.
#
# - NO NEW TRUST. A box that imports this trusts cache.nixos.org's key and no other, and the module
#   refuses a build that adds one. It takes from msa2 what cache.nixos.org signed and what is named
#   by its own content, and still builds its own system: what msa2 built itself carries only msa2's
#   signature, and Nix passes it over.
# - NEVER NEEDED (ADR-0060's first two invariants): with msa2 down or the mesh away a Nix run tries
#   the cache five times, 5 s each, then passes it over and fetches from cache.nixos.org as before
#   — about half a minute a run (measured 2026-11-14 on wallbee against a port nothing serves:
#   29.8 s, then the fetch). So a deploy never fails for want of msa2, and nothing pages when the
#   cache cannot be reached.
# - BY ADDRESS. These boxes' agents resolve no mesh name (hosts/kopia/configuration.nix says why),
#   so the cache is named by msa2's host address on the mesh, held by value as hosts/nas/nfs.nix
#   holds it: re-pin both if msa2 ever re-enrols. The mesh lets them reach it as members of
#   `srv_acc_nixcache` (netbird/groups.tf).
# - NOT msa2. The store is the cache; a box asking itself would be a loop, and the assertion below
#   says so by name.
#
# Reading it on a box: `nix config show substituters`; `curl -s http://100.94.12.253:5000/nix-cache-info`;
# and in a deploy's journal, `copying path '…' from 'http://100.94.12.253:5000'` beside
# `from 'https://cache.nixos.org'` and `building '…drv'` (docs/runbook-nixcache.md).
{ config, estate-lib, ... }:
{
  imports = [ "${estate-lib}/nix-cache.nix" ];

  manamesh.nixCache.url = "http://100.94.12.253:5000";

  assertions = [{
    assertion = config.networking.hostName != "msa2";
    message = "modules/nixcache-consumer.nix: msa2 serves the estate's cache from its own store and never asks it.";
  }];
}
