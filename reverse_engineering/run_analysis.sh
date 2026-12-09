#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD

INSTALLER="${1:-original_installer/Ballance_1.13_en.exe}"
WORK=reverse_engineering/work
JOBS="${JOBS:-4}"

for tool in python3 ./7zz ./ffmpeg; do
  [ -x "$tool" ] || command -v "$tool" > /dev/null || {
    echo "Missing tool: $tool (run ./fetch_tools.sh first)" >&2
    exit 1
  }
done
[ -f "$INSTALLER" ] || { echo "Input not found: $INSTALLER" >&2; exit 1; }
mkdir -p "$WORK"
rm -rf "$WORK/wise" "$WORK/payload" "$WORK/replay-libvorbis" "$WORK/replay-original"

python3 reverse_engineering/inspect_wise.py "$INSTALLER" --output "$WORK/wise"
python3 reverse_engineering/inspect_pe.py "$INSTALLER" --report "$WORK/outer-pe.json" > /dev/null
OVERLAY=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pe"]["overlay_offset"])' "$WORK/wise/report.json")
python3 reverse_engineering/scan_zlib.py "$INSTALLER" --start "$OVERLAY" --report "$WORK/zlib-overlay-scan.json"
python3 reverse_engineering/parse_wise_script.py "$WORK/wise/entry_01.bin" "$WORK/wise/report.json" \
  --report "$WORK/wise-script-records.json"

cp "$WORK/wise/entry_13.bin" "$WORK/MAIN.exe"
python3 reverse_engineering/inspect_pe.py "$WORK/MAIN.exe" --report "$WORK/main-pe.json" > /dev/null
./7zz t "$WORK/MAIN.exe" > "$WORK/main-test.log"
./7zz l -slt "$WORK/MAIN.exe" > "$WORK/main-7z-list.txt"
./7zz x -y -o"$WORK/payload" "$WORK/MAIN.exe" > "$WORK/main-extract.log"
python3 reverse_engineering/analyze_payload.py "$WORK/payload" --report "$WORK/payload-report.json"

python3 reverse_engineering/replay_media.py "$WORK/payload" "$WORK/payload-report.json" \
  "$WORK/replay-libvorbis" --ffmpeg ./ffmpeg --audio-decoder libvorbis --jobs "$JOBS" \
  --report "$WORK/replay-libvorbis.json"

if [ -n "${WINE:-}" ]; then
  python3 reverse_engineering/replay_original_windows.py "$WORK/payload" "$WORK/payload-report.json" \
    "$WORK/replay-original" --wine "$WINE" --wine-prefix "$WORK/wine-prefix" \
    --jobs "$JOBS" --report "$WORK/replay-original.json"
  python3 reverse_engineering/compare_decodes.py "$WORK/replay-original" "$WORK/replay-libvorbis" \
    "$WORK/payload-report.json" --report "$WORK/compare-original-libvorbis.json"
  rm -rf "$WORK/installed-payload"
  python3 reverse_engineering/reconstruct_installed_payload.py "$WORK/replay-original" \
    "$WORK/installed-payload" --report "$WORK/installed-payload.json"
  if [ "${COMPRESS:-0}" = "1" ]; then
    rm -f "$WORK/original-installed-default.7z"
    (
      cd "$WORK/installed-payload"
      "$ROOT/7zz" a -t7z -mx=9 -md=16m -mfb=273 -ms=on -mmt=1 \
        "$ROOT/$WORK/original-installed-default.7z" ./* \
        > "$ROOT/$WORK/original-installed-default.log"
    )
    stat --printf='Recompressed installed payload: %s bytes\n' "$WORK/original-installed-default.7z"
  fi
fi

echo "Analysis reports written to $WORK"
