# 100. No Crucial hardware

- Status: Accepted — Daniel's call of 2026-11-07, at the close of [[power-cut-recovery]]: *"This is
  not the first time crucial gear has acted up. other instances include nixmains ssds. We will put a
  ban on crucial hardware moving forward."*
- Date: 2026-11-07
- Deciders: Daniel
- Anchors: [0070](0070-self-hosted-forge-for-architecture-repos.md) (the forge on forgepi, which a
  Beelink replaces — [[forge-beelink]]), [0014](0014-storage-layout.md) (where the estate's data lives)

## Context

forgepi's drive is a Crucial P3. It has dropped off the Pi's PCIe bus with a recorded panic on
2026-09-11, 2026-10-11 and 2026-10-18, twice more on 2026-11-07, and rebooted a third time that day
from a cause no record kept ([[forgepi-drive-gen1-watch]]). Each record says the same thing: the
controller stopped answering and did not come back after a reset. The drive's own health log stayed
clean, and the same adapter on buildpi and wallpi runs Samsung drives that have never dropped. Turning
the drive's power saving off and slowing its link did not stop it. Other Crucial gear has misbehaved in
the estate before: nixmain's SSDs (Daniel).

## Decision

1. **No Crucial hardware enters the estate from 2026-11-07** — no Crucial drive, memory or other part,
   whether bought on its own or inside a machine.
2. **The ban looks forward.** It replaces nothing already in service; replacing a part listed below is a
   call of its own.

## Consequences

- **What it reaches today**, read from each box's block devices on 2026-11-07:
  - forgepi: Crucial P3 500 GB (`CT500P3PSSD8`) — leaves with forgepi ([[forge-beelink]]).
  - msa2: Crucial P310 2 TB (`CT2000P310SSD8`) — its only NVMe: the root and every database.
  - kopia: Crucial P310 500 GB (`CT500P310SSD8`) — its root; the backup pool is Seagate.
  - nixmain: two Crucial BX500 4 TB (`CT4000BX500SSD1`, SATA) and a Crucial P3 Plus 2 TB
    (`CT2000P3PSSD8`).
  - Unread: nixci's drive names no maker (`512GB SSD`), and no box ships `dmidecode`, so memory makers
    were not read.
- **A machine is checked on arrival.** The Beelink that replaces forgepi comes with its own SSD and
  RAM; a Crucial part among them is swapped before the box joins the estate.
- **Nothing enforces it.** A purchase happens off the estate, where no gate can see it, and the list
  above is a read by hand (`lsblk -d -o MODEL`). Boxes could report their drive models and a check could
  red on a Crucial one; that is not built.

## Alternatives considered

- **Replace only forgepi's drive, or ban only the P3.** Not chosen: the trouble is not one model's
  (nixmain's SSDs).
- **Keep the drive and pull more levers** — its host memory buffer, a lower power state, a longer
  watchdog for better records ([[forgepi-drive-gen1-watch]]). Not chosen: the box is being replaced.
