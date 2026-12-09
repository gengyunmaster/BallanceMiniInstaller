#!/usr/bin/env python3
"""Print offset-tagged ASCII and UTF-16LE strings from a binary file."""

import argparse
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--minimum", type=int, default=4)
    args = parser.parse_args()
    data = args.input.read_bytes()
    patterns = (
        ("ascii", re.compile(rb"[ -~]{%d,}" % args.minimum)),
        ("utf16le", re.compile(rb"(?:[ -~]\x00){%d,}" % args.minimum)),
    )
    matches = []
    for encoding, pattern in patterns:
        for match in pattern.finditer(data):
            text = match.group().decode("ascii" if encoding == "ascii" else "utf-16le")
            matches.append((match.start(), encoding, text))
    for offset, encoding, text in sorted(matches):
        print(f"0x{offset:08x} {encoding:7s} {text}")


if __name__ == "__main__":
    main()
