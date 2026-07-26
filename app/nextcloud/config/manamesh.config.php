<?php
// manamesh — Nextcloud system-config overlay. Nextcloud merges every config/*.config.php
// (the same mechanism as the image's own smtp.config.php) on top of config.php. Mounted
// READ-ONLY into BOTH the app AND cron containers' config dir (compose.yaml) — the cron
// container runs the background jobs that enforce the trash policy below, so a value it
// consumes must be visible there too. Declarative and git-tracked; never written back
// into config.php.
//
// Cap the WEB uploader's parallel chunk/file PUTs at 1 (default 5). max_parallel_count is
// shared across files AND a single file's chunks, so 1 = strictly serial = ~1 php-fpm
// worker per client — matching the desktop sync client (which ignores this setting and is
// already 1-sequential per file). On the relay-capped link (~4 MB/s/peer) parallel chunks
// only share the cap, so this costs no upload speed. Pairs with the raised worker pool in
// config/php-fpm-tuning.conf (5 -> 10): a demand-side cap plus supply-side headroom.
$CONFIG = [
  'files.chunked_upload.max_parallel_count' => 1,

  // Trash-bin retention. 'auto, D' = hard-delete trashed items older than D days, and STILL
  // evict younger ones early if space is needed (the 'auto' minimum keeps the default 30-day
  // space-pressure floor). Enforced proactively by the OCA\Files_Trashbin ExpireTrash job in
  // the cron container (~5-min tick) — hence that container also mounts this overlay. File
  // VERSIONS are deliberately left at the default: versions_retention_obligation stays unset
  // ('auto'), so version history keeps no time ceiling.
  'trashbin_retention_obligation' => 'auto, 180',
];
