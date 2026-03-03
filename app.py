#!/usr/bin/env python3
"""
Веб-интерфейс для PSD Template Replacer.

Запуск:
  python app.py
  # Откройте http://localhost:5000 в браузере
"""

import os
import uuid
import shutil
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    send_file,
)
from psd_tools import PSDImage
from werkzeug.utils import secure_filename

from psd_replacer import (
    get_text_style,
    process_psd,
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

ALLOWED_PSD = {".psd", ".psb"}
ALLOWED_IMG = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp"}


def _session_dir(session_id: str) -> Path:
    d = UPLOAD_DIR / session_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _collect_layers(layers, depth=0):
    """Рекурсивно собрать информацию о слоях в список словарей."""
    result = []
    for layer in layers:
        info = {
            "name": layer.name,
            "kind": layer.kind,
            "visible": layer.is_visible(),
            "left": layer.left,
            "top": layer.top,
            "width": layer.width,
            "height": layer.height,
            "depth": depth,
            "children": [],
        }
        if layer.kind == "type":
            info["text"] = layer.text
            style = get_text_style(layer)
            info["font_size"] = round(style["font_size"], 1)
            info["font_name"] = style["font_name"]
            info["color"] = style["color"]
        if layer.is_group():
            info["children"] = _collect_layers(layer, depth + 1)
        result.append(info)
    return result


# ──────────────────── Маршруты ────────────────────


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/upload", methods=["POST"])
def upload_psd():
    """Загрузить PSD-файл и вернуть список слоёв."""
    if "psd" not in request.files:
        return jsonify(error="Файл не выбран"), 400

    f = request.files["psd"]
    if not f.filename:
        return jsonify(error="Файл не выбран"), 400

    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_PSD:
        return jsonify(error=f"Неподдерживаемый формат: {ext}"), 400

    session_id = uuid.uuid4().hex[:12]
    session_dir = _session_dir(session_id)
    filename = secure_filename(f.filename) or "template.psd"
    psd_path = session_dir / filename
    f.save(str(psd_path))

    try:
        psd = PSDImage.open(str(psd_path))
    except Exception as e:
        shutil.rmtree(session_dir, ignore_errors=True)
        return jsonify(error=f"Ошибка чтения PSD: {e}"), 400

    layers = _collect_layers(psd)

    return jsonify(
        session_id=session_id,
        filename=filename,
        width=psd.width,
        height=psd.height,
        layers=layers,
    )


@app.route("/api/process", methods=["POST"])
def process():
    """Обработать шаблон и вернуть результат."""
    session_id = request.form.get("session_id", "").strip()
    if not session_id:
        return jsonify(error="Нет session_id"), 400

    session_dir = UPLOAD_DIR / session_id
    if not session_dir.is_dir():
        return jsonify(error="Сессия не найдена. Загрузите PSD заново."), 404

    # Найти PSD-файл в сессии
    psd_files = list(session_dir.glob("*.psd")) + list(session_dir.glob("*.psb"))
    if not psd_files:
        return jsonify(error="PSD-файл не найден"), 404
    psd_path = str(psd_files[0])

    # Формат и качество
    out_format = request.form.get("format", "jpg").lower()
    if out_format not in ("jpg", "png", "pdf"):
        out_format = "jpg"
    quality = int(request.form.get("quality", "90"))
    quality = max(1, min(100, quality))

    output_filename = f"result.{out_format}"
    output_path = str(session_dir / output_filename)

    # Собрать замены текста
    text_replacements = {}
    image_replacements = {}

    for key, value in request.form.items():
        if key.startswith("text:"):
            layer_name = key[5:]
            if value.strip():
                text_replacements[layer_name] = value

    # Собрать замены изображений
    for key, f in request.files.items():
        if key.startswith("image:") and f.filename:
            layer_name = key[6:]
            ext = Path(f.filename).suffix.lower()
            if ext not in ALLOWED_IMG:
                continue
            img_filename = secure_filename(f"{layer_name}_{f.filename}") or "img.png"
            img_path = session_dir / img_filename
            f.save(str(img_path))
            image_replacements[layer_name] = str(img_path)

    if not text_replacements and not image_replacements:
        return jsonify(error="Укажите хотя бы одну замену"), 400

    try:
        process_psd(
            psd_path=psd_path,
            output_path=output_path,
            text_replacements=text_replacements,
            image_replacements=image_replacements,
            quality=quality,
        )
    except Exception as e:
        return jsonify(error=f"Ошибка обработки: {e}"), 500

    mime = {
        "jpg": "image/jpeg",
        "png": "image/png",
        "pdf": "application/pdf",
    }

    return send_file(
        output_path,
        mimetype=mime.get(out_format, "application/octet-stream"),
        as_attachment=True,
        download_name=output_filename,
    )


@app.route("/api/cleanup", methods=["POST"])
def cleanup():
    """Удалить файлы сессии."""
    session_id = request.json.get("session_id", "") if request.is_json else ""
    if session_id:
        session_dir = UPLOAD_DIR / session_id
        if session_dir.is_dir():
            shutil.rmtree(session_dir, ignore_errors=True)
    return jsonify(ok=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
