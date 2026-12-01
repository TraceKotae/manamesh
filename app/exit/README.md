# app/exit — Mullvad exit node (ADR-0037)

Lets Daniel's devices **opt in** to route their internet traffic out through **Mullvad** for
obfuscation. A **lane-1 nspawn container** on msa2 since 2026-08-30 (ADR-0080,
[[service-shape-migrate-exit]]; a docker pod before that) — nothing host-installed; the routing
layer is contained to the container's network namespace, exactly as it was to the pod's.

## Shape

One container, one netns, five units beside resolved — all of them declared, none scripted:

```
  phone --mesh(wt0)--> [ steer + SNAT + kill-switch ] --> mlv0 --> Mullvad --> internet
        NetBird client = the ROUTING PEER               Mullvad WireGuard (the tunnel)
```

- **`netbird-exit`** — the mesh peer `exit` AND the **routing peer**: it advertises `0.0.0.0/0` +
  `::/0` (`netbird/routes.tf`, bound to this peer BY NAME). Its identity was seeded once from the
  pod's `nb-state` volume, so the routes never re-bound and the mesh IP (`100.94.252.105`) never
  moved.
- **`wireguard-mlv0`** (+ `wireguard-mlv0-peer-egress`) — the Mullvad tunnel as
  `networking.wireguard`: the private key read from a sops path decrypted **inside** the
  container, the peer's default routes written into routing table **100 only** — the main table
  keeps the real uplink, so the NetBird underlay and Mullvad's own handshake never ride the tunnel
  and devices still hole-punch **Direct** to this peer.
- **`exit-steer`** — `ip rule: iif wt0 lookup 100` (v4 + v6): only traffic that ARRIVED on the
  mesh is steered into the tunnel. A oneshot that waits for nothing (the kernel attaches the rule
  when `wt0` appears).
- **`nftables`** — `table inet exit`: SNAT onto `mlv0`'s Mullvad address, and the **kill switch**:
  anything from `wt0` that would leave by any interface but `mlv0` is **dropped** (counted). A dead
  tunnel fails **closed** — no internet for the device, never a leak out msa2's uplink.
- **`exit-tunnel-watch`** (timer, every minute) — **fails** when `mlv0` has had no handshake in
  180 s. msa2's health publisher counts failed units inside containers, so a dead tunnel reds
  `hosts_msa2` with `exit-inner-1-failed` — the signal the pod never had (its image's HEALTHCHECK
  answered to nobody). systemd writes nothing about a run of it that goes well (estate-lib's
  `quiet-timers.nix`), so the container's journal holds the watchdog's own verdicts and, when one
  fails, systemd's lines about the failure.

`egress.nix` holds the five as ONE module — imported by `container.nix` and by
`tests/exit-egress.nix`, which proves them on real WireGuard links in three VMs (`tests/README.md`).
`container.nix` adds the netbird client, the sops envelope, the veth (`172.31.249.0/24`, a
`manamesh.containerNat` member) and the host-side seeds.

## Secrets

- **`app/exit/secrets-container.yaml`** — `exit_mullvad_private_key`, the Mullvad WireGuard
  **private key**: the exit's one secret, decrypted INSIDE the container by its own age identity
  (`&ctr_exit` in `.sops.yaml`; the private half is `secrets/hosts/msa2-exit-ctr.yaml`, staged by
  `exit-age-seed`). msa2 is not a recipient. **Rotate**: generate a new key on mullvad.net, write
  it with `sops` (`docs/runbook-sops.md`), merge — sops-nix restarts the tunnel unit on the new
  content; verify with the watchdog's next line (`journalctl -M exit -u exit-tunnel-watch -n 1`).
- The NetBird setup key is **spent** (the identity was seeded, never re-enrolled);
  `app/exit/secrets.yaml` retired with the pod.

The non-secret server selection is git-visible in `container.nix` (`manamesh.exit.peer.*` and
`addresses`). Current server: **Gothenburg `se-got-wg-001`** (`185.213.154.66:51819`). Swap by
editing the three values and merging — the tunnel unit restarts with the new peer.

## Verify (from an opted-in device)

Daniel's phone is in `acc_exit` — `daniel-pixel11pro` since 2026-12-01, and `daniel-pixel6`
until it retires; nixsurfer left it on 2026-09-20 when it became the second admin
station (ADR-0089). Enable the `exit` exit node in the NetBird client
(Android: reconnect once — the DNS-at-establishment race). Then: `am.i.mullvad.net` shows the
Mullvad IP (`mullvad_exit_ip: true`; `curl -6` for the IPv6 half — forwarded since the container,
see **IPv6**); toggling the exit off restores the real IP; and the kill switch, on msa2:
`systemd-run -M exit --collect -qP /run/current-system/sw/bin/ip link set mlv0 down` must make
traffic **fail**, never show msa2's home IP — restore with `systemctl -M exit restart
wireguard-mlv0.service`. A DNS-leak test shows Mullvad's resolver **only if you've set Mullvad DoT
client-side** (see **DNS**).

## Enable / disable for a device

Two independent layers — *availability* (declared in git, the approval gate) and *use* (a runtime
toggle on the device):

**Make it available to a device** (one-line PR — the approval gate, ADR-0002):
- Append the device's enrolled peer to `acc_exit.peers` in `netbird/groups.tf` (it must already be a
  mesh peer). After the next reconcile on forgebee (~30 min) it receives the `0.0.0.0/0` + `::/0`
  route as a *selectable* exit node.
- Revoke: remove it from `acc_exit.peers` — the route drops on the next reconcile.

**Use it on the device** (runtime, opt-in — both routes carry `skip_auto_apply = true`, so NetBird
never switches the exit on; until 2026-11-28 they left it unset and NetBird did, on the phone —
`netbird/routes.tf`, ADR-0037's amendment of that date):
- NetBird client → *Exit nodes* / *Use exit node* → select `exit`. On Android, disconnect +
  reconnect once (the DNS-at-establishment race).
- Stop using it: toggle the exit node **off** in the client — immediate, no config change. The
  client keeps a selection made on the device, and that outranks the routes' flag: a device that
  picked `exit` stays on it until it is switched off there.

Only `0.0.0.0/0` + `::/0` (internet) is steered; mesh traffic (`100.x`) never goes through the exit.

## DNS

The mesh pushes **no resolver** to `acc_exit` devices (as of 2026-07-14; ADR-0037 amended). Only the
`manamesh.org` zone is distributed — mesh names resolve; every other name uses the **device's own
resolver**, on- or off-exit. With the exit ON, those queries ride the Mullvad tunnel like all other
traffic (the resolver sees a Mullvad IP, not yours).

Why no mesh-pushed Mullvad DNS: `194.242.2.x` answers plain Do53 **only inside a Mullvad tunnel** —
publicly it is DoT/DoH-only (verified 2026-07-14: `udp/53` + `tcp/53` off-tunnel return nothing; only
`:853` DoT answers). NetBird can push only plain `udp/53`, so a mesh-pushed Mullvad resolver is dead
whenever the exit is OFF — it broke `nixsurfer` on systemd-resolved (Android had hidden it by falling
back to its own resolver). See the ADR-0037 2026-07-14 amendment.

**Want guaranteed no-log Mullvad DNS regardless of exit state?** Set it on the DEVICE as **DoT** —
publicly reachable, works on and off exit, no dependency on this container:
- NixOS (systemd-resolved): `DNS=194.242.2.2#dns.mullvad.net` + `DNSOverTLS=opportunistic`; confirm
  `manamesh.org` names still resolve on the `netbird` link before switching to strict.
- Android: not through Private DNS. A DoT hostname there bypasses NetBird's resolver, so mesh names
  stop resolving, and new-user-onboarding.md §3 keeps it Off (ADR-0037's amendment of 2026-11-28).

## IPv6

Forwarded through the tunnel **since the container**. The docker pod never could: its netns had
`net.ipv6.conf.all.forwarding=0` because docker mounts `/proc/sys` read-only and the entrypoint's
write failed — devices' v6 was dropped at the exit ("fails closed", as this README used to say, but
by accident). A lane-1 guest's `/proc/sys/net` is writable; `egress.nix` turns v6 forwarding on
(`manamesh.exit.ipv6Forwarding`, Daniel's call 2026-08-30), and the kill switch is an `inet` table,
so v6 that cannot go through `mlv0` is dropped, never leaked — both proven in the VM test (T3, T5).

## Availability — do NOT put the admin machine (nixmain) on it

The exit is a **single routing peer** (no HA) and the container runs **on msa2**, so it is *down*
whenever the container restarts, the Mullvad tunnel drops, a deploy quarantines, a press runs (every
container stops for the backup window), **or msa2 itself is down**.

A device with the exit *enabled* when it goes down loses general internet until it recovers or you
toggle the exit off: the `0.0.0.0/0` route points at a dead peer and the kill switch fails **closed**
(no leak, but no internet either). Mesh traffic (`100.x`) and DNS still work — DNS no longer rides the
exit at all (the device uses its own resolver, or client-side Mullvad DoT) — but web/egress is gone.

⚠️ **Neither admin station — `nixmain` nor `nixsurfer` — may be in `acc_exit`.** (nixsurfer left it
on 2026-09-20 when it became the second one, ADR-0089.) These are the machines you
would use to diagnose and fix the estate, and because the container lives on msa2 a *msa2-down*
incident takes the exit down at the same moment — so an exit-dependent admin station could lose internet
exactly when you need it to fix things. Keep the admin machine's egress independent and reliable.

The phone pilot is safe because using the exit is **opt-in and occasional**: if it's down you simply
don't enable it. Before any device *relies* on the exit continuously, add HA (a second routing peer
on another box) and/or move the exit off msa2.

## Monitoring

Two signals, each for one half of "is the exit working":

- **Row `exit`** on `status.manamesh.org` (`control/watchpi/gatus/config.yaml`; since 2026-08-30,
  the estate's first `icmp://` row) — Gatus pings the peer's mesh IP every 2 min under
  `srv_acc_monitor_exit_icmp` and pages by email + ntfy when it stops answering. **The peer is up**:
  container running, enrolled, msa2 up. It reds during a press like every service row.
- **`exit-tunnel-watch`** inside the container → **`hosts_msa2`** (`exit-inner-1-failed`) — **the
  tunnel is alive**: a handshake with Mullvad in the last 180 s. Fired once on purpose at the
  migration (the task's Log). Signal only: WireGuard retries on its own but keeps its source port,
  and on 2026-10-30 that one flow had died past msa2 while the relay went on answering ping
  ([[exit-tunnel-no-handshake]]). Nothing moves the port by itself; the last command below does,
  and a handshake followed within 5 s, no restart.

Ops, from msa2:

```
systemctl -M exit list-units --state=failed                                  # what hosts_msa2 reads
journalctl -M exit -u exit-tunnel-watch -n 5                                 # the watchdog's verdicts
systemd-run -M exit --collect -qP /run/current-system/sw/bin/wg show mlv0    # handshake, transfer
systemd-run -M exit --collect -qP /run/current-system/sw/bin/nft list table inet exit   # the drop counter
systemd-run -M exit --collect -qP /run/current-system/sw/bin/ip rule         # the steering rules
systemd-run -M exit --collect -qP /run/current-system/sw/bin/wg set mlv0 listen-port 0   # a dead tunnel: a new source port
```

## Notes

- The container has **no service port**: ICMP is the only thing that reaches it — the devices'
  routing-peer reachability grant and Gatus's liveness ping. Nothing to open on `wt0`.
- Rollback is one generation switch; the pod's `nb-state` volume stays on msa2 until the task's
  close-out MR deletes it (the credential-move rule), so the previous generation's pod would come
  back with the same identity meanwhile.
- Hand-run commands inside go through `systemd-run -M exit --collect` with absolute paths — a
  failed transient unit pages `hosts_msa2` ([[health-publisher-transient-units]]).
