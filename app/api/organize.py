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

organize_bp = Blueprint("organize", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@organize_bp.route("/organize", methods=["POST"])
def organize():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file, max_size=current_app.config["MAX_TOTAL_SIZE"])
    if not ok:
        return jsonify({"error": err}), 400

    mode = (request.form.get("mode") or "extract").strip().lower()
    if mode not in ("extract", "delete"):
        return jsonify({"error": "Invalid mode. Choose extract or delete."}), 400

    pages_spec = request.form.get("pages") or ""
    if not pages_spec.strip():
        return jsonify({"error": "Please specify pages or ranges (e.g., 1-3, 5)."}), 400

    storage = _storage()
    upload_path = storage.save_upload(file, safe_upload_filename(file.filename, default_ext="pdf"))

    suffix = "_extracted" if mode == "extract" else "_trimmed"
    output_filename = safe_pdf_filename(file.filename, prefix="organized_")
    output_path = storage.result_path(output_filename)

    try:
        stats = pdf_service.organize(upload_path, output_path, pages_spec=pages_spec, mode=mode)
        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": clean_display_name(file.filename, suffix),
            "mode": mode,
            "original_pages": stats["original_pages"],
            "result_pages": stats["result_pages"],
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except (PdfProcessingError, ValueError) as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Organize operation failed")
        return jsonify({"error": "Organize failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
