#!/usr/bin/env python3
"""Create instrumental (vocals removed) tracks for UltraStar songs with Demucs.

For every song of the given folders that has no #INSTRUMENTAL track yet, the
song's audio is split by the Demucs AI model. The music without the vocals is
saved next to the song as "<audio name> [instrumental].mp3" and an
#INSTRUMENTAL line is added to the song's .txt file (a .txt.bak copy of the
original is kept). In the game, the "Vocals volume" option and the K key then
fade the vocals in and out at full quality.

Requirements: Python 3.9+ and Demucs (pip install demucs). A NVIDIA GPU makes
it much faster (a few seconds per song instead of about a minute).

Usage:
  python usvc_separate.py "C:/path/to/songs" [more folders] [--dry-run]
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

SUFFIX = " [instrumental].mp3"
AUDIO_TAGS = (b"#AUDIO:", b"#MP3:")


def decode(raw):
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


def read_song(txt_path):
    """Returns (lines, audio file name, has instrumental, encoding) or None."""
    with open(txt_path, "rb") as f:
        data = f.read()
    lines = data.splitlines(keepends=True)
    audio = {}
    has_instrumental = False
    encoding = "utf-8"
    for line in lines:
        upper = line.lstrip(b"\xef\xbb\xbf").upper()
        if not upper.startswith(b"#"):
            if upper.strip():
                break  # end of the header
            continue
        if upper.startswith(b"#INSTRUMENTAL:"):
            has_instrumental = True
        for tag in AUDIO_TAGS:
            if upper.startswith(tag):
                value, encoding = decode(line.lstrip(b"\xef\xbb\xbf")[len(tag):].strip())
                audio.setdefault(tag, value)
    # #AUDIO (format 1.1) wins over #MP3
    name = audio.get(b"#AUDIO:") or audio.get(b"#MP3:")
    if not name:
        return None
    return lines, name, has_instrumental, encoding


def add_instrumental_tag(txt_path, lines, file_name, encoding):
    """Inserts #INSTRUMENTAL after the audio line, keeping the line endings."""
    for i, line in enumerate(lines):
        upper = line.lstrip(b"\xef\xbb\xbf").upper()
        if upper.startswith(AUDIO_TAGS):
            ending = line[len(line.rstrip(b"\r\n")):] or b"\n"
            new = b"#INSTRUMENTAL:" + file_name.encode(encoding) + ending
            lines.insert(i + 1, new)
            break
    backup = txt_path + ".bak"
    if not os.path.exists(backup):
        shutil.copy2(txt_path, backup)
    with open(txt_path, "wb") as f:
        f.write(b"".join(lines))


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
        shutil.move(result, out_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", help="song folders to scan")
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
            sys.exit("Demucs is not installed: run  pip install demucs")

    todo = []
    for folder in args.folders:
        for root, _, files in os.walk(folder):
            for name in files:
                if not name.lower().endswith(".txt"):
                    continue
                txt = os.path.join(root, name)
                song = read_song(txt)
                if song is None or song[2]:
                    continue
                audio = os.path.join(root, song[1])
                if os.path.isfile(audio):
                    todo.append((txt, audio, song))

    print(f"{len(todo)} song(s) without an instrumental track")
    done = failed = 0
    for n, (txt, audio, (lines, audio_name, _, encoding)) in enumerate(todo, 1):
        out_name = os.path.splitext(audio_name)[0] + SUFFIX
        out_path = os.path.join(os.path.dirname(txt), out_name)
        print(f"[{n}/{len(todo)}] {os.path.relpath(txt, os.path.dirname(os.path.dirname(txt)))}")
        if args.dry_run:
            continue
        try:
            if not os.path.isfile(out_path):
                separate(audio, out_path, args.model, args.device)
            add_instrumental_tag(txt, lines, out_name, encoding)
            done += 1
        except (subprocess.CalledProcessError, OSError) as e:
            print(f"  failed: {e}")
            failed += 1
    if not args.dry_run:
        print(f"done: {done}, failed: {failed}")


if __name__ == "__main__":
    main()
