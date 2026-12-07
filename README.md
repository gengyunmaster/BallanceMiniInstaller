# Ballance Mini-Installer Builder

Pack a Ballance game/modpack into a **single-file Windows installer**
(`BallanceSetup.exe`) — one command, fully offline on Linux after fetching the
build tools. The current real-game test build turns a **78.6 MB** source
archive (236.0 MB unpacked) into a **24.8 MB** installer.

The technique is reverse-engineered from the original 2005 Ballance installer
(15 MB → 130 MB game): **lossy pre-encoding + install-time transcode**, not a
better lossless compressor. This project re-implements that trick with 2026
codecs (WebP + Vorbis + LZMA2) and wraps it in a silent, polished installer.

> **Bring your own game.** This repository contains **no game files** (see
> [Legal note](#legal-note)). You supply a `.7z` of your legally obtained
> Ballance installation; the scripts turn it into an installer.

**Contents**: [The Original Trick](#the-original-trick-reverse-engineering-the-15-mb-installer) ·
[How It Works](#how-it-works) · [Quick Start](#quick-start) ·
[Reproducible Builds](#reproducible-builds) ·
[Installer UX](#the-installer-ux-what-players-see) · [Tunables](#tunables) ·
[Self-check](#self-check-s8) · [CI](#ci--releases) ·
[Troubleshooting](#troubleshooting--lessons-learned) ·
[Third-party Notices](#third-party-notices) · [Legal Note](#legal-note)

---

## The Original Trick (reverse-engineering the 15 MB installer)

This project started with a puzzle: the classic `Ballance_1.13_en.exe` is
**15.7 MB**, yet installs **130 MB** of game — while re-compressing the
installed files with 7-Zip (LZMA, max settings) bottoms out at **42 MB**.
How can a 2005-era installer be 3× smaller than LZMA?

### Layer 1: a Wise shell that barely compresses

The exe is a 14 KB PE stub with a 15.7 MB overlay (entropy ≈ 8 bits/byte).
Strings identify it as **Wise Installation Wizard** (2000s-era). A naive scan
for zlib streams finds 31,770 candidate headers — **all false positives**
(expected random hits in 15 MB of high-entropy data; lesson: always verify by
actually decompressing). The real format (per
[REWise](https://codeberg.org/CYBERDEV/REWise) and the
[Archive Team wiki](http://fileformats.archiveteam.org/wiki/Wise_installer_package))
is a Wise header followed by `[raw-DEFLATE entry][CRC32]` records until EOF.

Walking the overlay yields 16 entries, all CRC-valid:

| # | offset | compressed | inflated | content |
|---|---|---|---|---|
| 0 | 0x3aa9 | 20,428 | 40,362 | WiseColors.dib (140×144 wizard image) |
| 1 | 0x8a79 | 3,445 | 12,606 | WiseScript.bin (install script, dialog strings) |
| 2–7 | … | ~137 KB | ~504 KB | Wise engine DLLs, dialog templates, resources |
| 8–11 | … | ~2.4 KB | ~5 KB | small data blocks |
| 12 | 0x2c34c | 61,622 | 153,088 | UNWISE.EXE (uninstaller) |
| **13** | **0x3b406** | **15,430,382** | **15,431,518** | **MAIN.exe** — deflate ratio 1.00007 |
| 14–15 | … | ~63 KB | ~317 KB | uninstall script data |

Entry 13 is the smoking gun: deflate gained **nothing** on it (already
compressed). Its CRC32 `7d872a8c` matches the game's own `INSTALL.LOG` record
exactly — a bit-exact recovery. The Wise wrapper (built 2010) is just a
delivery vehicle; the payload is **MAIN.exe (built 2005-04-07, v4.16.0.0)**.

### Layer 2: MAIN.exe is a 7-Zip SFX

```
Type = 7z, Offset = 79360          ← 79 KB UPX-packed SFX stub
Method = LZMA:24 BCJ, Solid = +    ← 16 MB dictionary + x86 filter
358 files: 42,758,769 → 15,346,746 bytes
```

### Layer 3: the payload is *not* the installed bytes

| Archive contents | Installed result | Ratio |
|---|---|---|
| 62 × `.ogg` (3.35 MB) | 62 × `.wav` (34.3 MB) | 10.3× |
| 62 × `.jpc` JPEG2000 (3.0 MB) | 62 × `.bmp` (~63 MB) | ~21× |
| NMO/DLL/TGA/AVI/etc. (~36 MB) | same files, byte-identical | — |

The archive also carries `temp/oggdec.exe` ("OggDec 1.0"), `temp/nicej2k.exe`
(a JPEG2000 decoder) and two batch scripts (`1.bat`/`2.bat`) that decode
everything at install time and then delete the sources and themselves.

**Proof**: re-decoding the OGGs reproduces the installed WAVs sample-for-sample
(±1 LSB on 0.05% of samples — just decoder rounding); the installed sky BMPs
match the .jpc decodes with **zero** pixel differences.

### The answer

Lossless compressors are bounded by the entropy of the bytes you feed them.
The installed WAV/BMP bytes have ~42 MB of entropy, so no lossless codec can
reach 15 MB. The installer simply never stored those bytes: it stored
**perceptually-encoded** media (10–21× smaller) and regenerated the WAVs/BMPs
at install time. It won by changing the game, not by playing it better.

*(Fun footnotes: `2.bat` contains a typo — `del /Q texures\atair.jpc` — so
`Textures/atari.JPC` survives every install to this day; and nicej2k padded
each converted BMP with 262,634 bytes of uninitialized tail junk, ~16 MB of
dead weight in every installation.)*

---

## How It Works

Same architecture, modern codecs:

```
Build side (Linux, offline)                     Install side (Windows, offline)
─────────────────────────────                   ───────────────────────────────
Textures *.bmp                                  BallanceSetup.exe double-clicked
  └─ downscale to ≤1024px + WebP q85  ──┐         ├─ 7z SFX stub unpacks payload
Sounds *.wav                            │         ├─ "Ballance Setup" prompt shows
  └─ Vorbis q4  ────────────────────────┼─ 7z     │    the real install path
Everything else (NMO/DLL/EXE/AVI/...)   │  LZMA2  ├─ run.vbs (hidden) drives install.bat:
  └─ stored as-is  ─────────────────────┘  solid  │    tools\dwebp.exe  → BMPs
                + 7zSD.sfx stub ──→ BallanceSetup.exe   tools\oggdec.exe → WAVs
                                                └─ desktop shortcut + uninstall entry,
                                                   cleanup, silent exit
```

- **WebP replaces JPEG2000** (better ratio, `dwebp.exe -bmp` decodes straight
  to BMP at install time)
- **Vorbis stays** (Opus would force 48 kHz and change every file's sample
  rate; Vorbis preserves the originals — same choice the 2005 packer made)
- **LZMA2 64 MB dictionary + BCJ2 + solid** replaces LZMA 16 MB
- BMPs with **trailing junk** (old nicej2k artifacts found in vanilla files)
  are truncated to their declared `bfSize` before encoding — ffmpeg would
  otherwise try to decode the junk as extra frames and fail

Current real-game measurements using the default settings (1024 px, WebP
q85/m6, Vorbis q4):

| Item | File count | Size in bytes |
|---|---:|---:|
| Input `Ballance.7z` | — | 78,584,811 |
| Unpacked source game | 396 | 236,006,457 |
| Source BMPs → generated WebPs | 137 | 101,832,274 → 675,904 |
| Source WAVs → generated OGGs | 62 | 54,708,854 → 4,888,714 |
| Packed `payload.7z` | — | 24,673,048 |
| Final `BallanceSetup.exe` | — | 24,802,726 (23.7 MiB) |

## Quick Start

```bash
# 1. Download the toolchain once (official sources, about 80 MiB)
./fetch_tools.sh

# 2. Package YOUR game as a .7z (see "Game package requirements" below)

# 3. Build (fully offline from here on)
./build_installer.sh Ballance.7z BallanceSetup.exe
```

To refresh an existing toolchain after dependency updates, run
`FORCE=1 ./fetch_tools.sh`.

### Game package requirements

The `.7z` must contain exactly one game root (a directory with `Textures/`
and `Sounds/` — auto-detected) with everything the installed game should have.
Existing `.webp` and `.ogg` files are rejected because these extensions are
reserved for the install-time transcode. The build then:

- converts every `.bmp` → `.webp` (downscaling anything over `IMG_SCALE` px),
- converts every `.wav` → `.ogg` (Vorbis q4),
- deletes `VC_redist.*.exe` at any depth, case-insensitively,
- keeps everything else byte-identical,
- verifies the result by replaying the install and diffing against the source
  (see [Self-check](#self-check-s8)).

Example (using the vanilla game): pack your `Ballance/` folder as
`Ballance.7z`, then `./build_installer.sh` (defaults: input `Ballance.7z`,
output `BallanceSetup.exe`).

## Reproducible Builds

On supported **x86-64 Linux** systems, the same repository revision, pinned
toolchain and `Ballance.7z` produce a byte-identical `BallanceSetup.exe`.
Build time, timezone, locale, umask, filesystem traversal order and `JOBS`
parallelism do not affect the product.

The build enforces this by:

- verifying every build/packaging tool against `toolchain.sha256` (a mismatch
  stops the build; run `FORCE=1 ./fetch_tools.sh` to restore the pinned tools),
- using FFmpeg bit-exact encoding and CPU-independent WebP encoding,
- normalizing payload mtimes to 2000-01-01 UTC and sorting the archive file
  list with the C locale,
- using one 7-Zip compression thread (`JOBS` still controls parallel media
  transcoding and verification).

Changing the source scripts, quality settings or toolchain can intentionally
change the output. Other CPU architectures need their own pinned toolchain;
the downloaded binaries currently target x86-64 Linux.

To verify an existing build, rebuild the same input and compare the files:

```bash
cp BallanceSetup.exe BallanceSetup.first.exe
JOBS=1 ./build_installer.sh Ballance.7z BallanceSetup.exe
cmp BallanceSetup.first.exe BallanceSetup.exe
rm BallanceSetup.first.exe
sha256sum -c SHA256.txt
```

CI performs this double-build comparison on the synthetic game using different
build times, timezone inputs, umasks and parallelism settings.

## The Installer UX (what players see)

1. Double-click → 7z extraction progress, then one **"Ballance Setup"** prompt
   showing the real install path (`%LOCALAPPDATA%\Programs\Ballance`).
   OK to install, Cancel to quit silently.
2. Everything else is invisible (no console window): files are copied
   (auto-created, auto-overwrite), textures decoded to BMP, sounds to WAV,
   with per-step exit-code checks and decoded-file-count assertions.
3. Success: a `Ballance` desktop shortcut (→ `Bin\Player.exe`, Start-in `Bin`),
   an "Apps & Features" entry with a working uninstaller and installed-size
   estimate (HKCU, no admin), temp files/decoders/scripts removed, silent exit.
4. Failure only: a message box with the error code.

The SFX stub carries an injected application manifest (`supportedOS`
Win7–Win11) so the Windows Program Compatibility Assistant stays silent
(see `patch_sfx_manifest.py`).

## Tunables

At the top of `build_installer.sh`:

| Variable | Default | Meaning |
|---|---|---|
| `IMG_SCALE` | `1024` | px; larger images are downscaled (aspect kept) |
| `IMG_Q` | `85` | WebP quality 0–100; higher values improve quality and increase size |
| `IMG_METHOD` | `6` | cwebp compression effort (6 = best ratio) |
| `QAUDIO` | `4` | Vorbis quality −1–10; higher values improve quality and increase size |

## Self-check (S8)

Every build replays the install on Linux and diffs against the source tree:

- non-media files: SHA1 must match
- BMPs: dimensions/bit-depth must match the downscale rule
- WAVs: sample rate/channels/depth must match; length delta ≤ 16 KB (Vorbis
  tail-granule alignment is normal); energy ratio 0.25×–4× (guards against
  decode failures); raw SNR printed for reference
- any missing/extra file fails the build

## CI / Releases

- `.github/workflows/ci.yml` — on every push/PR: fetches the toolchain,
  generates a **synthetic game** (`tests/make_synthetic_game.sh`: big/small
  BMPs, a junk-tailed BMP, multi-rate and silent WAVs, VC_redist cleanup),
  builds the installer twice with full self-checks, and requires the two
  products to be byte-identical.
- `.github/workflows/release.yml` — manual `workflow_dispatch`: give it a URL
  to your game `.7z` (hosted by you — never in this repo) and a tag; it builds
  and publishes `BallanceSetup.exe` + `SHA256.txt` as a GitHub Release.
  Or build locally and `gh release create <tag> BallanceSetup.exe SHA256.txt`.

## Troubleshooting / lessons learned

Everything below was learned the hard way on real machines:

- **`RunProgram="cmd /c install.bat"` fails** ("The system cannot find the
  file specified") — the stock SFX runs `RunProgram` through `CreateProcess`,
  which mishandles parameterized batch lines. Use `ExecuteFile` +
  `ExecuteParameters` (goes through `ShellExecuteEx`).
- **"failed to initialize player" from a desktop shortcut** — Virtools loads
  components relative to the *working directory*. Explorer double-clicks set
  CWD to the exe's folder; shortcuts use their "Start in" field. It must be
  `...\Bin`, not the game root.
- **PCA popup on Windows 10/11** ("This program might not have installed
  correctly") — the stock `7zSD.sfx` has no application manifest.
  `patch_sfx_manifest.py` rebuilds the PE resource section and injects one
  (original 8 resources preserved byte-for-byte). Registering an uninstall
  entry additionally satisfies PCA's installer heuristic.
- **ffmpeg "Cannot write more than one file with the same name"** on some
  BMPs — vanilla Ballance BMPs (produced by nicej2k in 2005) carry ~262 KB of
  trailing junk past their declared size; ffmpeg tries to decode the junk as
  extra frames. The build truncates to `bfSize` first.
- **Antivirus** may eat `install.bat`/decoder exes during extraction — if
  install fails at the decode step, check the quarantine log.
- **No console window**: `wscript.exe` (GUI subsystem) + `sh.Run(..., 0, True)`
  runs the batch fully hidden; error reporting goes through exit codes and
  the vbs wrapper's message boxes.

## Third-party notices

This project distributes **scripts only**. At setup time, `fetch_tools.sh`
downloads these components from their official sources; their licenses apply:

| Component | Version | Source | License |
|---|---|---|---|
| 7-Zip (`7zz`, `7zSD.sfx`) | 26.06 | [7-Zip releases](https://github.com/ip7z/7zip/releases/tag/26.06) | LGPL |
| libwebp (`cwebp`/`dwebp`) | 1.6.0 | [WebM project](https://storage.googleapis.com/downloads.webmproject.org/releases/webp/) | BSD |
| FFmpeg | 9.1 stable branch | [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-06-12-40) | GPL |
| OggDec | 1.10.1 | [rarewares.org](https://www.rarewares.org/ogg-oggdec.php) | GPL |
| `7zSD.sfx` manifest patch | — | `patch_sfx_manifest.py` (this repo) | MIT (this project) |

Format references: [REWise](https://codeberg.org/CYBERDEV/REWise),
[Archive Team — Wise installer package](http://fileformats.archiveteam.org/wiki/Wise_installer_package).

## Legal note

Ballance is a commercial game (Cyparade / Atari, 2004). **This repository
contains no game files and never will.** You must supply your own legally
obtained copy. The authors take no position on how you may share installers
you build — that is your responsibility. Do not attach game-containing
installers to public releases of this repository.

## License

MIT (selected at repository creation). The scripts in this repo
(`build_installer.sh`, `fetch_tools.sh`, `verify_replay.py`,
`patch_sfx_manifest.py`, `tests/`) are MIT-licensed; third-party components
remain under their own licenses (see above).
