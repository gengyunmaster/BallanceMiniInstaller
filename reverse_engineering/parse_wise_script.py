#!/usr/bin/env python3
"""Locate WiseScript file records by cross-checking extracted overlay records."""

import argparse
import datetime
import json
import struct
from pathlib import Path


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def c_string(data, offset):
    end = data.find(b"\0", offset)
    if end < 0:
        return None
    raw = data[offset:end]
    if not raw or len(raw) > 32768 or any(byte < 32 or byte > 126 for byte in raw):
        return None
    return raw.decode("ascii")


def dos_datetime(date, time):
    try:
        value = datetime.datetime(
            1980 + (date >> 9), (date >> 5) & 15, date & 31,
            time >> 11, (time >> 5) & 63, (time & 31) * 2,
        )
        return value.isoformat()
    except ValueError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wise_script", type=Path)
    parser.add_argument("wise_report", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    data = args.wise_script.read_bytes()
    outer = json.loads(args.wise_report.read_text())
    entries = outer["entries"]
    matches = []
    for offset in range(len(data) - 42):
        start = u32(data, offset + 2)
        inflated = u32(data, offset + 14)
        crc = u32(data, offset + 38)
        candidates = [entry for entry in entries
                      if entry["inflated"] == inflated
                      and int(entry["crc32"], 16) == crc]
        if not candidates:
            continue
        destination = c_string(data, offset + 42)
        if destination is None:
            continue
        for entry in candidates:
            entry_start = int(entry["offset_hex"], 0)
            relative_end = u32(data, offset + 6)
            data_base = entry_start - start
            matches.append({
                "record_offset": offset,
                "entry_index": entry["index"],
                "relative_deflate_start": start,
                "relative_deflate_start_hex": f"0x{start:x}",
                "relative_deflate_end": relative_end,
                "relative_deflate_end_hex": f"0x{relative_end:x}",
                "implied_data_base": data_base,
                "implied_data_base_hex": f"0x{data_base:x}",
                "resolved_deflate_start_hex": f"0x{data_base + start:x}",
                "resolved_deflate_end_hex": f"0x{data_base + relative_end:x}",
                "entry_end_offset": entry["end_offset_hex"],
                "dos_date": f"0x{u16(data, offset + 10):04x}",
                "dos_time": f"0x{u16(data, offset + 12):04x}",
                "timestamp": dos_datetime(u16(data, offset + 10), u16(data, offset + 12)),
                "inflated_size": inflated,
                "crc32": f"{crc:08x}",
                "destination": destination,
            })
    report = {"record_count": len(matches), "records": matches}
    text = json.dumps(report, indent=2) + "\n"
    print(text, end="")
    if args.report:
        args.report.write_text(text)


if __name__ == "__main__":
    main()
