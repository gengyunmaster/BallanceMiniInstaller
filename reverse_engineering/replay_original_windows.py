#!/usr/bin/env python3
"""Run the bundled OggDec 1.0 and nicej2k through an isolated Wine prefix."""

import argparse
import collections
import concurrent.futures
import json
import os
import shutil
import subprocess
from pathlib import Path

from replay_media import bmp_info, wav_info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("payload", type=Path)
    parser.add_argument("payload_report", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wine", type=Path, required=True)
    parser.add_argument("--wine-prefix", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    output = args.output.resolve()
    shutil.copytree(args.payload.resolve(), output)
    inventory = json.loads(args.payload_report.read_text())
    wine = args.wine.resolve()
    prefix = args.wine_prefix.resolve()
    prefix.mkdir(parents=True, exist_ok=True)
    home = prefix.parent / "wine-home"
    home.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment.pop("DISPLAY", None)
    environment.update({
        "HOME": str(home),
        "WINEPREFIX": str(prefix),
        "WINEDEBUG": "-all",
        "WINEDLLOVERRIDES": "mscoree,mshtml=",
    })

    def decode(command, decoder):
        result = subprocess.run([str(wine), decoder, command["source"]], cwd=output,
                                env=environment, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        if result.returncode:
            raise RuntimeError(f"{decoder} failed for {command['source']} ({result.returncode}):\n"
                               f"{result.stdout}\n{result.stderr}")
        return result.stdout

    def decode_audio(command):
        decode(command, "temp\\oggdec.exe")
        return command["source"]

    def decode_image(command):
        decode(command, "temp\\nicej2k.exe")
        return command["source"]

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
        for index, _ in enumerate(executor.map(decode_audio, inventory["ogg_decode_commands"]), 1):
            if index % 10 == 0 or index == len(inventory["ogg_decode_commands"]):
                print(f"OggDec: {index}/{len(inventory['ogg_decode_commands'])}", flush=True)
        for index, _ in enumerate(executor.map(decode_image, inventory["jpc_decode_commands"]), 1):
            if index % 10 == 0 or index == len(inventory["jpc_decode_commands"]):
                print(f"nicej2k: {index}/{len(inventory['jpc_decode_commands'])}", flush=True)

    files = {path.relative_to(output).as_posix().casefold(): path
             for path in output.rglob("*") if path.is_file()}
    audio = []
    for command in inventory["ogg_decode_commands"]:
        relative = Path(command["source"]).with_suffix(".wav").as_posix().casefold()
        path = files[relative]
        audio.append({"source": command["source"], "output": path.relative_to(output).as_posix(),
                      **wav_info(path)})
    images = []
    for command in inventory["jpc_decode_commands"]:
        relative = Path(command["source"]).with_suffix(".bmp").as_posix().casefold()
        path = files[relative]
        images.append({"source": command["source"], "output": path.relative_to(output).as_posix(),
                       **bmp_info(path)})

    audio_formats = collections.Counter((item["sample_rate"], item["channels"], item["bits"])
                                        for item in audio)
    image_formats = collections.Counter((item["width"], item["height"], item["bits_per_pixel"],
                                         item["size"] - item["declared_size"]) for item in images)
    report = {
        "decoder": "Bundled OggDec 1.0 and nicej2k via Wine",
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
            "total_declared_size": sum(item["declared_size"] for item in images),
            "total_trailing_bytes": sum(item["size"] - item["declared_size"] for item in images),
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
