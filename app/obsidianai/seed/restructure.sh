#!/usr/bin/env bash
# Restructure the backed-up obsidianbuddy vault for the manamesh Quartz publish
# job (ADR-0030, docs/plan-phase8-obsidianai.md P1).
#
# The bee1-era repo keeps notes at the ROOT; the estate's publish job
# (ci/recording-pipeline.yml) builds from `vault/` and reads a repo-root
# `quartz.config.ts`/`quartz.layout.ts`. This moves content under `vault/`,
# lifts the original Quartz theme to the root (it is stock v4 — v4.5.2
# compatible), retargets tailscale-era URLs, and drops in the publish stub.
# Git history + LFS pointers are preserved (git mv on top of the existing tree).
#
# Usage:
#   ./restructure.sh [WORKDIR]
#     WORKDIR — an existing clone of obsidianbuddy.git to restructure IN PLACE.
#     If omitted, a fresh clone of the local backup is made in a temp dir and
#     its path is printed at the end (then add your GitLab remote + push).
#
# This script does NOT push — pushing (incl. `git lfs push --all`) is the
# operator's step against the new campaigns/obsidianbuddy project. See README.md.
set -euo pipefail

SEED_DIR="$(cd "$(dirname "$(realpath "$0")")" && pwd)"
BACKUP="/mnt/nextcloud-4TBIronwolfHDD/NextcloudManahelm-Daniel/Backups/ManahelmEnd/gitlab-backup/Daniel/obsidianbuddy.git"

WORKDIR="${1:-}"
if [ -z "$WORKDIR" ]; then
  WORKDIR="$(mktemp -d /tmp/obsidianbuddy-seed.XXXXXX)/obsidianbuddy"
  echo "==> cloning backup -> $WORKDIR"
  git clone -q "$BACKUP" "$WORKDIR"
fi
cd "$WORKDIR"

if [ -d vault ]; then
  echo "!! $WORKDIR already has a vault/ — already restructured? aborting." >&2
  exit 1
fi

echo "==> moving root content under vault/ (history-preserving)"
mkdir -p vault
# Visible content dirs/files (the shell glob excludes dotfiles, so .git /
# .gitattributes / .quartz / .obsidian are untouched here).
shopt -s nullglob
for entry in *; do
  [ "$entry" = vault ] && continue
  git mv "$entry" "vault/$entry"
done
shopt -u nullglob
# Obsidian config travels with the vault (Quartz ignores it via ignorePatterns).
[ -e .obsidian ] && git mv .obsidian vault/.obsidian

echo "==> lifting the original Quartz theme to the repo root"
git mv .quartz/quartz.config.ts quartz.config.ts
git mv .quartz/quartz.layout.ts quartz.layout.ts
rmdir .quartz 2>/dev/null || true

echo "==> retargeting tailscale-era URLs -> vault.manamesh.org/buddy"
# baseUrl (the publish job also seds this, belt-and-suspenders) + the layout
# footer link (the publish job does NOT touch layout.ts, so this is the only fix).
sed -i 's|obsidianai\.tail378047\.ts\.net/buddy|vault.manamesh.org/buddy|g' quartz.config.ts
sed -i 's|https://obsidianai\.tail378047\.ts\.net|https://vault.manamesh.org/buddy|g' quartz.layout.ts

echo "==> installing the publish stub (.gitlab-ci.yml)"
cp "$SEED_DIR/obsidianbuddy.gitlab-ci.yml" .gitlab-ci.yml

git add quartz.config.ts quartz.layout.ts .gitlab-ci.yml
git commit -q -m "seed: content under vault/ + Quartz theme at root for the manamesh publish (ADR-0030)"

echo
echo "==> done. Restructured repo at: $WORKDIR"
echo "    tree:"
git -c core.quotepath=false ls-files | sed 's|/.*||' | sort -u | sed 's/^/      /'
echo
echo "Next (operator): create campaigns/obsidianbuddy, then:"
echo "    cd $WORKDIR"
echo "    git remote add origin https://gitlab.manamesh.org/campaigns/obsidianbuddy.git"
echo "    git push origin --all && git push origin --tags && git lfs push --all origin"
