# app/quartz/outside-guard.sh — `outside-guard <site dir> </slug>`: does the built site make a reader's
# browser ask anybody but the site? (app/quartz/README.md, "Served from the site"). Installed by
# image.nix as a writeShellApplication; @cdnHosts@ is the list of hosts it refuses.
#
# Exit 0 = no page, stylesheet or script names a CDN host, and every library address the site names
# (</slug>/static/lib/…) is a file in it; 1 = refused (each hit named); 2 = could not look — not a
# directory, no file to read, or a failed read — never read as clean.
#
# It reads the site's own files, not the libraries under static/lib/ (their code is upstream's,
# vendored as published). What it cannot see is in the README: a note that embeds something from
# outside, and a host that is not on the list — checks.quartz-fixture's browser run is what finds a
# new one, by loading the pages. The reads are awk, which answers 0 whether or not it found
# anything, so a failed read (xargs: 123) is never mistaken for an empty one.
dir=${1:?usage: outside-guard <site dir> </slug>}
prefix=${2:?usage: outside-guard <site dir> </slug>}
if [ ! -d "$dir" ]; then
  echo "outside-guard: $dir is not a directory — nothing read" >&2
  exit 2
fi
list=$(mktemp)
trap 'rm -f "$list"' EXIT
find "$dir" -path "$dir/static/lib" -prune -o -type f \( -name '*.html' -o -name '*.css' -o -name '*.js' -o -name '*.mjs' \) -print0 > "$list" || {
  echo "outside-guard: could not list $dir — nothing read" >&2
  exit 2
}
n=$(tr -cd '\0' < "$list" | wc -c)
if [ "$n" = 0 ]; then
  echo "outside-guard: no page, stylesheet or script under $dir — nothing read" >&2
  exit 2
fi

refused=0
# shellcheck disable=SC2016  # the $0 is awk's, not the shell's
hits=$(xargs -0 awk -v hosts=@cdnHosts@ '
  BEGIN { while ((getline h < hosts) > 0) if (h != "") H[h] = 1; if (length(H) == 0) exit 3 }
  { for (h in H) if (index($0, h)) print FILENAME ":" h }' < "$list") || {
  echo "outside-guard: reading the site's files failed (exit $?) — nothing read" >&2
  exit 2
}
if [ -n "$hits" ]; then
  echo "outside-guard: the site names a CDN host a reader's browser would ask (file:host):" >&2
  printf '%s\n' "$hits" | sed "s#^$dir/##" | sort -u | sed -n 1,12p >&2
  refused=1
fi

# shellcheck disable=SC2016  # the $0 is awk's, not the shell's
refs=$(xargs -0 awk -v re="$prefix/static/lib/[^\"'\`) ]+" '
  { s = $0; while (match(s, re)) { print substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH) } }' < "$list") || {
  echo "outside-guard: reading library addresses failed (exit $?) — nothing read" >&2
  exit 2
}
missing=()
nrefs=0
while IFS= read -r ref; do
  [ -n "$ref" ] || continue
  nrefs=$((nrefs + 1))
  [ -f "$dir/${ref#"$prefix"/}" ] || missing+=("$ref")
done < <(printf '%s\n' "$refs" | sort -u)
if [ "${#missing[@]}" -gt 0 ]; then
  echo "outside-guard: the site names ${#missing[@]} library address(es) it does not carry — the image's libraries are not the ones the plugins ask for (app/quartz/site-libs.nix):" >&2
  printf '  %s\n' "${missing[@]}" | sed -n 1,12p >&2
  refused=1
fi

[ "$refused" = 0 ] || exit 1
echo "outside-guard: no CDN host named in $n file(s) under $dir, and all $nrefs library address(es) are the site's own"
