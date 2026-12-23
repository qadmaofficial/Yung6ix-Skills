"""Launcher. `run.py --setup` installs the tools once; otherwise passes everything to song_timing.py."""
import os, shutil, subprocess, sys
from pathlib import Path

HOME = Path(os.environ.get("SONG_TIMING_HOME", Path.home() / ".cache" / "song-timing"))
VENV = HOME / "venv"; READY = HOME / ".ready"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PKGS = ["torch==2.8.0", "torchaudio==2.8.0", "numpy<2.3", "librosa", "soundfile", "demucs", "faster-whisper", "imageio-ffmpeg"]

def setup():
    HOME.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(HOME).free < 4e9: sys.exit("Needs about 4 GB of free disk space.")
    uv = shutil.which("uv")
    if uv:
        subprocess.run([uv, "venv", "--allow-existing", "--python", "3.12", str(VENV)], check=True)
        subprocess.run([uv, "pip", "install", "--python", str(PY), *PKGS], check=True)
    elif (3, 10) <= sys.version_info[:2] <= (3, 12):
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        subprocess.run([str(PY), "-m", "pip", "install", *PKGS], check=True)
    else:
        sys.exit("Install uv first (https://docs.astral.sh/uv/) or run this with Python 3.10 to 3.12.")
    subprocess.run([str(PY), "-c", "import torch, torchaudio, librosa, soundfile, demucs, faster_whisper, imageio_ffmpeg"], check=True)
    READY.write_text("ok"); print("Setup finished. Speech and vocal models (about 1 GB) download on the first song.")

if "--setup" in sys.argv: setup()
elif not (READY.exists() and PY.exists()): sys.exit("Not set up yet. Run: python3 run.py --setup")
else: sys.exit(subprocess.run([str(PY), str(Path(__file__).with_name("song_timing.py")), *sys.argv[1:]]).returncode)
