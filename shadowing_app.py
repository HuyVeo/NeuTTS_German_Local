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
    build_payload,
    ensure_ffmpeg,
    get_audio_duration,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

APP_DIR = Path(__file__).resolve().parent

BOOKS = {
    "a1_1": {
        "id": "a1_1",
        "title": "Menschen A1.1",
        "subtitle": "Shadowing Studio",
        "root": APP_DIR / "Menschen_A1_1_KB_Audio",
    },
    "a1_2": {
        "id": "a1_2",
        "title": "Menschen A1.2",
        "subtitle": "Shadowing Studio",
        "root": APP_DIR / "Menschen_A1_2_KB_Audio",
    },
    "a2_1": {
        "id": "a2_1",
        "title": "Menschen A2.1",
        "subtitle": "Shadowing Studio",
        "root": APP_DIR / "Menschen_A2_1_KB_Audio",
    },
    "a2_2": {
        "id": "a2_2",
        "title": "Menschen A2.2",
        "subtitle": "Shadowing Studio",
        "root": APP_DIR / "Menschen_A2_2_KB_Audio",
    },
}

for _b in BOOKS.values():
    (_b["root"] / "text").mkdir(parents=True, exist_ok=True)
    (_b["root"] / "timestamps").mkdir(parents=True, exist_ok=True)
    (_b["root"] / "vi").mkdir(parents=True, exist_ok=True)

FFMPEG_EXE = ensure_ffmpeg()

app = Flask(
    __name__,
    static_folder=str(APP_DIR / "static"),
    template_folder=str(APP_DIR / "templates"),
)
CORS(app)


def get_book_context(book_id: str | None = None) -> tuple[dict, Path, Path, Path, Path]:
    """Lấy thông tin và thư mục cho bộ sách đang chọn (mặc định a1_1)."""
    bid = (book_id or request.args.get("book") or "a1_1").strip()
    if bid not in BOOKS:
        abort(404)
    book = BOOKS[bid]
    root = book["root"]
    return book, root, root / "text", root / "timestamps", root / "vi"


def natural_track_sort_key(stem: str) -> tuple:
    """Sắp xếp tự nhiên cho A1.1, A1.2, A2.1 và A2.2 (có số thứ tự đầu file hoặc không)."""
    if stem.lower() == "intro":
        return (0, 0, 0, "", 0)
    m_num = re.match(r"^(\d+)[\s_-]+(.+)$", stem)
    if m_num:
        return (1, int(m_num.group(1)), 0, m_num.group(2).lower(), 0)
    m = re.match(r"^Lektion\s+(\d+),\s*(\d+)([a-zA-Z]*)(?:[_\s]+(\d+))?$", stem, re.IGNORECASE)
    if m:
        lek = int(m.group(1))
        num = int(m.group(2))
        sub = m.group(3).lower()
        extra = int(m.group(4)) if m.group(4) else 0
        return (2, lek, num, sub, extra)
    m_mod = re.match(r"^Modul\s+(\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m_mod:
        return (3, int(m_mod.group(1)), 0, m_mod.group(2).lower(), 0)
    return (4, 0, 0, stem.lower(), 0)


def parse_track_meta(stem: str) -> tuple[str, str]:
    """Tách tên nhóm (Lektion X / Modul X) và nhãn ngắn của bài."""
    if stem.lower() == "intro":
        return ("Intro", "Intro")
    m_a2_intro = re.match(r"^\d+-Intro$", stem, re.IGNORECASE)
    if m_a2_intro:
        return ("Intro", "Intro")
    m_a22 = re.match(r"^(\d+)_(Lektion|Modul)_(\d+)_(.+)$", stem, re.IGNORECASE)
    if m_a22:
        track_no = m_a22.group(1)
        kind = m_a22.group(2).capitalize()
        num = m_a22.group(3)
        part = m_a22.group(4).replace("_", " ")
        if kind == "Lektion":
            return (f"Lektion {num}", f"Aufgabe {part} (#{int(track_no)})")
        return (f"Modul {num}", part)
    m_a2_lek = re.match(r"^(\d+)-Lektion(\d+)[-_](.+)$", stem, re.IGNORECASE)
    if m_a2_lek:
        num = m_a2_lek.group(2)
        part = m_a2_lek.group(3).replace("_", "-")
        return (f"Lektion {num}", f"Aufgabe {part}")
    m_a2_mod = re.match(r"^(\d+)-Modul(\d+)[-_](.+)$", stem, re.IGNORECASE)
    if m_a2_mod:
        num = m_a2_mod.group(2)
        part = m_a2_mod.group(3).replace("_", "-")
        return (f"Modul {num}", part)
    m_prefixed = re.match(r"^(\d+)\s+(Lektion|Modul)\s+(\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m_prefixed:
        track_no = m_prefixed.group(1)
        kind = m_prefixed.group(2).capitalize()
        num = m_prefixed.group(3)
        part = m_prefixed.group(4).replace("_", "-")
        prefix_word = "Aufgabe" if kind == "Lektion" else "Teil"
        return (f"{kind} {num}", f"{prefix_word} {part} (#{track_no})")
    m = re.match(r"^(Lektion\s+\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m:
        return (m.group(1), f"Aufgabe {m.group(2).replace('_', '-')}")
    m_mod = re.match(r"^(Modul\s+\d+),\s*(.+)$", stem, re.IGNORECASE)
    if m_mod:
        return (m_mod.group(1), f"Teil {m_mod.group(2).replace('_', '-')}")
    return ("Khác", stem)


def load_vi_map(vi_dir: Path, stem: str) -> dict[str, str]:
    """Đọc bản dịch tiếng Việt nếu có."""
    vi_path = vi_dir / f"{stem}.json"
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


@app.route("/api/books", methods=["GET"])
def list_books():
    return jsonify({
        "books": [
            {"id": b["id"], "title": b["title"], "subtitle": b["subtitle"]}
            for b in BOOKS.values()
        ]
    })


@app.route("/api/tracks", methods=["GET"])
def list_tracks():
    book, audio_root, text_dir, ts_dir, vi_dir = get_book_context()
    mp3_files = sorted(audio_root.glob("*.mp3"), key=lambda p: natural_track_sort_key(p.stem))
    tracks = []
    for mp3 in mp3_files:
        stem = mp3.stem
        txt_path = text_dir / f"{stem}.txt"
        if not txt_path.exists():
            continue
        group, label = parse_track_meta(stem)
        ts_path = ts_dir / f"{stem}.json"
        vi_path = vi_dir / f"{stem}.json"
        preview = txt_path.read_text(encoding="utf-8").strip()
        if len(preview) > 90:
            preview = preview[:87].rstrip() + "..."
        tracks.append({
            "id": stem,
            "book": book["id"],
            "group": group,
            "label": label,
            "audio_file": mp3.name,
            "preview": preview,
            "has_timestamps": ts_path.exists() and ts_path.stat().st_size > 0,
            "has_vi": vi_path.exists() and vi_path.stat().st_size > 0,
        })
    return jsonify({"book": book["id"], "tracks": tracks, "total": len(tracks)})


@app.route("/api/tracks/<path:track_id>", methods=["GET"])
def get_track(track_id: str):
    # Chặn path traversal
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)

    book, audio_root, text_dir, ts_dir, vi_dir = get_book_context()
    mp3_path = audio_root / f"{track_id}.mp3"
    txt_path = text_dir / f"{track_id}.txt"
    if not mp3_path.exists() or not txt_path.exists():
        return jsonify({"error": "Không tìm thấy bài audio hoặc file txt tương ứng"}), 404

    ts_path = ts_dir / f"{track_id}.json"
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

    vi_map = load_vi_map(vi_dir, track_id)
    for sent in payload.get("sentences", []):
        sent["vi"] = vi_map.get(str(sent["id"]), "")

    group, label = parse_track_meta(track_id)
    payload["book"] = book["id"]
    payload["group"] = group
    payload["label"] = label
    payload["audio_url"] = f"/audio/{book['id']}/{mp3_path.name}"
    return jsonify(payload)


@app.route("/api/tracks/<path:track_id>/vi", methods=["POST"])
def save_track_vi(track_id: str):
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)
    data = request.get_json() or {}
    _, _, _, _, vi_dir = get_book_context(data.get("book"))
    translations = data.get("translations")
    if not isinstance(translations, dict):
        return jsonify({"error": "Dữ liệu translations không hợp lệ"}), 400
    clean = {str(k): str(v).strip() for k, v in translations.items() if str(v).strip()}
    vi_path = vi_dir / f"{track_id}.json"
    vi_path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"success": True, "count": len(clean)})


@app.route("/api/tracks/<path:track_id>/text", methods=["POST"])
def save_track_text(track_id: str):
    if "/" in track_id or "\\" in track_id or ".." in track_id:
        abort(400)
    data = request.get_json() or {}
    _, audio_root, text_dir, ts_dir, _ = get_book_context(data.get("book"))
    txt_path = text_dir / f"{track_id}.txt"
    mp3_path = audio_root / f"{track_id}.mp3"
    if not txt_path.exists() or not mp3_path.exists():
        return jsonify({"error": "Không tìm thấy bài"}), 404

    new_text = str(data.get("text", "")).strip()
    if not new_text:
        return jsonify({"error": "Nội dung văn bản không được để trống"}), 400

    txt_path.write_text(new_text, encoding="utf-8")
    # Xóa cache timestamp cũ nếu text thay đổi để server tính lại (hoặc align lại sau)
    ts_path = ts_dir / f"{track_id}.json"
    if ts_path.exists():
        ts_path.unlink()

    return jsonify({"success": True})


@app.route("/audio/<book_id>/<path:filename>", methods=["GET"])
def serve_book_audio(book_id: str, filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        abort(400)
    _, audio_root, _, _, _ = get_book_context(book_id)
    return send_from_directory(str(audio_root), filename, conditional=True)


@app.route("/audio/<path:filename>", methods=["GET"])
def serve_audio(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        abort(400)
    return send_from_directory(str(BOOKS["a1_1"]["root"]), filename, conditional=True)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "5050"))
    print("\n" + "=" * 64)
    print("🎧 MENSCHEN A1.1 SHADOWING WEB PLAYER ĐANG CHẠY")
    print(f"👉 Mở trình duyệt tại: http://127.0.0.1:{port}")
    print("=" * 64 + "\n")
    app.run(host="127.0.0.1", port=port, debug=False)
