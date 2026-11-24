# meshcanary — the mesh brokering canary

**Decision: ADR-0072.** A scratch NetBird sidecar whose only job is to be restarted every
~5 minutes by `hosts/msa2/meshcanary-reporter.nix` and prove that the mesh can still broker
a **fresh** connection — the capability that died in the 2026-08-11/12 signal outage while
every established tunnel stayed green and every ordinary probe with it.

- **The restart is the probe.** A restarted agent loses its in-memory state and must
  re-broker every connection through NetBird's signal plane. The reporter then runs
  `docker exec meshcanary-sidecar wget …/health` against Gatus on the Pi (up to 120 s).
- **A try counts only over the canary's own route** (since 2026-10-05; ADR-0072's amendment
  of that day has the measurement). Until then the first try ran before the fresh agent had
  an interface and was answered through msa2's own established tunnel, so the tile was green
  whatever the signal plane did. The probe (`hosts/msa2/meshcanary-probe.nix`) asks the
  sidecar where the route to Gatus leaves, and makes no request while that is the pod's
  default route. What the tile can say: `no-own-route-in-120s` (the fresh agent never got a
  route of its own), `no-fresh-handshake-in-120s` (it did, and nothing answered over it),
  `canary-restart-failed`. Each tick's answer is one line in the unit's journal:
  `journalctl -u meshcanary-reporter -n 5` on msa2.
- **The restart gives the sidecar 30 s to stop**, so a slow stop like the one in the internet drop
  of 2026-11-01 does not end in docker's force-kill and `hosts_msa2`'s `container-force-killed`
  ([[meshcanary-force-kill-row]]; the measurement is in `hosts/msa2/meshcanary-probe.nix`). A
  sidecar that takes longer than that is a fault, and reds that row by design.
- **A NetBird outage does not hold the stop either** (since 2026-11-24,
  [[sidecar-stop-in-netbird-outage]]). NetBird's entrypoint runs `netbird up` in the foreground,
  and bash acts on docker's SIGTERM only once that returns, which it does not while NetBird's
  management does not answer. So each restart that found the last one still logging in was forced
  at 30 s, five times in NetBird's outage of 2026-11-24, and `hosts_msa2` stayed red until the next
  switch. The sidecar now runs under docker's own init with `TINI_KILL_PROCESS_GROUP`, as every
  sidecar does (`modules/service-pod.nix`, "the sidecar's stop"): the stop reaches `netbird up`
  too, and takes about 2 s whatever NetBird is doing.
- **That limit was fired on 2026-11-01**, and this is how to fire it again, right after a tick
  (`systemctl list-timers meshcanary-reporter.timer`). Hold the daemon so its stop runs long, the
  thaw armed first: the host pid from `docker top meshcanary-sidecar -eo pid,args`, then
  `systemd-run --collect --on-active=8s /run/current-system/sw/bin/kill -CONT <pid>`,
  `kill -STOP <pid>` and `systemctl start --no-block meshcanary-reporter`. The two `Shutting down
  NetBird daemon` lines of `journalctl CONTAINER_NAME=meshcanary-sidecar` were 10.75 s apart, with
  no force-kill and a green tile. Cutting the sidecar's network does not do it: three cuts with
  `iptables -j DROP` in its namespace, up to a minute before the restart, stopped in 2.9 s as usual.
  What slowed the stop in the real drop is not known.
- **The verdict travels over msa2's own established tunnel**, which survives a brokering
  outage — so a red arrives as `success=false` on the `mesh_handshake-canary` tile, not
  merely a missed heartbeat.
- **Its red was fired for real on 2026-10-05**, and this is how to fire it again: take
  `netbird_group.scar_meshcanary.id` out of `srv_acc_gatus_tcp`'s sources in
  `netbird/policies.tf` for one landing, and put it back with the next. The canary then has
  its interface and nobody to send to while msa2 still reaches Gatus — the shape of a signal
  outage. The tile said `no-fresh-handshake-in-120s` and paged within ten minutes of the
  first landing, and was green again once the Pi had applied the second (its reconcile runs
  every half hour, so allow that). Disconnecting the sidecar's bridge, the first drill, proves
  less: it cuts every path at once.
- **Nothing depends on this pod.** No inbound policy, no DNS record, no data. Its sidecar is
  the shared `pullImage` recipe every pod reads (`modules/netbird-sidecar-image.nix`), so it
  moves with the whole fleet or not at all. ⚠ **hello is not a version canary** — that role
  died with Renovate on 2026-08-18 (ADR-0065's header) and became structurally impossible on
  2026-08-28, when one recipe replaced 25 pins. hello's live role is the pod layer's own
  canary ([[hello-shape-decision]]).
- **This pod is lane 2 and finished** ([[meshcanary-shape-exemption]], 2026-08-29): its only
  image is that shared recipe, so it carries no hand-typed pin and there is nothing to
  migrate. It stays a pod deliberately — the probe *is* `docker restart` + `docker exec`.
- **When this tile is red: do NOT restart mesh-facing pods.** A restart trades a working
  established tunnel for an unbrokerable fresh one — the outage's operational lesson.

Secrets: `secrets.yaml` holds `meshcanary_nb_setup_key` (one-off, minted by
`netbird/setup-keys.tf`, read via `tofu output -raw setup_key_meshcanary` on rpi5).
