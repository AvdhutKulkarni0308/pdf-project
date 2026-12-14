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

compress_bp = Blueprint("compress", __name__)

_VALID_LEVELS = set(pdf_service.COMPRESSION_PRESETS.keys())


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@compress_bp.route("/compress", methods=["POST"])
def compress():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file, max_size=current_app.config["MAX_TOTAL_SIZE"])
    if not ok:
        return jsonify({"error": err}), 400

    level = (request.form.get("level") or "medium").strip().lower()
    if level not in _VALID_LEVELS:
        return jsonify({"error": "Invalid compression level. Choose low, medium, or high."}), 400

    storage = _storage()
    upload_name = safe_upload_filename(file.filename, default_ext="pdf")
    upload_path = storage.save_upload(file, upload_name)

    output_filename = safe_pdf_filename(file.filename, prefix="compressed_")
    output_path = storage.result_path(output_filename)

    try:
        stats = pdf_service.compress(upload_path, output_path, level=level)
        original_size = stats["original_size"]
        compressed_size = stats["compressed_size"]
        reduction = (
            round((1 - compressed_size / original_size) * 100, 1)
            if original_size > 0
            else 0
        )

        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": clean_display_name(file.filename, "_compressed"),
            "size": compressed_size,
            "original_size": original_size,
            "reduction": max(0.0, reduction),
            "level": level,
            "already_optimized": stats["already_optimized"],
            "images_optimized": stats["images_optimized"],
            "download_url": f"/api/download/{output_filename}",
        })

    except PdfProcessingError as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Compress operation failed")
        return jsonify({"error": "Compression failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
