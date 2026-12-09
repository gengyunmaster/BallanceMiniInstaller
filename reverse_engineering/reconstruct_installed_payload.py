#!/usr/bin/env python3
"""Apply the original batch/Wise cleanup to a decoded payload copy."""

import argparse
import json
import shutil
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("decoded", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    shutil.copytree(args.decoded, args.output)
    files = [path for path in args.output.rglob("*") if path.is_file()]
    removed = []
    removed_size = 0
    for path in files:
        relative = path.relative_to(args.output).as_posix().casefold()
        is_sky_jpc = relative.startswith("textures/sky/") and relative.endswith(".jpc")
        remove = (relative.endswith(".ogg") or relative == "bin/splash.jpc" or is_sky_jpc
                  or (relative.startswith("temp/") and relative.endswith(".exe"))
                  or relative in {"1.bat", "2.bat"})
        if remove:
            removed.append(relative)
            removed_size += path.stat().st_size
            path.unlink()
    temp = args.output / "temp"
    if temp.is_dir() and not any(temp.iterdir()):
        temp.rmdir()
    retained_jpc = sorted(path.relative_to(args.output).as_posix()
                          for path in args.output.rglob("*")
                          if path.is_file() and path.suffix.lower() == ".jpc")
    remaining = [path for path in args.output.rglob("*") if path.is_file()]
    report = {
        "file_count": len(remaining),
        "total_size": sum(path.stat().st_size for path in remaining),
        "removed_count": len(removed),
        "removed_size": removed_size,
        "removed_files": removed,
        "retained_jpc": retained_jpc,
        "excludes": "MAIN.exe, UNWISE.EXE, INSTALL.LOG, registry and shortcut bookkeeping",
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "removed_files"}, indent=2))


if __name__ == "__main__":
    main()
