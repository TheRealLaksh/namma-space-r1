#!/usr/bin/env bash
# Puts the landing page and the app together in one folder, ready to test locally (and later to publish), in one of two
# address layouts. Nothing is uploaded.
#   about: the app stays at / exactly as today (links.txt, abstract, AR README unchanged); landing at /about/
#   root:  landing at /, app moved to /app/; _redirects sends /ar.html, /present/ and /assets/ to /app/, and the landing
#          forwards /?autostart=1, /?tour=1, /?to=... to /app/
# Usage: bash scripts/stage_landing.sh <about|root> <app site folder, e.g. demo/site or data/venue3/site5w> <out folder>
set -euo pipefail
layout=${1:?about or root}; app=${2:?app site folder}; out=${3:?out folder}
here=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$out"; mkdir -p "$out"

copy_landing() { # $1 = target folder, $2 = app href, $3 = AR href, $4 = deck href
  mkdir -p "$1"
  cp "$here/demo/landing/index.html" "$here/demo/landing/landing.css" "$here/demo/landing/landing.js" "$here/demo/landing/facts.js" "$here/demo/landing/icon.svg" "$1/"
  cp -r "$here/demo/landing/media" "$1/"
  sed -i -e "s|name=\"parallax-app\" content=\"[^\"]*\"|name=\"parallax-app\" content=\"$2\"|" \
         -e "s|name=\"parallax-ar\" content=\"[^\"]*\"|name=\"parallax-ar\" content=\"$3\"|" \
         -e "s|name=\"parallax-deck\" content=\"[^\"]*\"|name=\"parallax-deck\" content=\"$4\"|" "$1/index.html"
}

case "$layout" in
  about)
    cp -r "$app"/. "$out/"
    copy_landing "$out/about" "../" "../ar.html" "../present/"
    ;;
  root)
    mkdir -p "$out/app"; cp -r "$app"/. "$out/app/"
    # the pitch deck lives at the app's present/; publish folders made from viewer/ do not carry it
    if [ ! -f "$out/app/present/index.html" ]; then
      cp -r "$here/demo/present" "$out/app/present"; echo "added the deck from demo/present (the app folder had none)"
    fi
    copy_landing "$out" "app/" "app/ar.html" "app/present/"
    # Cloudflare Pages reads _headers and _redirects only at the site root
    if [ -f "$out/app/_headers" ]; then
      sed -E 's|^/|/app/|' "$out/app/_headers" > "$out/_headers"; rm "$out/app/_headers"
    fi
    printf '/media/*\n  Cache-Control: public, max-age=300\n' >> "$out/_headers"
    rm -f "$out/app/_redirects"
    # Pages already serves /ar.html as /ar, so both old spellings move
    cat > "$out/_redirects" <<'EOF'
/ar.html        /app/ar.html          301
/ar             /app/ar.html          301
/present        /app/present/         301
/present/*      /app/present/:splat   301
/assets/*       /app/assets/:splat    301
EOF
    ;;
  *) echo "layout must be about or root" >&2; exit 2 ;;
esac
big=$(find "$out" -type f -size +25M)
[ -n "$big" ] && echo "over Cloudflare's 25 MiB file limit: $big" >&2
du -sh "$out" | sed "s|^|staged ($layout): |"
