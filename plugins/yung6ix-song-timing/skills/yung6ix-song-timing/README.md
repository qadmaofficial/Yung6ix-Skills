# Yung6ix Song Timing: a skill for Claude Code

Gives Claude measured song times instead of guesses: exact length, when every lyric line and word is sung, tempo and beats. Makes SRT and LRC captions and an isolated vocal. Runs on your computer, with no API key.

## Install

1. Unzip, and move the `yung6ix-song-timing` folder into `~/.claude/skills/` (create it if needed).
2. Start a new Claude Code session (terminal, or the Code tab in the Claude desktop app).
3. Say: "Time this song", and give the audio file and the lyrics.

The first run asks to download about 2 GB of free tools. You need about 4 GB of free space, and either [uv](https://docs.astral.sh/uv/) or Python 3.10 to 3.12.

## Good to know

- Tested on an Apple Silicon Mac. Windows and Linux should work but are untested. Intel Macs are not supported.
- Made for Claude Code, not regular Claude chat.
- Works from audio or video files, not links. Use music you have the rights to.
- On a test track of clear computer-spoken words over music, line starts were within 0.03 s. Real singing and rap will be looser; unsure lines are marked CHECK.

Uses Demucs, wav2vec 2.0 (torchaudio), faster-whisper, librosa and FFmpeg, each under its own license.

## License

MIT, copyright (c) 2026 Yung6ix. See LICENSE.
