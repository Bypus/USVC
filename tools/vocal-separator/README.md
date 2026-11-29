# Vocal separator

The game can make high-quality instrumental tracks (vocals removed) with the
[Demucs](https://github.com/facebookresearch/demucs) AI model, on demand.
Your song folders are only read, never changed: the instrumentals are saved
in the game's own `instrumentals` folder. Delete that folder to undo
everything.

Demucs is a separate install (Python and PyTorch, about 2 GB), so the game
itself stays light. Without it, the game's live vocal filter is used.

## Install (once)

1. Install Python 3.9 or newer.
2. For a NVIDIA GPU (a few seconds per song instead of about a minute):
   `pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124`
3. `pip install demucs`

## In the game

Lower **Vocals volume** in the sound options (or press **K** while singing to
switch between 0 % and 100 %). Then, each time you stop on a song in the song
list, the game makes its instrumental in the background
(`game/resources/vocal-separator/usvc_separate.py`). It is usually ready before
the song starts; otherwise that time the live filter is used, and the next
time the instrumental.

Nothing is made while Vocals volume is at 100 %.

## By hand (optional)

To prepare many songs at once:

```
python game/resources/vocal-separator/usvc_separate.py --game "C:/path/to/game" "C:/path/to/songs"
```

- `--game` is the folder that holds the game's `config.ini`: the game folder
  for a portable copy, `%APPDATA%\ultrastardx` for an installed one.
- Finished songs are skipped, so it can be stopped and run again.
- `--dry-run` lists the songs without creating anything.
- `--model htdemucs_ft` gives slightly better results, about 4 times slower.
