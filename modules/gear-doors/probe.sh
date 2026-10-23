#!/usr/bin/env bash
# gear-doors probe — what this box reaches of the network gear's own doors, from the network its
# default route is on (manamesh LAN #21, ADR-0004 #7). It writes what it saw and no verdict: msa2's
# `lan-gear-doors` judges every box's look against manamesh `control/lan/doors.nix`.
#
# This file is manamesh's `modules/gear-doors/probe.sh`; the Pi repos that look (watchpi, probepi,
# buildpi) carry it byte for byte. A key one copy writes and msa2 does not expect is ignored, and a
# key msa2 expects that a copy does not write reads as unread there — never as a closed door.
#
#   probe.sh OUT SWITCH_LEG     OUT: the JSON document (written whole, then renamed into place)
#                               SWITCH_LEG: 1 when the switch has an address of its own (.2) on
#                               this box's network, else 0 (manamesh control/lan/doors.nix)
#
# Keys, each a door seen from here (net N = the third octet of this box's own address):
#   mgmt-1..mgmt-4  192.168.0.1–.4, the management LAN: ping, tcp/22, tcp/80, tcp/443; mgmt-1 udp/161
#   router          192.168.N.1, the router's own address here: ping, tcp/22, tcp/53, tcp/80,
#                   tcp/443, udp/161
#   switch          192.168.N.2 when SWITCH_LEG is 1: ping, tcp/22, tcp/80, tcp/443
#   router-ll, switch-ll   each one's IPv6 link-local on this box's link: ping, tcp/22, tcp/80, tcp/443
# Values: a ping `answer` | `none`; tcp `open` | `refused` | `filtered` (no answer in 3 s) |
# `unreach` (an ICMP error came back); udp/161 — an SNMPv3 request with no credentials, which an
# agent answers with a report — `answer` | `refused` | `filtered`; any of them `error:<why>` when the
# probe itself failed, which msa2 reads as unread. With no default route the document carries
# `net: null` and the reason, and no results.
set -u
out=$1
switch_leg=$2

# The gear's link-locals, the EUI-64 of each one's MAC (manamesh control/lan/doors.nix names the MACs).
router_ll=fe80::ee75:cff:fee8:5ab4
switch_ll=fe80::3e64:cfff:feda:6c7b
# SNMPv3 GetRequest, noAuthNoPriv, empty engine and user, reportable: an agent that hears it
# answers with a Report (usmStatsUnknownEngineIDs) whatever its users and passphrases.
snmp_req='\x30\x3a\x02\x01\x03\x30\x0f\x02\x02\x2e\x21\x02\x03\x00\xff\xe3\x04\x01\x04\x02\x01\x03\x04\x10\x30\x0e\x04\x00\x02\x01\x00\x02\x01\x00\x04\x00\x04\x00\x04\x00\x30\x12\x04\x00\x04\x00\xa0\x0c\x02\x02\x2e\x21\x02\x01\x00\x02\x01\x00\x30\x00'

now() { date -u +%Y-%m-%dT%H:%M:%SZ; }
host=$(cat /proc/sys/kernel/hostname 2>/dev/null) || host=""
ifc=$(ip -4 route show default 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit }}') || ifc=""
cidr=""
[ -n "$ifc" ] && { cidr=$(ip -o -4 addr show dev "$ifc" 2>/dev/null | awk '{print $4; exit}') || cidr=""; }
own=${cidr%/*}
net=""
case $own in 192.168.*.*) net=$(printf '%s' "$own" | cut -d. -f3) ;; esac

write() {  # write NET_JSON RESULTS_JSON ERROR_JSON
  jq -n --arg at "$(now)" --arg host "$host" --arg iface "$ifc" --arg addr "$cidr" \
    --argjson net "$1" --argjson results "$2" --argjson error "$3" \
    '{schema: "gear-doors/v1", collected_at: $at, host: $host, iface: $iface, addr: $addr,
      net: $net, error: $error, results: $results}' >"$out.tmp" && mv "$out.tmp" "$out"
}

if [ -z "$net" ]; then
  write null '{}' "$(jq -n --arg e "no address on a 192.168.x network behind the default route (iface '${ifc:-none}', addr '${cidr:-none}')" '$e')"
  exit 0
fi

tcp() {  # tcp HOST PORT
  local err rc
  err=$(timeout 3 bash -c "exec 3<>/dev/tcp/$1/$2" 2>&1 >/dev/null); rc=$?
  if [ $rc -eq 0 ]; then echo open
  elif [ $rc -eq 124 ]; then echo filtered
  elif [[ $err == *refused* ]]; then echo refused
  elif [[ $err == *nreachable* || $err == *"No route"* ]]; then echo unreach
  else echo "error:${err##*: }" | tr -c 'A-Za-z0-9:._\n-' '_'; fi
}
snmp() {  # snmp HOST — one request, one answer awaited for 3 s on a connected socket
  local rc err
  err=$( { exec 3<>"/dev/udp/$1/161" || exit 90; printf '%b' "$snmp_req" >&3 || exit 91
           IFS= read -r -d '' -t 3 -N 1 -u 3 _; } 2>&1 ); rc=$?
  if [ $rc -eq 0 ]; then echo answer
  elif [ $rc -gt 128 ]; then echo filtered
  elif [[ $err == *refused* ]]; then echo refused
  elif [[ $err == *nreachable* || $err == *"No route"* ]]; then echo unreach
  else echo "error:rc$rc:${err##*: }" | tr -c 'A-Za-z0-9:._\n-' '_'; fi
}
verdict_ping() { case $1 in 0) echo answer ;; 1) echo none ;; *) echo "error:ping-rc$1" ;; esac; }
ping4() { ping -n -c1 -W2 "$1" >/dev/null 2>&1; verdict_ping $?; }
ping6() { ping -n -6 -c1 -W2 -I "$ifc" "$1" >/dev/null 2>&1; verdict_ping $?; }

d=$(mktemp -d) || { write "\"$net\"" '{}' '"mktemp failed"'; exit 0; }
trap 'rm -rf "$d"' EXIT
n=0
look() {  # look KEY CMD ARGS... — every door at once; each writes its key and its value to a file
  n=$((n + 1))
  { printf '%s\t%s\n' "$1" "$("${@:2}")" >"$d/$n"; } &
}
for a in 1 2 3 4; do
  look "mgmt-$a ping" ping4 "192.168.0.$a"
  for port in 22 80 443; do look "mgmt-$a tcp/$port" tcp "192.168.0.$a" "$port"; done
done
look "mgmt-1 udp/161" snmp 192.168.0.1
look "router ping" ping4 "192.168.$net.1"
for port in 22 53 80 443; do look "router tcp/$port" tcp "192.168.$net.1" "$port"; done
look "router udp/161" snmp "192.168.$net.1"
if [ "$switch_leg" = 1 ]; then
  look "switch ping" ping4 "192.168.$net.2"
  for port in 22 80 443; do look "switch tcp/$port" tcp "192.168.$net.2" "$port"; done
fi
for who in router switch; do
  if [ "$who" = router ]; then a6=$router_ll; else a6=$switch_ll; fi
  look "$who-ll ping" ping6 "$a6"
  for port in 22 80 443; do look "$who-ll tcp/$port" tcp "$a6%$ifc" "$port"; done
done
wait
results=$(cat "$d"/* | jq -Rn '[inputs | split("\t") | {(.[0]): .[1]}] | add // {}') \
  || { write "\"$net\"" '{}' '"assembling the results failed"'; exit 0; }
write "\"$net\"" "$results" null
