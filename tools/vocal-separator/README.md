# Vocal separator

Creates high-quality instrumental tracks (vocals removed) for your songs with
the [Demucs](https://github.com/facebookresearch/demucs) AI model. Your song
folders are only read, never changed: the instrumentals are saved in the
game's own `instrumentals` folder, where the game finds them. Delete that
folder to undo everything.

Demucs is a separate install (Python and PyTorch, about 2 GB), so the game
itself stays light. Songs that are not processed still get the game's live
vocal filter, which is lighter but less clean.

## Install

1. Install Python 3.9 or newer.
2. `pip install demucs`

## Use

```
python usvc_separate.py --game "C:/path/to/game" "C:/path/to/songs"
```

- `--game` is the folder that holds the game's `config.ini`: the game folder
  for a portable copy, `%APPDATA%\ultrastardx` for an installed one.
- Each song gets `instrumentals/<song folder>/<audio name> [instrumental].mp3`
  in that folder.
- Only songs without an `#INSTRUMENTAL` track are processed. You can stop it
  and run it again later: finished songs are skipped.
- `--dry-run` lists the songs without creating anything.
- `--model htdemucs_ft` gives slightly better results, about 4 times slower.
- A NVIDIA GPU takes a few seconds per song; on a CPU count about a minute.

## In the game

Lower **Vocals volume** in the sound options (or press **K** while singing to
switch between 0 % and 100 %). Songs with an instrumental track switch to it;
the others use the live vocal filter.
