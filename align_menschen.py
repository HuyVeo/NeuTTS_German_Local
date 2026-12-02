#!/usr/bin/env python3
"""
Tạo word-level timestamps cho toàn bộ cặp (.mp3, .txt) trong Menschen_A1_1_KB_Audio.
Sử dụng mô hình Whisper đã cache cục bộ trên GPU (nếu có) để lấy timestamp từng từ,
sau đó đối chiếu (align) chính xác lên từng từ trong file .txt gốc của người dùng.
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
AUDIO_ROOT = BASE_DIR / "Menschen_A1_1_KB_Audio"
TEXT_DIR = AUDIO_ROOT / "text"
TS_DIR = AUDIO_ROOT / "timestamps"


def ensure_ffmpeg() -> str:
    """Đảm bảo có ffmpeg trong PATH và trả về đường dẫn executable."""
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg
        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        d = "/tmp/ffbin"
        os.makedirs(d, exist_ok=True)
        link = os.path.join(d, "ffmpeg")
        if not os.path.exists(link):
            os.symlink(ff_exe, link)
        if d not in os.environ.get("PATH", ""):
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
        return ff_exe
    except ImportError as exc:
        raise RuntimeError("Thiếu ffmpeg và imageio-ffmpeg") from exc


def get_audio_duration(mp3_path: Path, ffmpeg_exe: str) -> float:
    """Đọc thời lượng audio (giây) bằng ffmpeg."""
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-i", str(mp3_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
        if m:
            h, mins, secs = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return round(h * 3600 + mins * 60 + secs, 3)
    except Exception:
        pass
    return 0.0


def norm_token(text: str) -> str:
    """Chuẩn hóa token tiếng Đức để so khớp text."""
    t = text.lower().strip()
    t = t.replace("ß", "ss")
    t = re.sub(r"[^\w]", "", t, flags=re.UNICODE)
    return t


def split_into_sentences(tokens: list[str], max_words_soft: int = 24) -> list[list[int]]:
    """
    Gom danh sách chỉ số token thành các câu tự nhiên giống thẻ hiển thị Shadowing.
    - Ngắt ở cuối câu (. ! ? …) trừ trường hợp số thập phân/giờ (14.04) hoặc số thứ tự ngắn.
    - Nếu đoạn quá dài (> max_words_soft từ mà chưa có dấu kết câu), ngắt nhẹ ở dấu phẩy để thẻ không quá dài.
    """
    if not tokens:
        return []

    sentences: list[list[int]] = []
    current: list[int] = []

    for idx, tok in enumerate(tokens):
        current.append(idx)
        stripped = tok.strip()
        is_end_punct = bool(re.search(r'[.!?…]["»”)\]]*$', stripped))

        # Tránh ngắt nhầm tại giờ/số kiểu "14.04" hoặc "1." đứng trước từ thường ngắn
        if is_end_punct:
            if re.match(r"^\d{1,2}\.$", stripped) and idx + 1 < len(tokens):
                # Ví dụ "14." hoặc "1." ở giữa câu ngày tháng
                next_tok = tokens[idx + 1]
                if next_tok and next_tok[0].islower():
                    is_end_punct = False
            if re.match(r"^(z\.B\.|u\.a\.|bzw\.|ca\.|Nr\.|Dr\.|Prof\.|Hr\.|Fr\.)$", stripped, re.IGNORECASE):
                is_end_punct = False

        if is_end_punct:
            sentences.append(current)
            current = []
        elif len(current) >= max_words_soft and stripped.endswith(","):
            sentences.append(current)
            current = []

    if current:
        sentences.append(current)
    return sentences


def distribute_interval(tokens: list[str], start_t: float, end_t: float) -> list[tuple[float, float]]:
    """Phân bổ thời gian [start_t, end_t] theo độ dài ký tự của từng token."""
    n = len(tokens)
    if n == 0:
        return []
    span = max(0.05 * n, end_t - start_t)
    weights = [max(2, len(norm_token(tok)) or 2) for tok in tokens]
    total_w = sum(weights)
    out = []
    cursor = start_t
    for w in weights:
        dur = span * (w / total_w)
        nxt = cursor + dur
        out.append((round(cursor, 3), round(nxt, 3)))
        cursor = nxt
    return out


def align_tokens_to_asr(
    txt_tokens: list[str],
    asr_chunks: list[dict],
    duration: float,
) -> list[dict]:
    """
    Khớp danh sách token trong file .txt với word timestamps từ Whisper.
    Đảm bảo:
    - Giữ nguyên 100% chữ trong file .txt gốc.
    - Mọi từ đều có (start, end) đơn điệu tăng và hợp lệ.
    """
    if not txt_tokens:
        return []

    # Chuẩn hóa danh sách từ ASR
    asr_words: list[dict] = []
    prev_t = 0.0
    for ch in asr_chunks:
        raw_w = str(ch.get("text", "")).strip()
        if not raw_w:
            continue
        ts = ch.get("timestamp") or (None, None)
        s = ts[0] if ts[0] is not None else prev_t
        e = ts[1] if ts[1] is not None else (duration if duration > s else s + 0.35)
        s = max(prev_t, float(s))
        e = max(s + 0.04, float(e))
        # Nếu 1 từ bị kéo dài bất thường do khoảng lặng dài ở giữa (ví dụ tiếng chuông 10s),
        # giữ khoảng hiển thị từ tối đa hợp lý để ô vuông không đứng yên quá lâu.
        if e - s > 2.8:
            e = s + min(1.8, max(0.7, 0.14 * len(raw_w)))
        asr_words.append({"norm": norm_token(raw_w), "start": s, "end": e})
        prev_t = max(prev_t, e)

    if not asr_words:
        total_dur = duration if duration > 0 else max(1.0, len(txt_tokens) * 0.45)
        spans = distribute_interval(txt_tokens, 0.0, total_dur)
        return [
            {"word": tok, "start": s, "end": e}
            for tok, (s, e) in zip(txt_tokens, spans)
        ]

    txt_norms = [norm_token(t) for t in txt_tokens]
    asr_norms = [w["norm"] for w in asr_words]

    matcher = difflib.SequenceMatcher(None, txt_norms, asr_norms, autojunk=False)
    aligned: list[tuple[float, float] | None] = [None] * len(txt_tokens)

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                aw = asr_words[j1 + k]
                aligned[i1 + k] = (aw["start"], aw["end"])
        elif tag == "replace":
            seg_start = asr_words[j1]["start"]
            seg_end = asr_words[j2 - 1]["end"]
            spans = distribute_interval(txt_tokens[i1:i2], seg_start, seg_end)
            for k, sp in enumerate(spans):
                aligned[i1 + k] = sp

    # Điền các đoạn 'delete' (chữ có trong .txt nhưng ASR bỏ qua) bằng nội suy tuyến tính
    total_dur = duration if duration > 0 else max(asr_words[-1]["end"], len(txt_tokens) * 0.4)
    idx = 0
    while idx < len(aligned):
        if aligned[idx] is not None:
            idx += 1
            continue
        gap_start_idx = idx
        while idx < len(aligned) and aligned[idx] is None:
            idx += 1
        gap_end_idx = idx  # exclusive

        t_left = aligned[gap_start_idx - 1][1] if gap_start_idx > 0 else 0.0
        t_right = aligned[gap_end_idx][0] if gap_end_idx < len(aligned) else total_dur
        if t_right <= t_left:
            t_right = t_left + 0.25 * (gap_end_idx - gap_start_idx)

        spans = distribute_interval(txt_tokens[gap_start_idx:gap_end_idx], t_left, t_right)
        for k, sp in enumerate(spans):
            aligned[gap_start_idx + k] = sp

    # Đảm bảo đơn điệu nghiêm ngặt
    result = []
    last_end = 0.0
    for tok, span in zip(txt_tokens, aligned):
        assert span is not None
        s, e = span
        s = max(last_end, round(float(s), 3))
        e = max(s + 0.04, round(float(e), 3))
        if duration > 0:
            s = min(s, max(0.0, duration - 0.04))
            e = min(e, duration)
            e = max(s + 0.03, e)
        result.append({"word": tok, "start": round(s, 3), "end": round(e, 3)})
        last_end = s
    return result


def build_payload(
    stem: str,
    mp3_path: Path,
    txt_path: Path,
    asr_chunks: list[dict],
    duration: float,
    method: str,
) -> dict:
    """Tạo cấu trúc JSON chuẩn cho frontend shadowing."""
    raw_text = txt_path.read_text(encoding="utf-8").strip()
    tokens = raw_text.split()
    aligned_words = align_tokens_to_asr(tokens, asr_chunks, duration)
    sentence_groups = split_into_sentences(tokens)

    sentences = []
    for s_idx, word_indices in enumerate(sentence_groups):
        s_words = []
        for wi in word_indices:
            w = aligned_words[wi]
            s_words.append({
                "index": wi,
                "text": w["word"],
                "start": w["start"],
                "end": w["end"],
            })
        if not s_words:
            continue
        sentences.append({
            "id": s_idx,
            "text": " ".join(w["text"] for w in s_words),
            "start": s_words[0]["start"],
            "end": s_words[-1]["end"],
            "words": s_words,
        })

    return {
        "id": stem,
        "audio_file": mp3_path.name,
        "text_file": txt_path.name,
        "duration": round(duration, 3),
        "alignment_method": method,
        "source_mtime": txt_path.stat().st_mtime,
        "raw_text": raw_text,
        "sentences": sentences,
    }


def main():
    parser = argparse.ArgumentParser(description="Align MP3 & TXT files for word-by-word shadowing.")
    parser.add_argument("--force", action="store_true", help="Chạy lại cả những file đã có JSON")
    parser.add_argument("--only", type=str, default="", help="Chỉ xử lý 1 tên file (stem hoặc substring)")
    parser.add_argument("--batch-size", type=int, default=1, help="Batch size cho Whisper pipeline (mac dinh 1 de tranh tran VRAM khi tinh word timestamps)")
    args = parser.parse_args()

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    ffmpeg_exe = ensure_ffmpeg()
    TS_DIR.mkdir(parents=True, exist_ok=True)

    mp3_files = sorted(AUDIO_ROOT.glob("*.mp3"))
    pairs: list[tuple[Path, Path, Path]] = []
    for mp3 in mp3_files:
        if args.only and args.only.lower() not in mp3.stem.lower():
            continue
        txt = TEXT_DIR / f"{mp3.stem}.txt"
        if not txt.exists():
            continue
        out_json = TS_DIR / f"{mp3.stem}.json"
        if not args.force and out_json.exists() and out_json.stat().st_size > 0:
            try:
                existing = json.loads(out_json.read_text(encoding="utf-8"))
                if (
                    existing.get("alignment_method") == "whisper_word"
                    and abs(existing.get("source_mtime", 0) - txt.stat().st_mtime) < 0.01
                ):
                    continue
            except Exception:
                pass
        pairs.append((mp3, txt, out_json))

    if not pairs:
        print("Tat ca file da duoc align.")
        return

    import torch
    from transformers import pipeline

    cuda = torch.cuda.is_available()
    print(f"Device: {torch.cuda.get_device_name(0) if cuda else 'CPU'} | Files to align: {len(pairs)}")

    t_load = time.time()
    pipe = pipeline(
        "automatic-speech-recognition",
        model="primeline/whisper-large-v3-turbo-german",
        dtype=torch.float16 if cuda else torch.float32,
        device="cuda:0" if cuda else "cpu",
        chunk_length_s=30,
        batch_size=args.batch_size,
        ignore_warning=True,
    )
    print(f"Whisper model ready in {time.time() - t_load:.2f}s")

    for i, (mp3, txt, out_json) in enumerate(pairs, 1):
        t0 = time.time()
        dur = get_audio_duration(mp3, ffmpeg_exe)
        try:
            res = pipe(
                str(mp3),
                return_timestamps="word",
                generate_kwargs={
                    "language": "de",
                    "task": "transcribe",
                    "condition_on_prev_tokens": False,
                },
            )
            chunks = res.get("chunks", [])
            payload = build_payload(mp3.stem, mp3, txt, chunks, dur, method="whisper_word")
            out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(
                f"[{i}/{len(pairs)}] {mp3.name} -> {len(payload['sentences'])} cau, "
                f"{sum(len(s['words']) for s in payload['sentences'])} tu ({time.time() - t0:.2f}s)"
            )
        except Exception as exc:
            print(f"[{i}/{len(pairs)}] LOI {mp3.name}: {exc}", file=sys.stderr)
        finally:
            if cuda:
                torch.cuda.empty_cache()


if __name__ == "__main__":
    main()
