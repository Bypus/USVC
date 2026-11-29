# AI vocal removal (optional)

The game can make high-quality instrumental tracks (vocals removed) with the
[Demucs](https://github.com/facebookresearch/demucs) AI model, on demand.
It is optional and off by default: without it, the game's lighter live vocal
filter is used. In the Windows installer it is the unchecked "AI vocal
removal (optional)" component.

Your song folders are only read, never changed: the instrumentals are saved
in the game's own `instrumentals` folder, kept under **5 GB** (the
instrumentals sung the longest time ago are deleted first). Delete that folder
to undo everything.

## Install (once)

On Windows, the installer's "AI vocal removal (optional)" component does it
for you (Python 3.12 via winget if missing, PyTorch with CUDA when a NVIDIA
card is found, Demucs; about 2.5 GB). It can be run again by hand:
`powershell -ExecutionPolicy Bypass -File game/resources/vocal-separator/install_prerequisites.ps1`

By hand, or on Linux and macOS:

1. Install Python 3.9 or newer.
2. For a NVIDIA GPU (a few seconds per song instead of about a minute):
   `pip install torch --index-url https://download.pytorch.org/whl/cu124`
3. `pip install demucs`

The AI model is downloaded on first use, then used offline (no Hugging Face
account needed).

## In the game

1. Options > Sound > **AI vocal removal**: On.
2. Lower **Vocals volume** (or press **K** while singing to switch between
   0 % and 100 %).

Each time you stop on a song in the song list, the game makes its instrumental
in the background (`game/resources/vocal-separator/usvc_separate.py --serve`,
which keeps the model loaded: about 5 to 10 seconds per song on a RTX 4060).
If it isn't ready when the song starts, the live filter is used that time.
Messages go to `instrumentals/separator.log`.

## By hand (optional)

To prepare many songs at once:

```
python game/resources/vocal-separator/usvc_separate.py --game "C:/path/to/game" "C:/path/to/songs"
```

- `--game` is the folder that holds the game's `config.ini`: the game folder
  for a portable copy, `%APPDATA%\ultrastardx` for an installed one.
- Finished songs are skipped, so it can be stopped and run again.
- `--dry-run` lists the songs without creating anything.
- `--max-gb` changes the size limit (default 5).
