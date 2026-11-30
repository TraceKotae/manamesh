# runbook — omada-stats (router & network stats export)

Exports the Omada network's stats as JSON for the hub dashboard's network card.
Runs on **msa2** as `omada-stats.timer` → `/var/lib/omada-stats/latest.json` (schema
`omada-stats/v1`), refreshed every 2 min.

Module: `hosts/msa2/omada-stats.nix` · collector: `hosts/msa2/omada-stats/omada_stats.py`
· secrets: `secrets/hosts/msa2-omada.yaml`

## The estate's Omada kit

| Role | Device | Address |
|---|---|---|
| Controller | OC200 **v1.0**, controller `6.2.14.11`, firmware `1.41.11` | `192.168.0.2` |
| Gateway | ER7412-M2 v1.20, firmware `1.2.1 Build 20260811` (takes new firmware by itself, daily — below) | `.1` on **every** subnet it serves |
| Switch | SG2008P v3.20 | `192.168.0.3` |
| AP | EAP650(EU) v1.0 | `192.168.0.4` |

Site `home` = `6674379b6b9920278859b257` · omadacId = `ed0d554d194ca48005675f3bb0bf4ec3`

Each device's firmware as it runs now, read on msa2 at the app's Viewer role (the path refuses
without `page` and `pageSize`): `sudo omada-stats --env-file "$ENV" --raw
"sites/6674379b6b9920278859b257/devices?page=1&pageSize=100"`, each row's `firmwareVersion`.

## Two sources, because one is not enough

**Inventory + health** comes from the OC200's **Open API** (`client_credentials`, app role
**Viewer** — see ⚠ Security): device cpu/mem/uptime/status, client counts
(total/wired/wireless/guest), PoE draw, ports. The same app feeds the hourly stranger check on
36 and 31 (below, "The stranger check").

**WAN throughput** comes from **SNMPv3 on the gateway**. This is not a preference —
no Omada Open API version exposes live throughput. Verified endpoint-by-endpoint on
controller **5.14.26.23** and again after upgrading to **6.2.14.11**:

- `dashboard/isp-load?start&end` exists but returns points containing **only `time`**,
  no values — it is the multi-WAN load-balancing widget and is empty on a single WAN.
- `gateways/{mac}` and `gateways/{mac}/ports` are config only (pvid, duplex, link mode).
- A sweep of ~50 name variants (`traffic`, `throughput`, `bandwidth`, `statistics`,
  `usage`, `realtime`, …) under `sites/{id}/`, `dashboard/` and `insight/` returned no
  non-404s, and TP-Link's northbound spec has no traffic paths.

Don't go looking again — it isn't there.

## ⭐ Two beats, because the OC200 is a small box

The unit still fires every 2 minutes, but most of those runs never speak to the
controller. Measured against 192.168.0.2 on 2026-08-02:

| | cost |
| --- | --- |
| fresh TLS handshake to the OC200 | **~60 ms** |
| a request on an already-open connection | **~1.4 ms** |
| the four inventory GETs, each incl. handshake + auth | 280–477 ms |

The first version opened a connection per call and re-authorized every run, so it spent
~4,300 requests and ~4,300 handshakes a day — on data that changes by the minute. Three
things fixed that, and all three are visible in the snapshot's `timing` block:

- **one connection per run**, reused (`api_handshakes` should read `1`, never `6`);
- **the token is cached between runs** in `/run/omada-stats/token.json` — tmpfs, 0600,
  `RuntimeDirectoryPreserve=yes` (a oneshot's RuntimeDirectory is otherwise deleted the
  instant the run ends). ⭐ It must NEVER move to `/var/lib/omada-stats`: that directory
  is bind-mounted into the hub pod, which holds no tokens by design. A unit test pins it;
- **the controller half is carried over** for `inventoryMaxAge` (default 300 s). In
  between, a run is SNMP against the gateway and nothing else: `api_calls: 0`.

The WAN rate keeps the full 2-minute beat, because that is the number that moves.

Two timestamps come out of this and the page reads both: **`collected_at`** (this
snapshot, stamped when the WAN sample ended) and **`inventory_at`** (when the controller
was last asked). The wall greys the client/talker/hardware rows on the second one —
a single timestamp would have claimed those rows were as fresh as the dials.

To watch the controller answer on every beat again (debugging), pass
`--inventory-max-age 0`.

## ⭐ Addressing

Both halves are plain LAN routing since **ADR-0063** (docker pools → `172.16.0.0/12`):

- **SNMP targets `192.168.0.1`** — the router's canonical management address, chosen
  for durability: it survives msa2 being replugged onto another port/VLAN, where a
  per-subnet gateway leg (`192.168.28.1`) would silently stop being ours. Reachable
  only since ADR-0063. The router answers on every subnet leg it serves, so the host's
  own gateway remains the manual fallback if VLAN ACLs ever pinch `.0.1`.
- **The controller `192.168.0.2`** is an ordinary LAN host via the default gateway. No
  host route exists for it, **by design** — do not add one back.

### History (why this section used to be called "traps")

Docker's built-in pools on msa2 squatted `192.168.0.0/20` and `192.168.32.0/20`,
colliding with LAN VLAN 1 and the wifi VLAN. That shadowed `.0.1` (a bridge held it as
a **local** address — unfixable by routing; `ping` "succeeded" in 0.04 ms, msa2 pinging
itself) and `.0.2` (a container ARP-answered it — msa2 got its own nginx 404 in 2 ms).
The `/32` workaround shipped in #700 was **reverted** (#705 closed unmerged): a host
`/32` to `.0.2` hijacks *reply* routing for whichever container happens to hold that
IP — on the 2026-08-01 post-reap boot that was ytqueue's sidecar, deaf until
`ip route del` (Management reconnected in 5 s). The holder varies per boot, so a
boot-reliable `/32` = a random pod severed every boot. The boot-time add also lost a
race against dhcpcd ("Nexthop has invalid gateway"), and living in
`networking.interfaces` baked route config into stage-1 — an ADR-0021 staged reboot per
edit. ADR-0063 removed the squat instead of patching around it.

### ⭐ Exit 4 right after a boot = wrong endpoint, not the cert

With broken addressing, `192.168.0.2` resolves onto a docker bridge and the pin
**correctly refuses** the wrong certificate (seen live 2026-08: vault-sidecar serving
the `*.manamesh.org` wildcard — vault was a docker pod then; it is a lane-1 container
since 2026-08-23, so expect a different container name, not a different mechanism). Do **not** re-pin. Triage: `ip route get 192.168.0.2` — a
`br-…` device means a pool squat regressed; `docker network inspect` the offender for a
`192.168.*` subnet (ADR-0063 forbids them; the fix is recreating that network, i.e.
stop→start its pod). A *genuine* re-pin case (controller upgrade) presents with the
controller reachable and `ip route get` showing `via 192.168.28.1 dev enp4s0`.

**The same exit 4 with a clean route: another device at the controller's address** (measured
2026-10-11, [[triangle-containment]]). The route went through the gateway (`via 192.168.28.1 dev
enp3s0` that day) and no docker network sat in `192.168.*`, and the pin still refused — rightly: after
the estate had been off, the switch answered at `192.168.0.2` and the controller sat at
`192.168.0.4`. Do **not** re-pin, and do not point the collector at the new address: the gear gets
its addresses back. To tell the cases apart, ask the address what it is, which sends no credential:

```sh
curl -sk --max-time 8 https://192.168.0.2/api/info      # the controller: JSON with controllerVer; a switch: TP-Link's 501 page
curl -skI --max-time 8 https://192.168.0.2/ | grep -i '^server:'    # `Web Switch` is the switch
OMADA_HOST=192.168.0.4 omada-stats --show-pin           # a neighbour that prints the pinned fingerprint IS the controller
```

While the collector fails this way it fails every ninety seconds for as long as the wall asks for its
card, and a landing on msa2 whose switch one of those runs falls into is rolled back
([[deploy-apply-unrelated-unit-quarantine]]). When nothing asks, its start is skipped and the unit
shows no failure at all — 211 failures and not one failed unit on 2026-10-12 — so a clean
`systemctl --failed` does not say it is cured. A run that finished does:
`journalctl -b -u omada-stats | grep Finished`. It was cured on 2026-10-12 by powering the estate
off and restarting the routers (Daniel): the controller answered at `192.168.0.2` again, the switch
at `192.168.0.3`, and the first run after msa2's boot finished.

### Exit 3 for minutes = the controller is off the network

`ERROR: cannot reach 192.168.0.2: [Errno 113] No route to host` (now and then `timed out`) run
after run means the router gets no ARP answer for the controller: the box itself is off the
network, not its app (measured 2026-10-15, [[lan-controller-drops]]). Its MAC is then missing
from the router's ARP table, and from the management LAN nothing answers at `.0.2` or at the
OC200's no-DHCP fallback `192.168.0.253`; the router, switch and access point keep forwarding.

```sh
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.0.1 IP-MIB::ipNetToMediaPhysAddress | grep -i '00:00:5e:00:53:15'
```

It need not end by itself: on 2026-10-15 the controller stayed dark from ~20:43Z until its USB
power lead was replugged (where it hangs and what powers it: `control/lan/README.md`). A boot
then reads as two or three `token request failed (HTTP 404)` — the web front up, the app still
loading — and then `Finished`: ping back at 22:16:03Z, `/api/info` at 22:19:05Z, a full read at
22:21:27Z. While it is dark, the landings on msa2 are at risk exactly as above.

The `services_omada-stats` row stays **green** through a drop — it pushes the last good
snapshot's verdict (green at 19:48, 20:48 and 21:18Z that day). The row that reds is
`hosts_msa2` (`1-failed-units`), and only while the wall asks for the card.

The OC200's own SSH CLI (Global View → Network Tools → SSH) has nothing to diagnose a drop
with: `show system-info` (model, MAC, IP), `reboot`, `ping`, `tracert`, its own login, and a
`debug` mode for TP-Link support — no logs, uptime, memory or storage (TP-Link's *Hardware
Controller Terminal CLI Guide*, 2026-01).

## The WAN interface: `eth0` — ifIndex `2` on firmware 1.2.1

⭐ **The ifIndex is firmware-coupled, and the gateway takes firmware unattended.** The
2026-08-31 upgrade to `1.2.1 Build 20260811` (installed and rebooted ~04:05 UTC with no
hand on the estate) renumbered the whole SNMP table: the old firmware offset every
IF-MIB index by **+1024** relative to IP-MIB's `ipAdEntIfIndex` (eth0 = 1026); 1.2.1
aligned the two (eth0 = **2**; `pe-wan1_poe` = 35, now equal to its IP-MIB row).
That incident cost 12 h of blank dials (the unit green throughout — a degradation,
not a failure), so since 2026-08-31 the collector treats the **NAME as the identity**
(`OMADA_SNMP_WAN_IFNAME=eth0`): every run spends one GET verifying
`ifDescr.<last-known-index>` against the name — which also kills the QUIET failure
mode, a renumbering seating a *different* interface at the pinned number — and on
disagreement walks the table and re-resolves **in the same run**. A renumbering is
now one journal line (`WAN ifindex re-resolved 2 -> N`) plus `ifindex_resolved_from`
in that snapshot; the dials never blank. Still loud, by design: the name absent from
the table (gateway replaced — the degraded message lists what it found), an
ambiguous name, and SNMP itself dead. `OMADA_SNMP_WAN_IFINDEX` is only the seed used
before a first snapshot exists. What automation never does: decide **which name to
trust** — that is the load test below, after any gateway firmware move.

Established empirically 2026-08-02, re-proven by load 2026-08-31 on 1.2.1 — and the
obvious-looking candidate is **wrong**:

- `pe-wan1_poe` (ifIndex `35`) is the interface that actually holds the public IP —
  and its counters are bypassed by hardware flow offload. 2026-08-02: **1 MiB of a
  49 MiB transfer**; 2026-08-31, new firmware, same disease: **2.0 MB of a 119 MB**
  cfspeedtest run (~57×). Same for `inf.7` (the PPPoE VLAN, `34`).
- `eth0` (ifIndex `2`) is the truthful counter, both directions: on a quiet-line
  99.5/38.8 Mbit run that moved 119 MB down / 120 MB up (ground truth: msa2's own NIC
  byte counters), eth0 logged 123 MB in / 121 MB out — +3 % / +1 %, PPPoE+ethernet
  overhead. Download traffic *enters* on eth0, which is what makes eth0 the WAN side
  and eth1 the LAN side.
- ⭐ **A low-rate passive sample cannot tell these apart.** Offload engages per-flow
  under load, so below ~3 Mbit `pe-wan1_poe`/`inf.7` track reality convincingly —
  they fooled exactly this comparison on 2026-08-31, right up until the load test.
  Only confirm-by-load votes.

`ifHCInOctets` = download, `ifHCOutOctets` = upload.

**Counters refresh only every ~10–17 s, irregularly.** A short sampling window can
therefore return a delta of zero, indistinguishable from an idle link. `wan_rate()`
polls until the counters actually move (minimum `OMADA_SNMP_INTERVAL`, hard cap 60 s) and
reports `counters_static: true` only when they genuinely never moved. A run takes ~35 s.

### Re-deriving the WAN interface (gateway replaced, or firmware renumbered it)

```sh
# 1. which index holds the public (ISP) address?
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.0.1 IP-MIB::ipAdEntAddr
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.0.1 IP-MIB::ipAdEntIfIndex
# 2. map to IF-MIB by NAME, never by offset — the offset is firmware-dependent
#    (+1024 before 1.2.1, 0 on 1.2.1):
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.0.1 IF-MIB::ifDescr
# 3. CONFIRM by load, never by a passive sample (offload hides only under load — the
#    ⭐ note above). Generate the load with the cfspeedtest BINARY directly (path:
#    systemctl show speedtest -p Environment — NOT `systemctl start speedtest`, which
#    appends the run to the 14-day baseline history), and check each candidate's
#    ifHC delta against msa2's own NIC bytes (/sys/class/net/<nic>/statistics/):
#    the truthful counter lands within a few % both directions; the PPPoE-side
#    counters miss ~98 % of it.
```

## Operations

Attended runs need the config the unit gets from its sops-rendered env file — reuse it
(the path is in the unit's `ExecStart`; root-only, hence sudo):

```sh
ENV=$(systemctl cat omada-stats | grep -oP -- '--env-file \K\S+')
sudo omada-stats --env-file "$ENV" --wan        # throughput right now (SNMP only)
# fire the re-resolve branch on purpose (a real env var beats the file's — setdefault):
sudo OMADA_SNMP_WAN_IFINDEX=999 omada-stats --env-file "$ENV" --wan
#   -> expect "ifindex": 2 plus "ifindex_resolved_from": 999
sudo omada-stats --env-file "$ENV" --snapshot   # full JSON to stdout (always fetches:
                                                #   inventory reuse needs --output)
sudo omada-stats --env-file "$ENV" --discover   # what THIS firmware serves (re-probe after upgrades)
omada-stats --show-pin                          # cert fingerprint (needs only OMADA_HOST=192.168.0.2)
systemctl start omada-stats                     # refresh latest.json now
journalctl -u omada-stats -n 50                 # what the last runs did
cat /var/lib/omada-stats/latest.json

# what the last run cost the controller — api_handshakes 1 = reuse working,
# api_calls 0 = that beat carried the inventory over and never dialled it
jq '{collected_at, inventory_at, inventory_reused, timing}' /var/lib/omada-stats/latest.json
```

Exit codes: `0` ok · `1` API/SNMP error · `2` config missing · `3` controller
unreachable · `4` **cert pin mismatch**.

`degraded` in the snapshot is a list — empty means everything resolved. It names what
failed rather than silently omitting it — and since 2026-08-31 it is READ, twice
([[omada-wan-failure-signal]]; before that, the 12 h blank-dial incident's reason sat
unrendered in the JSON):

- **the wall** renders the first entry on the network shelf chip (amber `warn`; a
  down device still outranks it) while the dials show "–";
- **Gatus pages on it**: `omada-reporter` on msa2 (30 min, round the clock) pushes
  the snapshot's sticky verdict to the `services_omada-stats` external endpoint —
  success=false the moment `degraded` is non-empty or `wan` is null, first false
  push pages (ntfy + email). Staleness is deliberately not asserted (demand-gated
  collector; the 2 h heartbeat watches the reporter, not the collector). ⚠ Never
  replace the push with a Gatus pull of `/api/omada` — every GET there feeds the
  demand contract and would keep the OC200 polled around the clock.

```sh
# fire the whole failure path on purpose (degraded snapshot -> amber chip -> red row -> page):
sudo OMADA_SNMP_WAN_IFNAME=nonexistent omada-stats --env-file "$ENV" \
  --snapshot --output /var/lib/omada-stats/latest.json
sudo systemctl start omada-reporter          # row services_omada-stats goes red, pages
sudo hub-demand poke omada && sudo systemctl start omada-stats   # normal run heals the file
sudo systemctl start omada-reporter          # row green, resolved notice
```

### Reading a link: the access point's uplink, and Wi-Fi against a wired box

The Viewer app reads the access point's own link to the switch — speed, duplex, the switch port, and
the link's error and drop counters since the access point started — and each radio's channel and
width. The switch's side of a port it does not read: `switches/<mac>/ports` answers `-1600`
(*Unsupported request path*), and the switch's own record lists its ports' settings alone (profile,
override, PoE mode), so that side is read on the controller's page (2026-11-30, [[ap-uplink-gigabit]]).

```sh
B=sites/6674379b6b9920278859b257
sudo omada-stats --env-file "$ENV" --raw "$B/aps/00-00-5E-00-53-08/wired-uplink"  # rate "1000"/"100"; duplex 2 = full; linkSpeed 3 = 1000M, 2 = 100M
sudo omada-stats --env-file "$ENV" --raw "$B/aps/00-00-5E-00-53-08/radios"        # wp2g/wp5g: actualChannel, bandWidth, maxTxRate
sudo omada-stats --env-file "$ENV" --raw "$B/lan-profiles?page=1&pageSize=50"     # port profiles: EEE, flow control, PoE — no speed
```

What Wi-Fi carries to a wired box: nixci pulls a large file from msa2's nix cache for 30 s — msa2,
the switch, port 3, the access point, nixci — over a path that already exists (`srv_acc_nixcache`)
and runs direct: msa2's `netbird-mesh status -d` shows nixci P2P on its `192.168.36.x` address. For
numbers that compare, nixci is on the 5 GHz radio: `radioId` 1 in its row of
`"$B/clients?page=1&pageSize=100"`. After the access point restarts, the boxes on 36 wait on 2.4 GHz
until wifi.nix brings them back (`control/lan/README.md`, «Wi-Fi»).

```sh
# on msa2: a big store path, sent as it is (its narinfo reads Compression: none)
nix path-info -rs /run/current-system | sort -k2 -n | tail -3
# on nixci, as daniel: the narinfo's URL, then 30 s of it
curl -s http://100.94.12.253:5000/<hash>.narinfo | grep -E '^(URL|Compression):'
curl -s -o /dev/null -m 30 -w '%{size_download} %{speed_download}\n' "http://100.94.12.253:5000/<URL>"
# bytes/s × 8 / 1e6 = Mbit/s; exit 28 with bytes is the 30 s running out, as meant —
# 0 bytes or any other exit is a failed read, not a slow link
```

nixci on the 5 GHz radio read 86.0 Mbit/s through the 100 Mbit link and 337.3 once it ran at
gigabit; forgebee, at −70 dBm, 249.2 (2026-11-30, [[ap-uplink-gigabit]]).

## The stranger check (`lan-stranger`)

The same tool, app and token do a second job on msa2. Once an hour (`lan-stranger.timer`, at
:33) it asks the controller who is on HouseWiFi (36) and the smart-home network 31, and it
pages Daniel on ntfy `manamesh-alerts` when a device that `control/lan/members.nix` does not
name is there, or a member of one network is seen on the other ([[lan-stranger-alert]];
ADR-0004 #6). It is never a Gatus row: the network gear must not gain a say over updates.

**What it reads** — two GETs, both readable at Viewer (2026-10-18):

- `sites/{id}/clients` — who is connected now: SSID, `vid`, the switch and port of a wire, the
  address, the uptime.
- `sites/{id}/insight/clients` — the controller's *known* clients: one row per MAC that stays
  after the device has left, with the network it was last on (`vid`), `wireless`, and
  `lastSeen` — its join time while it is connected, its leave time after. That is why a look
  an hour is enough: a visit that begins and ends between two checks is still in this list.
  probepi's wire, unplugged at 18:10:32Z on 2026-10-18, read back at 18:31Z as wired, on 31,
  603 s; the list then reached back to 2026-08-01.

**What it says** — a page (priority 4) for each appearance: a device on 36 or 31 now, or one
that came and went since the last check, with its name, MAC, how it joined and when; a quiet
line (priority 2) once a paged device has left; after three checks in a row that could not read
the controller, one note (priority 3), and one more when it reads again. A message ntfy did
not take is said again by the next check — the state takes only what was delivered.

**What fails the unit** — a fault of the check's own: an unreadable members or state file, a
bug; msa2's health row shows it like any failed unit. The controller's trouble — off the
network, a pin mismatch, an answer it cannot parse — exits 0 and counts toward the note.

**What it cannot see**:

- a device of ours that keeps one MAC on every network (NixMain, WinMain) and visits 36 or 31,
  then joins another network before the next check — its known row keeps only the last network;
- a visit while the controller itself is off;
- a stopped timer: nothing pages for that — `systemctl list-timers lan-stranger` is the look.

```sh
systemctl start lan-stranger           # a check now, instead of waiting for :33
journalctl -u lan-stranger -n 20       # one line per finding, then the verdict line
cat /var/lib/lan-stranger/state.json   # what it has said. Deleted, the next check pages every
                                       # stranger the known list holds on 36 and 31 again
# fire the unread branch without asking the controller anything — a wrong pin sends no byte.
# On a copy of the state, so the drill knows what was said and pages nothing twice:
M=$(systemctl cat lan-stranger | grep -oP -- '--members \K\S+')
sudo cp /var/lib/lan-stranger/state.json /run/lan-stranger-drill.json
# Both runs on the unit's token cache: a drill never mints a second token for the app.
T=/run/omada-stats/token.json
sudo OMADA_CERT_SHA256=$(printf '0%.0s' {1..64}) omada-stats --env-file "$ENV" --strangers \
  --members "$M" --state /run/lan-stranger-drill.json --unread-after 1 --token-cache "$T" \
  --ntfy https://ntfy.manamesh.org/manamesh-alerts           # -> the note
sudo omada-stats --env-file "$ENV" --strangers --members "$M" --state /run/lan-stranger-drill.json \
  --token-cache "$T" --ntfy https://ntfy.manamesh.org/manamesh-alerts   # -> "reads again" (and any stranger)
sudo rm /run/lan-stranger-drill.json
```

## The doors watch (`lan-gear-doors`)

Since the LAN rework the network gear's own doors answer the admin port alone, and nothing on the
gear says when one opens again. So once an hour (`lan-gear-doors.timer`, at :27) msa2 holds every
look at those doors to [`control/lan/doors.nix`](../control/lan/doors.nix) and pages Daniel on ntfy
`manamesh-alerts` where a door differs ([[lan-gear-doors-watch]]; ADR-0004 #7). It is never a Gatus
row: the network gear must not gain a say over updates.

**The looks** — every 30 min a box on each network the estate has a box on runs `gear-doors`
(`modules/gear-doors.nix` on the flake hosts; probepi and wallbee carry
`modules/gear-doors/probe.sh` byte for byte in their own repos — wallbee looks from 36 since
2026-11-12, buildpi before it, [[plugs-on-wallbee]]). From the network its default route
is on it asks the management LAN's four addresses, the router's own address there and the switch's
where it has one, both their IPv6 link-locals and the router's SNMP, and writes what answered — no
verdict — where msa2 already reads that box: msa2 `/var/lib/gear-doors/latest.json`, nas
`/tank/.hubstats/nas-gear-doors.json`, kopia `wt0:8731/gear-doors.json`, wallbee
`wt0:8733/gear-doors.json` beside its firewall's facts, a Pi inside its pihealth facts as
`gear_doors`, read from hoststats' cache. msa2 also looks at every address the router holds
on its internet side — today the PPPoE address on `pe-wan1_poe` and the DSL VLAN's own on `inf.7`,
both global (2026-10-23) — learning them at each check from the router's `IP-MIB` over omada-stats'
SNMP credential and naming each by its interface; an address is written nowhere.

**What it says** — a page (priority 4) for a door that answers and doors.nix does not name; a note
(3) for a door doors.nix names that no longer answers — the record wants bringing up to date; a quiet
line (2) when either is as recorded again; after three checks in a row that could not read a lookout,
one note (3) saying why, and one more (2) when it reads again. A look counts only when its box reached
the router at all — `router ping` for the IPv4 doors, `router-ll ping` for the IPv6 ones, `wan ping`
for each WAN-side address's — and a look older than 75 min, or from another network than its
lookout's, is unread:
never "all closed". A message ntfy did not take is said again by the next check.

**What fails the unit** — a fault of its own: a doors.nix it cannot take, a state file it cannot
parse, a bug; msa2's health row shows it like any failed unit. The gear's trouble and the lookouts'
exit 0.

**What it cannot see** — a door that opens and shuts between two looks; a network no lookout sits on
(the admin port 22, the management LAN and TempM, the guest network 30, the router's sealed free
ports); a door of a kind no look asks (another port, another protocol); a stopped timer —
`systemctl list-timers gear-doors lan-gear-doors` is the look.

```sh
systemctl start gear-doors lan-gear-doors     # msa2's own look now, then a check
journalctl -u lan-gear-doors -n 20            # one line per finding and per unread lookout, then the verdict
cat /var/lib/lan-gear-doors/state.json        # what it has said. Deleted, the next check says every open door again
jq .results /var/lib/gear-doors/latest.json   # msa2's look; on a Pi, `jq .gear_doors /run/pihealth/latest.json`
# fire the unread note without asking any box anything new — on a copy of the state, so the drill
# knows what was said and pages nothing twice: nas's road led nowhere and the WAN's credential gone,
# noted at once; then the unit's own roads, for "looks again". Real messages to manamesh-alerts.
X=$(systemctl show lan-gear-doors -p ExecStart --value | grep -oP 'argv\[\]=\K[^;]*')
sudo cp /var/lib/lan-gear-doors/state.json /run/lan-gear-doors-drill.json
sudo $(echo "$X" | sed -e 's#--state [^ ]*#--state /run/lan-gear-doors-drill.json#' \
  -e 's#nas=file:[^ ]*#nas=file:/nonexistent#' -e 's#--env-file [^ ]*#--env-file /dev/null#') --unread-after 1
sudo $(echo "$X" | sed -e 's#--state [^ ]*#--state /run/lan-gear-doors-drill.json#') --unread-after 1
sudo rm /run/lan-gear-doors-drill.json
```

## ⭐ After a controller firmware upgrade

1. **Re-pin the certificate.** The controller regenerates its self-signed cert on
   upgrade — it changed during 5.14.26.23 → 6.2.14.11, and polling fails closed with
   exit 4 until re-pinned. Confirm out-of-band, then:
   ```sh
   omada-stats --show-pin      # -> update certSha256 in hosts/msa2/omada-stats.nix
   ```
   The pin lives in git, not sops, deliberately: it is not a secret, and keeping it in
   the nix file means a pin change shows up in a diff and gets reviewed. Current cert is
   valid to **2028-11-03**.
2. **Verify the Open API app survived** — `omada-stats --snapshot`, expect `degraded: []`.
   Check its **role is still Viewer** while you are in there; an upgrade that resets it
   upward would go unnoticed otherwise (the collector needs nothing above Viewer, so a
   raised role produces no symptom at all — it just re-opens the door).
3. **Re-probe the surface** — `omada-stats --discover`. Note "not found" changed form
   between versions: HTTP 404 on 5.14, `errorCode -1600 "Unsupported request path."` on
   6.2. Any probe classifier needs to handle both.
4. **Read both schedules again** — Global View → Firmware → Periodic Upgrade (each
   device's daily check) and Site → Network Config → Schedule (`MonthlyRestart`). A
   controller upgrade removed one once, without a word (Daniel, 2026-10-17), and nothing
   on the estate reads them (`control/lan/README.md`, «Changing it»).

The **gear's** firmware moves by itself: the controller checks the router, the switch and
the access point every day and installs a newer Stable release, which restarts the device —
its hours, and why they sit where they do, are `control/lan/README.md`, «Changing it». When
the router's moves, the SNMP ifIndex table can renumber wholesale (measured 2026-08-31,
the upgrade at ~04:05 UTC): the collector finds the WAN interface again by its name and
says it did. Symptom and procedure: "The WAN interface" above.

### Upgrading the OC200 itself

"Check for Update" is **broken** on some builds (returns *"The controller does not
exist."*) — upgrade manually, and **unzip the download first**; uploading the `.zip`
produces *"Invalid firmware file."* Pick the download matching the **hardware version**
(this is a v1.0; the V2.x/V3.x files are different hardware). Back up first via Global
View → Settings → Maintenance. Note v6.0+ removed **Built-in RADIUS** on the OC200.

## ⚠ Security

**The Open API client secret is credential-bearing, not just telemetry.** On controller
6.2, `…/sites/{siteId}/internet` returns the **ISP PPPoE username and password in
cleartext**. The collector never calls that endpoint (guard comment at the top of
`omada_stats.py` — do not add it), but anything holding the token can read it. Hence:
sops, msa2-only, and no wider distribution of the client pair.

### ⭐⭐ The app's role is Viewer, and that is a decision — not a default

The app was **elevated above Viewer on 2026-08-01** to unlock `…/gateways/{mac}` while
hunting live WAN throughput. That hunt failed (the endpoint is config-only; SNMP won), and
the elevation was never walked back. Reviewed 2026-08-03: what it was still buying was the
gateway's `temp` field — one `39 °C` on the wall — since `showModel`/`uptime` duplicate the
Viewer-readable `/devices` list and `firmwareVersion` was never displayed. The call and the
reading are now gone.

Why this is worth more than a temperature:

- The reprogramming verbs people worry about — DHCP options, DNS, NAT/port-forwarding,
  firewall rules, VLANs, port mirroring, admin-user creation — **are not in the northbound
  API at any role**. They live in the controller's internal web-UI API, behind the admin
  password, which is held **physically** (sealed beside the router, with intrusion
  detection) and deliberately not stored on the estate.
- That makes this token the **only remote door** into the router/controller/switch
  triangle. Not one of several. The Open API write surface behind it is device
  reboot/locate, **firmware install**, per-port **PoE power**, LED, SSID/radio toggles,
  WLAN optimize, and client block/unblock.
- The triangle sits outside both estate safety nets: it is not declarative (there is no
  rebuild-from-git) and the power-cut containment does not reach it — it keeps running and
  is what a restored-clean machine trusts on reconnect. See the task
  `docs/tasks/triangle-containment.md` (and its children) for the containment work.

**There is no SNMP fallback for the temperature** — probed 2026-08-03, the ER7412-M2
implements neither `ENTITY-SENSOR-MIB` (`1.3.6.1.2.1.99`) nor `ENTITY-MIB`
(`1.3.6.1.2.1.47`), and its TP-Link enterprise tree (`1.3.6.1.4.1.11863`) exposes nothing
thermal. Don't go looking again.

A unit test guards the role: the fake controller in `test_omada_stats.py` answers only the
four Viewer-readable paths and raises on anything else, and one test asserts no requested
path contains `/gateways/` or `/internet`. Verified by injecting the regression and
watching it fail — a re-elevating call cannot land silently.

The controller's cert is self-signed, so it is **pinned by SHA-256** rather than
verified — `verify=False` is never used. The pin is checked after the TLS handshake but
**before any request bytes are sent**, so a swapped certificate never sees the token, and
a missing pin refuses to open a socket at all.

SNMP is **v3 authNoPriv with MD5** (user `wallpi`). authPriv needs controller v6.0+ and
is not currently configured. The passphrase is in sops and never appears in the *unit's*
command line or `systemctl cat` (the service passes an env file) — but it does ride the
argv of each short-lived `snmpget` child, world-readable in /proc for milliseconds per
query. Accepted deliberately: msa2 has no untrusted local users, the credential is a
LAN-scoped read-only telemetry user, and the `snmp.conf defAuthPassphrase` alternative
cannot carry this passphrase (it contains `#`, net-snmp's config comment character).
Only the **gateway** answers SNMP — the OC200 and the switch do not.

## Tests

```sh
python3 -m unittest discover -s hosts/msa2/omada-stats -v
```

Gated on every PR by `checks.hub-collector-tests` (flake.nix), which copies
`omada-stats.nix` in beside the suite — one test asserts facts about the UNIT
(token cache on tmpfs), not the code. No network required. They pin the behaviours that were wrong at some point and would
fail *silently* in production: a bad-credentials run reporting an empty result instead of
erroring, a too-short SNMP window reporting a false 0 bps, a gateway reboot producing a
negative rate, and secrets leaking into error text. `TestStrangers` drives the stranger check
end to end against a fake controller and a fake ntfy: one page per appearance, the quiet line,
a member on the wrong network, the note after three unread checks and never a failed unit for
them, a page ntfy did not take said again, and nothing asked beyond the three Viewer paths.
`checks.ntfy-door` reads its `--ntfy` from the unit and sends a page there through the door — the doors
watch's too. `checks.lan-gear-doors-tests` drives the doors watch (`hosts/msa2/lan-gear-doors/`)
against fake looks and a fake ntfy — a page once per open door and its quiet line, a recorded answer
that stops, a look that did not reach the router read as unread and never as closed, the note after
three unread checks, a page ntfy did not take said again, each WAN-side address looked at by its
interface and its address in no message or look — loads the estate's doors.nix and msa2's roads, and
runs `modules/gear-doors/probe.sh` for real
in the build, its keys held to the judge's.

## Related

- `app/obsidianai/runbook.md`, `docs/runbook-nixcache.md` — host-daemon siblings
- `hosts/msa2/games-control.nix` — the stdlib-python host-daemon mould this follows
