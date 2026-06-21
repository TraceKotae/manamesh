<?php
// manamesh — Nextcloud system-config overlay. Nextcloud merges every config/*.config.php
// (the same mechanism as the image's own smtp.config.php) on top of config.php. Mounted
// READ-ONLY into the app container's config dir (compose.yaml), so the value is
// declarative and git-tracked and is never written back into config.php.
//
// Cap the WEB uploader's parallel chunk/file PUTs at 1 (default 5). max_parallel_count is
// shared across files AND a single file's chunks, so 1 = strictly serial = ~1 php-fpm
// worker per client — matching the desktop sync client (which ignores this setting and is
// already 1-sequential per file). On the relay-capped link (~4 MB/s/peer) parallel chunks
// only share the cap, so this costs no upload speed. Pairs with the raised worker pool in
// config/php-fpm-tuning.conf (5 -> 10): a demand-side cap plus supply-side headroom.
$CONFIG = [
  'files.chunked_upload.max_parallel_count' => 1,
];
