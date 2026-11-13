# control/rpi3-reaper — the estate's shutdown order (ADR-0026)

The reaper was a Raspberry Pi 3, normally off, that shut the whole estate down in order when it was
switched on. It retired on 2026-11-08 ([[reaper-retired]]): its card was read and wiped, its mesh
identity removed, and its board was to become `route36pi`, which retired before it ever ran
([[pi-consolidation]] #8). A button on the wall will
take its place ([[fleet-off-button]]); until then the estate is shut down by hand — "Taking the whole
estate down by hand" in [`docs/runbook-reboot-round.md`](../../docs/runbook-reboot-round.md).

What stays here is `reaper-mission.sh`, the mission the reaper ran, because its `TARGETS` line is the
estate's shutdown order and each host's deadline in it:

- `modules/safe-stop.nix` reads each flake host's deadline from that line at eval and refuses to build
  a host whose stop bound plus 150 s exceeds it, or a host the line does not name exactly once. Moving
  the file or reshaping the line stops msa2, nas and kopia from building; prose added to the file must
  never repeat a `host:ip:seconds` triple.
- The UPS's shutdown reuses the order ([[ups-clean-shutdown]]).

The hosts still carry the `reaper` user and its public key (`modules/reaper-target.nix`, and each box
repo's copy). The private half was on the wiped card, so nothing can log in with it; the user and key
leave when the button replaces them ([[fleet-off-button]]). Never test that key against a host — any
login with it powers the host off. Its static check is `ssh root@<host> cat
/etc/ssh/authorized_keys.d/reaper`.

The rest of the reaper — its flash script, provisioning and units — is in git history
(`git log -- control/rpi3-reaper`).
