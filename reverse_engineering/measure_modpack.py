#!/usr/bin/env python3
"""Measure and independently cross-check a completed modpack build."""

import argparse
import collections
import hashlib
import json
from pathlib import Path


def index(root):
    result = {}
    for path in root.rglob("*"):
        if path.is_file():
            relative = path.relative_to(root).as_posix().casefold()
            if relative in result:
                raise ValueError(f"case-insensitive collision: {relative}")
            result[relative] = path
    return result


def summarize(files):
    return {"count": len(files), "bytes": sum(path.stat().st_size for path in files)}


def extension_summary(files):
    groups = collections.defaultdict(list)
    for path in files:
        groups[path.suffix.lower() or "<none>"].append(path)
    return {extension: summarize(paths) for extension, paths in sorted(groups.items())}


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def is_vc_redist(relative):
    name = Path(relative).name
    return name.startswith("vc_redist.") and name.endswith(".exe")


def converted_name(relative, source_extension, output_extension):
    if relative.endswith(source_extension):
        return relative[:-len(source_extension)] + output_extension
    return relative


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--payload", type=Path, required=True)
    parser.add_argument("--verify", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    source = index(args.source)
    payload = index(args.payload)
    verify = index(args.verify)
    source_files = list(source.values())
    source_bmp = [path for path in source_files if path.suffix.lower() == ".bmp"]
    source_wav = [path for path in source_files if path.suffix.lower() == ".wav"]
    payload_webp = [path for path in payload.values() if path.suffix.lower() == ".webp"]
    payload_ogg = [path for path in payload.values() if path.suffix.lower() == ".ogg"]
    verify_bmp = [path for path in verify.values() if path.suffix.lower() == ".bmp"]
    verify_wav = [path for path in verify.values() if path.suffix.lower() == ".wav"]
    removed = [relative for relative in source if is_vc_redist(relative)]

    trailing = []
    for path in source_bmp:
        with path.open("rb") as stream:
            header = stream.read(6)
        if header[:2] != b"BM":
            raise ValueError(f"invalid BMP: {path}")
        declared = int.from_bytes(header[2:6], "little")
        actual = path.stat().st_size
        if actual > declared:
            trailing.append({"path": str(path), "declared_bytes": declared,
                             "actual_bytes": actual, "trailing_bytes": actual - declared})

    failures = []
    unchanged_source_payload = 0
    unchanged_source_verify = 0
    hashes = {}

    def cached_digest(path):
        if path not in hashes:
            hashes[path] = digest(path)
        return hashes[path]

    for relative, source_path in source.items():
        if is_vc_redist(relative):
            if relative in payload or relative in verify:
                failures.append(f"VC_redist was not removed: {relative}")
            continue
        payload_name = converted_name(converted_name(relative, ".bmp", ".webp"), ".wav", ".ogg")
        if payload_name not in payload:
            failures.append(f"missing payload file: {payload_name}")
        if relative not in verify:
            failures.append(f"missing replay file: {relative}")
            continue
        if relative.endswith((".bmp", ".wav")):
            continue
        if payload_name in payload:
            if cached_digest(source_path) == cached_digest(payload[payload_name]):
                unchanged_source_payload += 1
            else:
                failures.append(f"payload SHA-256 mismatch: {relative}")
        if cached_digest(source_path) == cached_digest(verify[relative]):
            unchanged_source_verify += 1
        else:
            failures.append(f"replay SHA-256 mismatch: {relative}")

    report = {
        "input": {"path": str(args.input), "bytes": args.input.stat().st_size,
                  "sha256": digest(args.input)},
        "source": {**summarize(source_files), "by_extension": extension_summary(source_files)},
        "source_bmp_trailing_data": {
            "count": len(trailing),
            "bytes": sum(item["trailing_bytes"] for item in trailing),
            "files": trailing,
        },
        "removed_vc_redist": {"count": len(removed), "paths": removed},
        "transcode": {
            "source_bmp": summarize(source_bmp),
            "payload_webp": summarize(payload_webp),
            "replay_bmp": summarize(verify_bmp),
            "source_wav": summarize(source_wav),
            "payload_ogg": summarize(payload_ogg),
            "replay_wav": summarize(verify_wav),
        },
        "payload_unpacked": summarize(list(payload.values())),
        "payload_archive": {"bytes": args.archive.stat().st_size,
                            "sha256": digest(args.archive)},
        "installer": {"bytes": args.installer.stat().st_size,
                      "sha256": digest(args.installer)},
        "sfx_and_config_overhead_bytes": args.installer.stat().st_size - args.archive.stat().st_size,
        "unchanged_nonmedia": {
            "source_to_payload_sha256": unchanged_source_payload,
            "source_to_replay_sha256": unchanged_source_verify,
        },
        "independent_failures": failures,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({key: value for key, value in report.items()
                      if key not in {"source_bmp_trailing_data", "independent_failures"}},
                     indent=2))
    print(f"Source BMPs with trailing data: {len(trailing)}, bytes: "
          f"{sum(item['trailing_bytes'] for item in trailing)}")
    if failures:
        raise SystemExit(f"Independent build cross-check failed: {failures[:20]}")
    print("Independent build cross-check passed")


if __name__ == "__main__":
    main()
