#!/usr/bin/env python3
"""verify_replay.py — Self-check: compare the source game tree with the tree
rebuilt by replaying the install-time decode.

Usage: python3 verify_replay.py <source_game_dir> <rebuilt_dir> [img_scale]

Checks:
  1. Non-media files: SHA1 must match (missing/mismatch = failure)
  2. BMP: dimensions must equal source dimensions downscaled to img_scale
     (same rule the build uses: fit inside img_scale x img_scale, aspect kept)
  3. WAV: sample rate / channels / bit depth must match; length delta
     <= 16384 bytes (Vorbis tail-granule alignment, normal); energy ratio
     within 0.25x..4x (guards against decode failures/empty files).
     Raw SNR is printed for reference only (lossy-codec noise is
     psychoacoustically shaped; raw SNR is not a valid quality gate).
"""
import hashlib
import math
import os
import struct
import sys

if len(sys.argv) not in (3, 4):
    sys.exit("Usage: python3 verify_replay.py <source_game_dir> <rebuilt_dir> [img_scale]")

src, ver = sys.argv[1], sys.argv[2]
SCALE = int(sys.argv[3]) if len(sys.argv) > 3 else 0

def index(root, skip):
    out = {}
    for r, _, fs in os.walk(root):
        for f in fs:
            rel = os.path.relpath(os.path.join(r, f), root).replace(os.sep, "/").lower()
            if not skip(rel):
                if rel in out:
                    raise ValueError(f"case-insensitive path collision: {rel}")
                out[rel] = os.path.join(r, f)
    return out

def wav_parse(p):
    with open(p, "rb") as f:
        d = f.read()
    if d[:4] != b"RIFF" or d[8:12] != b"WAVE":
        raise ValueError(p)
    rate = ch = bits = None
    pos = 12
    while pos + 8 <= len(d):
        cid, sz = d[pos:pos+4], struct.unpack("<I", d[pos+4:pos+8])[0]
        if cid == b"fmt ":
            ch = struct.unpack("<H", d[pos+10:pos+12])[0]
            rate = struct.unpack("<I", d[pos+12:pos+16])[0]
            bits = struct.unpack("<H", d[pos+22:pos+24])[0]
        elif cid == b"data":
            return rate, ch, bits, d[pos+8:pos+8+sz]
        pos += 8 + sz + (sz & 1)
    raise ValueError(f"no data chunk: {p}")

def bmp_info(p):
    with open(p, "rb") as f:
        d = f.read(30)
    return (struct.unpack("<i", d[18:22])[0], struct.unpack("<i", d[22:26])[0],
            struct.unpack("<H", d[28:30])[0])

def expected_dims(w, h):
    """Dimensions after the build's downscale rule (fit inside SCALE, aspect kept)."""
    if SCALE <= 0 or max(w, h) <= SCALE:
        return w, h
    f = SCALE / max(w, h)
    return max(1, int(round(w * f))), max(1, int(round(h * f)))

def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

is_bmp = lambda p: p.endswith(".bmp")
is_wav = lambda p: p.endswith(".wav")
def is_vc(p):
    name = os.path.basename(p)
    return name.startswith("vc_redist.") and name.endswith(".exe")
is_aux = lambda p: (p.startswith(("tools/", "install.bat", "run.vbs"))
                    or p.endswith((".webp", ".ogg")))

try:
    src_map = index(src, is_vc)
    ver_map = index(ver, is_aux)
except ValueError as e:
    sys.exit(f"SELF-CHECK FAILED: {e}")

same = bmp_ok = wav_ok = 0
fails, warns, snrs = [], [], []
for rel, sp in sorted(src_map.items()):
    vp = ver_map.get(rel)
    if vp is None:
        fails.append(f"missing: {rel}")
        continue
    if is_bmp(rel):
        sw, sh, sbpp = bmp_info(sp)
        vw, vh, vbpp = bmp_info(vp)
        if (vw, vh) == expected_dims(sw, sh) and vbpp == sbpp:
            bmp_ok += 1
        else:
            fails.append(f"BMP mismatch {rel}: src {(sw,sh,sbpp)} -> rebuilt {(vw,vh,vbpp)}, "
                         f"expected {expected_dims(sw, sh) + (sbpp,)}")
    elif is_wav(rel):
        ra, ca, ba, pa = wav_parse(sp)
        rb, cb, bb, pb = wav_parse(vp)
        if (ra, ca, ba) != (rb, cb, bb):
            fails.append(f"WAV format mismatch {rel}: {(ra,ca,ba)} vs {(rb,cb,bb)}")
            continue
        if ba != 16:
            fails.append(f"WAV self-check only supports 16-bit PCM: {rel} has {ba}-bit")
            continue
        dlen = abs(len(pa) - len(pb))
        if dlen > 16384:
            fails.append(f"WAV length delta too large {rel}: {len(pa)} vs {len(pb)}")
            continue
        n = min(len(pa), len(pb)) // 2
        sa = struct.unpack(f"<{n}h", pa[:n*2]); sb = struct.unpack(f"<{n}h", pb[:n*2])
        ea = sum(x*x for x in sa)
        eb = sum(x*x for x in sb)
        if ea == 0 or eb == 0:
            if ea != eb:
                fails.append(f"WAV silence mismatch {rel}: source energy {ea}, rebuilt energy {eb}")
                continue
        else:
            ratio = eb / ea
            if not (0.25 < ratio < 4.0):
                fails.append(f"WAV energy anomaly {rel}: {ratio:.2f}x")
                continue
        pn = sum((x-y)**2 for x, y in zip(sa, sb))
        if ea and pn:
            snrs.append((10 * math.log10(ea / pn), rel))
        if dlen:
            warns.append(f"{rel}: tail delta {dlen} bytes")
        wav_ok += 1
    else:
        if sha1(sp) == sha1(vp):
            same += 1
        else:
            fails.append(f"SHA1 mismatch: {rel}")

extra = [r for r in ver_map if r not in src_map]
print(f"Non-media files SHA1-identical: {same}")
print(f"BMP dimensions/bpp OK: {bmp_ok}")
print(f"WAV format/length/energy OK: {wav_ok} ({len(warns)} with tail-granule delta, normal)")
if snrs:
    snrs.sort()
    lo, med, hi = snrs[0], snrs[len(snrs)//2], snrs[-1]
    print(f"WAV lossy-codec reference SNR: min {lo[0]:.1f} dB ({lo[1]}), "
          f"median {med[0]:.1f} dB, max {hi[0]:.1f} dB")
if extra:
    print(f"Unexpected extra files: {len(extra)}: {extra[:5]}")
    fails.append("unexpected extra files present")
if fails:
    print("SELF-CHECK FAILED:")
    for x in fails[:20]:
        print(" ", x)
    sys.exit(1)
print("SELF-CHECK PASSED")
