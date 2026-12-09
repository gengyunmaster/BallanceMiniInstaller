#!/usr/bin/env python3
"""Count candidate zlib headers and test whether each one really decompresses."""

import argparse
import json
import zlib
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--start", type=lambda value: int(value, 0), default=0)
    args = parser.parse_args()

    data = args.input.read_bytes()
    if not 0 <= args.start <= len(data):
        parser.error("--start is outside the input")
    view = memoryview(data)
    broad = []
    strict = []
    for offset in range(args.start, len(data) - 1):
        cmf, flg = data[offset:offset + 2]
        if cmf & 0x0F != 8 or (cmf << 8 | flg) % 31 != 0:
            continue
        broad.append(offset)
        if cmf >> 4 <= 7:
            strict.append(offset)

    decoded = []
    dictionary_required = []
    errors = {}
    for number, offset in enumerate(strict, 1):
        engine = zlib.decompressobj()
        try:
            output = engine.decompress(view[offset:])
            output += engine.flush()
            if engine.eof:
                decoded.append({"offset": offset, "size": len(output)})
        except zlib.error as error:
            message = str(error)
            if "Error 2" in message:
                dictionary_required.append(offset)
            else:
                code = message.split(":", 1)[0]
                errors[code] = errors.get(code, 0) + 1
        if number % 5000 == 0:
            print(f"Tested {number}/{len(strict)} strict candidates", flush=True)

    report = {
        "input": str(args.input),
        "input_size": len(data),
        "scan_start": args.start,
        "scanned_size": len(data) - args.start,
        "broad_rule": "(CMF & 15) == 8 and big-endian CMF/FLG divisible by 31",
        "broad_candidates": len(broad),
        "strict_rule": "broad rule plus CINFO <= 7",
        "strict_candidates": len(strict),
        "successful_complete_streams": decoded,
        "dictionary_required_count": len(dictionary_required),
        "errors": errors,
    }
    print(json.dumps(report, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
