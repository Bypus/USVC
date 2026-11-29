# Vocal separator

Creates high-quality instrumental tracks (vocals removed) for your songs with
the [Demucs](https://github.com/facebookresearch/demucs) AI model, and adds the
`#INSTRUMENTAL` tag to each song so the game uses them.

Demucs is a separate install (Python and PyTorch, about 2 GB), so the game
itself stays light. Songs that are not processed still get the game's live
vocal filter, which is lighter but less clean.

## Install

1. Install Python 3.9 or newer.
2. `pip install demucs`

## Use

```
python usvc_separate.py "C:/path/to/songs"
```

- Only songs without an `#INSTRUMENTAL` track are processed. You can stop it
  and run it again later: finished songs are skipped.
- For each song it writes `<audio name> [instrumental].mp3` next to the song
  and keeps a copy of the original `.txt` as `.txt.bak`.
- `--dry-run` lists the songs without changing anything.
- `--model htdemucs_ft` gives slightly better results, about 4 times slower.
- A NVIDIA GPU takes a few seconds per song; on a CPU count about a minute.
- If your songs are under `C:\Program Files`, run the command prompt as
  administrator, or Windows will refuse to write the files.

## In the game

Lower **Vocals volume** in the sound options (or press **K** while singing to
switch between 0 % and 100 %). Songs with an instrumental track switch to it;
the others use the live vocal filter.
