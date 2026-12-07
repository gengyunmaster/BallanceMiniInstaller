#!/usr/bin/env bash
# ============================================================================
# fetch_tools.sh — Download the offline build toolchain from official sources.
#
# Produces (paths expected by build_installer.sh):
#   ./7zz                                    7-Zip 26.06 prebuilt     (github.com/ip7z/7zip, LGPL)
#   ./ffmpeg                                 FFmpeg 9.1 stable + libvorbis (FFmpeg-Builds, GPL)
#   libwebp-1.6.0-linux-x86-64/              WebP tools Linux          (googleapis, BSD)
#   tools/win/dwebp.exe                      WebP decoder Windows      (googleapis, BSD)
#   tools/win/oggdec.exe                     OggDec 1.10.1 win32       (rarewares.org, GPL)
#   tools/sfx/7zSD.sfx                       7z SFX stub, manifest-patched (github.com/ip7z/7zip, LGPL)
#   tools/sfx/7zSD.sfx.orig                  pristine backup of the stub
#
# Existing files are kept; set FORCE=1 to re-download everything.
# Requires: curl, tar, python3, sha256sum, mktemp.
# ============================================================================
set -euo pipefail
cd "$(dirname "$0")"

ZVER=2606          # 7-Zip / LZMA SDK version
ZREL=26.06         # 7-Zip release tag
WVER=1.6.0         # libwebp version
FVER=9.1           # FFmpeg stable branch
FREV=n9.1-12-g79619c55e3
FBUILD=autobuild-2026-12-06-12-40

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

need() { [ ! -e "$1" ] || [ "${FORCE:-0}" = "1" ]; }
dl()   { echo ">> $2"; curl -fSL --retry 3 --connect-timeout 30 -o "$1" "$2"; }

unzip_member() {
  python3 - "$1" "$2" "$3" <<'PY'
import fnmatch
import os
import shutil
import sys
import zipfile

archive, pattern, dest = sys.argv[1:]
with zipfile.ZipFile(archive) as zf:
    matches = [i for i in zf.infolist() if not i.is_dir() and fnmatch.fnmatch(i.filename, pattern)]
    if len(matches) != 1:
        raise SystemExit(f"Expected one {pattern!r} in {archive}, found {len(matches)}")
    info = matches[0]
    os.makedirs(dest, exist_ok=True)
    target = os.path.join(dest, os.path.basename(info.filename))
    with zf.open(info) as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst)
PY
}

# ---- 7zz (needed first, also used to unpack the LZMA SDK) -----------------
if need ./7zz; then
  dl "$WORK/7z-linux.tar.xz" "https://github.com/ip7z/7zip/releases/download/${ZREL}/7z${ZVER}-linux-x64.tar.xz"
  tar -xf "$WORK/7z-linux.tar.xz" -C "$WORK" 7zz
  mv "$WORK/7zz" ./7zz && chmod +x ./7zz
fi

# ---- 7zSD.sfx from the LZMA SDK + manifest patch ---------------------------
if need tools/sfx/7zSD.sfx; then
  mkdir -p tools/sfx
  dl "$WORK/lzmasdk.7z" "https://github.com/ip7z/7zip/releases/download/${ZREL}/lzma${ZVER}.7z"
  ./7zz e -y "$WORK/lzmasdk.7z" bin/7zSD.sfx -otools/sfx > /dev/null
  rm -f tools/sfx/7zSD.sfx.orig
  python3 patch_sfx_manifest.py tools/sfx/7zSD.sfx
fi

# ---- libwebp (Linux tools + Windows dwebp.exe) ------------------------------
if need "libwebp-${WVER}-linux-x86-64/bin/cwebp" || need "libwebp-${WVER}-linux-x86-64/bin/dwebp"; then
  dl "$WORK/libwebp-linux.tar.gz" "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-${WVER}-linux-x86-64.tar.gz"
  tar -xf "$WORK/libwebp-linux.tar.gz"
  chmod +x "libwebp-${WVER}-linux-x86-64/bin/"*
fi
if need tools/win/dwebp.exe; then
  dl "$WORK/libwebp-win.zip" "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-${WVER}-windows-x64.zip"
  unzip_member "$WORK/libwebp-win.zip" '*/bin/dwebp.exe' tools/win
fi

# ---- oggdec.exe --------------------------------------------------------------
if need tools/win/oggdec.exe; then
  dl "$WORK/oggdec.zip" "https://www.rarewares.org/files/ogg/oggdecV1.10.1.zip"
  unzip_member "$WORK/oggdec.zip" oggdec.exe tools/win
fi

# ---- ffmpeg ------------------------------------------------------------------
if need ./ffmpeg; then
  dl "$WORK/ffmpeg.tar.xz" "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/${FBUILD}/ffmpeg-${FREV}-linux64-gpl-${FVER}.tar.xz"
  tar -xf "$WORK/ffmpeg.tar.xz" -C "$WORK"
  mv "$WORK/ffmpeg-${FREV}-linux64-gpl-${FVER}/bin/ffmpeg" ./ffmpeg
  chmod +x ./ffmpeg
fi

# ---- sanity check -------------------------------------------------------------
ok=1
for t in ./7zz ./ffmpeg "libwebp-${WVER}-linux-x86-64/bin/cwebp" "libwebp-${WVER}-linux-x86-64/bin/dwebp" \
         tools/win/dwebp.exe tools/win/oggdec.exe tools/sfx/7zSD.sfx; do
  if [ -f "$t" ]; then echo "OK   $t"; else echo "FAIL $t"; ok=0; fi
done
[ "$ok" = 1 ] || exit 1
if ! sha256sum -c toolchain.sha256 > /dev/null; then
  echo "Toolchain checksum mismatch. Run FORCE=1 ./fetch_tools.sh to restore the pinned tools."
  exit 1
fi
echo "Toolchain checksums OK."
echo "Toolchain ready. You can now run ./build_installer.sh (offline)."
