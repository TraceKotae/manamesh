# app/obsidianai/units-tie.nix — how the two inner units are TIED, as one definition.
#
# The pod ran the API and the worker under one entrypoint whose `wait -n` promised: if either
# dies, both restart, and the worker only ever starts after the API. That promise is
# load-bearing, not cosmetic — the API's startup sweep (src/main.py, "Stale-job recovery") is the
# ONLY thing that requeues a job the worker died inside, so a worker that came back alone would
# leave that job 'processing' forever, and an API that came back alone would requeue a job a
# still-running worker is mid-way through (a duplicate reply in the room).
#
# Two consumers import this file so the shape that was PROVEN is the shape that SHIPS:
#   * app/obsidianai/container.nix — the real units, merged onto these attrs;
#   * tests/obsidianai-unit-tie.nix — two stub units with exactly these attrs, each half killed
#     on purpose (`nix build .#vmTests.x86_64-linux.obsidianai-unit-tie`).
# checks.obsidianai-invariants reads the tie back off the container's units in the gate.
{
  # The API pulls the worker up whenever IT starts (Wants — boot, restart, auto-restart), and a
  # worker restart drags the API along (PartOf on this side), so the sweep runs either way.
  # This Wants is the worker's ONLY pull at boot: the worker is deliberately not wantedBy
  # multi-user.target, so its network wait can never hold the inner boot (container.nix).
  api = {
    wants = [ "obsidianai-worker.service" ];
    partOf = [ "obsidianai-worker.service" ];
  };
  # The worker cannot run without the API (Requires + BindsTo), starts after it (After), and
  # follows every stop/restart of it (PartOf).
  worker = {
    requires = [ "obsidianai-api.service" ];
    after = [ "obsidianai-api.service" ];
    bindsTo = [ "obsidianai-api.service" ];
    partOf = [ "obsidianai-api.service" ];
  };
}
