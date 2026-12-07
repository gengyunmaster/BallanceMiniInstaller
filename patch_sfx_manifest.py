#!/usr/bin/env python3
"""patch_sfx_manifest.py — Inject an RT_MANIFEST resource into 7zSD.sfx.

Why: 7zSD.sfx ships without an application manifest, so on Windows 10/11 the
Program Compatibility Assistant (PCA) shows "This program might not have
installed correctly" after the SFX exits. Adding a manifest that declares
supportedOS for Win7..Win11 opts out of PCA (documented behavior).

How: parses all resources of the PE, re-serializes the .rsrc section with an
added (RT_MANIFEST=24, name=1, lang=0) entry, writes it back over the last
section (.rsrc, which ends at EOF), and fixes the section header and the
resource data directory. CheckSum is already 0; SizeOfImage is recomputed
from the new virtual size.

Usage: python3 patch_sfx_manifest.py <sfx_file>   (backs up to <sfx_file>.orig)
"""
import os
import shutil
import struct
import sys

MANIFEST = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
      <supportedOS Id="{1f676c76-80e1-4239-95bb-83d0f6d0da78}"/>
      <supportedOS Id="{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}"/>
      <supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"/>
    </application>
  </compatibility>
</assembly>
'''

FILE_ALIGN = 0x200


def align(v, a):
    return (v + a - 1) // a * a


def parse_resources(d):
    """Return (resources, meta). resources: {(type,name,lang): bytes}."""
    if len(d) < 0x40 or d[:2] != b"MZ":
        sys.exit("not a DOS/PE executable")
    e_lfanew = struct.unpack_from("<I", d, 0x3C)[0]
    if d[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        sys.exit("PE header not found")
    opt = e_lfanew + 24
    if struct.unpack_from("<H", d, opt)[0] != 0x10B:
        sys.exit("only PE32 executables are supported")
    rsrc_rva, _ = struct.unpack_from("<II", d, opt + 96 + 2 * 8)
    nsec = struct.unpack_from("<H", d, e_lfanew + 6)[0]
    sec_off = opt + struct.unpack_from("<H", d, e_lfanew + 20)[0]
    secs = []
    rsrc_sec = None
    for i in range(nsec):
        name = d[sec_off + i * 40:sec_off + i * 40 + 8].rstrip(b"\0").decode("latin1")
        vsize, vaddr, rsize, roff = struct.unpack_from("<IIII", d, sec_off + i * 40 + 8)
        secs.append((name, vaddr, vsize, roff, rsize, i))
        if vaddr == rsrc_rva:
            rsrc_sec = (name, vaddr, vsize, roff, rsize, i)
    if rsrc_sec is None:
        sys.exit("resource section not found")

    def rva2off(rva):
        for name, vaddr, vsize, roff, rsize, _ in secs:
            if vaddr <= rva < vaddr + max(vsize, rsize):
                return roff + (rva - vaddr)
        return None

    base = rva2off(rsrc_rva)
    res = {}

    def walk(off, path):
        n_named, n_id = struct.unpack_from("<HH", d, off + 12)
        if n_named:
            sys.exit("named resource entries are not supported by this patcher")
        for i in range(n_id):
            rid, val = struct.unpack_from("<II", d, off + 16 + i * 8)
            cur = path + (rid & 0xFFFF,)
            if val & 0x80000000:
                walk(base + (val & 0x7FFFFFFF), cur)
            else:
                drva, dsize, cp, _res = struct.unpack_from("<IIII", d, base + (val & 0x7FFFFFFF))
                res[cur] = (d[rva2off(drva):rva2off(drva) + dsize], cp)

    walk(base, ())
    meta = dict(e_lfanew=e_lfanew, opt=opt, rsrc_sec=rsrc_sec, rsrc_rva=rsrc_rva)
    return res, meta


def build_rsrc(res):
    """Serialize a new .rsrc section from {(type,name,lang): (data, codepage)}."""
    types = sorted({t for t, _, _ in res})
    names = {(t, n) for t, n, _ in res}
    names_by_type = {t: sorted(n for (tt, n) in names if tt == t) for t in types}
    # layout: top dir | type dirs (variable size!) | name dirs | data entries | blobs
    off_typedirs = 16 + 8 * len(types)
    off_namedirs = off_typedirs + sum(16 + 8 * len(names_by_type[t]) for t in types)
    off_dataentries = off_namedirs + sum(
        16 + 8 * len([l for (tt, nn, l) in res if tt == t and nn == n])
        for t in types for n in names_by_type[t])
    blob_pos = off_dataentries + 16 * len(res)

    out = bytearray(b"\0" * blob_pos)
    blob_rvas = {}

    def put_dir(off, entries):
        struct.pack_into("<IIHHHH", out, off, 0, 0, 0, 0, 0, len(entries))
        for i, (rid, val) in enumerate(entries):
            struct.pack_into("<II", out, off + 16 + i * 8, rid, val)

    top_entries = []
    typedir_off = off_typedirs
    namedir_off = off_namedirs
    dataentry_off = off_dataentries
    for t in types:
        top_entries.append((t, 0x80000000 | typedir_off))
        tnames = names_by_type[t]
        struct.pack_into("<IIHHHH", out, typedir_off, 0, 0, 0, 0, 0, len(tnames))
        for i, n in enumerate(tnames):
            struct.pack_into("<II", out, typedir_off + 16 + i * 8, n, 0x80000000 | namedir_off)
            langs = sorted(l for (tt, nn, l) in res if tt == t and nn == n)
            struct.pack_into("<IIHHHH", out, namedir_off, 0, 0, 0, 0, 0, len(langs))
            for j, l in enumerate(langs):
                struct.pack_into("<II", out, namedir_off + 16 + j * 8, l, dataentry_off)
                data, cp = res[(t, n, l)]
                blob_pos = align(blob_pos, 4)
                blob_rvas[(t, n, l)] = (blob_pos, len(data))
                blob_pos += len(data)
                struct.pack_into("<IIII", out, dataentry_off, 0, len(data), cp, 0)  # RVA patched later
                dataentry_off += 16
            namedir_off += 16 + 8 * len(langs)
        typedir_off += 16 + 8 * len(tnames)
    put_dir(0, top_entries)
    return out, blob_rvas, off_dataentries


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 patch_sfx_manifest.py <sfx_file>")
    path = sys.argv[1]
    with open(path, "rb") as f:
        d = bytearray(f.read())
    res, meta = parse_resources(bytes(d))
    roff, rsize = meta["rsrc_sec"][3], meta["rsrc_sec"][4]
    if roff + rsize != len(d):
        sys.exit("the resource section must be the last section and end at EOF")
    if any(t == 24 for t, _, _ in res):
        sys.exit("RT_MANIFEST already present; nothing to do")
    print(f"parsed {len(res)} existing resources")
    res[(24, 1, 0)] = (MANIFEST, 0)

    out, blob_rvas, de_start = build_rsrc(res)
    vaddr = meta["rsrc_sec"][1]
    # rewrite data-entry RVAs in the exact order build_rsrc wrote them
    ordered = sorted(res)
    for i, key in enumerate(ordered):
        boff, blen = blob_rvas[key]
        struct.pack_into("<I", out, de_start + i * 16, vaddr + boff)
    # append blob data at their final offsets
    for key in ordered:
        boff, blen = blob_rvas[key]
        data, _ = res[key]
        if len(out) < boff + blen:
            out.extend(b"\0" * (boff + blen - len(out)))
        out[boff:boff + blen] = data

    new_size = len(out)
    raw_size = align(new_size, FILE_ALIGN)
    out.extend(b"\0" * (raw_size - new_size))

    roff, sec_hdr_idx = meta["rsrc_sec"][3], meta["rsrc_sec"][5]
    e_lfanew, opt = meta["e_lfanew"], meta["opt"]
    sec_off = opt + struct.unpack_from("<H", d, e_lfanew + 20)[0] + sec_hdr_idx * 40
    # truncate/extend file: keep everything before the .rsrc raw offset
    newd = bytearray(d[:roff]) + out
    # fix section header: VirtualSize, SizeOfRawData
    struct.pack_into("<I", newd, sec_off + 8, new_size)
    struct.pack_into("<I", newd, sec_off + 16, raw_size)
    # fix data directory (resource table size), RVA unchanged
    struct.pack_into("<I", newd, opt + 96 + 2 * 8 + 4, new_size)
    # SizeOfImage: recompute (vaddr + aligned vsize)
    sec_align = struct.unpack_from("<I", newd, opt + 32)[0]
    struct.pack_into("<I", newd, opt + 56, vaddr + align(new_size, sec_align))

    backup = path + ".orig"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    with open(path, "wb") as f:
        f.write(newd)
    print(f"patched {path}: .rsrc {meta['rsrc_sec'][2]} -> {new_size} bytes, "
          f"file {len(d)} -> {len(newd)} bytes, backup at {backup}")


if __name__ == "__main__":
    main()
