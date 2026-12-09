#!/usr/bin/env bash
# ============================================================================
# tests/make_synthetic_game.sh — Generate a tiny fake "game" for CI testing.
#
# Produces tests/synthetic_game.7z with the structure build_installer.sh
# expects (a root dir containing Textures/ and Sounds/), covering:
#   - small and >IMG_SCALE textures (downscale path)
#   - a BMP with trailing junk after bfSize (truncation path, like the
#     original 2005 nicej2k-produced files)
#   - WAVs at multiple sample rates / channel counts, including digital silence
#   - VC_redist installers at multiple depths and with different casing
#   - non-media files (sha1-compare path)
# Requires: ./7zz and ./ffmpeg (run ./fetch_tools.sh first).
# ============================================================================
set -euo pipefail
cd "$(dirname "$0")/.."

G=build/synthetic/Ballance
rm -rf build/synthetic tests/synthetic_game.7z
mkdir -p "$G/Textures/Sky" "$G/Sounds" "$G/Bin" "$G/3D Entities"

# --- textures ---
./ffmpeg -y -loglevel error -f lavfi -i "testsrc=size=128x128:duration=1" -frames:v 1 "$G/Textures/brick.bmp"
./ffmpeg -y -loglevel error -f lavfi -i "testsrc=size=256x256:duration=1" -frames:v 1 "$G/Textures/wood.bmp"
./ffmpeg -y -loglevel error -f lavfi -i "testsrc=size=2048x2048:duration=1" -frames:v 1 "$G/Textures/Sky/sky_a_back.bmp"
./ffmpeg -y -loglevel error -f lavfi -i "testsrc2=size=3400x3400:duration=1" -frames:v 1 "$G/Textures/Sky/sky_j_right.bmp"
# junk tail: valid 512x512 BMP + 262634 bytes of garbage (mimics nicej2k artifacts)
./ffmpeg -y -loglevel error -f lavfi -i "testsrc=size=512x512:duration=1" -frames:v 1 "$G/Textures/Sky/sky_b_front.bmp"
head -c 262634 /dev/zero >> "$G/Textures/Sky/sky_b_front.bmp"
# a TGA to keep as-is
./ffmpeg -y -loglevel error -f lavfi -i "testsrc=size=64x64:duration=1" -frames:v 1 "$G/Textures/font_1.tga"

# --- audio ---
./ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=440:sample_rate=22050:duration=0.5" -ac 1 "$G/Sounds/click.wav"
./ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=880:sample_rate=44100:duration=0.5" -ac 2 "$G/Sounds/music_theme_1_1.wav"
./ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=220:sample_rate=48000:duration=0.5" -ac 2 "$G/Sounds/atari.wav"
./ffmpeg -y -loglevel error -f lavfi -i "anullsrc=r=44100:cl=mono:d=0.25" -ac 1 "$G/Sounds/silence.wav"

# --- non-media files ---
echo "dummy virtools file" > "$G/3D Entities/Level_01.NMO"
head -c 1024 /dev/zero > "$G/Bin/CK2.dll"
echo "fake player" > "$G/Bin/Player.exe"
echo "fake codec" > "$G/Bin/wmaudsdk.dll"
echo "obsolete runtime" > "$G/VC_redist.x64.exe"
mkdir -p "$G/Redist"
echo "obsolete runtime" > "$G/Redist/vc_redist.x86.exe"
echo "keep this file" > "$G/Redist/VC_redist_notes.txt"

./7zz a -t7z -mx=5 tests/synthetic_game.7z "./build/synthetic/Ballance" > /dev/null
echo "Created tests/synthetic_game.7z ($(stat -c %s tests/synthetic_game.7z) bytes)"
