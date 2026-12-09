# Ballance Mini-Installer Builder

Build a Ballance game or modpack into a single-file Windows installer on
x86-64 Linux. The build uses local tools after a one-time download; the modern
modpack is the build target, while the original Ballance installer is used only
as a reverse-engineering reference.

For the verified input documented below, a **78,584,811-byte** source archive
containing **236,006,457 bytes** of files produced a **24,802,726-byte**
(`23.65 MiB`) `BallanceSetup.exe`. These are measurements for one named input,
not expected sizes for every modpack.

> **Bring your own game.** No game files or game-containing installers are
> tracked in Git. Supply a legally obtained game archive and keep generated
> game products out of public releases.

**Contents**: [Verified modern build](#verified-modern-build) ·
[Original installer analysis](#original-installer-analysis) ·
[Reproducing the analysis](#reproducing-the-original-analysis) ·
[Quick start](#quick-start) · [Reproducible builds](#reproducible-builds) ·
[Install-time behavior](#install-time-behavior) ·
[Configuration and verification](#configuration-and-verification) ·
[CI and releases](#ci-and-releases) ·
[Third-party notices](#third-party-notices) · [Legal note](#legal-note)

---

## Verified modern build

The measurements in this section were regenerated from the supplied
`Ballance.7z`, not retained from an earlier build.

| Input or output | Files | Verified size |
|---|---:|---:|
| Input `Ballance.7z` | 396 | 78,584,811 bytes (74.94 MiB) |
| Unpacked source tree | 396 | 236,006,457 bytes (225.07 MiB) |
| Source BMP files | 137 | 101,832,274 bytes |
| Generated WebP files | 137 | 675,904 bytes (660.06 KiB) |
| Source WAV files | 62 | 54,708,854 bytes |
| Generated Ogg Vorbis files | 62 | 4,888,714 bytes |
| Unpacked payload, including install tools | 400 | 85,831,772 bytes |
| Packed `payload.7z` | 400 | 24,673,048 bytes (23.53 MiB) |
| Final `BallanceSetup.exe` | — | 24,802,726 bytes (23.65 MiB) |

Input and output identities:

```text
Ballance.7z
  SHA-256 c743326835d683033564b4f952895b4251d57a3a9df278b46acdfe0f42be3ee2
payload.7z
  SHA-256 051e9e3bb6a819631229f82b609241f4058fcd894458939980928da80a0bdfa7
BallanceSetup.exe
  SHA-256 54cc5dfd2d693c85c0f9f23d518b749467b97c02a9a690a32ad44268fd623085
```

The final file consists of a 129,536-byte manifest-patched SFX stub, a
142-byte SFX configuration, and the 24,673,048-byte archive. The archive starts
at offset 129,678. Its measured methods are `LZMA2:26 LZMA:20 BCJ2`, with solid
mode and two blocks; `LZMA2:26` denotes a 64 MiB dictionary. BCJ2 is selected
by 7-Zip for the PE-containing block rather than by a separate option in the
build script.

Two complete builds were run with different build times, `JOBS` settings,
timezones, and umasks. Both installers and both payload archives were
byte-identical, and `SHA256.txt` verified successfully. The independent
`measure_modpack.py` reports were identical as well.

The same independent check found:

- 197 non-media files with matching SHA-256 hashes in the source, payload, and
  replayed trees;
- 137 BMP and 62 WAV outputs present after replay;
- 12 source BMPs with trailing data, each containing 1,049,120 trailing bytes,
  totaling 12,589,440 bytes;
- no `vc_redist.*.exe` files in this particular input.

The original installer and this modpack are different datasets. Their file
counts and media sizes must not be mixed.

## Original installer analysis

### Input identity

The analyzed file is `original_installer/Ballance_1.13_en.exe`:

```text
Size:    15,736,041 bytes (15.01 MiB)
SHA-256: 39d1ed44d41e52e9f33eeb2d7f23e8ac3c5e0977618a3137794fb1a4c479f4b4
```

The analysis code is in `reverse_engineering/`; generated files and JSON
reports are written to the Git-ignored `reverse_engineering/work/` directory.

### Layer 1: Wise wrapper and raw DEFLATE

The PE sections end at offset 14,848. The overlay occupies the remaining
15,721,193 bytes and has a measured Shannon entropy of 7.999987 bits per byte.
Strings in the PE identify the Wise Installation Wizard.

A deliberately broad overlay scan finds 31,770 two-byte sequences satisfying
`(CMF & 15) == 8` and the zlib header checksum rule. Also requiring
`CINFO <= 7` leaves 16,007 candidates. None yields a complete dictionary-free
zlib stream. These numbers describe the scanner's rules, not 31,770 genuine
zlib streams.

The actual Wise layout is a header followed by raw-DEFLATE records, each with a
little-endian CRC32 of its inflated data. `inspect_wise.py` finds and validates
all 16 records through EOF. It also detects one zero padding byte between the
DEFLATE stream and CRC of entry 13.

| Entry | Start offset | DEFLATE bytes | Inflated bytes | Identified content |
|---|---|---:|---:|---|
| 0 | 0x3aa9 | 20,428 | 40,362 | 140×144, 16-bpp DIB |
| 1 | 0x8a79 | 3,445 | 12,606 | Wise install script and strings |
| 2–7 | 0x97f2–0x23deb | 139,715 | 402,208 | Wise DLLs and resources |
| 8–11 | 0x2b9cd–0x2c12f | 2,415 | 4,983 | Small Wise data blocks |
| 12 | 0x2c34c | 61,622 | 153,088 | Wise uninstaller PE |
| **13** | **0x3b406** | **15,430,382** | **15,431,518** | **`MAIN.exe`** |
| 14–15 | 0xef26f9, 0xefa11f | 62,952 | 316,799 | Wise graphics/dialog data |

Entry 13's inflated/deflated ratio is 1.00007: the outer layer cannot
meaningfully compress it. Its CRC32 is `7d872a8c`, independently matching the
`%MAINDIR%\MAIN.exe` record extracted from WiseScript by
`parse_wise_script.py`.

PE timestamps and Wise file timestamps are different fields:

- Outer PE COFF timestamp: **2001-10-25 19:47:11 UTC**. This is the reusable
  stub's timestamp, not evidence of the Ballance package's assembly date.
- `MAIN.exe` fixed file version: **4.16.0.0**.
- `MAIN.exe` PE COFF timestamp: **2005-03-29 17:55:16 UTC**.
- `MAIN.exe` modification time in its Wise record: **2005-04-07 00:37:00**.
  DOS timestamps have no timezone field.

### Layer 2: MAIN.exe is a 7-Zip SFX

`inspect_pe.py` finds UPX section names and the 7z signature at offset 79,360.
A 7-Zip integrity test passes and reports:

```text
Type = 7z
Offset = 79,360
Method = LZMA:24 BCJ
Solid = +
Files = 358
Unpacked file bytes = 42,758,769
Packed data bytes = 15,346,746
7z physical bytes = 15,352,158 (including 5,412 header bytes)
```

`LZMA:24` denotes a 16 MiB dictionary. The complete `MAIN.exe`, including its
79,360-byte SFX stub, is 15,431,518 bytes.

### Layer 3: encoded sources are transcoded during installation

The 358-file archive contains these relevant media groups:

| Stored payload | Original decoder replay result | Expansion |
|---|---|---:|
| 62 Ogg Vorbis files, 3,348,827 bytes | 62 WAV files, 34,345,896 bytes | 10.25× |
| 62 raw JPEG2000 codestreams, 3,021,445 bytes | 62 BMP files, 64,306,478 bytes | 21.28× |
| 63 existing BMP files, 3,207,624 bytes | copied unchanged | — |

Other game assets, including NMO, DLL, TGA, AVI, and JPG files, are extracted
unchanged. The archive additionally contains `temp/oggdec.exe` (identifying
itself as OggDec 1.0), `temp/nicej2k.exe`, `1.bat`, and `2.bat`.

The first batch decodes and deletes the OGG files. The second decodes the JPC
files, deletes the sky and splash sources, and removes the decoder programs.
WiseScript contains separate delete operations for `MAIN.exe` and the batches.
The typo `del /Q texures\atair.jpc` leaves `Textures/atari.JPC` in the cleaned
payload.

The original decoder replay established the following details:

- Every generated WAV is 22,050 Hz, 16-bit PCM: 28 mono and 34 stereo.
- OggDec emits 17,171,584 16-bit sample values, while current FFmpeg with
  libvorbis emits 17,166,336. Among the common positions, 6,468 values
  (0.0377%) differ, each by exactly one least-significant bit.
- All 62 generated BMPs are 24-bit. Sixty-one are 512×512 and one is 472×219.
- Only 48,285,804 of the 64,306,478 BMP bytes are within the declared file
  sizes. Each 512×512 BMP has 262,634 trailing bytes; the splash BMP has none.
  The trailing total is 16,020,674 bytes.
- Original nicej2k leaves `biSizeImage` zero in all 62 BMP headers.
- All 16,094,152 decoded pixels match the current FFmpeg JPEG2000 output.
  This comparison excludes file headers and trailing bytes.

After applying the batch and WiseScript cleanup, the reconstructed game
payload contains 355 files and 134,789,555 bytes (128.55 MiB). This measurement
excludes `MAIN.exe`, `UNWISE.EXE`, `INSTALL.LOG`, registry entries, and
shortcuts. A retained run compressed this tree to 44,372,942 bytes
(42.32 MiB) using 7-Zip with `-mx=9 -md=16m -mfb=273 -ms=on -mmt=1`.

This direct-recompression measurement is not an entropy calculation or a
theoretical lower bound for lossless compression. The demonstrated saving is
architectural: the installer stores Vorbis and JPEG2000 sources instead of the
much larger PCM and BMP bytes, then recreates those formats during installation.

## Reproducing the original analysis

Install the pinned build/analysis tools, put the original installer at the path
shown above, and run:

```bash
./fetch_tools.sh
./reverse_engineering/run_analysis.sh
```

To execute the bundled Windows decoders instead of relying only on a Linux
replay, supply a Wine binary with 32-bit application support. The recorded
analysis used a Wine 11.23 WoW64 build. Wine is optional and is not downloaded
or pinned by `fetch_tools.sh`.

```bash
WINE=/path/to/wine ./reverse_engineering/run_analysis.sh
```

Add `COMPRESS=1` to repeat the cleaned-payload 7-Zip measurement. `JOBS`
controls media replay parallelism and defaults to 4 in this runner. Every Wine
invocation uses the isolated `reverse_engineering/work/wine-prefix/`; an
ambient `WINEPREFIX` is not reused.

The scripts and their evidence files are organized as follows:

| Script | Evidence produced in `reverse_engineering/work/` |
|---|---|
| `inspect_wise.py` | `wise/report.json`: PE overlay, entropy, record offsets, sizes, CRC32, SHA-256 |
| `inspect_pe.py` | `outer-pe.json`, `main-pe.json`: COFF times, versions, sections, 7z offsets |
| `extract_strings.py` | Manual use: offset-tagged ASCII/UTF-16LE strings on stdout; not run automatically |
| `scan_zlib.py` | `zlib-overlay-scan.json`: candidate rules, counts, decompression results |
| `parse_wise_script.py` | `wise-script-records.json`: resolved offsets, DOS times, paths, CRC32 |
| `analyze_payload.py` | `payload-report.json`: extension totals, batch commands, JPEG2000 dimensions |
| `replay_original_windows.py` | `replay-original.json`: original OggDec/nicej2k output sizes and formats |
| `replay_media.py` | `replay-libvorbis.json`: current FFmpeg output sizes and formats |
| `compare_decodes.py` | `compare-original-libvorbis.json`: WAV sample and BMP pixel differences |
| `reconstruct_installed_payload.py` | `installed-payload.json`: cleaned file count, size, retained JPC |
| `run_analysis.sh` | Runs the complete flow and optional direct recompression |

Extracted game files, decoded media, downloaded analysis tools, and reports are
local analysis products; the `work/` ignore rule prevents them from being
committed accidentally.

## Quick start

### 1. Fetch the pinned tools

```bash
./fetch_tools.sh
```

Every downloaded tool used by the build is checked against
`toolchain.sha256`. To replace an existing toolchain after an intentional
dependency update, use `FORCE=1 ./fetch_tools.sh`.

### 2. Supply a game archive

The `.7z` must have exactly one auto-detected game root containing `Textures/`
and `Sounds/`. Include everything that should be installed. Existing `.webp`
and `.ogg` inputs are rejected because those extensions are reserved for the
install-time transcode.

### 3. Build

```bash
./build_installer.sh Ballance.7z BallanceSetup.exe
```

After the tools have been fetched, this command performs no downloads. It
writes `BallanceSetup.exe` and `SHA256.txt` and runs the Linux replay check.

For each source tree, the build:

- converts every BMP to WebP, truncating data after the declared `bfSize` and
  applying the configured downscale rule;
- converts every WAV to Ogg Vorbis;
- deletes files matching `vc_redist.*.exe` at any depth, case-insensitively;
- keeps other files byte-identical, including files such as
  `VC_redist_notes.txt`;
- adds the Windows decoders, `install.bat`, and `run.vbs`;
- replays the media decode on Linux and checks the resulting tree.

## Reproducible builds

On supported x86-64 Linux systems, the same source revision, input archive,
and pinned toolchain produce the same installer bytes. The implementation:

- sets `LC_ALL=C`, `TZ=UTC`, `SOURCE_DATE_EPOCH=946684800`, and umask 022;
- uses FFmpeg bit-exact options and cwebp `-noasm`;
- normalizes payload timestamps to 2000-01-01 UTC;
- sorts the archive list in the C locale;
- uses one 7-Zip compression thread while allowing `JOBS` to parallelize media
  encoding and replay.

To repeat the real-input comparison:

```bash
./build_installer.sh Ballance.7z BallanceSetup.exe
cp BallanceSetup.exe BallanceSetup.first.exe
sleep 1
umask 077
JOBS=1 TZ=Pacific/Honolulu ./build_installer.sh Ballance.7z BallanceSetup.exe
cmp BallanceSetup.first.exe BallanceSetup.exe
sha256sum -c SHA256.txt
rm BallanceSetup.first.exe
```

Changing source scripts, quality settings, or tool versions can intentionally
change the output. Other CPU architectures need a separately pinned toolchain.

## Install-time behavior

The generated SFX and scripts are configured to perform the following steps on
Windows without network access:

1. Extract the payload and display the `Ballance Setup` OK/Cancel prompt. The
   destination is `%LOCALAPPDATA%\Programs\Ballance`.
2. Use `wscript.exe` and a hidden `sh.Run(..., 0, True)` call to run the batch
   without a console window.
3. Copy files with overwrite enabled, decode WebP to BMP and Ogg to WAV, check
   decoder exit codes, and assert the decoded file counts.
4. Create a desktop shortcut targeting `Bin\Player.exe` with `Bin` as its
   working directory.
5. Create a per-user uninstall entry under HKCU, including an estimated size
   and an uninstall VBS, then remove temporary media sources, decoders, and
   install scripts.
6. Show an error message if the batch returns a nonzero exit code.

`patch_sfx_manifest.py` adds a type-24 application manifest to `7zSD.sfx`.
The measured resource check found eight resources before patching and nine
afterward; all eight original resource payloads and code-page fields were
unchanged. The patcher writes a `.orig` backup when one does not already exist.

## Configuration and verification

The defaults at the top of `build_installer.sh` are:

| Variable | Default | Meaning |
|---|---:|---|
| `IMG_SCALE` | `1024` | Maximum width or height in pixels; aspect ratio is retained |
| `IMG_Q` | `85` | WebP quality passed to cwebp |
| `IMG_METHOD` | `6` | WebP compression-effort value passed to cwebp |
| `QAUDIO` | `4` | Vorbis quality passed to FFmpeg libvorbis |

Every build runs `verify_replay.py` after extraction and decode replay:

- non-media files must have matching SHA-1 hashes;
- BMP dimensions must match the downscale rule and bit depth must match;
- WAV sample rate, channel count, and bit depth must match;
- WAV data length may differ by at most 16,384 bytes per file;
- non-silent WAV energy ratios must be strictly greater than 0.25 and less
  than 4.0;
- raw SNR is printed for information, not used as the quality gate;
- missing and unexpected files fail the build.

For the verified real input, this check passed for 197 non-media files, 137
BMPs, and 62 WAVs; 16 WAVs had an allowed length delta. Because WebP and Vorbis
are lossy here, the check intentionally validates structure and integrity, not
bit-identical media.

To regenerate the independent measurements after a build, run:

```bash
python3 reverse_engineering/measure_modpack.py \
  --input Ballance.7z \
  --source build/src/Ballance \
  --payload build/payload \
  --verify build/verify \
  --archive build/payload.7z \
  --installer BallanceSetup.exe \
  --report reverse_engineering/work/modern.json
```

This script independently checks SHA-256 preservation for non-media files,
source-to-payload media mappings, replay completeness, exact byte totals, and
BMP trailing data.

## CI and releases

- `.github/workflows/ci.yml` runs shell/Python static checks, fetches the pinned
  tools, generates a synthetic game, and builds it twice. The synthetic input
  covers small and large BMPs, a BMP with trailing data, several WAV formats,
  digital silence, VC_redist removal, and preservation of
  `VC_redist_notes.txt`. The two installers must be byte-identical and pass
  their checksum and replay checks.
- `.github/workflows/release.yml` is manual. It accepts a user-hosted archive
  URL and tag, builds the installer, and publishes `BallanceSetup.exe` and
  `SHA256.txt` through GitHub CLI.

The same BMP trailing-data path was exercised with the pinned FFmpeg build.
Without truncation, an original nicej2k-produced BMP reproduced the image2
error `Cannot write more than one file with the same name`; truncating at
`bfSize` is therefore part of the build, not merely a cosmetic cleanup.

## Third-party notices

The Git-tracked project contains scripts and documentation only. At setup time,
`fetch_tools.sh` downloads components from these sources; their licenses apply:

| Component | Version | Source | License |
|---|---|---|---|
| 7-Zip (`7zz`, `7zSD.sfx`) | 26.06 | [7-Zip releases](https://github.com/ip7z/7zip/releases/tag/26.06) | LGPL |
| libwebp (`cwebp`/`dwebp`) | 1.6.0 | [WebM project](https://storage.googleapis.com/downloads.webmproject.org/releases/webp/) | BSD |
| FFmpeg | 9.1 stable branch | [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-12-06-12-40) | GPL |
| OggDec used by the modern installer | 1.10.1 | [rarewares.org](https://www.rarewares.org/ogg-oggdec.php) | GPL |
| SFX manifest patch | — | `patch_sfx_manifest.py` in this repository | MIT |

Wise format references: [REWise](https://codeberg.org/CYBERDEV/REWise) and
[Archive Team — Wise installer package](http://fileformats.archiveteam.org/wiki/Wise_installer_package).
The optional Wine analysis runtime is not distributed by this project.

## Legal note

Ballance is a commercial game. No game files are tracked in this repository.
You must supply your own legally obtained copy and are responsible for any
installers you choose to share. Do not attach game-containing installers or
extracted game content to public releases of this repository.

## License

Project scripts, analysis code, tests, and documentation are MIT-licensed; see
`LICENSE`. Third-party components remain under their respective licenses.
