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

protect_bp = Blueprint("protect", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@protect_bp.route("/protect", methods=["POST"])
def protect():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file, max_size=current_app.config["MAX_TOTAL_SIZE"])
    if not ok:
        return jsonify({"error": err}), 400

    mode = (request.form.get("mode") or "encrypt").strip().lower()
    if mode not in ("encrypt", "decrypt"):
        return jsonify({"error": "Invalid mode. Choose encrypt or decrypt."}), 400

    password = request.form.get("password") or ""
    if not password:
        return jsonify({"error": "Please enter a password."}), 400

    storage = _storage()
    upload_path = storage.save_upload(file, safe_upload_filename(file.filename, default_ext="pdf"))

    suffix = "_protected" if mode == "encrypt" else "_unlocked"
    output_filename = safe_pdf_filename(file.filename, prefix=f"{mode}ed_")
    output_path = storage.result_path(output_filename)

    try:
        pdf_service.protect(upload_path, output_path, password=password, mode=mode)
        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": clean_display_name(file.filename, suffix),
            "mode": mode,
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except (PdfProcessingError, ValueError) as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Protect operation failed")
        return jsonify({"error": "Operation failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
