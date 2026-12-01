#!/bin/sh
# Die PNG-Symbole fuer das installierte Finance OS (Telefon, Startbildschirm) aus den SVGs.
# qlmanage zeichnet, sips verkleinert -- nur macOS, keine Abhaengigkeit.
#   symbol.svg          -> symbol-192.png, symbol-512.png          (Browser, Android "any")
#   symbol-maskable.svg -> symbol-maskable-512.png, symbol-180.png (Android "maskable", iPhone)
# Nach einer Aenderung an einem SVG neu laufen lassen und die PNGs mit einchecken.
set -eu
cd "$(dirname "$0")/../finctl/web/statisch"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for svg in symbol symbol-maskable; do
  qlmanage -t -s 1024 -o "$tmp" "$svg.svg" >/dev/null 2>&1
done
sips -z 192 192 "$tmp/symbol.svg.png" --out symbol-192.png >/dev/null
sips -z 512 512 "$tmp/symbol.svg.png" --out symbol-512.png >/dev/null
sips -z 512 512 "$tmp/symbol-maskable.svg.png" --out symbol-maskable-512.png >/dev/null
sips -z 180 180 "$tmp/symbol-maskable.svg.png" --out symbol-180.png >/dev/null
echo "Symbole erzeugt: $(pwd)"
