# app/quartz/publish.sh — `quartz-publish`: build a content repo's vault/ with Quartz v5 and publish it
# (app/quartz/README.md). Installed into the image by image.nix (writeShellApplication: bash with
# errexit, nounset and pipefail; the tools below are on its PATH).
#
#   cd <content repo> && SITE=vault SLUG=meetings [CAMPAIGN=meetings] quartz-publish
#   quartz-publish [--tree DIR] [--work DIR] [--root DIR] [--repo DIR]   (the gate's test passes these)
#
# A publish job runs it after its `git lfs pull`; the gate's test runs the same script on fixture
# repos. Every refusal exits non-zero BEFORE rsync, so the served site stays as it was:
#   2 = could not run (an argument, SITE, SLUG, no vault/, v4-shaped settings in the repo, or a shallow
#       checkout where the settings date pages by git)
#   1 = refused what it built (Quartz failed, or reported an error, a warning or one of the faults
#       below, or a guard refused the site)

usage() {
  echo "usage: [SITE=vault|dndlog SLUG=<slug> CAMPAIGN=<title>] quartz-publish [--tree DIR] [--work DIR] [--root DIR] [--repo DIR]" >&2
  exit 2
}
refuse() { echo "quartz-publish: REFUSED — $*; the served site is untouched" >&2; exit "${rc:-1}"; }

tree=@quartzTree@
work=/tmp/quartz
root=/var/lib/sites
repo=${CI_PROJECT_DIR:-$PWD}
while [ $# -gt 0 ]; do
  case $1 in
    --tree|--work|--root|--repo) [ $# -ge 2 ] || usage; declare "${1#--}=$2"; shift 2 ;;
    *) usage ;;
  esac
done

rc=2
case "${SITE:-}" in
  dndlog) host=dndlog.manamesh.org ;;
  vault) host=vault.manamesh.org ;;
  *) refuse "SITE is '${SITE:-}', want vault or dndlog" ;;
esac
[[ ${SLUG:-} =~ ^[a-z0-9][a-z0-9-]*$ ]] || refuse "SLUG is '${SLUG:-}', want lowercase letters, digits and dashes"
[ -d "$repo/vault" ] || refuse "no vault/ in $repo"
# v4's settings dialect: a repo moves to quartz.config.yaml in its own change, never half-way here.
for f in quartz.config.ts quartz.layout.ts quartz-plugins; do
  [ ! -e "$repo/$f" ] || refuse "$repo/$f is Quartz v4's settings, which v5 does not read — the repo moves to quartz.config.yaml first"
done

# The tree: the image's /opt/quartz is a symlink farm into the store, and Quartz writes its
# transpile cache beside its own files — so a dereferenced, writable copy (the v4 jobs' cp -aL).
rm -rf "$work"
cp -aL "$tree" "$work"
chmod -R u+w "$work"

# Settings: the repo's own, or upstream's defaults with the repo's title — never no file at all,
# which Quartz v5 answers by building its defaults silently (upstream's address, analytics on).
if [ -f "$repo/quartz.config.yaml" ]; then
  cp "$repo/quartz.config.yaml" "$work/quartz.config.yaml"
  title=()
else
  cp "$work/quartz.config.default.yaml" "$work/quartz.config.yaml"
  title=(--title "${CAMPAIGN:-$SLUG}")
fi
QUARTZ_SITE_FONTS=@siteFonts@ quartz-settings "$work" --base-url "$host/$SLUG" "${title[@]}"
quartz-no-analytics "$work"
# Dates by git ([[campaign-page-dates]]): where the settings date a note by git — upstream's defaults and
# the campaign settings do, the vault settings do not — a note with no modified date of its own shows its
# last commit, which Quartz reads from the repo the vault sits in. In a shallow checkout a note older than
# the checkout's oldest commit shows that commit's date instead, and every push moves it on; so a publish
# job of such a site fetches the whole history (GIT_DEPTH: "0") and a shallow checkout is refused here. A
# folder that is no git checkout has no history to read: Quartz dates its notes by their files and says so.
bygit=$(cd "$work" && node -e '
  const Y = require("yaml"), fs = require("fs");
  const p = (Y.parse(fs.readFileSync("quartz.config.yaml", "utf8")).plugins || [])
    .find((e) => e && e.source === "@quartz-community/created-modified-date" && e.enabled !== false);
  const order = p && ((p.options || {}).priority || ["frontmatter", "git", "filesystem"]);
  process.stdout.write(order && order.includes("git") ? "yes" : "no");
') || refuse "could not read whether the settings date pages by git"
if [ "$bygit" = yes ] && [ -e "$repo/.git" ]; then
  shallow=$(git -C "$repo" rev-parse --is-shallow-repository) || refuse "could not ask git whether $repo is a shallow checkout"
  case $shallow in
    false) ;;
    true) refuse "$repo is a shallow checkout and its settings date pages by git: a note older than the checkout would show the date of its oldest commit — the publish job fetches the whole history (GIT_DEPTH: \"0\")" ;;
    *) refuse "git answered '$shallow' when asked whether $repo is a shallow checkout" ;;
  esac
fi
# The site's own fonts: @font-face rules pointing at static/fonts/, appended to the stylesheet
# Quartz offers for exactly this (quartz/styles/custom.scss).
cat @siteLibs@/fonts.scss >> "$work/quartz/styles/custom.scss"

rc=1
log=$work/build.log
cd "$work"
qrc=0
node quartz/bootstrap-cli.mjs build -d "$repo/vault" -o "$work/public" > "$log" 2>&1 || qrc=$?
cat "$log"
[ "$qrc" = 0 ] || refuse "Quartz exited $qrc"
# Quartz v5 reports these faults and still exits 0 (the goal's Briefing, measured 2026-10-01 and
# again on 2026-11-08's Quartz): a plugin that is not installed, is not a plugin or throws while
# loading, an emitter that fails, two pages that land on one address. Quartz's own diagnostics
# (quartz/util/diagnostics.ts) put ✗ before an error and ⚠ before a warning, and both refuse here:
# a warning is also how Quartz says a feature has nothing feeding it, or that the settings name a
# plugin it has taken into its core. Three faults are printed without a mark, so Quartz's words are
# matched: two pages on one address (quartz/util/slugCollisions.ts), an emitter that fails
# (quartz/processors/emit.ts), a plugin's components or frames that fail to load (quartz/plugins/
# loader/); and a plugin that fails to install, which only a git plugin source can. A plugin's own
# plain "Warning:" line stays a warning — the link-preview images' font fetch is one.
# checks.quartz-fixture fires ✗, ⚠ and the collision words on every rebuild, so a Quartz move that
# stops a planted fault from refusing fails the gate, not a publish.
# The log is read without its colours, and a read that fails is a refusal, never a clean log.
sed -E 's/\x1b\[[0-9;]*m//g' "$log" > "$log.plain"
grc=0
faults=$(grep -E -e '^(✗|⚠)' -e 'Failed to install' \
  -e 'declares (components|frames) but failed to load' -e 'Emitter "[^"]*" failed|emitter failure' \
  -e 'slug collisions? detected' "$log.plain") || grc=$?
case $grc in
  0) refuse "Quartz reported a fault and exited 0:
$faults" ;;
  1) ;;
  *) refuse "could not read Quartz's log for faults (grep exit $grc)" ;;
esac

# The site's own copies of what the plugins would load from a CDN, and the addresses pointed at
# them. Libraries keep the CDN's path below static/lib/, so the rewrite is a prefix swap and the
# address a plugin asks for is the file the image carries; outside-guard refuses an address the
# site cannot answer. Root-relative WITH the sub-path: it holds on every page at every depth.
pub=$work/public
mkdir -p "$pub/static/lib" "$pub/static/fonts"
# --no-preserve=mode: the store's copies are read-only, and the served copies are ordinary files
# the next publish replaces.
cp -r --no-preserve=mode @siteLibs@/lib/. "$pub/static/lib/"
cp --no-preserve=mode @siteLibs@/fonts/* "$pub/static/fonts/"
find "$pub" -path "$pub/static/lib" -prune -o -type f \( -name '*.html' -o -name '*.js' -o -name '*.mjs' -o -name '*.css' \) -print0 \
  | xargs -0 -r sed -i \
      -e "s#https://cdn\.jsdelivr\.net/npm/#/$SLUG/static/lib/npm/#g" \
      -e "s#https://cdnjs\.cloudflare\.com/ajax/libs/#/$SLUG/static/lib/cdnjs/#g" \
      -e 's#<link rel="preconnect" href="https://cdnjs\.cloudflare\.com" crossorigin="anonymous"/>##g'

# An old folder address opens its folder page: Quartz writes a redirect page at a page's old address,
# never at a folder's (folder-redirects.mjs).
folder-redirects "$pub" "/$SLUG" || refuse "folder-redirects could not write the old folders' redirect pages (above)"

lfs-pointer-guard "$pub" || refuse "lfs-pointer-guard refused the built site (above)"
analytics-guard "$pub" || refuse "analytics-guard refused the built site (above)"
outside-guard "$pub" "/$SLUG" || refuse "outside-guard refused the built site (above)"

mkdir -p "$root/$SITE/$SLUG"
rsync -a --delete "$pub/" "$root/$SITE/$SLUG/"
echo "quartz-publish: published ${CI_PROJECT_PATH:-$repo} vault/ -> https://$host/$SLUG/ ($(find "$pub" -type f | wc -l) files)"
