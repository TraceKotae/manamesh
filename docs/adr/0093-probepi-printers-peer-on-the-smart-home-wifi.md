# 93. probepi — the printers' Pi on the smart-home Wi-Fi

- Status: Accepted — decided by Daniel 2026-10-17: the box and its name in session #10 of
  [[lan-topology-rework]] (*"A raspberrypi 3 as a routing peer on the wifi that i can setup
  for my scanning&printing"*, *"probepi is the cleanest in my mind"*), its shape in the
  planning of [[probepi]]'s session #1 (*"1-5 all as recommended"*).
- Date: 2026-10-17
- Deciders: Daniel
- Anchors: [0004](0004-all-mesh-connectivity.md) (the direct lane, which 31 is not on),
  [0068](0068-container-lan-default-deny.md) (#6, #7, #9 and #11 — a box's LAN side, its
  read-back, FORWARD's policy), [0076](0076-watch-tower-watchpi.md) (the mainline Pi 3 mold
  this ports), [0078](0078-pi-lane-prebuilt-systems.md) (the Pi lane),
  [0013](0013-access-control-model.md) (the host class),
  [0070](0070-self-hosted-forge-for-architecture-repos.md) (the repo's home),
  [0026](0026-break-glass-fleet-shutdown-reaper.md) (the reaper's targets)

## Context

Daniel's office printer and his two 3D printers live on the smart-home Wi-Fi,
SmartWiFi (VLAN 31), a network that reaches nothing but the internet. He wants to
print and scan from where he sits without moving a computer between networks, and wants
the 3D printers in their LAN-only mode, so his models never pass through their maker's
cloud. The investigation [[lan-printing-local]] found the narrowest way in: a mesh peer on
31 that routes to the printers. Daniel chose a Raspberry Pi 3 for it and named it probepi;
it will also read the 3D printers' progress for the wall. The printers' operating facts are
[`control/lan/README.md`](../../control/lan/README.md), "The printers".

## Decision

1. **probepi is an estate box**: a Raspberry Pi 3 on mainline NixOS (the estate's stable
   branch) in a repo of its own, `architecture/probepi` on the forge — watchpi's mold
   without the watch-tower's roles. It is the only estate box on 31, on Wi-Fi alone.
2. **It runs from its SD card alone** (Daniel: *"probepi id drive just from the sd
   directly"*). The card holds the standard NixOS SD layout — a FAT firmware partition
   and an ext4 root that carries `/boot` — written whole from an image of probepi's own
   system, built natively on buildpi, with the host key planted on the card before the
   first boot. There is no rescue partition: a broken box is repaired from its card in a
   reader at an admin station, as #7 of ADR-0068 has it for every Pi. The boot fallback
   is watchpi's U-Boot rung; its one-shot line reads `trial.conf` from the root
   partition's `/boot/extlinux/` where watchpi's reads its third partition.
3. **It joins SmartWiFi on that network's shared key for now**, and takes a key of
   its own, bound to its MAC, when 31 moves to one key per device ([[lan-iot-wifi-keys]]).
   The box needs no controller change.
4. **A host-class peer** (`host_probepi` + `hosts`), like every estate box but the
   watch-tower and the reaper: admin and the reaper reach its SSH, it pushes its health to
   Gatus, it gets the mesh's DNS — and as a source, `hosts` reaches nothing else. The
   forge, the cache and the build manifest are granted by name once the peer exists; msa2
   reads its facts on `wt0:8733`.
5. **Its mesh paths relay through NetBird's relay**: 31 is not on the direct lane, and the
   switch rule's group that carries the lane is full. The relay carries ciphertext only.
   Whether 31 earns a lane is a question for printing, measured with printing's traffic.
6. **A Pi-lane consumer** like every Pi: buildpi builds its system, msa2 serves it, the
   box downloads and never evaluates. NetBird comes from stable nixpkgs, as on watchpi:
   the break-glass path still evaluates on the box, where ADR-0076 measured the unstable
   overlay's second nixpkgs at 883 MB against stable's 604 MB.
7. **Its LAN side is the estate's**: the mesh's port and nothing else, FORWARD's policy
   DROP, forwarding off — read back by `hosts_lan-accept` like the other eight boxes.
   The routing this box exists for — which routes, which ports, the masquerade — is an
   amendment to this decision, made with [[probepi-printing]].
8. **It rides the update press** (round 2, merged before forgepi) **and is a reaper
   target**, like every box.

## Consequences

- The first estate box on a network outside the direct lane: every mesh path to it is
  relayed.
- Whoever holds 31's shared key shares a network with probepi; its LAN side takes only the
  mesh's port, which is the premise every box on a shared segment already rests on
  (ADR-0004 #1).
- Nothing reaches the printers through probepi until the routing lands.
- The card is the box. Losing it costs a fresh image, and a new host key — so a re-key of
  probepi's own secrets — because the key's private half exists only on the card.
- probepi's boot fallback differs from watchpi's in that one line, and is proven on
  probepi's first landing.

## Rejected

- **watchpi's card layout** (firmware, a rescue system, a boot partition, the root on a
  USB drive): it is installed from an installer running on the box, which on 31 — a
  network nothing else reaches — means a keyboard and a screen at the Pi. The drive
  Daniel offered protects no state this box keeps.
- **A control-class peer** (`frd_me_*`, watchpi's and the reaper's class): it exists for
  boxes off the deploy and host-SSH path; probepi is an ordinary estate box.
- **buildpi as the printers' peer** — Daniel's fallback, not taken: probepi is *"the
  cleanest"*, and buildpi sits on HouseWiFi, not 31.

*(Amended 2026-10-17 #1 — **the routing: probepi is the one router of a NetBird Network,
`printers`, and each printer opens its own ports and no more.** #7 left which routes, which
ports and the masquerade to [[probepi-printing]]; session #2 of [[probepi]] settled them on the
agent's proposals (Daniel: *"1. ok 2. ok 3. ok lets try it as locked down as possible first but
im not too hesitant to expose e.g the admin page etc. 4. yes open them"*). Each printer is one
host resource at its DHCP reservation (`control/lan`, "The printers"), probepi is the network's
router with masquerade on — 31 knows no way back to the mesh, so a printer sees probepi's
address — and a policy per printer opens its ports from `acc_printers` under `acc_baseline`
(`netbird/networks.tf`, `policies.tf`; the group class and the per-resource naming are
ADR-0013's amendment of the same day). A seat receives a printer's route only through such a
policy, so nothing else on 31 is routed. The HP opens 631 (IPP over TLS) and 443 (eSCL over
HTTPS, its admin page with it); 80, 9100 and 3910 answer on it and stay shut. The A1, in
LAN-only mode, opens 8883 (MQTT over TLS), 990 (FTPS), its camera on 6000 and FTPS's data ports
2024–2027: it hands each concurrent data connection the lowest free port from 2024, measured
from probepi — twenty transfers in a row took 2024, four at once 2024–2027 — so the range is
how many transfers may run at once; and 3000, where Bambu Studio adds a printer it does not know
yet — its add step opens 3000 before anything else and hung at "connecting" while probepi
dropped it, measured the same evening; and 3002, the A1's TLS, where the same Bambu Studio on
Windows adds it instead — the add step on WinMain opened 3002 and hung at "connecting" the same way
(session #3). The H2D waits for a session of its own that puts it in
LAN-only mode (*"in a later session (and not today) so we dont interrupt its ongoing print"*).
**The box forwards:** its repo declares IPv4 and IPv6 forwarding on — NetBird 0.71.4 switches
both on when it starts routing and never back off (read in its source) — and FORWARD's policy
stays DROP in both families. The printers' port filter lives in NetBird's own nftables table,
which msa2's read-back (`hosts_lan-accept`, `iptables -S`) does not see; for the LAN side it
need not, because iptables' FORWARD has to pass every packet as well and passes nothing from
the LAN but replies. **#5 is answered — the relay stays:** *"relay is ok, also no need to
measure. We get ~16Mbit relayed which is enough for printing, 2d and 3d."* **No failure
signal of its own** (*"10. ok"*): a row on a printer reds whenever the printer is off and would
hold the press for gear; `hosts_probepi` and `hosts_lan-accept` stay the box's signals, and a
broken route shows as a job that does not arrive. Rejected: a legacy NetBird route with an
access-control group — the same effect, in the model NetBird is leaving; proxies on probepi —
the A1's FTPS names the printer's own address inside TLS, which only a route carries; one
policy with every port to every printer — each printer would open the others'. **Landed
2026-10-17** as architecture/probepi !3 (`c626329`, committed through tryboot at 22:01Z), then
manamesh !1223 (`b5d07f33`, applied 22:07Z) and !1224 (`a8263602`, 3000, 22:41Z), and 3002 in session #3, the dumps
before and after showing the declared objects and nixsurfer's `acc_printers` alone. **Fired
from both sides:** from nixsurfer the granted ports open and the HP's 80, 9100 and 3910 —
open on the printer — and every other address on 31 stay dark; from 31, on watchpi's radio,
probepi answers nothing and forwards nothing toward the mesh or another network (its FORWARD
policy counter 0 → 14). FORWARD's DROP is load-bearing here: NetBird marks a connection a
printer starts toward the mesh for masquerade as well, and only that policy refuses it.
Task: [[probepi-printing]].)*

*(Amended 2026-10-22 #2 — **the printers on the wall: probepi reads them, msa2 fetches the
reading.** Session #4 of [[probepi]], on the agent's proposals (Daniel: *"2. ok, id probe on
probepi, msa2 fetching updates so probepi doesnt have a grant into msa2 (only viceversa)"*, *"3.
yes ok"*, *"4. a"*). probepi looks at each Bambu over the printer's own MQTT from its address on
31 — no route and no policy, the printers are its LAN neighbours — every 15 min while a printer is
idle and every 5 min while it prints, hanging up between looks (Daniel: *"sample the printers every
15min if they are idle. once they begin printing we can poll faster. once per second is decidedly
way too fast"*; five minutes is the floor the community's notes give a full-state request on the
P1 class, which the A1 resembles). It sends a printer its access code
only after the printer's certificate has verified against the CAs Bambu Studio ships and named
the printer's serial, the one name a Bambu certificate carries. The codes are probepi's own sops
file, `secrets/printers.yaml`, so a re-pair is one small file encrypted again from public keys.
What the printers report, and how each read goes, rides the facts port msa2 already reads
(`srv_acc_pihealth_tcp`, 8733); `bambu-stats` on msa2 fetches it and makes a print a lane of the
job contract (ADR-0081), relayed by hoststats — the printer's own percent the bar, the end the
printer expects as the act's `eta`, which the wall counts down (*"a countdown on the wall is 100% ok
for this"*), a finished print the usual lap, a failed one red until the printer moves on. A refused code or a foreign certificate draws the printer red and sends one ntfy to
`manamesh-alerts`, never a Gatus row (amendment #1: a row on a printer reds whenever it is off). Rejected: msa2 reading the printers
itself — a grant into `printers` and the codes on msa2; a reading pushed from probepi — a way
from probepi to msa2, which Daniel ruled out. **Landed 2026-10-22** as architecture/probepi !7
(`5cd1477`, committed through tryboot at 21:54Z) and manamesh !1267 (`4723fad3`). **Fired:** a running
print's lane counting down on the live page, and a wrong code drawn red on the wall and said once on
ntfy, the red gone at the next read with the right one; the print's finish reached the hub's feed as
its lap. Task: [[probepi-wall]].)*

*(Amended 2026-10-23 #3 — **a print is followed: the look that finds it stays on the line until it
ends.** Session #3 of [[probepi-follow-ons]], on the agent's proposals (Daniel: *"2. yes lets stay
connected when we print."*, *"3. I have a lot of printer downtime, hence a "every 5min" check will
cause a lot of overhead only to then display nothing on the wall."*, *"4. we can go with 30s, prints
move slow after all"*, *"5. yes."*). Amendment #2's five-minute looks left a running print's bar,
layer and end up to five minutes old on the wall, plus msa2's minute. An idle printer is still looked
at every 15 min, hanging up between looks; a look that finds a print under way no longer hangs up —
it takes every report the printer sends, as it sends it, until the print ends, and then hangs up. The
printer is asked for its whole state once per print, as Home Assistant's ha-bambulab asks only when
it connects. A follow that loses the line or hears nothing for a minute hangs up, and the print is
looked at and followed again five minutes later — never more often than amendment #2's looks. The
record says each follow, since when, and when and why it ended. `bambu-stats` fetches every 30 s, and
says the step a preparing printer is on (`stg_cur`) in Bambu Studio's own words where `layer 0`
stood. **Measured before the build** (2026-10-23, from probepi with the reader's own credentials):
the H2D, printing, sent its whole state — 24 KB — 111 times in 121 s, about 2 % of probepi's CPU to
take, while NixMain's Bambu Studio kept its own connection; the A1, idle, took four MQTT clients at
once — that seat's Bambu Studio and three of probepi's — and refused a fifth at the TLS handshake
without dropping any of the four, so a followed A1 print leaves three for seats. Rejected: a look
every minute — a full-state request a minute, which the community's notes advise against more often
than every five on the P1 class the A1 resembles; a connection held always — it would cut the
quarter hour a print can take to appear, at the cost of the H2D's 24 KB a second around the clock
and one of the A1's four slots, for a start lag Daniel keeps; the bar gliding toward the printer's
end between looks — a prediction where the printer's own percent can be had. Task:
[[printer-progress-pace]].)*

*(Amended 2026-10-23 #4 — **a print's camera still on the wall: probepi takes it, msa2 fetches it,
the hub serves it from its own origin.** Session #2 of [[probepi-follow-ons]], on the agent's
proposals (Daniel: *"1. as recommended"*, *"3. 5min"*, *"4. ok"*, *"5. accept, good defaults"*; and
in session #1, *"4. grayscale is good"*). While probepi follows a print from a printer whose camera it
reads, it takes a still — when the look finds the print, every five minutes, and when the print ends:
one frame over TLS, the certificate checked as amendment #2 checks the MQTT one before the access code
goes into the camera's login, made grayscale and half its size on probepi, so no colour picture leaves
the box, and kept in RAM beside the report (`modules/bambu-report.nix`). msa2's `bambu-stats` fetches it
over the grant it already holds (`srv_acc_pihealth_tcp`) into RAM (`/run/bambu-stills`) and names it on
the print's face (ADR-0081's amendment of 2026-10-23); the hub serves it read-only from its own origin
(`/api/still/`, the CSP's `img-src 'self'` as it was), and the wall draws it at the print row's right
with its age. Only the latest still of each printer is kept, only while its print's lane is on the
wall, and only `acc_hub` sees the wall; a camera that cannot be read shows its last still with its age
and why — no ntfy and no Gatus row, as #1 has it for the printers. The moving picture on demand is a
task of its own ([[printer-camera-live-view]]). **Measured before the build** (2026-10-23, from probepi
with the reader's own codes): the A1's camera on 6000 sends a chain to Bambu's CA under its serial, so
the reader's own check passes, and 1536×1080 JPEGs about every 2.5 s, to two viewers at once; a seat's
Bambu Studio kept its stream through stills taken beside it. The H2D's camera ports send the leaf its
MQTT port sends, without the intermediate that completes the chain; its 6000 refused the A1's camera
login; and its RTSP on 322 (LIVE555, Digest, H.264 at 1680×1080 and 30 fps) stops every viewer's video
when one viewer tears its session down — a seat's view froze for two minutes. So the A1's camera is
read, and the H2D's waits for a session of its own. Rejected: Pillow for the grayscale — 49 MiB on
probepi's card against libjpeg-turbo's 2.3; the still inline in the JSON — a `data:` picture the CSP
refuses, on the five-second host poll; the hub reading probepi itself — a second grant into probepi
for what msa2 fetches on the one it has; the picture in colour — the wall keeps hue for alarms.
**Landed 2026-10-23** as architecture/probepi !12 (`35442f3`, booted through its trial at 15:39Z) and
manamesh !1293 (`c7533f8d`, applied 16:49Z). **Fired:** an A1 print's still on the live page at the row's
right with its age, a new one every five minutes, and the still taken at the print's end standing in
its lap. Task: [[printer-camera-on-wall]].)*

*(Amended 2026-10-23 #5 — **the H2D's still too: its RTSP key frame, made a picture on probepi; a seat
watching that camera freezes at each one.** Session #5 of [[probepi-follow-ons]], on the agent's
proposals and Daniel's answers (Daniel: *"1. correct"* — he would not build much around who is
watching; *"2. accept the freezes"*; *"4. no, we decode both on the same device. if probepi can do it
without exploding thats fine. if we go msa2 its also fine."*). Amendment #4 left the H2D's camera out,
because its RTSP server stops every viewer's video when one leaves. probepi now takes the H2D's still
as well, at #4's pace: the camera's leaf checked as the MQTT one is, with the intermediate the camera
ports leave out carried beside Bambu Studio's CAs (`bambu-device-ca.pem` — an anchor of its own it is
not); the access code only inside a Digest answer; the first access unit with a key frame; TEARDOWN.
openh264 makes the key frame a picture in a process of its own, grayscale and half the size as #4 has
it, so still no colour picture leaves probepi, and both printers' stills are made on the one box Daniel
asked for. **Measured before the build** (2026-10-23, from probepi, the H2D printing): a grab is 0.8 s
from the dial to a 106 KB key frame; openh264 — one 1.2 MiB library, where ffmpeg-headless would have
added 142 MiB to the card — decoded it in 0.20 s and 42 MB, bit-exact against ffmpeg; and a viewer that
hangs up without a TEARDOWN freezes the others too. So **each H2D still freezes a seat watching that
camera until it reconnects, about two minutes** — accepted; nothing takes notice of who watches.
Rejected: a still only while no seat watches, read from probepi's connection table, which carries every
seat's way to the printers — a privileged reader on probepi for what Daniel accepted (*"2. does it need
to know?"*); one session held through the whole print — 2 Mbit/s over 31's 2.4 GHz air for every print
hour, and a seat's own leaving freezes it as well; both stills made on msa2 — as fine to Daniel, but it
would move the A1's working path and send colour pictures off probepi, which measured able. **Landed
2026-10-23** as architecture/probepi !13 (`75178b5`, merged 20:13Z, booted through its trial at 20:22Z).
**Fired:** the H2D's print drew its still on the live page at 20:26Z — 840x540, grayscale, at the
row's right with its age, beside the A1's drawn as before. Task: [[printer-camera-on-wall]].)*

*(Amended 2026-10-23 #6 — **the cameras are opened only while the hub's home page is open: msa2 tells
probepi so.** Session #8 of [[probepi-follow-ons]], on the agent's proposals (Daniel, after #5:
*"Ideally id only poll if the wall is actually live."*, *"1. "that" the page is open is good as a
signal"*, *"2. only the cams as recommended"*; on the plan, *"1-5 as recommended"*). #4 and #5 took a
still every five minutes during every print, whether or not anyone looked, so with the wall off or on
another tile a seat watching the H2D froze for nobody. The signal is the hub's own (its §demand): the
host feed's demand file on msa2, fresh within its 45 s while any browser shows the home page.
`bambu-stats`, which stays ungated for #2's alert, sends probepi one empty `POST /bambu/demand` each run
while that file is fresh, over the grant it holds (`srv_acc_pihealth_tcp`, msa2 alone), so probepi
still has no way to msa2. `pihealth-server` takes that one POST and keeps only the time it was told, on
its own clock, in a directory it does not serve — its first write, which keeps nothing a request says;
what it serves stays read-only. The reader opens a camera only while it was told within 90 s — three
of msa2's runs, the hub's own rule for a TTL — so from about two minutes after the last home page
closes no camera is touched. A still that falls due meanwhile, the one at a print's end among them, is
skipped and its record says why once — `paused — nobody was looking` on the wall — and is taken as soon
as the word comes again, reaching the page within about a minute. The print's own follow over MQTT is
not gated (answer 2). The report carries when probepi was last told (`demand_at`), and a page open for
two minutes that the report has not seen is a `degraded` note on the wall, the change's failure
signal: no new still will come. Rejected: the GET msa2 already makes carrying the word — a side effect
on a method HTTP keeps safe; msa2 sending the demand's age for probepi to judge — the server would keep
what a request said; telling probepi only while a print's lane is on the wall — a newly found print
would wait one more run for its first still. **Landed 2026-10-23** as manamesh !1302 (`34aaba5e`,
applied on msa2 at 22:43Z) and architecture/probepi !14 (`b2c683c`, booted through its trial at
22:54Z). **Fired:** before probepi's half landed, its server's 501 put the `degraded` note on the
live page; with the home page open nowhere, the H2D's still due at 23:09:40Z was skipped while a
seat watching that camera stayed live and the print's steps moved on the wall's lane; the page open
again, a still was taken 5 s after its first request and was on the live page within a minute.
Task: [[printer-stills-when-watched]].)*

*(Amended 2026-10-24 #7 — **the cameras live: probepi hands msa2 a camera as the printer sends it,
nothing decoded on the Pi.** Session #6 of [[probepi-follow-ons]], on the agent's proposals and Daniel's
answers (Daniel: *"1. thats one way, probepi as a pure relay is also an option. I dont think that probepi
can actually handle the live videofeed. (In a way where its more or less fluent at least)"*, *"2. No- the
fullscreen webcam watch should just be the live camera feed, no grayscale etc. The more FPS the better
experience."*, *"4. ok"*, *"5. ok"*; and on a throwaway relay's stream, *"thats actually more fluent than
the stream in bambulab itself."*). The printers' cameras are to be watched live, in colour at the
camera's own rate, on a page of the hub's own (sessions #9 and #10). Only probepi reaches the printers
and holds their codes (#2), so the picture starts there: msa2 asks for a camera on probepi's wt0:8734 —
a port and a policy of their own, `srv_acc_probepi_cams_tcp`, msa2 alone — and `bambu-live`, which
systemd starts for each connection, hands it over as the printer sends it: the H2D's H.264 access unit
by access unit with its RTP clock, the A1's JPEGs as they come, nothing decoded or re-encoded on the Pi 3
(probepi `modules/bambu-report/bambu_live.py`). The camera is open only while msa2 holds the line: the
relay lets it go — TEARDOWN for the H2D — when msa2 hangs up or stops reading, after an hour (msa2 asks
again while anyone watches) and at a stop, and opens a session again when one freezes, as a seat leaving
the H2D's camera freezes ours. **One camera session from probepi at a time:** the reader's stills and
the relay take turns on a file per camera (a flock tmpfiles makes room for); the relay waits out a still,
and a still that falls due while the relay streams is skipped, `paused — watched live`. Accepted with it
(Daniel, *"4. ok"*): a seat watching the H2D's camera freezes when a live view ends and pauses half a
second when one starts, as at a still; and colour pictures now leave probepi for msa2, where #4 had every
picture that left probepi grayscale. **Measured before the build** (2026-10-24, both printers printing,
a throwaway relay on probepi streaming to NixMain over the mesh through SSH): the H2D arrived at 30 fps
and 2.0 Mbit/s, its delay flat for 4½ minutes, the longest gap between two pictures mostly under 260 ms;
the A1 one JPEG about every 2.3 s, 0.43 Mbit/s; probepi at 19 % of its four cores with both, SSH's
encryption included — the H2D's relay 13 % of one core and 15 MB, the NetBird agent 12.5 % of one — and
its Wi-Fi at 3 Mbit/s each way; a GET_PARAMETER every 25 s kept an RTSP session for 291 s; and the
reader's still at 15:08:29Z froze the stream for 3.9 s until the relay had a new session playing 0.7 s
after it gave up on the old one — the collision the turns remove. Rejected: decoding on probepi — the
Pi 3, by Daniel's word; msa2 reaching the cameras through the printers' Network — a grant into
`printers` and the codes on msa2, as #2 has it; the stream on 8733 through pihealth-server — a grant
whose name says facts would carry live video, and the facts server the codes; a second session beside a
still — what froze the stream. **Landed 2026-10-24** as manamesh !1316 (`145a7cd1`; watchpi's reconcile
wrote the one policy at 15:46Z, every other object unchanged) and architecture/probepi !15 (`a425bf9c`,
booted through its trial at 15:53Z). **Fired:** from msa2, both cameras at once through the relay for
270 s — the H2D at 30 pictures a second with its delay flat, the A1's JPEGs as they came — the reader's
stills that fell due skipped, `paused — watched live`, and taken a second after msa2 hung up; NixMain
answered nothing on the port. Task: [[printer-camera-relay]].)*

*(Amended 2026-10-24 #8 — **the cameras in a browser: msa2 shares each camera among its viewers, and the
hub's page decodes it.** Session #9 of [[probepi-follow-ons]], on the agent's proposals and Daniel's
answers (*"1. we can go with A, its seems like the least trouble right now. "an mp4 stream" was just meant
as "a video stream" i really do not care about the format here."*, *"2. yes that is ok."*). Amendment #7
brought a camera to msa2, one session per camera from probepi; a browser still had to play it, and the
hub's pages take nothing from anywhere but their own origin. `bambu-cams` on msa2 holds the one connection
to each camera for every viewer and hands each of them probepi's records as they come — the H2D's access
units with their RTP clock, the A1's JPEGs — adding only a line of words when no picture comes: the camera
opening, what probepi answered, when it is asked again. It finds the key frames and nothing more, so that a
viewer starts on one, at once from the one it keeps; a viewer that falls behind skips to the next key frame
without slowing the camera or the other viewers; and it lets the camera go ten seconds after its last
viewer leaves, so a reload keeps it. The hub's page decodes the H.264 with WebCodecs onto a canvas, timed by
the camera's own clock half a second behind it, and draws the A1's JPEGs on one the same way: **nothing on
the estate decodes or re-encodes a picture**, and the page needs no more than the `connect-src 'self'` it
had. The hub's nginx reaches `bambu-cams` the way it reaches imagegen-control (ADR-0067's amendment of
2026-09-27): a socket systemd owns, in a directory mounted into the hub container and nowhere else,
root:nginx 0660 — no port, no policy, no bearer. `bambu-cams` itself may reach probepi's 8734 alone (its
unit's IP filter), on msa2's grant there (#7). Never a Gatus row (#2): the page says in words why a camera
shows no picture, and a fault of the daemon fails its unit, which msa2's health row counts. **Measured
before the build** (2026-10-24, on NixMain): the estate's pinned Chromium 155 and Zen 1.23.4b each decoded
probepi's H.264 test key frame through WebCodecs; through a stand-in probepi serving a 1680×1080 30 fps
H.264 stream, both played the page at 30 pictures a second under the hub's own CSP. Rejected: msa2
remuxing the H.264 into fragmented MP4 for the browser's media element — a muxer to keep, and the CSP
opened to `media-src blob:`; go2rtc, the usual camera relay — an adapter in front of probepi's records that
a raw pipe would strip of the camera's clock, an API that also adds and edits streams to fence off, and a
third-party player in a page whose mold has none (ADR-0058). **Landed 2026-10-24** as manamesh !1323
(`ae1ce462`, applied on msa2 at 19:49:53Z). **Fired:** from NixMain through the hub, both cameras at once —
the H2D at 30 pictures a second, a second viewer's first picture 0.19 s after asking, on the one
connection — and the live page in a headless Chromium drew 7079 pictures in four minutes with none late;
the A1's still that fell due meanwhile was skipped, `paused — watched live`, and taken two seconds after its
camera was let go; msa2 and probepi let each camera go ten seconds after its last viewer left. Task:
[[printer-camera-hub-stream]].)*

*(Amended 2026-10-25 #9 — **the printers' firmware moves from a USB stick or a microSD card, when
Daniel wants it; LAN-only mode is never left for an update.** Session #7 of [[probepi-follow-ons]], on
the agent's proposals (Daniel: *"yes full local route is preferrable."*; to whether that means never a
cloud window, *"yes id install via usb or sd card."*; and how often, *"updates happen every few months,
whenever i feel like it."*). In LAN-only mode the printers take no firmware from Bambu's cloud, and
leaving the mode for an update costs a re-pair: a new access code on every seat and in probepi's
`secrets/printers.yaml` (#2). So a printer moves only by the offline package Bambu publishes for it —
from the H2D's USB stick, from the A1's microSD card — installed on its own screen whenever Daniel
wants one, every few months; a release Bambu ships only through its cloud waits until it has a
package. Nothing is built to say that a release exists: Daniel looks when he wants to (the agent's
default under that answer) — a notice would be a task of its own, since probepi asks a printer for its
state and never for its version. How an update is made, and what to look at after it:
`control/lan/README.md`, "The printers". **Read before the call** (2026-10-25, Bambu's firmware
download page and wiki): the newest packages were the A1's 01.08.00.00 (2026-05-13) and the H2D's
01.03.00.00 (2026-03-23), while the printers run 01.08.01.00 and 01.04.00.00 (`control/lan`), taken
over the cloud before LAN-only mode — so there is nothing to install yet, and the A1's 01.08.01.00
still has no package; the page lists a package every two to seven months per printer. **Not proven
here:** that an offline update keeps LAN-only mode and the access code — the wiki writes the route for
a printer without internet and says nothing of either. The first update proves it: the printer's
LAN-only switch after it, and the wall's next read of that printer, which draws a changed code red and
says it once on ntfy (#2). Rejected: a cloud window once a month (Daniel's thought of 2026-10-17) — a
re-pair on every seat and on probepi each time, and the printer on Bambu's cloud while it lasts; the
packages on a fixed rhythm — Daniel moves them when he feels like it. Task:
[[bambu-firmware-lan-only]].)*

*(Amended 2026-11-21 #10 — **the Hue from both phones: a network of its own, probepi its router, the
bridge's HTTPS alone.** Session #26 of [[lan-topology-rework]], on the Hue design session's proposals of
2026-11-06 (Daniel: *"1. Yes 2. Both pixels only (mine and robins) 3. As recommended 4. I make it 5. No
alert"*) and the shape Daniel chose on 2026-11-21, a network of its own. The goal's decision 5 of
2026-10-14 — no way to the Hue, its local control given up — is reversed for two phones. The Hue bridge,
wired to 31's switch port 4 at its reservation `192.168.31.2`, is one host resource in a NetBird Network
of its own, `hue`, with probepi its one router and masquerade on, as #1 has it for the printers; `acc_hue`
— Daniel's Pixel 6 and Robin's — reaches it on tcp/443 alone under `acc_baseline` (`netbird/networks.tf`,
`groups.tf`, `policies.tf`), over #5's relay like every path to probepi. 80 answers on the bridge and stays
shut, since its API v1 over plain HTTP carries the app's key in the URL, and so does udp/2100, Hue Sync's
Entertainment API. The bridge's certificate names its ID, never its address, so a routed address changes
nothing for TLS. **Hue's cloud is the other way:** the phones at home are on the guest network,
which reaches nothing on 31, and the app takes Philips' cloud while the route is down — it switched the
lights with NetBird off, and on mobile data with Wi-Fi and Bluetooth off (Daniel, 2026-11-21), where the
session had first written, on Daniel's note, that the cloud was gone. **No failure signal of its own**
(*"5. No alert"*): the app falls back to the cloud by itself, and `hosts_probepi` reds when the box is
down, as for the printers. **probepi needs no change:** NetBird writes the accept and the masquerade into
its own table; probepi's docs, which name the printers alone, stay as they are (*"we will leave probepi
alone with the readme wrong until then"*) and are true again once the route leaves. Rejected: a fourth
resource in `printers` — the same reach, but the network's name would stop being true. **Landed
2026-11-21** as manamesh !1778 (`816fbecb`; forgebee's reconcile wrote the six objects at 18:41:13Z, every
other object unchanged in the full dumps before and after). **Fired:** Daniel's phone reached the bridge's
443 through probepi, its connections read in probepi's connection table; `http://` to the bridge, which
answers 80 on 31, was refused at probepi; Robin's phone stands in probepi's accept beside Daniel's, and
NixMain, outside `acc_hue`, holds no route. Not told apart: whether the app on mobile data with NetBird on
went through probepi or the cloud. **It goes with the bridge's move:** Daniel's target since the same day
is the bridge on the internet and nothing local (*"the hue should now have just the minimum reach it needs
locally - which should be none"*) — it moves alone onto network 35, and this route is removed with the
move (*"T1 remove it with the move in 27"*), [[hue-internet-only]]. Task: [[lan-hue-phones]].)*

*(Amended 2026-11-28 #11 — **the Hue's route leaves with the bridge's move.** Session #27 of
[[lan-topology-rework]]. #10's network `hue` — probepi its router, `192.168.31.2/32` in `res_hue`,
`acc_hue_tcp` from both phones — goes in the change that records the bridge's move off 31, as Daniel had
it (*"T1 remove it with the move in 27"*): the bridge sits alone on network 23 since 2026-11-28 and
reaches nothing local (ADR-0004 #11), and a grant left on `.31.2` would open whatever device took that
address next. Its six objects leave `netbird/` together — the network, its router and resource, `res_hue`,
`acc_hue` and the policy — read first in a plan from a scratch copy of the applier's state: six to
destroy, nothing else. The phones reach the bridge through Philips' cloud alone, as they did before #10,
and Daniel's DHCP reservation at `.31.2` goes once the route has. probepi needs no change: NetBird drops
the accept it wrote into `netbird-rt-fwd`, and probepi routes the printers alone again, as its README and
runbook say; two comments in its repo that named 31's switch port and `.2` as the bridge's go with
[[probepi-loose-ends]]. **Landed 2026-11-28** as manamesh !1940 (`9962b333`): forgebee's reconcile
destroyed the six and wrote nothing else (11:07Z), and the full dumps before and after differ by those
six alone, both phones' group lists short of `acc_hue` and nothing more, every other object the same but
its live last-seen; probepi holds no rule for `.31.2`, its printers' accepts unchanged; the reservation
went through the temporary account (11:07:39Z). Task: [[hue-internet-only]].)*
