#!/usr/bin/env python3
"""Report PE timestamps, sections, fixed version data, and embedded 7z signatures."""

import argparse
import datetime
import hashlib
import json
import struct
from pathlib import Path


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def version_pair(ms, ls):
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def inspect(data):
    if data[:2] != b"MZ":
        raise ValueError("not an MZ executable")
    pe = u32(data, 0x3C)
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("missing PE signature")
    coff = pe + 4
    timestamp = u32(data, coff + 4)
    section_count = u16(data, coff + 2)
    optional_size = u16(data, coff + 16)
    section_table = coff + 20 + optional_size
    sections = []
    for index in range(section_count):
        offset = section_table + 40 * index
        sections.append({
            "name": data[offset:offset + 8].rstrip(b"\0").decode("ascii", "replace"),
            "virtual_size": u32(data, offset + 8),
            "virtual_address": u32(data, offset + 12),
            "raw_size": u32(data, offset + 16),
            "raw_offset": u32(data, offset + 20),
            "characteristics": f"0x{u32(data, offset + 36):08x}",
        })
    versions = []
    signature = b"\xbd\x04\xef\xfe"
    start = 0
    while True:
        offset = data.find(signature, start)
        if offset < 0:
            break
        start = offset + 1
        if offset + 52 <= len(data) and u32(data, offset + 4) & 0xFFFF0000 == 0x00010000:
            versions.append({
                "offset": offset,
                "structure_version": f"{u32(data, offset + 4) >> 16}.{u32(data, offset + 4) & 0xFFFF}",
                "file_version": version_pair(u32(data, offset + 8), u32(data, offset + 12)),
                "product_version": version_pair(u32(data, offset + 16), u32(data, offset + 20)),
            })
    signatures = []
    start = 0
    while True:
        offset = data.find(b"7z\xbc\xaf\x27\x1c", start)
        if offset < 0:
            break
        signatures.append(offset)
        start = offset + 1
    return {
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "pe_offset": pe,
        "coff_timestamp": timestamp,
        "coff_timestamp_utc": datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc
        ).isoformat(),
        "sections": sections,
        "last_section_raw_end": max(s["raw_offset"] + s["raw_size"] for s in sections),
        "fixed_version_info": versions,
        "seven_zip_signature_offsets": signatures,
        "contains_upx_marker": b"UPX!" in data,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report = inspect(args.input.read_bytes())
    report["input"] = str(args.input)
    text = json.dumps(report, indent=2) + "\n"
    print(text, end="")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text)


if __name__ == "__main__":
    main()
