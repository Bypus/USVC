"""Create instrumental (vocals removed) tracks for UltraStar songs with Demucs.

Optional AI part of the game (Options > Sound > AI vocal removal). Song
folders are only read, never changed: the music without the vocals is saved
in the game's user folder (the one that holds config.ini) as
  instrumentals/<song folder>/<audio name> [instrumental].mp3
where the game finds it. Delete the "instrumentals" folder to undo everything.
The folder is kept under a size limit (5 GB by default): the instrumentals of
the songs sung the longest time ago are deleted first.

The game starts this script with --serve: the AI model is loaded once, then
the song folders to process are read from the standard input, one per line.
It can also be run by hand on whole folders:
  python vocal_separator.py --game "C:/path/to/game" "C:/path/to/songs" [--dry-run]

Requirements: Python 3.9+ and Demucs (pip install demucs). A NVIDIA GPU makes
it much faster (a few seconds per song instead of about a minute).
"""

import argparse
import os
import sys
from pathlib import Path

SUFFIX = " [instrumental].mp3"
AUDIO_TAGS = (b"#AUDIO:", b"#MP3:")
BOM = b"\xef\xbb\xbf"
BITRATE = 128  # kbps: plenty for backing music, about 3.5 MB per song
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


def find_songs(folder):
    """(song folder, audio path, audio name) of the songs without instrumental."""
    songs = []
    for root, _, files in os.walk(folder):
        for name in files:
            if not name.lower().endswith(".txt"):
                continue
            song = read_song(os.path.join(root, name))
            if song is None or song[1]:
                continue
            audio = os.path.join(root, song[0])
            if os.path.isfile(audio):
                songs.append((root, audio, song[0]))
    return songs


def output_path(out_root, root, audio_name):
    return out_root / os.path.basename(root) / (os.path.splitext(audio_name)[0] + SUFFIX)


class Separator:
    """The Demucs model, loaded once."""

    def __init__(self, model, device):
        # the model is cached after its first download: don't ask the
        # Hugging Face Hub for updates on every start (slow without an account)
        os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            import torch
            import demucs.api
            import demucs.audio
        except ImportError:
            print("Demucs is not installed: run  pip install demucs")
            sys.exit(EXIT_NO_DEMUCS)
        self.torch = torch
        self.save_audio = demucs.audio.save_audio
        if not device:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        try:
            self.sep = demucs.api.Separator(model=model, device=device, progress=False)
        except Exception:
            # not downloaded yet: allow the download once
            del os.environ["HF_HUB_OFFLINE"]
            self.sep = demucs.api.Separator(model=model, device=device, progress=False)
        print(f"Demucs model {model} loaded on {device}", flush=True)

    def separate(self, audio_path, out_path):
        wav = self.sep._load_audio(Path(audio_path))
        # keeping the whole song on the GPU is about 1/3 faster
        if self.device == "cuda":
            wav = wav.to(self.device)
        _, stems = self.sep.separate_tensor(wav)
        instrumental = sum(w for name, w in stems.items() if name != "vocals")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # the game must never see a half-written file
        part = out_path.with_name(out_path.name + ".part.mp3")
        # fastest MP3 preset: 3.5 s instead of 13 s per song, same bitrate
        self.save_audio(instrumental.cpu(), str(part), samplerate=self.sep.samplerate,
                        bitrate=BITRATE, preset=7)
        os.replace(part, out_path)


def enforce_limit(out_root, max_bytes, keep):
    """Deletes the least recently used instrumentals above the size limit.
    The game updates a file's date each time it is sung."""
    # not rglob("*" + SUFFIX): its [] would be read as a pattern
    files = [p for p in out_root.rglob("*.mp3") if p.name.endswith(SUFFIX) and p.is_file()]
    total = sum(p.stat().st_size for p in files)
    for p in sorted(files, key=lambda p: p.stat().st_mtime):
        if total <= max_bytes:
            break
        if p == keep:
            continue
        total -= p.stat().st_size
        p.unlink()
        try:
            p.parent.rmdir()  # only if empty
        except OSError:
            pass
        print(f"size limit: removed {p.parent.name}", flush=True)


def process(sep, out_root, folder, max_bytes):
    done = failed = 0
    for root, audio, audio_name in find_songs(folder):
        out = output_path(out_root, root, audio_name)
        if out.is_file():
            continue
        print(f"separating {os.path.basename(root)}", flush=True)
        try:
            sep.separate(audio, out)
            enforce_limit(out_root, max_bytes, out)
            done += 1
        except Exception as e:  # keep serving the next songs
            print(f"  failed: {e}", flush=True)
            failed += 1
    return done, failed


def serve(args, out_root, max_bytes):
    """Worker started by the game: song folders arrive on the standard input
    (UTF-8, one per line); the most recent one is done first, since it is the
    song the player is looking at."""
    import threading

    # started without a console: everything, including the messages of the
    # libraries, goes to a log file (the game never reads the pipes)
    out_root.mkdir(parents=True, exist_ok=True)
    log = open(out_root / "separator.log", "w", encoding="utf-8", buffering=1)
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    sys.stdout = sys.stderr = log

    queue = []
    cond = threading.Condition()
    closed = [False]

    def read_requests():
        for raw in sys.stdin.buffer:  # ends when the game closes
            folder = raw.decode("utf-8", errors="replace").strip()
            if folder:
                with cond:
                    if folder in queue:
                        queue.remove(folder)
                    queue.append(folder)
                    cond.notify()
        with cond:
            # the game closed: finish the current song only
            queue.clear()
            closed[0] = True
            cond.notify()

    threading.Thread(target=read_requests, daemon=True).start()
    sep = Separator(args.model, args.device)
    while True:
        with cond:
            while not queue and not closed[0]:
                cond.wait()
            if not queue:
                return
            folder = queue.pop()  # newest first
        process(sep, out_root, folder, max_bytes)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="*", help="song folders to scan")
    parser.add_argument("--game", required=True,
                        help="the game's user folder, the one that holds config.ini "
                             "(the game folder, or %%APPDATA%%/ultrastardx when installed)")
    parser.add_argument("--serve", action="store_true",
                        help="read song folders from the standard input (used by the game)")
    parser.add_argument("--max-gb", type=float, default=5,
                        help="size limit of the instrumentals folder (default 5 GB)")
    parser.add_argument("--model", default="htdemucs",
                        help="Demucs model (htdemucs, or htdemucs_ft: better, 4x slower)")
    parser.add_argument("--device", help="cuda or cpu (default: automatic)")
    parser.add_argument("--dry-run", action="store_true",
                        help="only list the songs that would be processed")
    args = parser.parse_args()

    game = Path(args.game)
    out_root = game / "instrumentals"
    max_bytes = int(args.max_gb * 1024 ** 3)

    if args.serve:
        serve(args, out_root, max_bytes)
        return

    # song names may not fit the console's code page (Windows)
    sys.stdout.reconfigure(errors="replace")
    if not (game / "config.ini").is_file():
        print(f"warning: no config.ini in {game}, is it the right folder?")
    songs = [s for f in args.folders for s in find_songs(f)
             if not output_path(out_root, s[0], s[2]).is_file()]
    print(f"{len(songs)} song(s) to process, saved in {out_root}")
    if args.dry_run:
        for root, _, _ in songs:
            print(f"  {os.path.basename(root)}")
        return
    sep = Separator(args.model, args.device)
    done = failed = 0
    for folder in args.folders:
        d, f = process(sep, out_root, folder, max_bytes)
        done += d
        failed += f
    print(f"done: {done}, failed: {failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
