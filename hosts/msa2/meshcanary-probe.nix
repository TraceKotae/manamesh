# hosts/msa2/meshcanary-probe.nix — the mesh canary's probe (ADR-0072), a shell snippet the
# reporter imports into its `script`. It leaves `err` empty when a FRESH connection carried
# the request, and names why not otherwise.
#
# WHY IT IS A FILE WITH A TEST OF ITS OWN. Until 2026-10-05 the probe was six lines inside
# hosts/msa2/meshcanary-reporter.nix: restart the sidecar, then `wget` Gatus from inside it,
# 24 tries. Measured that day on msa2, it had never asked what the ADR says it asks. The
# first try ran before the restarted agent had an interface, so the request left by the pod's
# default route, was forwarded by msa2 and went out of msa2's OWN mesh interface, over msa2's
# established tunnel:
#
#     14:36:37.140Z  the reporter starts, `docker restart`
#     14:36:40.746Z  the fresh agent's daemon is up
#     14:36:40.892Z  the reporter has FINISHED, green pushed
#     14:36:41.255Z  the fresh agent has its routes
#     14:36:41.793Z  the fresh agent carries its first packet to its peer
#
# msa2's connection table held 172.16.1.2 -> 100.94.182.150:8080, completed — the canary's
# street address, masqueraded as msa2. All 520 runs the journal still held had taken 3.7-4.3 s,
# where a first try that fails costs 5 s more: every one was answered on the first try. The
# canary's 2026-08-12 record names 3.3 s ticks on its first day, so it was very likely so from
# the start. A signal outage, the one fault this canary exists for, would have left it green.
#
# So a try COUNTS only when the route to Gatus is the canary's own. Asked without naming the
# interface, which is the image's word and not this repo's: the route to Gatus must leave by
# a different interface than the pod's default route does. Before the agent has made its
# interface there is no such route, the answer is the default route, and the try is not made.
# The container fence refuses the path through msa2 as well (ADR-0068 amendment #4); this
# snippet does not lean on it, because that fence has a lever and a known way to be unhooked
# ([[container-fence-docker-stop]]).
#
# WHAT `err` SAYS, one of:
#   canary-restart-failed        docker could not restart the sidecar
#   no-own-route-in-<N>s         the fresh agent never had a route of its own to Gatus
#   no-fresh-handshake-in-<N>s   it had one, and no request was answered over it
#
# WHY 30 S TO STOP. Until 2026-11-01 the restart gave the sidecar 5 s, the one tight timer left on
# the estate (modules/service-pod.nix has the rule, "a long leash, not a tight timer", and the
# pods' 120 s floor). Measured on msa2 over 562 of these restarts, 10-30 to 11-01, from the
# sidecar's own shutdown lines: a stop takes 3.15 s (median) and 3.42 s at worst. In the internet
# drop of 11-01 03:30Z it was still at work when the 5 s ran out, its engine stopped at 4.76 s
# against the usual 0.7 s, and a fixed 2.00 s always follows that, so about 6.8 s all told
# (inferred). docker's "using the force" then held hosts_msa2 red for seven hours over a sidecar
# doing as it was told ([[meshcanary-force-kill-row]]). 30 s is four times that, and it fits the
# unit: 30 s and 24 tries of up to 10 s stay inside the reporter's TimeoutStartSec of 5 min, where
# the pods' 120 s would not. A sidecar still not stopped after 30 s is a fault, and reds that row
# as it should. Fired on msa2 the same day, by holding the stop for 10.75 s: app/meshcanary/README.md.
# A NETBIRD OUTAGE IS ANOTHER MATTER, AND NO NUMBER HERE COVERS IT (2026-11-24,
# [[sidecar-stop-in-netbird-outage]]). While NetBird's management does not answer, the image's
# entrypoint sits in a foreground `netbird up` that does not return, and bash holds docker's SIGTERM
# until it does: five of these restarts were forced at 30 s that day. That is fixed where every
# sidecar starts — docker's init hands the stop to the whole seat (modules/service-pod.nix, "the
# sidecar's stop") — so the 30 s is again only the leash for a stop that is slow.
#
# THE SEAM: MESHCANARY_TRIES and MESHCANARY_SLEEP_S override the 24 x 5 s; the suite beside
# this file (./meshcanary-probe-tests.nix, checks.meshcanary-probe-tests) fires every branch
# against a stub docker with them. None of these branches can be summoned on the estate
# without breaking the mesh.
#
# ⚠ Comments stay out here, never inside the '' text — the text is the unit's script.
{ docker, pi, sidecar ? "meshcanary-sidecar" }:
''
  tries="''${MESHCANARY_TRIES:-24}"; nap="''${MESHCANARY_SLEEP_S:-5}"
  own_route() {
    local rt def dev defdev
    rt="$(${docker} exec ${sidecar} ip -o route get ${pi} 2>/dev/null)" || return 1
    def="$(${docker} exec ${sidecar} ip -o route show default 2>/dev/null)" || return 1
    dev="$(printf '%s\n' "$rt" | sed -n 's/.* dev \([^ ]*\).*/\1/p' | sed -n 1p)"
    defdev="$(printf '%s\n' "$def" | sed -n 's/.* dev \([^ ]*\).*/\1/p' | sed -n 1p)"
    [ -n "$dev" ] && [ -n "$defdev" ] && [ "$dev" != "$defdev" ]
  }
  err=""
  if ! ${docker} restart -t 30 ${sidecar} >/dev/null 2>&1; then
    err="canary-restart-failed"
  else
    up=""; owned=""
    for _ in $(seq 1 "$tries"); do
      if own_route; then
        owned=1
        if ${docker} exec ${sidecar} wget -q -O /dev/null -T 5 "http://${pi}:8080/health" >/dev/null 2>&1; then
          up=1
          break
        fi
      fi
      sleep "$nap"
    done
    if [ -z "$up" ]; then
      if [ -n "$owned" ]; then
        err="no-fresh-handshake-in-$((tries * nap))s"
      else
        err="no-own-route-in-$((tries * nap))s"
      fi
    fi
  fi
''
