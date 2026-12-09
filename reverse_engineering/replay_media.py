#!/usr/bin/env python3
"""Replay the original decoder command lists with a specified FFmpeg decoder."""

import argparse
import collections
import concurrent.futures
import json
import os
import shutil
import struct
import subprocess
import wave
from pathlib import Path


def wav_info(path):
    with wave.open(str(path), "rb") as wav:
        return {
            "size": path.stat().st_size,
            "sample_rate": wav.getframerate(),
            "channels": wav.getnchannels(),
            "bits": wav.getsampwidth() * 8,
            "frames": wav.getnframes(),
            "pcm_data_size": wav.getnframes() * wav.getnchannels() * wav.getsampwidth(),
        }


def bmp_info(path):
    with path.open("rb") as stream:
        data = stream.read(54)
    if len(data) < 54 or data[:2] != b"BM":
        raise ValueError(f"invalid BMP: {path}")
    declared_size = struct.unpack_from("<I", data, 2)[0]
    return {
        "size": path.stat().st_size,
        "declared_size": declared_size,
        "trailing_bytes": path.stat().st_size - declared_size,
        "width": struct.unpack_from("<i", data, 18)[0],
        "height": struct.unpack_from("<i", data, 22)[0],
        "bits_per_pixel": struct.unpack_from("<H", data, 28)[0],
    }


def run(command):
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {command}\n{result.stderr}")
    return result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("payload_report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--audio-decoder", default="libvorbis")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    payload = args.payload.resolve()
    output = args.output.resolve()
    ffmpeg = args.ffmpeg.resolve()
    inventory = json.loads(args.payload_report.read_text())
    shutil.copytree(payload, output)
    file_map = {path.relative_to(output).as_posix().casefold(): path
                for path in output.rglob("*") if path.is_file()}

    def decode_audio(command):
        source = file_map[command["source"].casefold()]
        destination = source.with_suffix(".wav")
        run([str(ffmpeg), "-v", "error", "-y", "-c:a", args.audio_decoder,
             "-i", str(source), "-map", "0:a:0", "-map_metadata", "-1",
             "-c:a", "pcm_s16le", "-fflags", "+bitexact", "-flags:a", "+bitexact",
             str(destination)])
        return {"source": command["source"], "output": destination.relative_to(output).as_posix(),
                **wav_info(destination)}

    def decode_image(command):
        source = file_map[command["source"].casefold()]
        destination = source.with_suffix(".bmp")
        run([str(ffmpeg), "-v", "error", "-y", "-threads:v", "1", "-i", str(source),
             "-map", "0:v:0", "-frames:v", "1", "-c:v", "bmp", "-update", "1",
             str(destination)])
        return {"source": command["source"], "output": destination.relative_to(output).as_posix(),
                **bmp_info(destination)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
        audio = list(executor.map(decode_audio, inventory["ogg_decode_commands"]))
        images = list(executor.map(decode_image, inventory["jpc_decode_commands"]))

    audio_formats = collections.Counter((item["sample_rate"], item["channels"], item["bits"])
                                        for item in audio)
    image_formats = collections.Counter((item["width"], item["height"], item["bits_per_pixel"],
                                         item["trailing_bytes"]) for item in images)
    report = {
        "decoder": f"FFmpeg {args.audio_decoder} for Vorbis; FFmpeg jpeg2000 for JPC",
        "audio": audio,
        "images": images,
        "audio_summary": {
            "count": len(audio),
            "total_size": sum(item["size"] for item in audio),
            "total_pcm_data_size": sum(item["pcm_data_size"] for item in audio),
            "formats": [{"sample_rate": key[0], "channels": key[1], "bits": key[2], "count": count}
                        for key, count in sorted(audio_formats.items())],
        },
        "image_summary": {
            "count": len(images),
            "total_size": sum(item["size"] for item in images),
            "formats": [{"width": key[0], "height": key[1], "bits_per_pixel": key[2],
                         "trailing_bytes": key[3], "count": count}
                        for key, count in sorted(image_formats.items())],
        },
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"audio_summary": report["audio_summary"],
                      "image_summary": report["image_summary"]}, indent=2))


if __name__ == "__main__":
    main()
