"""Regenerate the synthetic technician notes with text-to-speech (macOS `say`).

Every note is fictional: synthetic tickets, synthetic devices, fake password.
Usage: python samples/generate_audio.py
"""
import json
import subprocess
from pathlib import Path

AUDIO = Path(__file__).parent / "audio"
VOICE = "Samantha"

for entry in json.loads((AUDIO / "manifest.json").read_text()):
    out = AUDIO / entry["file"]
    subprocess.run(
        ["say", "-v", VOICE, "-r", "175", "--file-format=WAVE", "--data-format=LEI16@16000", "-o", str(out), entry["transcript"]],
        check=True,
    )
    print("wrote", out.name)
