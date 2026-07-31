#!/usr/bin/env bash
# ============================================================================
# fetch_tools.sh — Download the offline build toolchain from official sources.
#
# Produces (paths expected by build_installer.sh):
#   ./7zz                                    7-Zip 26.02 static        (7-zip.org, LGPL)
#   ./ffmpeg                                 ffmpeg static + libvorbis (johnvansickle.com, GPL)
#   libwebp-1.4.0-linux-x86-64/              WebP tools Linux          (googleapis, BSD)
#   tools/win/dwebp.exe                      WebP decoder Windows      (googleapis, BSD)
#   tools/win/oggdec.exe                     OggDec 1.10.1 win32       (rarewares.org, GPL)
#   tools/sfx/7zSD.sfx                       7z SFX stub, manifest-patched (7-zip.org, LGPL)
#   tools/sfx/7zSD.sfx.orig                  pristine backup of the stub
#
# Existing files are kept; set FORCE=1 to re-download everything.
# Requires: curl, tar, unzip, python3.
# ============================================================================
set -euo pipefail
cd "$(dirname "$0")"

ZVER=2602          # 7-Zip / LZMA SDK version
WVER=1.4.0         # libwebp version

need() { [ ! -e "$1" ] || [ "${FORCE:-0}" = "1" ]; }
dl()   { echo ">> $2"; curl -fSL --retry 3 --connect-timeout 30 -o "$1" "$2"; }

# ---- 7zz (needed first, also used to unpack the LZMA SDK) -----------------
if need ./7zz; then
  dl /tmp/7z-linux.tar.xz "https://www.7-zip.org/a/7z${ZVER}-linux-x64.tar.xz"
  tar -xf /tmp/7z-linux.tar.xz 7zz && chmod +x 7zz && rm /tmp/7z-linux.tar.xz
fi

# ---- 7zSD.sfx from the LZMA SDK + manifest patch ---------------------------
if need tools/sfx/7zSD.sfx; then
  mkdir -p tools/sfx
  dl /tmp/lzmasdk.7z "https://www.7-zip.org/a/lzma${ZVER}.7z"
  ./7zz e -y /tmp/lzmasdk.7z bin/7zSD.sfx -otools/sfx > /dev/null
  rm /tmp/lzmasdk.7z
  python3 patch_sfx_manifest.py tools/sfx/7zSD.sfx   # inject supportedOS manifest (PCA fix)
fi

# ---- libwebp (Linux tools + Windows dwebp.exe) ------------------------------
if need "libwebp-${WVER}-linux-x86-64/bin/cwebp"; then
  dl /tmp/libwebp-linux.tar.gz "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-${WVER}-linux-x86-64.tar.gz"
  tar -xf /tmp/libwebp-linux.tar.gz && rm /tmp/libwebp-linux.tar.gz
  chmod +x "libwebp-${WVER}-linux-x86-64/bin/"*   # do not rely on tar-preserved modes
fi
if need tools/win/dwebp.exe; then
  mkdir -p tools/win
  dl /tmp/libwebp-win.zip "https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-${WVER}-windows-x64.zip"
  unzip -o -j /tmp/libwebp-win.zip '*/bin/dwebp.exe' -d tools/win > /dev/null
  rm /tmp/libwebp-win.zip
fi

# ---- oggdec.exe --------------------------------------------------------------
if need tools/win/oggdec.exe; then
  mkdir -p tools/win
  dl /tmp/oggdec.zip "https://www.rarewares.org/files/ogg/oggdecV1.10.1.zip"
  unzip -o -j /tmp/oggdec.zip oggdec.exe -d tools/win > /dev/null
  rm /tmp/oggdec.zip
fi

# ---- ffmpeg ------------------------------------------------------------------
if need ./ffmpeg; then
  dl /tmp/ffmpeg.tar.xz "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
  tar -xf /tmp/ffmpeg.tar.xz
  mv ffmpeg-*-amd64-static/ffmpeg ./ffmpeg && chmod +x ./ffmpeg
  rm -rf ffmpeg-*-amd64-static /tmp/ffmpeg.tar.xz
fi

# ---- sanity check -------------------------------------------------------------
ok=1
for t in ./7zz ./ffmpeg "libwebp-${WVER}-linux-x86-64/bin/cwebp" "libwebp-${WVER}-linux-x86-64/bin/dwebp" \
         tools/win/dwebp.exe tools/win/oggdec.exe tools/sfx/7zSD.sfx; do
  if [ -e "$t" ]; then echo "OK   $t"; else echo "FAIL $t"; ok=0; fi
done
[ "$ok" = 1 ] && echo "Toolchain ready. You can now run ./build_installer.sh (offline)."
