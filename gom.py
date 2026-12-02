#!/usr/bin/env python3
"""Gom tat ca file .txt trong thu muc Audio vao thu muc con text."""
import shutil
from pathlib import Path

SRC = Path("/home/huyveo/NeuTTS_German_Local/Menschen_A1_1_KB_Audio")
DST = SRC / "text"

DST.mkdir(parents=True, exist_ok=True)

moved = 0
for f in SRC.glob("*.txt"):
    if f.is_file():
        shutil.move(str(f), DST / f.name)
        moved += 1

print(f"Da gom {moved} file .txt vao {DST}")
