"""Moi file mp3 -> 1 file .txt cung ten, nam canh file mp3."""
import os
import shutil
import sys
from pathlib import Path

# --- ffmpeg: dung ban he thong, neu khong co thi dung imageio-ffmpeg ---
if not shutil.which("ffmpeg"):
    try:
        import imageio_ffmpeg
        d = "/tmp/ffbin"
        os.makedirs(d, exist_ok=True)
        link = os.path.join(d, "ffmpeg")
        if not os.path.exists(link):
            os.symlink(imageio_ffmpeg.get_ffmpeg_exe(), link)
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    except ImportError:
        sys.exit("Thieu ffmpeg: sudo apt install -y ffmpeg  (hoac uv add imageio-ffmpeg)")

import torch
from transformers import pipeline

SRC = Path("/home/huyveo/NeuTTS_German_Local/Menschen_A1_1_KB_Audio")
MODEL = "primeline/whisper-large-v3-turbo-german"
BATCH_SIZE = 8  # giam xuong 4 neu het VRAM

cuda = torch.cuda.is_available()
print("GPU:", torch.cuda.get_device_name(0) if cuda else "khong co, chay CPU")

pipe = pipeline(
    "automatic-speech-recognition",
    model=MODEL,
    torch_dtype=torch.float16 if cuda else torch.float32,
    device="cuda:0" if cuda else "cpu",
    chunk_length_s=30,
    batch_size=BATCH_SIZE,
)

files = sorted(SRC.rglob("*.mp3"))
print(f"Tim thay {len(files)} file mp3")

for i, f in enumerate(files, 1):
    out = f.with_suffix(".txt")
    if out.exists() and out.stat().st_size > 0:  # bo qua file da lam
        continue
    try:
        res = pipe(
            str(f),
            return_timestamps=True,
            generate_kwargs={
                "language": "de",
                "task": "transcribe",
                "condition_on_prev_tokens": False,
            },
        )
        out.write_text(res["text"].strip(), encoding="utf-8")
        print(f"[{i}/{len(files)}] {f.name} -> {out.name}")
    except Exception as e:
        print(f"[{i}/{len(files)}] LOI {f.name}: {e}", file=sys.stderr)

print("Xong")