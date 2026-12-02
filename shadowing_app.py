#!/usr/bin/env python3
"""
Web Server luyện Shadowing đồng bộ từng từ (Word-by-word Box Highlighting)
cho bộ audio + transcript trong Menschen_A1_1_KB_Audio.
"""
import json
import re
import sys
from pathlib import Path
from flask import Flask, jsonify, render_template, request, send_from_directory, abort
from flask_cors import CORS

from align_menschen import (
    AUDIO_ROOT,
    TEXT_DIR,
    TS_DIR,
    build_payload,
    ensure_ffmpeg,
    get_audio_duration,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

APP_DIR = Path(__file__).resolve().parent
VI_DIR = AUDIO_ROOT / "vi"
VI_DIR.mkdir(parents=True, exist_ok=True)
TS_DIR.mkdir(parents=True, exist_ok=True)

FFMPEG_EXE = ensure_ffmpeg()

app = Flask(
    __name__,
    static_folder=str(APP_DIR / "static"),
    template_folder=str(APP_DIR / "templates"),
)
CORS(app)


def natural_track_sort_key(stem: str) -> tuple:
    """Sắp xếp tự nhiên: Intro trước, Lektion 1..12, rồi Modul 1..4."""
    if stem.lower() == "intro":
        return (0, 0, 0, "", 0)
    m = re.match(r"^Lektion\s+(\d+),\s*(\d+)([a-zA-Z]*)(?:[_\s]+(\d+))?$", stem, re.IGNORECASE)
    if m:
        lek = int(m.group(1))
        num = int(m.group(2))
        sub = m.group(3).lower()
        extra = int(m.group(4)) if m.group(4) else 0
        return (1, lek, num, sub, extra)
    m_mod = re.match(r"^Modul\s+(\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m_mod:
        return (2, int(m_mod.group(1)), 0, m_mod.group(2).lower(), 0)
    return (3, 0, 0, stem.lower(), 0)


def parse_track_meta(stem: str) -> tuple[str, str]:
    """Tách tên nhóm (Lektion X / Modul X) và nhãn ngắn của bài."""
    if stem.lower() == "intro":
        return ("Intro", "Intro")
    m = re.match(r"^(Lektion\s+\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m:
        return (m.group(1), f"Aufgabe {m.group(2).replace('_', '-')}")
    m_mod = re.match(r"^(Modul\s+\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m_mod:
        return (m_mod.group(1), f"Teil {m_mod.group(2).replace('_', '-')}")
    return ("Khác", stem)


def load_vi_map(stem: str) -> dict[str, str]:
    """Đọc bản dịch tiếng Việt nếu có."""
    vi_path = VI_DIR / f"{stem}.json"
    if not vi_path.exists():
        return {}
    try:
        data = json.loads(vi_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
        if isinstance(data, list):
            return {str(i): str(v) for i, v in enumerate(data)}
    except Exception:
        pass
    return {}


@app.route("/")
def index():
    return render_template("shadowing.html")


@app.route("/api/tracks", methods=["GET"])
def list_tracks():
    mp3_files = sorted(AUDIO_ROOT.glob("*.mp3"), key=lambda p: natural_track_sort_key(p.stem))
    tracks = []
    for mp3 in mp3_files:
        stem = mp3.stem
        txt_path = TEXT_DIR / f"{stem}.txt"
        if not txt_path.exists():
            continue
        group, label = parse_track_meta(stem)
        ts_path = TS_DIR / f"{stem}.json"
        vi_path = VI_DIR / f"{stem}.json"
        preview = txt_path.read_text(encoding="utf-8").strip()
        if len(preview) > 90:
            preview = preview[:87].rstrip() + "..."
        tracks.append({
            "id": stem,
            "group": group,
            "label": label,
            "audio_file": mp3.name,
            "preview": preview,
            "has_timestamps": ts_path.exists() and ts_path.stat().st_size > 0,
            "has_vi": vi_path.exists() and vi_path.stat().st_size > 0,
        })
    return jsonify({"tracks": tracks, "total": len(tracks)})


@app.route("/api/tracks/<path:track_id>", methods=["GET"])
def get_track(track_id: str):
    # Chặn path traversal
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)

    mp3_path = AUDIO_ROOT / f"{track_id}.mp3"
    txt_path = TEXT_DIR / f"{track_id}.txt"
    if not mp3_path.exists() or not txt_path.exists():
        return jsonify({"error": "Không tìm thấy bài audio hoặc file txt tương ứng"}), 404

    ts_path = TS_DIR / f"{track_id}.json"
    txt_mtime = txt_path.stat().st_mtime
    payload = None

    if ts_path.exists() and ts_path.stat().st_size > 0:
        try:
            cached = json.loads(ts_path.read_text(encoding="utf-8"))
            if abs(cached.get("source_mtime", 0) - txt_mtime) < 0.01:
                payload = cached
        except Exception:
            payload = None

    if payload is None:
        dur = get_audio_duration(mp3_path, FFMPEG_EXE)
        payload = build_payload(
            track_id,
            mp3_path,
            txt_path,
            asr_chunks=[],
            duration=dur,
            method="proportional",
        )

    vi_map = load_vi_map(track_id)
    for sent in payload.get("sentences", []):
        sent["vi"] = vi_map.get(str(sent["id"]), "")

    group, label = parse_track_meta(track_id)
    payload["group"] = group
    payload["label"] = label
    payload["audio_url"] = f"/audio/{mp3_path.name}"
    return jsonify(payload)


@app.route("/api/tracks/<path:track_id>/vi", methods=["POST"])
def save_track_vi(track_id: str):
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)
    data = request.get_json() or {}
    translations = data.get("translations")
    if not isinstance(translations, dict):
        return jsonify({"error": "Dữ liệu translations không hợp lệ"}), 400
    clean = {str(k): str(v).strip() for k, v in translations.items() if str(v).strip()}
    vi_path = VI_DIR / f"{track_id}.json"
    vi_path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"success": True, "count": len(clean)})


@app.route("/api/tracks/<path:track_id>/text", methods=["POST"])
def save_track_text(track_id: str):
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)
    txt_path = TEXT_DIR / f"{track_id}.txt"
    mp3_path = AUDIO_ROOT / f"{track_id}.mp3"
    if not txt_path.exists() or not mp3_path.exists():
        return jsonify({"error": "Không tìm thấy bài"}), 404

    data = request.get_json() or {}
    new_text = str(data.get("text", "")).strip()
    if not new_text:
        return jsonify({"error": "Nội dung văn bản không được để trống"}), 400

    txt_path.write_text(new_text, encoding="utf-8")
    # Xóa cache timestamp cũ nếu text thay đổi để server tính lại (hoặc align lại sau)
    ts_path = TS_DIR / f"{track_id}.json"
    if ts_path.exists():
        ts_path.unlink()

    return jsonify({"success": True})


@app.route("/audio/<path:filename>", methods=["GET"])
def serve_audio(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        abort(400)
    return send_from_directory(str(AUDIO_ROOT), filename, conditional=True)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "5050"))
    print("\n" + "=" * 64)
    print("🎧 MENSCHEN A1.1 SHADOWING WEB PLAYER ĐANG CHẠY")
    print(f"👉 Mở trình duyệt tại: http://127.0.0.1:{port}")
    print("=" * 64 + "\n")
    app.run(host="127.0.0.1", port=port, debug=False)
