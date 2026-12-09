#!/usr/bin/env bash
# ============================================================================
# build_installer.sh — Build a single-file Ballance installer exe from a 7z
#
# Usage:
#   ./build_installer.sh [input.7z] [output.exe]
#   Defaults: input Ballance.7z, output BallanceSetup.exe
#
# Prerequisites: run ./fetch_tools.sh once to download the offline toolchain:
#   ./7zz                                    7-Zip prebuilt (unpack/pack)
#   ./ffmpeg                                 prebuilt (audio encode / verify decode)
#   libwebp-1.6.0-linux-x86-64/bin/cwebp     WebP encoder (Linux)
#   libwebp-1.6.0-linux-x86-64/bin/dwebp     WebP decoder (Linux, verify only)
#   tools/win/dwebp.exe                      WebP decoder (Windows, shipped)
#   tools/win/oggdec.exe                     OGG decoder (Windows, shipped)
#   tools/sfx/7zSD.sfx                       7z self-extracting stub (dialog,
#                                          manifest-patched by fetch_tools.sh)
# After that the build runs fully offline.
#
# How it works (same trick as the original 15MB installer):
#   BMP  --cwebp--> WebP (downscaled + lossy) ; WAV --vorbis--> OGG
#   At install time install.bat calls dwebp.exe/oggdec.exe to decode them back.
# ============================================================================
set -euo pipefail

export LC_ALL=C
export TZ=UTC
export SOURCE_DATE_EPOCH=946684800
umask 022

SRC7Z="${1:-Ballance.7z}"
OUT="${2:-BallanceSetup.exe}"

# ---- Tunables -------------------------------------------------------------
IMG_SCALE=1024     # px: images larger than this are downscaled (aspect kept)
IMG_Q=85           # WebP quality 0-100 (real game: 137 WebPs, 675,904 bytes total)
IMG_METHOD=6       # cwebp compression effort 0-6 (6 = best ratio)
QAUDIO=4           # Vorbis quality -1..10 (4 ≈ 128kbps @44.1kHz)
# ----------------------------------------------------------------------------

CW=libwebp-1.6.0-linux-x86-64/bin/cwebp
DW=libwebp-1.6.0-linux-x86-64/bin/dwebp
JOBS="${JOBS:-$(nproc)}"

stage() { echo; echo "════════ $* ════════"; }

# ---------- S0 Preflight ----------
stage "S0 Preflight"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a positive integer"; exit 1; }
MISSING=0
for t in ./7zz ./ffmpeg "$CW" "$DW" tools/win/dwebp.exe tools/win/oggdec.exe tools/sfx/7zSD.sfx; do
  [ -e "$t" ] || { echo "Missing tool: $t"; MISSING=1; }
done
[ "$MISSING" -eq 0 ] || { echo "Run ./fetch_tools.sh first to download the toolchain."; exit 1; }
if ! sha256sum -c toolchain.sha256 > /dev/null; then
  echo "Toolchain checksum mismatch. Run FORCE=1 ./fetch_tools.sh to restore the pinned tools."
  exit 1
fi
[ -f "$SRC7Z" ] || { echo "Input not found: $SRC7Z"; exit 1; }
echo "Tools OK. Input: $SRC7Z ($(stat -c %s "$SRC7Z") bytes)"

rm -rf build
mkdir -p build/src build/payload build/verify

# ---------- S1 Extract source game ----------
stage "S1 Extract source game"
./7zz x -y -obuild/src "$SRC7Z" > /dev/null
# Locate exactly one game root (a directory containing both Textures/ and Sounds/).
mapfile -t ROOT_CANDIDATES < <(find build/src -maxdepth 3 -type d -name Sounds -printf '%h\n' | sort)
ROOTS=()
for candidate in "${ROOT_CANDIDATES[@]}"; do
  [ ! -d "$candidate/Textures" ] || ROOTS+=("$candidate")
done
[ "${#ROOTS[@]}" -eq 1 ] || { echo "Expected one game root, found ${#ROOTS[@]}"; exit 1; }
ROOT=${ROOTS[0]}
echo "Game root: $ROOT"
cp -a "$ROOT"/. build/payload/

RESERVED_MEDIA=$(find build/payload -type f \( -iname '*.webp' -o -iname '*.ogg' \) -print -quit)
[ -z "$RESERVED_MEDIA" ] || {
  echo "Existing WebP/OGG files are not supported: $RESERVED_MEDIA"
  exit 1
}

# ---------- S2 Trim ----------
stage "S2 Remove VC_redist installers"
find build/payload -type f -iname 'vc_redist.*.exe' -print -delete

# ---------- S3 Images: BMP -> WebP (downscale + lossy) ----------
stage "S3 Image transcode (max ${IMG_SCALE}px, WebP q$IMG_Q m$IMG_METHOD)"
export CW DW IMG_Q IMG_METHOD IMG_SCALE
NBMP=$(find build/payload -iname '*.bmp' | wc -l)
find build/payload -iname '*.bmp' -print0 | xargs -0 -r -P "$JOBS" -n 1 bash -c '
  f="$1"; n="${f%.*}"
  # Some source BMPs carry trailing junk after the declared size (e.g. files
  # produced by old nicej2k converters); ffmpeg then tries to decode the junk
  # as extra frames and fails. Feed it a copy truncated to the declared bfSize.
  sz=$(od -An -t u4 -j 2 -N 4 "$f" | tr -d " ")
  src="$f"
  if [ -n "$sz" ] && [ "$sz" -ge 54 ] && [ "$sz" -lt "$(stat -c %s "$f")" ]; then
    head -c "$sz" "$f" > "$n.trunc.bmp" && src="$n.trunc.bmp"
  fi
  ./ffmpeg -y -loglevel error -cpuflags 0 -filter_threads 1 -i "$src" \
    -vf "scale=min($IMG_SCALE\,iw):min($IMG_SCALE\,ih):force_original_aspect_ratio=decrease:flags=bitexact" \
    -pix_fmt rgb24 "$n.ppm" &&
  "$CW" -q "$IMG_Q" -m "$IMG_METHOD" -quiet -noasm "$n.ppm" -o "$n.webp" &&
  rm -f "$n.ppm" "$n.trunc.bmp" "$f"
' _
NWEBP=$(find build/payload -iname '*.webp' | wc -l)
WSUM=$(find build/payload -iname '*.webp' -printf '%s\n' | awk '{s+=$1} END{print s+0}')
echo "Created $NWEBP .webp files, $WSUM bytes total"
[ "$NWEBP" -eq "$NBMP" ] || { echo "S3 FAILED: $NBMP BMPs in, only $NWEBP WebP out"; exit 1; }

# ---------- S4 Audio: WAV -> OGG Vorbis ----------
stage "S4 Audio transcode (Vorbis q$QAUDIO)"
NWAV=$(find build/payload -iname '*.wav' | wc -l)
find build/payload -iname '*.wav' -print0 | xargs -0 -r -P "$JOBS" -n 1 bash -c '
  f="$1"; n="${f%.*}"
  ./ffmpeg -y -loglevel error -cpuflags 0 -i "$f" -c:a libvorbis -q:a '"$QAUDIO"' \
    -fflags +bitexact -flags:a +bitexact "$n.ogg" && rm -f "$f"
' _
NOGG=$(find build/payload -iname '*.ogg' | wc -l)
OSUM=$(find build/payload -iname '*.ogg' -printf '%s\n' | awk '{s+=$1} END{print s+0}')
echo "Created $NOGG .ogg files, $OSUM bytes total"
[ "$NOGG" -eq "$NWAV" ] || { echo "S4 FAILED: $NWAV WAVs in, only $NOGG OGGs out"; exit 1; }

# ---------- S5 Install-time components ----------
stage "S5 Write install.bat and decoder tools"
mkdir -p build/payload/tools
cp tools/win/dwebp.exe tools/win/oggdec.exe build/payload/tools/

sed 's/$/\r/' > build/payload/install.bat <<'EOF'
@echo off
if "%~1"=="" exit /b 1
set "DST=%~1"
cd /d "%~dp0" || exit /b 1
if not exist "%DST%" mkdir "%DST%"
xcopy /e /i /y /q . "%DST%\" >nul || exit /b 1
cd /d "%DST%" || exit /b 1
for /r %%f in (*.webp) do tools\dwebp.exe "%%f" -bmp -o "%%~dpnf.bmp" >nul 2>&1 || exit /b 1
for /r %%f in (*.ogg) do tools\oggdec.exe "%%f" >nul 2>&1 || exit /b 1
set NB=0 & set NW=0
for /f %%c in ('dir /b /s *.bmp 2^>nul ^| find /c /v ""') do set NB=%%c
for /f %%c in ('dir /b /s *.wav 2^>nul ^| find /c /v ""') do set NW=%%c
if %NB% LSS __NBMP__ exit /b 1
if %NW% LSS __NWAV__ exit /b 1
del /s /q *.webp *.ogg >nul 2>&1
del /q tools\dwebp.exe tools\oggdec.exe >nul 2>&1
rd tools >nul 2>&1
del /q "%DST%\install.bat" "%DST%\run.vbs" >nul 2>&1
exit /b 0
EOF
sed -i "s/__NBMP__/$NBMP/g; s/__NWAV__/$NWAV/g" build/payload/install.bat

sed 's/$/\r/' > build/payload/run.vbs <<'EOF'
Option Explicit
Dim sh, fso, cwd, dst, rc, lnk, ans
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
cwd = fso.GetParentFolderName(WScript.ScriptFullName)
dst = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Ballance"
ans = MsgBox("Ballance will be installed to:" & vbCrLf & dst & vbCrLf & vbCrLf & "Existing files will be overwritten. Click OK to install, or Cancel to quit.", vbOKCancel + vbInformation, "Ballance Setup")
If ans = vbCancel Then WScript.Quit 0
rc = sh.Run("cmd /c cd /d """ & cwd & """ && install.bat """ & dst & """", 0, True)
If rc <> 0 Then
  MsgBox "Installation failed (error " & rc & "). Check antivirus and free disk space.", vbExclamation, "Ballance Setup"
  WScript.Quit 1
End If
If Not fso.FileExists(dst & "\Bin\Player.exe") Then
  MsgBox "Installation failed: game files not found in " & dst, vbExclamation, "Ballance Setup"
  WScript.Quit 1
End If
Set lnk = sh.CreateShortcut(sh.SpecialFolders("Desktop") & "\Ballance.lnk")
lnk.TargetPath = dst & "\Bin\Player.exe"
lnk.WorkingDirectory = dst & "\Bin"
lnk.IconLocation = dst & "\Bin\Player.exe,0"
lnk.Description = "Ballance"
lnk.Save
Dim ufs, installedSizeKB
Set ufs = fso.CreateTextFile(dst & "\uninstall.vbs", True)
ufs.WriteLine "Set sh = CreateObject(""WScript.Shell"")"
ufs.WriteLine "Set fso = CreateObject(""Scripting.FileSystemObject"")"
ufs.WriteLine "If MsgBox(""Uninstall Ballance?"", vbOKCancel + vbQuestion, ""Ballance Setup"") = vbCancel Then WScript.Quit 0"
ufs.WriteLine "On Error Resume Next"
ufs.WriteLine "sh.RegDelete ""HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\"""
ufs.WriteLine "fso.DeleteFile sh.SpecialFolders(""Desktop"") & ""\Ballance.lnk"", True"
ufs.WriteLine "fso.DeleteFolder """ & dst & """, True"
ufs.Close
installedSizeKB = Int((fso.GetFolder(dst).Size + 1023) / 1024)
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\DisplayName", "Ballance", "REG_SZ"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\DisplayIcon", dst & "\Bin\Player.exe,0", "REG_SZ"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\InstallLocation", dst, "REG_SZ"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\EstimatedSize", installedSizeKB, "REG_DWORD"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\UninstallString", "wscript.exe """ & dst & "\uninstall.vbs""", "REG_SZ"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\DisplayVersion", "1.0", "REG_SZ"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\NoModify", 1, "REG_DWORD"
sh.RegWrite "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Ballance\NoRepair", 1, "REG_DWORD"
WScript.Quit 0
EOF

# ---------- S6 Pack 7z ----------
stage "S6 Pack 7z (LZMA2:64M solid, reproducible)"
find build/payload -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
find build/payload -mindepth 1 -printf '%P\n' | sort > build/payload-files.txt
(
  cd build/payload
  ../../7zz a -t7z -mx=9 -md=64m -ms=on -mqs=on -mfb=273 -mmt=1 \
    ../payload.7z @../payload-files.txt > /dev/null
)
ls -la build/payload.7z | awk '{printf "payload.7z: %d bytes (%.1f MiB)\n", $5, $5/1048576}'

# ---------- S7 Assemble SFX ----------
stage "S7 Assemble $OUT"
sed 's/$/\r/' > build/config.txt <<'EOF'
;!@Install@!UTF-8!
Title="Ballance Setup"
Progress="yes"
ExecuteFile="wscript.exe"
ExecuteParameters="//nologo run.vbs"
;!@InstallEnd@!
EOF
cat tools/sfx/7zSD.sfx build/config.txt build/payload.7z > "$OUT"
chmod +x "$OUT"
ls -la "$OUT" | awk '{printf "%s: %d bytes (%.1f MiB)\n", $9, $5, $5/1048576}'

# ---------- S8 Self-check: replay install and compare ----------
stage "S8 Self-check"
./7zz x -y -obuild/verify "$OUT" > /dev/null
echo "Replaying image decode ..."
find build/verify -iname '*.webp' -print0 | xargs -0 -r -P "$JOBS" -n 1 bash -c '
  f="$1"; "$DW" "$f" -bmp -o "${f%.*}.bmp" > /dev/null 2>&1 && rm -f "$f"
' _
echo "Replaying audio decode ..."
find build/verify -iname '*.ogg' -print0 | xargs -0 -r -P "$JOBS" -n 1 bash -c '
  f="$1"; ./ffmpeg -y -loglevel error -i "$f" -f wav "${f%.*}.wav" && rm -f "$f"
' _

python3 verify_replay.py "$ROOT" build/verify "$IMG_SCALE"

stage "Build finished"
sha256sum "$OUT" | awk -v f="$(basename "$OUT")" '{print $1"  "f}' > SHA256.txt
echo "Product: $OUT ($(stat -c %s "$OUT") bytes)"
echo "Checksum written to SHA256.txt"
