from flask import Blueprint, request, jsonify, current_app

from app.core import pdf_service
from app.core.pdf_service import PdfProcessingError
from app.core.storage import StorageService
from app.core.validators import (
    validate_pdf_upload,
    safe_upload_filename,
    safe_pdf_filename,
    clean_display_name,
)

watermark_bp = Blueprint("watermark", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@watermark_bp.route("/watermark", methods=["POST"])
def watermark():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file, max_size=current_app.config["MAX_TOTAL_SIZE"])
    if not ok:
        return jsonify({"error": err}), 400

    text = request.form.get("text") or ""
    position = (request.form.get("position") or "diagonal").strip().lower()
    color = (request.form.get("color") or "gray").strip().lower()
    try:
        opacity = float(request.form.get("opacity", 0.3))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid opacity value."}), 400

    storage = _storage()
    upload_path = storage.save_upload(file, safe_upload_filename(file.filename, default_ext="pdf"))

    output_filename = safe_pdf_filename(file.filename, prefix="watermarked_")
    output_path = storage.result_path(output_filename)

    try:
        pdf_service.watermark(
            upload_path,
            output_path,
            text=text,
            position=position,
            opacity=opacity,
            color=color,
        )
        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": clean_display_name(file.filename, "_watermarked"),
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except (PdfProcessingError, ValueError) as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Watermark operation failed")
        return jsonify({"error": "Watermark failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
