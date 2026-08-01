# runbook — omada-stats (router & network stats export)

Exports the Omada network's stats as JSON for the wallpi hub dashboard's network card.
Runs on **msa2** as `omada-stats.timer` → `/var/lib/omada-stats/latest.json` (schema
`omada-stats/v1`), refreshed every 2 min.

Module: `hosts/msa2/omada-stats.nix` · collector: `hosts/msa2/omada-stats/omada_stats.py`
· secrets: `secrets/hosts/msa2-omada.yaml`

## The estate's Omada kit

| Role | Device | Address |
|---|---|---|
| Controller | OC200 **v1.0**, controller `6.2.14.11`, firmware `1.41.11` | `192.168.0.2` |
| Gateway | ER7412-M2 v1.20 | `.1` on **every** subnet it serves |
| Switch | SG2008P v3.20 | `192.168.0.3` |
| AP | EAP650(EU) v1.0 | `192.168.0.4` |

Site `home` = `6674379b6b9920278859b257` · omadacId = `ed0d554d194ca48005675f3bb0bf4ec3`

## Two sources, because one is not enough

**Inventory + health** comes from the OC200's **Open API** (`client_credentials`):
device cpu/mem/uptime/status, client counts (total/wired/wireless/guest), PoE draw,
ports, gateway temperature.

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

## ⭐ Addressing traps

Both are **msa2-side** and invisible from the router. The network itself permits all of
this (nixmain reaches everything fine); msa2 simply never puts the packets on the wire.

**SNMP must target `192.168.28.1`, not `192.168.0.1`.** The router answers on every
subnet it serves, and msa2 must use its own subnet's gateway — because msa2's Docker
bridge `br-c02d02e60efa` holds `192.168.0.1` as a **local** address:

```
local 192.168.0.1 dev br-c02d02e60efa proto kernel scope host
```

A route cannot fix this: the local table is consulted first and always wins. The trap is
nasty because `ping 192.168.0.1` from msa2 *succeeds* in ~0.04 ms — msa2 pinging itself.

**The controller at `192.168.0.2` needs the `/32` route** that the module installs
(`192.168.0.2/32 via 192.168.28.1 dev enp4s0`). That address is on-link on the same
Docker bridge, where `vault-sidecar` answers ARP for it, so msa2 gets its own nginx 404
in ~2 ms. Unlike `.0.1` this *is* fixable, because a /32 beats the bridge's /20 by
longest-prefix match.

> **Latent estate-wide landmine.** Docker's default address pools on msa2 squat ranges
> the LAN also uses — `192.168.0.0/20` (LAN VLAN 1) and `192.168.32.0/20` (which covers
> the `192.168.35.x` wifi VLAN). Any msa2 → LAN host in those ranges silently resolves
> to a container. The durable fix is renumbering the pools to `172.16/12` and recreating
> the networks, which bounces every pod on msa2 — deliberately deferred.

## The WAN interface: `eth0`, ifIndex `1026`

Established empirically, and the obvious-looking candidate is **wrong**:

- `pe-wan1_poe` (ifIndex `1062`) is the interface that actually holds the public IP —
  and its counters are bypassed by hardware flow offload. It logged **1 MiB of a 49 MiB
  transfer**, a ~50× undercount. Same for `inf.7` (the PPPoE VLAN).
- `eth0` (ifIndex `1026`) is the truthful counter. Under a rate-capped download its
  `ifHCInOctets` went **237 → 1718 KB/s** while `eth1`'s `ifHCOutOctets` mirrored it
  (the router forwarding to the LAN). Download traffic *enters* on eth0, which is what
  makes eth0 the WAN side and eth1 the LAN side.

`ifHCInOctets` = download, `ifHCOutOctets` = upload.

**Counters refresh only every ~10–17 s, irregularly.** A short sampling window can
therefore return a delta of zero, indistinguishable from an idle link. `wan_rate()`
polls until the counters actually move (minimum `OMADA_SNMP_INTERVAL`, hard cap 60 s) and
reports `counters_static: true` only when they genuinely never moved. A run takes ~35 s.

### Re-deriving the WAN interface (if the gateway is replaced)

```sh
# 1. which index holds the public (ISP) address?
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.28.1 IP-MIB::ipAdEntAddr
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.28.1 IP-MIB::ipAdEntIfIndex
# 2. map to IF-MIB. NOTE: on the ER7412-M2, IF-MIB ifIndex = ipAdEntIfIndex + 1024
snmpwalk -v3 -l authNoPriv -u wallpi -a MD5 -A "$PW" 192.168.28.1 IF-MIB::ifDescr
# 3. CONFIRM by load, don't trust the mapping: run a rate-capped download and see which
#    interface's ifHCInOctets actually rises. The PPPoE iface will not.
```

## Operations

Attended runs need the config the unit gets from its sops-rendered env file — reuse it
(the path is in the unit's `ExecStart`; root-only, hence sudo):

```sh
ENV=$(systemctl cat omada-stats | grep -oP -- '--env-file \K\S+')
sudo omada-stats --env-file "$ENV" --wan        # throughput right now (SNMP only)
sudo omada-stats --env-file "$ENV" --snapshot   # full JSON to stdout
sudo omada-stats --env-file "$ENV" --discover   # what THIS firmware serves (re-probe after upgrades)
omada-stats --show-pin                          # cert fingerprint (needs only OMADA_HOST=192.168.0.2)
systemctl start omada-stats                     # refresh latest.json now
journalctl -u omada-stats -n 50                 # what the last runs did
cat /var/lib/omada-stats/latest.json
```

Exit codes: `0` ok · `1` API/SNMP error · `2` config missing · `3` controller
unreachable · `4` **cert pin mismatch**.

`degraded` in the snapshot is a list — empty means everything resolved. It names what
failed rather than silently omitting it.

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
3. **Re-probe the surface** — `omada-stats --discover`. Note "not found" changed form
   between versions: HTTP 404 on 5.14, `errorCode -1600 "Unsupported request path."` on
   6.2. Any probe classifier needs to handle both.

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

No network required. They pin the behaviours that were wrong at some point and would
fail *silently* in production: a bad-credentials run reporting an empty result instead of
erroring, a too-short SNMP window reporting a false 0 bps, a gateway reboot producing a
negative rate, and secrets leaking into error text.

## Related

- `docs/runbook-obsidianai.md`, `docs/runbook-nixcache.md` — host-daemon siblings
- `hosts/msa2/games-control.nix` — the stdlib-python host-daemon mould this follows
