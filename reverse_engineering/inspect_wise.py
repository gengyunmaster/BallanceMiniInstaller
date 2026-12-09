#!/usr/bin/env python3
"""Parse and extract the raw-DEFLATE records in a Wise PE overlay."""

import argparse
import datetime
import hashlib
import json
import math
import struct
import zlib
from pathlib import Path


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def pe_info(data):
    if data[:2] != b"MZ":
        raise ValueError("not an MZ executable")
    pe = u32(data, 0x3C)
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("missing PE signature")
    coff = pe + 4
    section_count = u16(data, coff + 2)
    optional_size = u16(data, coff + 16)
    section_table = coff + 20 + optional_size
    sections = []
    for index in range(section_count):
        offset = section_table + 40 * index
        name = data[offset:offset + 8].rstrip(b"\0").decode("ascii", "replace")
        raw_size = u32(data, offset + 16)
        raw_offset = u32(data, offset + 20)
        sections.append({
            "name": name,
            "raw_offset": raw_offset,
            "raw_size": raw_size,
            "characteristics": f"0x{u32(data, offset + 36):08x}",
        })
    overlay = max((s["raw_offset"] + s["raw_size"] for s in sections), default=0)
    timestamp = u32(data, coff + 4)
    return {
        "pe_offset": pe,
        "coff_timestamp": timestamp,
        "coff_timestamp_utc": datetime.datetime.fromtimestamp(
            timestamp, datetime.timezone.utc
        ).isoformat(),
        "sections": sections,
        "overlay_offset": overlay,
        "overlay_size": len(data) - overlay,
    }


def shannon_entropy(data):
    if not data:
        return 0.0
    counts = [0] * 256
    for byte in data:
        counts[byte] += 1
    return -sum((count / len(data)) * math.log2(count / len(data))
                for count in counts if count)


def inflate_record(data, offset):
    engine = zlib.decompressobj(-15)
    try:
        inflated = engine.decompress(memoryview(data)[offset:])
        inflated += engine.flush()
    except zlib.error:
        return None
    if not engine.eof or not inflated:
        return None
    consumed = len(data) - offset - len(engine.unused_data)
    crc_offset = offset + consumed
    actual_crc = zlib.crc32(inflated) & 0xFFFFFFFF
    padding = 0
    if crc_offset + 4 > len(data) or u32(data, crc_offset) != actual_crc:
        if crc_offset + 5 > len(data) or data[crc_offset] != 0 or u32(data, crc_offset + 1) != actual_crc:
            return None
        padding = 1
    return {
        "offset": offset,
        "compressed": consumed,
        "padding": padding,
        "inflated": len(inflated),
        "crc32": f"{actual_crc:08x}",
        "next_offset": crc_offset + padding + 4,
        "data": inflated,
    }


def find_records(data, overlay_offset):
    search_end = min(len(data), overlay_offset + 65536)
    for offset in range(overlay_offset, search_end):
        first = inflate_record(data, offset)
        if first is None:
            continue
        records = []
        record = first
        while record is not None:
            records.append(record)
            if record["next_offset"] == len(data):
                return records
            if record["next_offset"] > len(data):
                break
            record = inflate_record(data, record["next_offset"])
    raise ValueError("no CRC-valid record chain reaches EOF")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("--output", type=Path, required=True,
                        help="directory for extracted records and report.json")
    args = parser.parse_args()

    data = args.installer.read_bytes()
    args.output.mkdir(parents=True, exist_ok=True)
    info = pe_info(data)
    records = find_records(data, info["overlay_offset"])
    entries = []
    for index, record in enumerate(records):
        payload = record.pop("data")
        record["index"] = index
        record["offset_hex"] = f"0x{record.pop('offset'):x}"
        next_offset = record.pop("next_offset")
        record["end_offset_hex"] = f"0x{next_offset:x}"
        record["sha256"] = hashlib.sha256(payload).hexdigest()
        filename = f"entry_{index:02d}.bin"
        (args.output / filename).write_bytes(payload)
        record["extracted_file"] = filename
        entries.append(record)

    report = {
        "input": str(args.installer),
        "input_size": len(data),
        "input_sha256": hashlib.sha256(data).hexdigest(),
        "pe": info,
        "overlay_entropy_bits_per_byte": shannon_entropy(data[info["overlay_offset"]:]),
        "first_record_offset": entries[0]["offset_hex"],
        "record_count": len(entries),
        "records_end": entries[-1]["end_offset_hex"],
        "entries": entries,
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")

    print(f"Input: {len(data)} bytes, sha256={report['input_sha256']}")
    print(f"PE overlay: offset=0x{info['overlay_offset']:x}, size={info['overlay_size']} bytes")
    print(f"PE COFF timestamp: {info['coff_timestamp_utc']}")
    print(f"Overlay entropy: {report['overlay_entropy_bits_per_byte']:.6f} bits/byte")
    print(f"Records: {len(entries)}, first={entries[0]['offset_hex']}, end={report['records_end']}")
    print(" #  offset      compressed  inflated   CRC32")
    for entry in entries:
        print(f"{entry['index']:2d}  {entry['offset_hex']:>10}  "
              f"{entry['compressed']:10d}  {entry['inflated']:9d}  {entry['crc32']}")


if __name__ == "__main__":
    main()
