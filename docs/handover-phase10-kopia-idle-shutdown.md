# Handover — Phase 10: Kopia idle-shutdown + RTC wake

*The very last build stage (ADR-0011 amendment; checklist Phase 10). Self-contained
so it can be executed cold. Decisions below were locked in the 2026-06-08 design
session; live findings are point-in-time — **re-verify on the box before building**.*

---

## Why this is last (don't start it early)

- **It needs Phase 9 to exist.** The idle-watcher's whole job is to recognise a *real*
  backup session and never cut it. Its thresholds can only be calibrated honestly
  against the msa2 orchestrator's actual stop/start runs — which don't exist until
  Phase 9. Building it earlier means tuning against synthetic snapshots, then re-tuning.
- **During build-out you want kopia always-on**, not auto-sleeping (you're constantly
  pushing test snapshots / poking the repo). Auto-shutdown is pure friction until the
  estate is steady-state.
- **The maintenance switch is a GitOps toggle**, which presupposes the loop. The loop is
  live as of Phase 5.0, so by the time you reach here this is a non-issue — noted only
  to explain the ordering.

**Preconditions to check before starting:**
1. Phase 9 done — a real orchestrated backup runs in the **03:00–07:00 UTC** window.
2. GitOps loop live (it is) — kopia self-converges on its 5-min pull.
3. Observability (Phase 9 / ADR-0015, landing on the Pi control node) ideally live, so a
   *missed wake* or *wrongful sleep* surfaces as an alert rather than a silent gap.

---

## Decisions locked this session (these are the gates — don't relitigate silently)

**Busy signal (OR of all four — any one keeps the box awake):**
```
busy = kopia-status-nonempty  OR  wt0-rx-delta>thr  OR  tank-disk-delta>thr  OR  active-login
```
- **Scrub counts as busy** (Daniel's call): no scrub-guard, the box stays up until a
  scrub finishes. Safe because `zfs-scrub.timer` is `monthly` + `Persistent=yes`, so a
  scrub missed while the box was asleep at 00:00 **catches up at the 03:00 boot** → runs
  inside the wake window and simply holds the box up until done.
- **CLI / interactive login counts as busy** (`loginctl`): the box never sleeps under an
  active SSH session. This is also the answer to "how do I keep it up for hands-on
  maintenance" — just log in; the GitOps toggle (below) is only for *unattended/extended*
  maintenance.
- **Kopia's own state is primary/authoritative**; wt0 + disk are backstops; **CPU is not a
  signal** (the server only stores blobs — clients do the crypto).

**Timing:**
- Sleep-eligible **only outside the 03:00–07:00 UTC window** (protects the whole backup
  window even before the first client connects — avoids a 03:00→03:30 idle-race against
  an orchestrator that starts at 03:05).
- 15-min check cadence; requires **2 consecutive idle checks** (~30 min) before poweroff,
  so a lull between services can't cut a run.
- **No tight uptime ceiling** — the first full snapshot is long by design.

**RTC wake:**
- On poweroff, arm the next **03:00 UTC** alarm via `rtcwake -m no -u -t <epoch>`
  (schedule in Nix, not BIOS). **Always-on, independent of the toggle** — any poweroff
  (idle, manual, reboot) re-arms 03:00 so the box is never unreachable past the next
  window. **RTC wake is already validated on this hardware** (Daniel) — no firmware
  power-off test required, only verify the arming logic (non-destructive, below).

**Maintenance switch = a declarative GitOps Nix toggle**, NOT a flag file / on-box CLI:
- `manamesh.kopia.idleShutdown.enable` (bool, default `true`). `false` fully suspends the
  idle-watcher (timer not installed). rtcwake-on-shutdown stays active regardless.
- Flip it the normal way: edit in `hosts/kopia/`, PR → flake-check → merge → Actions
  FF `deploy` → kopia pulls it on its next 5-min tick.
- **Chicken-and-egg note:** a sleeping box only pulls while awake. For *hands-on*
  maintenance just SSH in (login = busy). For *unattended* maintenance, flip the toggle
  while the box is reachable (during a window, or after waking it).

---

## Live findings (probed 2026-06-08 on `kopia`, mesh `100.94.4.51` — re-verify)

| Thing | Finding | Use |
|---|---|---|
| kopia version | 0.22.3 | — |
| RTC | `rtc0` = `rtc_cmos`; `/sys/class/rtc/rtc0/wakealarm` writable; **RTC in UTC** | `rtcwake -m no -u -t <epoch>` |
| `rtcwake` | present (`/run/current-system/sw/bin/rtcwake`) | — |
| next-03:00 math | `date -u -d 'today 03:00' +%s` (use if `> now`, else `'tomorrow 03:00'`) | verified |
| Kopia busy query | `kopia server status` → **RC=0, empty when idle**; lists source + upload state when a client pushes | primary signal |
| Control creds | `/run/secrets/kopia/server_control_password` (user `control`); client pw at `…/server_password` | for the status query |
| Cert fingerprint | **openssl is ABSENT** on the box — instead grep the kopia-server journal for `SERVER CERT SHA256:` (logged at cert generation) | avoids adding openssl |
| wt0 backstop | **only kopia listens on `wt0:51515`** → wt0 rx-byte delta cleanly separates idle (keepalive bytes) from a backup (MB/s) | `/proc/net/dev` |
| disk backstop | sda/sdb sectors ×512 = bytes; counts **unconditionally** (scrub = busy) | `/proc/diskstats` |
| login signal | `loginctl` + `who` present | active-session check |
| scrub timer | `zfs-scrub.timer` = `monthly` + `Persistent=yes` | catches up at 03:00 boot |

Authoritative busy query (run as root on the box):
```sh
FP=$(journalctl -u kopia-server | grep -oiE 'SERVER CERT SHA256: *[0-9a-f]+' | tail -1 | grep -oiE '[0-9a-f]{64}')
kopia server status \
  --address "https://localhost:51515" \
  --server-cert-fingerprint "$FP" \
  --server-control-username control \
  --server-control-password "$(cat /run/secrets/kopia/server_control_password)"
# empty output (RC=0) ⇒ no active client/source ⇒ idle on the primary signal
```

---

## Implementation sketch

New module `hosts/kopia/power.nix`, imported by `hosts/kopia/configuration.nix`. Runs as
root (needs poweroff, secret reads, `/proc`). Declarative tuning via options.

- **Options:** `manamesh.kopia.idleShutdown.{enable, windowStartHour=3, windowEndHour=7,
  checkInterval="15min", idleChecksRequired=2, wt0DeltaBytes, tankDeltaBytes}` — defaults
  baked, thresholds overridable in git once calibrated.
- **Unit A — `kopia-rtcwake.service`** (always installed): `Type=oneshot`,
  `RemainAfterExit=true`, `ExecStart=true` (no-op), `ExecStop` = compute next 03:00 UTC +
  `rtcwake -m no -u -t`. `wantedBy=multi-user.target`.
- **Unit B — `kopia-idle-watcher`** (`mkIf cfg.enable`): a `.service` (oneshot, runs the
  check script) + a `.timer` (`OnCalendar=*:00/15`). Per-tick state in `/run`
  (prev wt0 bytes, prev disk sectors, prev timestamp, consecutive-idle count — `/run` so
  it resets cleanly each boot).
- **Check script logic:**
  1. If `enable=false` → exit (defensive; timer shouldn't exist anyway).
  2. If current UTC hour ∈ [windowStart, windowEnd) → reset idle-count, exit (in-window).
  3. Evaluate the 4 busy signals; **log every raw value** (for calibration + observability).
  4. busy → reset idle-count; idle → increment.
  5. idle-count ≥ `idleChecksRequired` → `systemctl poweroff` (which fires Unit A's
     ExecStop → arms 03:00).
- **openssl not needed** (fingerprint from the journal).
- Emit a heartbeat / last-decision line for the Phase-9 observability pipeline.

---

## Validation plan (mostly non-destructive)

1. **Deploy `enable=true`**; confirm the timer is active and the watcher logs raw signals
   each tick.
2. **Calibrate thresholds** from data: capture a real idle baseline (several ticks) *and*
   a real orchestrated backup (Phase 9). Set `wt0DeltaBytes` / `tankDeltaBytes` between the
   two observed ranges; commit the values.
3. **Never-cuts-a-snapshot:** during a real backup, confirm the watcher reports `busy`
   every tick and idle-count stays 0.
4. **Arming check (no downtime):** `systemctl stop kopia-rtcwake` runs ExecStop *without*
   powering off → read `/sys/class/rtc/rtc0/wakealarm` and confirm it equals the next
   03:00 UTC epoch.
5. **Toggle:** PR `enable=false` → merge → deploy → pull → timer gone (watcher suspended);
   reverse → returns. Also confirm an active SSH login alone keeps the box awake.
6. **Full cycle (optional — RTC already validated):** let the watcher poweroff after a
   07:00 idle (or arm a short test alarm + `poweroff`) → box wakes at 03:00 →
   `kopia-server` back up and rejoined the mesh.

---

## Gate (checklist Phase 10)

> kopia powers off on sustained idle after 07:00 and wakes via RTC at 03:00; a running
> snapshot (net/disk active) **never** triggers shutdown.

---

## Gotchas

- **Scheduled-availability + deploys:** once live, kopia is only up during the window /
  during backups / while someone's logged in. A Nix change lands only when it's awake. Use
  a login (hands-on) or the toggle (unattended) to hold it up for maintenance.
- **ExecStop arms on every poweroff incl. reboots** — harmless: an alarm in the past/future
  on a running box is a no-op; it only matters when the box is actually off.
- **Don't add a scrub-guard** — scrub-as-busy is intentional. Just make sure the scrub
  timer stays `Persistent` (it is) so it can't be permanently skipped by the off-window.
- **Re-verify the live-findings table** before building — paths, the journal fingerprint
  line, and the control-secret path are from 2026-06-08 and could drift.
