#!/usr/bin/env bash
# Populate backend/bhashini_translate/assets/{fonts,tessdata} — the vendored,
# repo-tracked assets that let the app run with ZERO run-time network access
# for fonts or OCR language data (Phase 0 of the production hardening plan).
#
# Run this once from a machine that CAN reach GitHub (e.g. a build/CI host or
# your own laptop) — NOT on a locked-down production server. Commit the
# resulting files; the app reads them from disk at run time, never over the
# network.
#
# Usage:
#   bash backend/scripts/vendor_assets.sh
#
# To add a new script's font or a new OCR language pack later, add one line
# to the FONTS or TESSDATA arrays below and re-run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FONTS_DIR="$ROOT/backend/bhashini_translate/assets/fonts"
TESSDATA_DIR="$ROOT/backend/bhashini_translate/assets/tessdata"
mkdir -p "$FONTS_DIR" "$TESSDATA_DIR"

NOTO_BASE="https://raw.githubusercontent.com/googlefonts/noto-fonts/main/hinted/ttf"
GFONTS_BASE="https://raw.githubusercontent.com/google/fonts/main"
TESSDATA_BASE="https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main"

# name=url pairs. One Regular face per scheduled script, plus the extra Tamil
# weights pdf_font_for_style() can ask for and Mukta Malar (Tamil default).
FONTS=(
  "NotoSans-Regular.ttf=$NOTO_BASE/NotoSans/NotoSans-Regular.ttf"
  "NotoSerif-Regular.ttf=$NOTO_BASE/NotoSerif/NotoSerif-Regular.ttf"
  "NotoSansDevanagari-Regular.ttf=$NOTO_BASE/NotoSansDevanagari/NotoSansDevanagari-Regular.ttf"
  "NotoSerifDevanagari-Regular.ttf=$NOTO_BASE/NotoSerifDevanagari/NotoSerifDevanagari-Regular.ttf"
  "NotoSansBengali-Regular.ttf=$NOTO_BASE/NotoSansBengali/NotoSansBengali-Regular.ttf"
  "NotoSansGujarati-Regular.ttf=$NOTO_BASE/NotoSansGujarati/NotoSansGujarati-Regular.ttf"
  "NotoSansGurmukhi-Regular.ttf=$NOTO_BASE/NotoSansGurmukhi/NotoSansGurmukhi-Regular.ttf"
  "NotoSansKannada-Regular.ttf=$NOTO_BASE/NotoSansKannada/NotoSansKannada-Regular.ttf"
  "NotoSansMalayalam-Regular.ttf=$NOTO_BASE/NotoSansMalayalam/NotoSansMalayalam-Regular.ttf"
  "NotoSansOriya-Regular.ttf=$NOTO_BASE/NotoSansOriya/NotoSansOriya-Regular.ttf"
  "NotoSansTelugu-Regular.ttf=$NOTO_BASE/NotoSansTelugu/NotoSansTelugu-Regular.ttf"
  "NotoSansArabic-Regular.ttf=$NOTO_BASE/NotoSansArabic/NotoSansArabic-Regular.ttf"
  "NotoSansMeeteiMayek-Regular.ttf=$NOTO_BASE/NotoSansMeeteiMayek/NotoSansMeeteiMayek-Regular.ttf"
  "NotoSansOlChiki-Regular.ttf=$NOTO_BASE/NotoSansOlChiki/NotoSansOlChiki-Regular.ttf"
  "NotoSansTamil-Regular.ttf=$NOTO_BASE/NotoSansTamil/NotoSansTamil-Regular.ttf"
  "NotoSansTamil-Medium.ttf=$NOTO_BASE/NotoSansTamil/NotoSansTamil-Medium.ttf"
  "NotoSansTamil-SemiBold.ttf=$NOTO_BASE/NotoSansTamil/NotoSansTamil-SemiBold.ttf"
  "NotoSansTamil-Bold.ttf=$NOTO_BASE/NotoSansTamil/NotoSansTamil-Bold.ttf"
  "NotoSerifTamil-Regular.ttf=$NOTO_BASE/NotoSerifTamil/NotoSerifTamil-Regular.ttf"
  "NotoSerifTamil-Medium.ttf=$NOTO_BASE/NotoSerifTamil/NotoSerifTamil-Medium.ttf"
  "NotoSerifTamil-SemiBold.ttf=$NOTO_BASE/NotoSerifTamil/NotoSerifTamil-SemiBold.ttf"
  "NotoNaskhArabic-Regular.ttf=$NOTO_BASE/NotoNaskhArabic/NotoNaskhArabic-Regular.ttf"
  "MuktaMalar-Regular.ttf=$GFONTS_BASE/ofl/muktamalar/MuktaMalar-Regular.ttf"
  "MuktaMalar-SemiBold.ttf=$GFONTS_BASE/ofl/muktamalar/MuktaMalar-SemiBold.ttf"
  "MuktaMalar-Bold.ttf=$GFONTS_BASE/ofl/muktamalar/MuktaMalar-Bold.ttf"
)

# OCR language packs (tessdata_fast — small, good enough for the review/flag
# workflow; swap to tessdata_best if accuracy matters more than size).
TESSDATA=(
  "eng.traineddata=$TESSDATA_BASE/eng.traineddata"
  "tam.traineddata=$TESSDATA_BASE/tam.traineddata"
  "hin.traineddata=$TESSDATA_BASE/hin.traineddata"
)

fetch() {
  local dest="$1" url="$2"
  if curl -sS -f -L --max-time 30 -o "$dest" "$url"; then
    local sz
    sz=$(stat -c%s "$dest" 2>/dev/null || stat -f%z "$dest")
    if [ "$sz" -lt 1000 ]; then
      echo "  ! $dest looks too small ($sz bytes) — leaving in place, check manually"
      return 1
    fi
    echo "  ok $dest ($sz bytes)"
  else
    echo "  FAILED $dest <- $url"
    return 1
  fi
}

echo "Fonts -> $FONTS_DIR"
fail=0
for entry in "${FONTS[@]}"; do
  name="${entry%%=*}"
  url="${entry#*=}"
  fetch "$FONTS_DIR/$name" "$url" || fail=1
done

echo "Tessdata -> $TESSDATA_DIR"
for entry in "${TESSDATA[@]}"; do
  name="${entry%%=*}"
  url="${entry#*=}"
  fetch "$TESSDATA_DIR/$name" "$url" || fail=1
done

if [ "$fail" -ne 0 ]; then
  echo
  echo "One or more assets failed to download — see FAILED lines above."
  exit 1
fi

echo
echo "Done. Review with 'git status', then commit the new/changed files under"
echo "backend/bhashini_translate/assets/."
