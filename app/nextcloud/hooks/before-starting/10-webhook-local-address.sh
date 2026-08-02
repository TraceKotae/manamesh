#!/bin/sh
# Let webhook_listeners' deliveries reach the MESH (ADR-0064).
#
# Nextcloud's HTTP client refuses "local" destinations, and OC\Net\IpAddressClassifier counts
# 100.64.0.0/10 — the CGNAT block the entire NetBird mesh sits inside — as local. Without this
# patch the delivery job dies inside the client, every time:
#   Webhook(N) call failed: Host "100.94.231.201" (kestra.manamesh.org:80) violates local access
#   rules   [OCP\Http\Client\LocalServerException]
# (measured on live NC 34.0.2.1, 2026-08-02, before this patch existed — not a theory.)
#
# The narrow lever is a PER-REQUEST option: $options['nextcloud']['allow_local_address'], which core
# itself uses for exactly this reason (lib/private/Preview/Imaginary.php,
# lib/public/SetupCheck/CheckServerResponseTrait.php). There are TWO guard layers and this one option
# satisfies both — Client.php:159 (the RemoteHostValidator check) and DnsPinMiddleware.php:120 (the
# re-resolve guard, active because dns_pinning defaults true). Verified on 34.0.2.1; patching only the
# first would have left the second still blocking.
#
# WHY THIS IS NARROW: every webhook_listeners route is #[AuthorizedAdminSetting], so the only URLs
# this can ever reach are ones the estate ADMIN registered — never a payload-chosen destination, and
# never a user-supplied one.
#
# The GLOBAL `allow_local_remote_servers` flag is REJECTED. It is the only other escape in
# OC\Security\RemoteHostValidator (read at 34.0.2.1: NC has no per-host allowlist, unlike GitLab's
# outbound_local_requests_whitelist that ADR-0047 used for this same problem), and flipping it would
# open every local address — the whole LAN, the omada gateway, every sibling pod — to every HTTP
# client in the instance, including the USER-TRIGGERABLE server-side fetches (calendar subscriptions,
# link previews) that are the actual SSRF surface. Default-deny plus one narrow grant is the posture.
#
# WHY A RUNTIME HOOK, NOT A BUILD-TIME `RUN sed`: the tree that EXECUTES is the persistent bind mount
# /var/www/html (msa2 NVMe), not the image's /usr/src/nextcloud. The entrypoint rsyncs src -> html on
# install and on every version upgrade, which would silently revert a baked-in patch at the next
# major. `run_path before-starting` runs AFTER that rsync on every container start, so the patch
# re-applies itself for the life of the pod.
#
# ⭐ The `cron` container does NOT run this hook — its entrypoint is /cron.sh, which has no hook
# support — and cron is the container that actually DELIVERS webhooks (php cron.php). It does not
# need to: both containers mount the SAME /var/lib/nextcloud/html, so patching here patches the code
# cron executes. A delivery firing in the seconds between pod start and this hook is lost (NC's
# QueuedJob does not retry a failed run) — one of the things the daily backstop exists to cover.
#
# FAILURE POSTURE — NON-FATAL, and LOUD ELSEWHERE. Every failure path below logs a line tagged
# `[adr0064-webhook-local-address] FAILED:` and exits **0**, so Nextcloud starts and serves normally.
# The alarm is not this script's job: hosts/msa2/nextcloud-webhooks.nix detects "this image SHIPS the
# hook, yet the patch is absent", quotes the FAILED line below verbatim, and pushes it to Gatus
# `services_nextcloud-webhook-patch` — which pages by email + ntfy. So the message text here IS the
# alert text; keep it specific and self-describing.
#
# ⭐⭐ WHY NOT FATAL (this was fatal until 2026-08-02, and the reasoning was wrong): exiting non-zero
# does NOT get the estate a clean rollback. `docker compose up -d` returns as soon as containers are
# STARTED, and the app container carries `restart: unless-stopped`, so a refusing hook produces a
# CRASH LOOP while the pod unit reports success — and the deploy loop's health check only asserts
# sshd + netbird + the tank mount, so it would report "switched and healthy" regardless. Worse, the
# entrypoint runs its upgrade path (rsync + `occ upgrade`) BEFORE this hook, so on a major bump the
# DATABASE IS ALREADY MIGRATED by the time we run: re-pinning the previous image would put old code
# against a newer schema. Refusing to start therefore protects nothing that is still protectable —
# it just takes Nextcloud down over a media-rescan concern. Serve, and shout.
#
# A patch that produced unparseable PHP is still never installed: the work happens on a TEMP copy
# gated by `php -l`, and the live file is replaced only by an atomic mv.
set -eu

# Every exit below is 0 — see FAILURE POSTURE above. `fail` exists to make that deliberate rather
# than accidental, and to keep the message shape identical across all the ways this can give up.
fail() {
  echo "[adr0064-webhook-local-address] FAILED: $1" >&2
  echo "[adr0064-webhook-local-address] webhook deliveries to the mesh will be REFUSED by Nextcloud;" >&2
  echo "[adr0064-webhook-local-address] the media-rescan doorbell is dead until this is fixed (the daily backstop still reconciles)." >&2
  exit 0
}

target=/var/www/html/apps/webhook_listeners/lib/BackgroundJobs/WebhookCall.php
# Double quotes so the PHP single-quotes stay literal; \$ keeps $data out of the shell's hands.
anchor="'body' => json_encode(\$data),"
insert="'nextcloud' => ['allow_local_address' => true],"
tag="[adr0064-webhook-local-address]"

if [ ! -f "$target" ]; then
  fail "$target is missing — webhook_listeners is not in this Nextcloud's app tree (removed or relocated upstream?)"
fi

if grep -qF "$insert" "$target"; then
  echo "$tag already applied"
  exit 0
fi

# Exactly one call site, or the anchor is ambiguous and we must not guess which one to patch.
hits=$(grep -cF "$anchor" "$target" || true)
if [ "$hits" != "1" ]; then
  fail "expected exactly 1 occurrence of the request-options anchor <$anchor> in $target, found $hits — upstream reshaped the delivery call; re-derive the anchor in app/nextcloud/hooks/ (ADR-0064)"
fi

tmp="$target.adr0064.tmp"
trap 'rm -f "$tmp"' EXIT

# index() is a literal substring match, so the PHP punctuation needs no regex escaping; the inserted
# line copies the anchor line's own leading whitespace, keeping NC's tab indentation intact.
awk -v anchor="$anchor" -v insert="$insert" '
  { print }
  !done && index($0, anchor) {
    match($0, /^[ \t]*/)
    printf "%s%s\n", substr($0, 1, RLENGTH), insert
    done = 1
  }
' "$target" > "$tmp"

if ! grep -qF "$insert" "$tmp"; then
  fail "the anchor matched but the insert did not land in $target — the anchor line's shape changed (ADR-0064)"
fi

# Never install PHP we haven't parsed. The live file is still untouched at this point.
if ! php -l "$tmp" >/dev/null 2>&1; then
  php -l "$tmp" >&2 || true
  fail "the patched $target does not parse — refusing to install it; the live file is UNCHANGED (ADR-0064)"
fi

chmod 0644 "$tmp"
mv "$tmp" "$target"
trap - EXIT
echo "$tag applied — webhook deliveries may reach mesh addresses"
