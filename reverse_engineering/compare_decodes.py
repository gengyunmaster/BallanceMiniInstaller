#!/usr/bin/env python3
"""Compare the WAV samples and BMP pixels produced by two decode replays."""

import argparse
import array
import collections
import json
import struct
import sys
import wave
from pathlib import Path


def file_map(root):
    result = {path.relative_to(root).as_posix().casefold(): path
              for path in root.rglob("*") if path.is_file()}
    return result


def read_wav(path):
    with wave.open(str(path), "rb") as wav:
        parameters = (wav.getframerate(), wav.getnchannels(), wav.getsampwidth() * 8)
        frames = wav.getnframes()
        raw = wav.readframes(frames)
    if parameters[2] != 16:
        raise ValueError(f"only 16-bit PCM is supported: {path}")
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    return parameters, samples


def compare_wav(reference, candidate):
    ref_format, ref = read_wav(reference)
    cand_format, cand = read_wav(candidate)
    differences = collections.Counter()
    maximum = 0
    for left, right in zip(ref, cand):
        delta = abs(left - right)
        if delta:
            differences[delta] += 1
            maximum = max(maximum, delta)
    return {
        "reference_format": ref_format,
        "candidate_format": cand_format,
        "reference_samples": len(ref),
        "candidate_samples": len(cand),
        "different_samples": sum(differences.values()),
        "different_by_one": differences[1],
        "maximum_absolute_difference": maximum,
        "difference_histogram": {str(key): differences[key] for key in sorted(differences)},
    }


def read_bmp(path):
    data = path.read_bytes()
    if data[:2] != b"BM":
        raise ValueError(f"not a BMP: {path}")
    pixel_offset = struct.unpack_from("<I", data, 10)[0]
    width, height = struct.unpack_from("<ii", data, 18)
    bits = struct.unpack_from("<H", data, 28)[0]
    compression = struct.unpack_from("<I", data, 30)[0]
    if bits != 24 or compression != 0:
        raise ValueError(f"only uncompressed 24-bit BMP is supported: {path}")
    return data, pixel_offset, width, height, bits


def compare_bmp(reference, candidate):
    ref, ref_offset, ref_width, ref_height, _ = read_bmp(reference)
    cand, cand_offset, cand_width, cand_height, _ = read_bmp(candidate)
    if (ref_width, ref_height) != (cand_width, cand_height):
        return {"dimensions_match": False,
                "reference_dimensions": [ref_width, ref_height],
                "candidate_dimensions": [cand_width, cand_height]}
    width = abs(ref_width)
    height = abs(ref_height)
    stride = (width * 3 + 3) & ~3
    different_pixels = 0
    different_channels = 0
    maximum = 0
    for row in range(height):
        start = ref_offset + row * stride
        other_start = cand_offset + row * stride
        left = ref[start:start + width * 3]
        right = cand[other_start:other_start + width * 3]
        if left == right:
            continue
        for pixel in range(width):
            a = left[pixel * 3:pixel * 3 + 3]
            b = right[pixel * 3:pixel * 3 + 3]
            if a == b:
                continue
            different_pixels += 1
            for x, y in zip(a, b):
                delta = abs(x - y)
                if delta:
                    different_channels += 1
                    maximum = max(maximum, delta)
    return {
        "dimensions_match": True,
        "dimensions": [ref_width, ref_height],
        "pixels": width * height,
        "different_pixels": different_pixels,
        "different_channels": different_channels,
        "maximum_absolute_channel_difference": maximum,
        "reference_trailing_bytes": len(ref) - struct.unpack_from("<I", ref, 2)[0],
        "candidate_trailing_bytes": len(cand) - struct.unpack_from("<I", cand, 2)[0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("payload_report", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audio-only", action="store_true")
    mode.add_argument("--images-only", action="store_true")
    args = parser.parse_args()
    inventory = json.loads(args.payload_report.read_text())
    reference = file_map(args.reference.resolve())
    candidate = file_map(args.candidate.resolve())

    audio = []
    if not args.images_only:
        for command in inventory["ogg_decode_commands"]:
            relative = Path(command["source"]).with_suffix(".wav").as_posix().casefold()
            result = compare_wav(reference[relative], candidate[relative])
            result["path"] = relative
            audio.append(result)
    images = []
    if not args.audio_only:
        for command in inventory["jpc_decode_commands"]:
            relative = Path(command["source"]).with_suffix(".bmp").as_posix().casefold()
            result = compare_bmp(reference[relative], candidate[relative])
            result["path"] = relative
            images.append(result)

    report = {
        "audio_summary": {
            "count": len(audio),
            "reference_samples": sum(item["reference_samples"] for item in audio),
            "candidate_samples": sum(item["candidate_samples"] for item in audio),
            "different_samples": sum(item["different_samples"] for item in audio),
            "different_by_one": sum(item["different_by_one"] for item in audio),
            "maximum_absolute_difference": max((item["maximum_absolute_difference"] for item in audio), default=0),
            "format_mismatches": sum(item["reference_format"] != item["candidate_format"] for item in audio),
        },
        "image_summary": {
            "count": len(images),
            "pixels": sum(item.get("pixels", 0) for item in images),
            "different_pixels": sum(item.get("different_pixels", 0) for item in images),
            "different_channels": sum(item.get("different_channels", 0) for item in images),
            "dimension_mismatches": sum(not item["dimensions_match"] for item in images),
            "maximum_absolute_channel_difference": max((
                item.get("maximum_absolute_channel_difference", 0) for item in images), default=0),
        },
        "audio": audio,
        "images": images,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"audio_summary": report["audio_summary"],
                      "image_summary": report["image_summary"]}, indent=2))


if __name__ == "__main__":
    main()
