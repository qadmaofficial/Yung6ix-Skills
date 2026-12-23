---
name: yung6ix-song-timing
license: MIT
description: Listen to a song and measure it exactly - true length, when each lyric line and word is sung, tempo and beat times - from an audio or video file on this computer. Use for lyric videos, captions, SRT or LRC files, beat-synced cuts, isolating vocals, or any question about when something happens in a song. Use this instead of estimating timestamps.
---

# Song timing

Everything is measured on the user's computer; the song is not uploaded. Never estimate a song time yourself; run the script and quote its output.

In the commands below, SKILL_DIR is the folder containing this file. On Windows use `python` instead of `python3`.

## First time only

If a run says "Not set up yet", tell the user it downloads about 2 GB of free tools and models (more on Linux) and get their OK, then:

```bash
python3 "SKILL_DIR/scripts/run.py" --setup
```

## Run

```bash
python3 "SKILL_DIR/scripts/run.py" "SONG.wav" --lyrics "LYRICS.txt" --out "song-timing/SONG-NAME"
```

- Input: WAV, MP3, M4A or a video file, not a web link. Prefer the original master.
- `--lyrics`: a .txt file, one sung line per row, repeats written out in full (.rtf and .docx also work on a Mac). Section headings are ignored. Ask the user for the real lyrics.
- Without `--lyrics` it writes `draft_lyrics.txt` by ear. Rap, slang and accents often come out wrong: say it is a draft, get it corrected, then rerun with it. Reruns in the same folder are much faster.
- Lyric timing expects words in the Latin alphabet and is tuned for English. For the draft in another language add e.g. `--language es`, and tell the user timing is less certain.
- `--say "2nite=tonight"` when a word is sung differently from its spelling (repeatable).
- `--bpm 90` if the tempo is known. `--frames` on a video saves the picture at each line start; read those images.
- Run songs one at a time.

## Output (in the `--out` folder)

`report.txt` (read first), `timing.json` (lines, words, beats), `lyrics.srt`, `lyrics.lrc`, `vocals.flac` (isolated vocal).

## Before reporting

1. Give the measured length first.
2. List every `CHECK` line and every "Vocal with no lyric" range for the user to check by ear. Never present those as certain.
3. Tempo may be felt at half or double. Which beat is the "1" of the bar is not measured.
4. "Tempo varies or grid unclear" (normal on short clips) means the beats are not reliable.
5. This measures timing. It does not judge mood, genre, melody or quality; do not claim it does.
