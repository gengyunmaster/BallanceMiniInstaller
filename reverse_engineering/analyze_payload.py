#!/usr/bin/env python3
"""Inventory an extracted original Ballance payload and its decoder batches."""

import argparse
import collections
import json
import struct
from pathlib import Path


def jpeg2000_info(path):
    data = path.read_bytes()
    if data.startswith(b"\xff\x4f\xff\x51"):
        length = struct.unpack_from(">H", data, 4)[0]
        xsiz, ysiz, xosiz, yosiz = struct.unpack_from(">IIII", data, 8)
        component_count = struct.unpack_from(">H", data, 40)[0]
        depths = [(data[42 + 3 * index] & 0x7F) + 1 for index in range(component_count)]
        return {"container": "J2K", "width": xsiz - xosiz, "height": ysiz - yosiz,
                "components": component_count, "bits_per_component": depths,
                "siz_segment_length": length}
    offset = data.find(b"ihdr")
    if offset >= 0 and offset + 22 <= len(data):
        height, width = struct.unpack_from(">II", data, offset + 4)
        components = struct.unpack_from(">H", data, offset + 12)[0]
        bits = (data[offset + 14] & 0x7F) + 1
        return {"container": "JP2", "width": width, "height": height,
                "components": components, "bits_per_component": [bits]}
    raise ValueError(f"unrecognized JPEG2000 header: {path}")


def batch_commands(path, decoder):
    commands = []
    for line_number, line in enumerate(path.read_text().splitlines(), 1):
        stripped = line.strip()
        if stripped.lower().startswith(decoder.lower() + " "):
            source = stripped[len(decoder) + 1:].strip().strip('"').replace("\\", "/")
            commands.append({"line": line_number, "source": source})
    return commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    root = args.payload.resolve()
    files = sorted(path for path in root.rglob("*") if path.is_file())
    by_extension = collections.defaultdict(lambda: {"count": 0, "size": 0})
    for path in files:
        extension = path.suffix.lower() or "<none>"
        by_extension[extension]["count"] += 1
        by_extension[extension]["size"] += path.stat().st_size

    ogg_commands = batch_commands(root / "1.bat", "temp\\oggdec.exe")
    jpc_commands = batch_commands(root / "2.bat", "temp\\nicej2k.exe")
    file_map = {path.relative_to(root).as_posix().casefold(): path for path in files}
    if len(file_map) != len(files):
        raise ValueError("case-insensitive path collision")
    for command in ogg_commands + jpc_commands:
        source = file_map.get(command["source"].casefold())
        command["exists"] = source is not None
        command["size"] = source.stat().st_size if source is not None else None
    images = []
    for command in jpc_commands:
        path = file_map.get(command["source"].casefold())
        if path is not None:
            images.append({"path": command["source"], "size": path.stat().st_size,
                           **jpeg2000_info(path)})

    report = {
        "payload": str(args.payload),
        "file_count": len(files),
        "total_file_size": sum(path.stat().st_size for path in files),
        "by_extension": dict(sorted(by_extension.items())),
        "ogg_decode_commands": ogg_commands,
        "jpc_decode_commands": jpc_commands,
        "jpeg2000_images": images,
        "batch_1_deletion_lines": [line for line in (root / "1.bat").read_text().splitlines()
                                   if line.lower().startswith(("del ", "rd "))],
        "batch_2_deletion_lines": [line for line in (root / "2.bat").read_text().splitlines()
                                   if line.lower().startswith(("del ", "rd "))],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Files: {len(files)}, bytes: {report['total_file_size']}")
    for extension, values in report["by_extension"].items():
        print(f"{extension:10s} {values['count']:4d} {values['size']:12d}")
    print(f"OggDec commands: {len(ogg_commands)}, all exist: {all(x['exists'] for x in ogg_commands)}")
    print(f"nicej2k commands: {len(jpc_commands)}, all exist: {all(x['exists'] for x in jpc_commands)}")
    dimensions = collections.Counter((image["width"], image["height"], image["components"],
                                      tuple(image["bits_per_component"])) for image in images)
    for key, count in sorted(dimensions.items()):
        print(f"JPEG2000 {key}: {count}")


if __name__ == "__main__":
    main()
