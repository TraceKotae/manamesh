# control/estate-off — the estate's shutdown order (ADR-0026)

`order.json` is the order in which the whole estate is powered off, and each box's deadline in it.
It replaced the retired reaper's mission script on 2026-11-14, whose `TARGETS` line held the same
order ([[fleet-off-button]]); the reaper is in git history (`git log -- control/rpi3-reaper`).

**The order.** The first box goes alone: msa2, because nas exports `/tank` to it over a hard NFS
mount and nas's own shutdown hangs while msa2 still holds it (ADR-0021). Every other box goes once
msa2 is dark or its deadline has passed — except a box with `"after"`, which waits until the box it
names is dark, however long that takes: nas waits for msa2. The `runner`, forgebee, goes last,
because it runs the shutdown. A box is dark after a minute of silence on its mesh port 22, and one
still answering its deadline after its shutdown was sent is sent it again.

**Who reads it.**
- `modules/safe-stop.nix`, at eval: a flake host's deadline must cover its prepared stop plus 150 s
  for the shutdown itself, and a flake host the file does not name exactly once does not build.
- `modules/estate-off.nix`, at eval: the `runner`'s `key`, below.
- forgebee's run — the wall's button starts it — from the copy of `deploy` forgebee's applier keeps.
  Until that run is live ([[fleet-off-button]]), the estate is shut down by hand in this order:
  "Taking the whole estate down by hand" in [`docs/runbook-reboot-round.md`](../../docs/runbook-reboot-round.md).

**The runner's key.** forgebee's run logs into every box as the user `estate-off`, with a key born on
forgebee whose private half exists nowhere else (forgebee's README, «The estate's shutdown»).
`runner.key` is its public half, written here first. Every box hands it to estate-lib's
`estate-off.nix` from its own repo, since estate-lib holds code and no box's facts: msa2, nas and
kopia read it out of this file; nixci, probepi and wallbee each carry a copy, pointing back here. A
new key on forgebee — a reinstall of that box bears one — moves this line and the three copies, and
until a box has it forgebee's check names that box: *it does not take this run's key*.

**Changing it.** A box joins with its name, its mesh address — pinned here, because the run reads no
DNS — and a deadline, and takes estate-lib's `estate-off.nix` in its own repo, handed the runner's
key; forgebee's check names it until it does. A box that leaves takes its line with it
(`box-offboarding.md`, §7). A box's address moves only if it enrols again.
