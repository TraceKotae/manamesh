---
title: probepi keeps its time through a power cut, then looks names up through a resolver of its own
description: "probepi is a Raspberry Pi 3 with no clock; a resolver that checks signatures refuses every answer until the time is set, and setting the time needs a name looked up first, so it would start off the mesh after a power cut; its time is made safe first, then it runs unbound like every other box"
area: mesh
type: change
parent: boxes-stay-on-mesh
status: done
size: 1
adr: "ADR-0078, ADR-0093, ADR-0105"
opened: 2026-11-29
sessions: 1
closed: 2026-12-04
---

## What

probepi, the printers' Pi, has no clock of its own. A resolver that checks the signatures on its answers refuses every
answer until the time is right, and setting the time needs a name looked up first — so after a power cut such a box
would start cut off from the mesh, with its card in a reader as the only way back. Its time is made safe first; then it
gets a resolver of its own like every other box.

## Done means

probepi rejoins the mesh by itself after a power cut and looks names up through a resolver of its own.

## Log
- 2026-11-29 — opened at the close of session #7 of [[boxes-stay-on-mesh]] ([[far-relay-worth-it]]'s closing Log):
  Daniel's *"3. id say all boxes"* (*"unbound"*), and probepi's clock in a session of its own (*"as recommended."*).
  - `[R]` A Raspberry Pi 3 has no clock of its own, so DNSSEC validation refuses answers after a power cut until its
    time is set ([[house-resolver]]'s Log); `docs/runbook-reboot-round.md` has a Pi's clock. probepi's break-glass is
    its card in a reader at an admin station (its repo's `hardware.nix`; ADR-0068 #7), and its systems are prebuilt on
    msa2 (ADR-0078).
  - `[M]` 2026-11-15: it asks `1.1.1.1` then `9.9.9.9` on its Wi-Fi. 2026-11-29: msa2's agent pairs with it Relayed — it
    sits on network 31, which reaches no other network.
- 2026-12-01 — its blocker closed at session #14 of [[boxes-stay-on-mesh]]: every box in a repo of its own but probepi
  runs estate-lib's `own-resolver.nix` and `mesh-relay-facts.nix` with its repo's addresses, staged and taken at its lane's
  word ([[own-resolver-box-repos]]'s Log), the shape this task gives probepi once its time is safe.
- 2026-12-04 — **session #13 of [[boxes-stay-on-mesh]] starts**, from NixMain. Daniel's calls on the agent's plan:
  *"1. yes, allow a narrow skip signatures skip"* — asking why it would fix the loop, answered with the NixMain run below
  — *"2. a"*, the rule in estate-lib for every box that runs timesyncd; *"3. a"*, probepi takes it the way every landing
  reaches it, switched and then booted once as a trial; *"4. a yes im in reach of probepi"*, a real power cut with the
  saved time pushed back about five days; then *"understood. go"*.
  - `[M]` probepi at 14:11Z: no clock chip (`/sys/class/rtc` empty), systemd 260.5. Its boot of 2026-12-02 set the clock
    to the built-in date `2026-03-17 19:55:52` at +3.7 s (`System time advanced to built-in epoch`); it read
    `19:07:35` that day when timesyncd started at +21.8 s, and NTP stepped it at +64.8 s after `0.nixos.pool.ntp.org`,
    asked through the lease's `1.1.1.1 9.9.9.9`. timesyncd's saved time was 10 s old (every minute). The agent, 0.71.4,
    programs resolved on wt0; polkit loaded and inactive; no dhcpcd; 575 MB available of 865.
  - `[M]` The root's SOA signature valid from 04:00Z for 13 days, .org's from 12:11Z for 21; ntp.org, pool.ntp.org and
    netbird.io carry no DS (org's does). NetBird's certificates: `api.` and `signal.netbird.io` from 2026-10-30,
    `relay.netbird.io` from 2026-11-24.
  - `[R]` unbound 1.26.2: `val-sig-skew-max` 24 h, `ede` off unless set. systemd 260.5: timesyncd's unit sets
    `SYSTEMD_NSS_RESOLVE_VALIDATE=0`, and resolved sets CD upstream only when it checks signatures itself
    (`resolved-dns-transaction.c:2084`), which the estate's does not — so unbound checks timesyncd's lookups; a
    SERVFAIL with no EDE is retried with fewer features, then sent to the scope's next server (`:1251-1335`,
    `dns_transaction_limited_retry`), the road by which NetBird's names should reach Google through the delegate
    while unbound refuses — unmeasured. NixOS 26.05: timesyncd is off in a container (`!boot.isContainer`), and
    `unbound-anchor` failing does not stop unbound (`|| echo "Root anchor updated!"`).
  - `[M]` On NixMain, unbound 1.26.2 on its loopback, its clock set by `val-override-date`
    (`/tmp/claude-1000/s/829972738317/scratchpad/unbound-clock-test/run.sh`): with the right clock the pool's name,
    `github.com` and `relay.netbird.io` answered; five days back and at 2026-03-17 all three SERVFAIL — `signature
    before inception date from … for DS org. while building chain of trust`; with `domain-insecure` for the four pool
    names the pool's name answered and the other two still SERVFAIL.
- 2026-12-04 — **estate-lib's half, built** on its branch `own-resolver-time-servers`: `own-resolver.nix` hands unbound
  the names the box's timesyncd asks for — NixOS's `servers` and `fallbackServers` — as `domain-insecure`, only where
  timesyncd runs, absent elsewhere so a container's `unbound.conf` is what it was; `own-resolver-test.nix` reads it back
  on fixture boxes and in unbound's own file.
  - `[M]` Fired at build, each red read back by name and the file restored from HEAD: the rule turned off (*where
    timesyncd runs, the names it asks for skip the signature check* and *a box's own time servers skip it* not held);
    the file read for a name it lacks (`unbound.conf has no domain-insecure line …`); the rule on in a container (`a box
    that runs no timesyncd has a name skip the signature check`). Green with `no-addresses`, the errexit lint and the
    facts' test.
  - `[M]` Against that branch: probepi's system gains unbound, its file with the four pool names, the delegate, the facts'
    units and NetworkManager's and resolved's files (NetworkManager's units restart for theirs; dbus' and polkit's
    triggers move with the system's path, which gains unbound) — its NetBird unit unchanged, and the pin's move from
    `c5bf621` brings nothing else it runs (nix-diff); msa2's, nas's and kopia's differ in `unbound.conf` alone, no
    container's.
- 2026-12-04 — **landed: estate-lib !49** (`1e256fd`, merged 17:28:54Z, its main gate green 17:30:02Z, its copy on msa2's
  GitLab carrying it; merge-watch `MERGED`).
- 2026-12-04 — **probepi landed: !46** (`2119352`, merged 17:33:05Z unsquashed, main's tip the commit itself; its gate,
  pipeline 6143, green). msa2's builder summoned by hand on `manamesh-builders` at 17:33:27Z; probepi's tick of 17:37Z
  switched to it and booted it once as a trial, which committed — read from the hub's relay at 17:39:42Z, 4.5 min after
  the merge.
  - `[M]` Read back at 17:40Z: booted and current the new system, no failed unit. resolved asks `127.0.0.1` alone, with no
    fallback list; wt0 carries the mesh's zone at probepi's own address; `wlan0` no server, while NetworkManager holds the
    lease's `1.1.1.1 9.9.9.9` and prints `dns=none`, `rc-manager=unmanaged`, `systemd-resolved=false`; `search
    netbird.cloud`; the delegate's current server `127.0.0.1`. With the cache bypassed `github.com`, `cache.nixos.org`, the
    probe name, the pool's name and NetBird's names answered, `forge.manamesh.org` on wt0. unbound's file names the four
    pool names `domain-insecure`.
  - `[M]` The boot, by its monotonic clock: the clock to the built-in date at +3.7 s, to the saved time `17:37:44` at
    +21.6 s (PID 1, after the switch to the real root), timesyncd +22.4 s, resolved +23.4 s, unbound +31.9 s,
    `tryboot-health` healthy +48.6 s (wt0 after 15 s), committed +53.5 s, NTP through unbound at +65.4 s, stepped to
    `17:39:11`. No failed lookup among the boot's 1,042 lines; resolved's `degraded feature set` for NetBird's DNS on wt0
    stands in the boot before too, three times — not this change's. The agent on `streamline-de-fra1-5`, Frankfurt; the
    facts' first run, 17:39:35Z, `lookup: true` and the agent's relay `de-fra1-5`. unbound holds 12 MB; 535 MB available.
  - `[M]` The bench on probepi: its own `unbound.conf` on `127.0.0.1@5399` in a capped transient unit, its clock set by
    `val-override-date`. Five days back and at 2026-03-17 the pool's name answered (4 addresses) and `github.com` and
    `relay.netbird.io` SERVFAIL; five days back with the four `domain-insecure` lines taken out, all three SERVFAIL. The
    box's own unbound untouched, every name answering after.
- 2026-12-04 — **the row reads probepi: manamesh !2115** (`6c8f81b`, merged 17:53:27Z, its gate green 17:55:58Z, msa2, nas
  and kopia applied by 17:59:18Z, merge-watch `LANDED`), with estate-lib's pin at `1e256fd`, so msa2, nas and kopia carry
  the rule too.
  - `[M]` msa2's look by hand at 17:59Z: `ok — … probepi: lookup answered, 1 near`. msa2, nas and kopia: unbound active
    with the four pool names `domain-insecure`, `github.com` answering, no failed unit; Gatus with no row failing.
- 2026-12-04 — **the drill of the row's red on probepi**, in a transient unit capped at 10 min whose `ExecStopPost` started
  unbound and reloaded resolved however it ended, waiting for a flag.
  - `[M]` unbound stopped at 18:00:00Z: `github.com`, `cache.nixos.org` and the probe name `Connection refused` — no
    public server stands in; NetBird's names answered through the delegate, its current server `8.8.8.8`, over `wlan0`;
    `forge.manamesh.org` on wt0. The facts by hand at 18:00:21Z: `"lookup": false`. msa2's look at 18:00:30Z: `red
    probepi-resolver-silent`, Gatus failing `mesh_relays` that second and paging. The flag at 18:00:44Z: unbound back, the
    delegate on `127.0.0.1`, the facts `"lookup": true` at 18:00:47Z, msa2's look `ok` and Gatus passing at 18:00:49Z —
    19 s red. One read inside resolved's reload failed (`No appropriate name servers`), the next answered.
- 2026-12-04 — **the power cut**, Daniel at the box. timesyncd stopped and its saved time set back to `2026-11-29
  18:01:09` at 18:01:09Z, so the box would wake five days behind: past every signature's window, inside NetBird's
  certificates (`api.` and `signal.netbird.io` from 2026-10-30, the Frankfurt relays from 2026-11-24, read at 17:45Z).
  - `[M]` The plug pulled at 18:02:04Z (sshd dark); nothing for 15 min, then Daniel: *"the cable moved. I re-seated it
    properly."* — the first re-plug never powered the box. Meanwhile `hosts_probepi` red at 18:10:12Z (its heartbeat) and
    `mesh_relays` at 18:16:36Z (`unread-10m-probepi-facts`), each paging.
  - `[M]` Power back at about 18:17:38Z (by the box's uptime), sshd answering on the mesh at 18:18:27Z — 49 s. The boot,
    by its monotonic clock: the built-in date at +3.7 s, the saved `2026-11-29 18:01:09` at +22.5 s; timesyncd +23.4 s,
    resolved +24.4 s, unbound +33.6 s, NetBird +34.2 s — its log stamped `2026-11-29T18:01:28Z` on — setting its peers up
    by +48.3 s; `tryboot-health` healthy at +50.0 s, wt0 addressed after 16 s; NTP at +63.0 s, `0.nixos.pool.ntp.org`
    looked up through unbound with the clock still five days behind, stepping it to `2026-12-04 18:18:41`.
  - `[M]` After it: the delegate's current server `8.8.8.8`, though unbound had started before NetBird and was never
    stopped — unbound's refusals moved NetBird's names to Google, the failover read in resolved's source above, now
    measured; every name answering through unbound, no failed unit, the saved time current. The facts at 18:19:14Z:
    `"lookup": true`, the agent on `streamline-de-fra1-5`, Frankfurt, drawn through Google. msa2's look at 18:19:32Z
    `ok — … probepi: lookup answered, 1 near`; Gatus passing `mesh_relays` at 18:19:31Z and `hosts_probepi` at
    18:21:29Z, no row failing.
- 2026-12-04 — **session #13 done**, its exit met: probepi rejoined the mesh by itself after a power cut that woke it five
  days behind, and looks names up through unbound of its own, which the row reads — each part fired once on purpose: the
  rule's refusals at build, the loop on the box's own file with unbound's clock set back, the row's red with unbound
  stopped, the power cut. Left as they are, named: NetBird's names on probepi sit on Google until resolved next reloads or
  the box reboots, by design (ADR-0105, Consequences); nixci, wallbee and forgebee take the time servers' rule at the next
  move of their estate-lib pins. What outlives this task is in ADR-0105's amendment of 2026-12-04, `netbird/README.md`
  «Relays», `docs/runbook-reboot-round.md` (the Pi's clock), and probepi's runbook («Names, and the clock»).

