"""Create instrumental (vocals removed) tracks for UltraStar songs with an AI.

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

Models: with a NVIDIA GPU, the vocals Mel-Band RoFormer (roformer.py, much
cleaner than Demucs, about 25 s per song on a laptop RTX 4060; its weights,
about 900 MB, are downloaded on first use). Without one, Demucs htdemucs
(RoFormer would take about 20 minutes per song on a CPU). The model that made
each instrumental is noted in instrumentals/models.json: the Demucs ones are
made again with RoFormer when it is available.

Requirements: Python 3.9+, PyTorch and Demucs (pip install demucs), which also
reads and writes the audio files.
"""

import argparse
import json
import os
import sys
from pathlib import Path

SUFFIX = " [instrumental].mp3"
AUDIO_TAGS = (b"#AUDIO:", b"#MP3:")
BOM = b"\xef\xbb\xbf"
BITRATE = 128  # kbps: plenty for backing music, about 3.5 MB per song
EXIT_NO_DEMUCS = 3  # known by the game (UVocalSeparator)
ROFORMER = "roformer"
FALLBACK = "htdemucs"
MODELS_FILE = "models.json"  # instrumental (relative path) -> model that made it
# sent to the game (UVocalSeparator), besides 0 to 100 (% of the current song)
PROGRESS_IDLE = 101
PROGRESS_LOADING = 102
SEPARATION_SHARE = 0.88  # the rest of a song's time is the MP3 encoding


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


class Progress:
    """Tells the game how far the work is, with one byte per change: the pipe
    then holds the changes of many songs, should the game not read it."""

    def __init__(self, fd=None):
        self.fd = fd
        self.last = None

    def send(self, value):
        if self.fd is None or value == self.last:
            return
        self.last = value
        try:
            os.write(self.fd, bytes([value]))
        except OSError:  # the game has closed
            self.fd = None

    def song(self, fraction):
        self.send(int(100 * min(max(fraction, 0), 1)))


class Separator:
    """The AI model, loaded on first use."""

    def __init__(self, model, device, progress=None):
        self.progress = progress or Progress()
        # the Demucs models are cached after their first download: don't ask
        # the Hugging Face Hub for updates on every start (slow without an account)
        os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            import torch
            import demucs.api  # noqa: F401
            import demucs.audio
        except ImportError:
            print("Demucs is not installed: run  pip install demucs")
            sys.exit(EXIT_NO_DEMUCS)
        self.torch = torch
        self.audio = demucs.audio
        if not device:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        if model == "auto":
            model = ROFORMER if device.startswith("cuda") else FALLBACK
        self.model = model
        self.net = None

    def load(self):
        if self.net is not None:
            return
        self.progress.send(PROGRESS_LOADING)
        if self.model == ROFORMER:
            try:
                import roformer
                self.net = roformer.load_model(self.torch.device(self.device))
                self.samplerate = roformer.SAMPLE_RATE
                print(f"Mel-Band RoFormer loaded on {self.device}", flush=True)
                return
            except Exception as e:  # no Internet for the first download...
                print(f"Mel-Band RoFormer unavailable ({e}), using Demucs {FALLBACK}", flush=True)
                self.model = FALLBACK
        import demucs.api
        try:
            self.net = demucs.api.Separator(model=self.model, device=self.device, progress=False)
        except Exception:
            # not downloaded yet: allow the download once
            os.environ.pop("HF_HUB_OFFLINE", None)
            self.net = demucs.api.Separator(model=self.model, device=self.device, progress=False)
        self.net.update_parameter(callback=self.demucs_progress)
        self.samplerate = self.net.samplerate
        print(f"Demucs model {self.model} loaded on {self.device}", flush=True)

    def separation_progress(self, fraction):
        self.progress.song(SEPARATION_SHARE * fraction)

    def demucs_progress(self, info):
        if info["state"] == "start" and info["audio_length"]:
            done = info["segment_offset"] / info["audio_length"]
            self.separation_progress((info["model_idx_in_bag"] + done) / info["models"])

    def load_audio(self, path):
        """Stereo float tensor at the model's sample rate, read as Demucs does."""
        try:
            import sphn
            data, sr = sphn.read(str(path))
            return self.audio.convert_audio(self.torch.from_numpy(data), int(sr), self.samplerate, 2)
        except Exception:
            # FFmpeg reads more formats
            return self.audio.AudioFile(Path(path)).read(streams=0, samplerate=self.samplerate,
                                                         channels=2)

    def separate(self, audio_path, out_path):
        self.load()
        self.progress.song(0)
        wav = self.load_audio(audio_path)
        # keeping the whole song on the GPU is about 1/3 faster
        if self.device.startswith("cuda"):
            wav = wav.to(self.device)
        if self.model == ROFORMER:
            import roformer
            instrumental = wav - roformer.separate_vocals(
                self.net, wav, progress=self.separation_progress)
        else:
            _, stems = self.net.separate_tensor(wav)
            instrumental = sum(w for name, w in stems.items() if name != "vocals")
        self.separation_progress(1)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # the game must never see a half-written file
        part = out_path.with_name(out_path.name + ".part.mp3")
        try:
            # fastest MP3 preset: 3.5 s instead of 13 s per song, same bitrate
            self.audio.save_audio(instrumental.cpu(), str(part), samplerate=self.samplerate,
                                  bitrate=BITRATE, preset=7)
            try:
                os.replace(part, out_path)
            except PermissionError:
                # Windows: the game is playing the previous one; made again next time
                raise RuntimeError("the instrumental is in use, kept the previous one")
        finally:
            if part.exists():
                part.unlink()


class Models:
    """instrumentals/models.json: which model made each instrumental. Files made
    before it existed are Demucs ones."""

    def __init__(self, out_root):
        self.root = out_root
        self.path = out_root / MODELS_FILE
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def key(self, out):
        return out.relative_to(self.root).as_posix()

    def get(self, out):
        return self.data.get(self.key(out), FALLBACK)

    def set(self, out, model):
        self.data[self.key(out)] = model
        # forget the instrumentals removed by the size limit or by hand
        self.data = {k: v for k, v in self.data.items() if (self.root / k).is_file()}
        tmp = self.path.with_name(MODELS_FILE + ".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, self.path)


def needs_work(sep, models, out):
    """No instrumental yet, or a Demucs one while RoFormer is available."""
    return not out.is_file() or (sep.model == ROFORMER and models.get(out) != ROFORMER)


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


def process(sep, models, out_root, folder, max_bytes):
    done = failed = 0
    for root, audio, audio_name in find_songs(folder):
        out = output_path(out_root, root, audio_name)
        if not needs_work(sep, models, out):
            continue
        try:
            sep.load()
            # without RoFormer (first download failed), a Demucs one is kept
            if not needs_work(sep, models, out):
                continue
            print(f"separating {os.path.basename(root)}", flush=True)
            sep.separate(audio, out)
            sep.progress.song(1)
            models.set(out, sep.model)
            enforce_limit(out_root, max_bytes, out)
            done += 1
        except Exception as e:  # keep serving the next songs
            print(f"  failed: {e}", flush=True)
            failed += 1
    sep.progress.send(PROGRESS_IDLE)
    return done, failed


def pipe_lines(fd):
    """The lines read from a pipe, until it is closed.

    On Windows, a thread blocked reading a pipe blocks every other use of that
    handle, and some libraries check the standard handles while they load:
    Python then hangs in "import numpy". So the pipe is only read when it has
    data."""
    if os.name == "nt":
        import ctypes
        import msvcrt
        import time
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        FILE_TYPE_PIPE = 3
        if kernel32.GetFileType(handle) == FILE_TYPE_PIPE:
            available = wintypes.DWORD()
            pending = b""
            # fails once the game has closed its end
            while kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(available), None):
                if not available.value:
                    time.sleep(0.2)
                    continue
                pending += os.read(fd, available.value)
                *lines, pending = pending.split(b"\n")
                yield from lines
            if pending:
                yield pending
            return
    with os.fdopen(fd, "rb", closefd=False) as f:
        yield from f


def serve(args, out_root, max_bytes):
    """Worker started by the game: song folders arrive on the standard input
    (UTF-8, one per line); the most recent one is done first, since it is the
    song the player is looking at."""
    import threading

    # started without a console: everything, including the messages of the
    # libraries, goes to a log file; the game only reads the progress, on what
    # was the standard output
    out_root.mkdir(parents=True, exist_ok=True)
    log = open(out_root / "separator.log", "w", encoding="utf-8", buffering=1)
    progress = Progress(os.dup(1))
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    sys.stdout = sys.stderr = log

    queue = []
    cond = threading.Condition()
    closed = [False]

    def read_requests():
        for raw in pipe_lines(sys.stdin.fileno()):  # ends when the game closes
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

    # PyTorch is imported here, the model is loaded by the first song that needs it
    sep = Separator(args.model, args.device, progress)
    models = Models(out_root)
    threading.Thread(target=read_requests, daemon=True).start()
    while True:
        with cond:
            while not queue and not closed[0]:
                cond.wait()
            if not queue:
                return
            folder = queue.pop()  # newest first
        process(sep, models, out_root, folder, max_bytes)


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
    parser.add_argument("--model", default="auto",
                        help="roformer (Mel-Band RoFormer), a Demucs model (htdemucs, "
                             "htdemucs_ft), or auto (default): roformer on a NVIDIA GPU, "
                             "htdemucs otherwise")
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
    sep = Separator(args.model, args.device)
    models = Models(out_root)
    songs = [s for f in args.folders for s in find_songs(f)
             if needs_work(sep, models, output_path(out_root, s[0], s[2]))]
    print(f"{len(songs)} song(s) to process with {sep.model}, saved in {out_root}")
    if args.dry_run:
        for root, _, _ in songs:
            print(f"  {os.path.basename(root)}")
        return
    done = failed = 0
    for folder in args.folders:
        d, f = process(sep, models, out_root, folder, max_bytes)
        done += d
        failed += f
    print(f"done: {done}, failed: {failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
