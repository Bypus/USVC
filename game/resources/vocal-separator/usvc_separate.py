#!/usr/bin/env python3
"""Create instrumental (vocals removed) tracks for UltraStar songs with Demucs.

For every song of the given folders that has no #INSTRUMENTAL track yet, the
song's audio is split by the Demucs AI model. Nothing is written into the song
folders: the music without the vocals is saved in the game's user folder (the
one that holds config.ini) as
  instrumentals/<song folder>/<audio name> [instrumental].mp3
where the game finds it. Delete the "instrumentals" folder to undo everything.
In the game, the "Vocals volume" option and the K key then fade the vocals in
and out at full quality.

The game starts this script by itself for each song you preview in the song
list (when the vocals volume is below 100 %), so running it by hand on the
whole library is optional.

Requirements: Python 3.9+ and Demucs (pip install demucs). A NVIDIA GPU makes
it much faster (a few seconds per song instead of about a minute).

Usage:
  python usvc_separate.py --game "C:/path/to/game" "C:/path/to/songs" [--dry-run]
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SUFFIX = " [instrumental].mp3"
AUDIO_TAGS = (b"#AUDIO:", b"#MP3:")
BOM = b"\xef\xbb\xbf"
EXIT_NO_DEMUCS = 3  # known by the game (UVocalSeparator)


def decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def read_song(txt_path):
    """Returns (audio file name, has instrumental) or None. Read only."""
    with open(txt_path, "rb") as f:
        data = f.read()
    audio = {}
    has_instrumental = False
    for line in data.splitlines():
        line = line.lstrip(BOM)
        upper = line.upper()
        if not upper.startswith(b"#"):
            if upper.strip():
                break  # end of the header
            continue
        if upper.startswith(b"#INSTRUMENTAL:"):
            has_instrumental = True
        for tag in AUDIO_TAGS:
            if upper.startswith(tag):
                audio.setdefault(tag, decode(line[len(tag):].strip()))
    # #AUDIO (format 1.1) wins over #MP3
    name = audio.get(b"#AUDIO:") or audio.get(b"#MP3:")
    if not name:
        return None
    return name, has_instrumental


def separate(audio_path, out_path, model, device):
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [sys.executable, "-m", "demucs", "--two-stems", "vocals",
               "-n", model, "--mp3", "--mp3-bitrate", "256", "-o", tmp]
        if device:
            cmd += ["-d", device]
        cmd.append(audio_path)
        subprocess.run(cmd, check=True)
        stem = os.path.splitext(os.path.basename(audio_path))[0]
        result = os.path.join(tmp, model, stem, "no_vocals.mp3")
        # the game must never see a half-written file
        part = out_path + ".part"
        shutil.move(result, part)
        os.replace(part, out_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", help="song folders to scan")
    parser.add_argument("--game", required=True,
                        help="the game's user folder, the one that holds config.ini "
                             "(the game folder, or %%APPDATA%%/ultrastardx when installed)")
    parser.add_argument("--model", default="htdemucs",
                        help="Demucs model (htdemucs, or htdemucs_ft: better, 4x slower)")
    parser.add_argument("--device", help="cuda or cpu (default: automatic)")
    parser.add_argument("--dry-run", action="store_true",
                        help="only list the songs that would be processed")
    args = parser.parse_args()
    # song names may not fit the console's code page (Windows)
    sys.stdout.reconfigure(errors="replace")

    if not args.dry_run:
        try:
            import demucs  # noqa: F401
        except ImportError:
            print("Demucs is not installed: run  pip install demucs")
            sys.exit(EXIT_NO_DEMUCS)

    game = Path(args.game)
    if not (game / "config.ini").is_file():
        print(f"warning: no config.ini in {game}, is it the right folder?")
    out_root = game / "instrumentals"

    todo = []
    for folder in args.folders:
        for root, _, files in os.walk(folder):
            for name in files:
                if not name.lower().endswith(".txt"):
                    continue
                song = read_song(os.path.join(root, name))
                if song is None or song[1]:
                    continue
                audio = os.path.join(root, song[0])
                if os.path.isfile(audio):
                    todo.append((root, audio, song[0]))

    print(f"{len(todo)} song(s) without an instrumental track, saved in {out_root}")
    done = skipped = failed = 0
    for n, (root, audio, audio_name) in enumerate(todo, 1):
        song_folder = os.path.basename(root)
        out_path = out_root / song_folder / (os.path.splitext(audio_name)[0] + SUFFIX)
        print(f"[{n}/{len(todo)}] {song_folder}")
        if args.dry_run:
            continue
        if out_path.is_file():
            skipped += 1
            continue
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            separate(audio, str(out_path), args.model, args.device)
            done += 1
        except (subprocess.CalledProcessError, OSError) as e:
            print(f"  failed: {e}")
            failed += 1
    if not args.dry_run:
        print(f"done: {done}, already done: {skipped}, failed: {failed}")
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
