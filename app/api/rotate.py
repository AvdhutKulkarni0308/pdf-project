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

rotate_bp = Blueprint("rotate", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@rotate_bp.route("/rotate", methods=["POST"])
def rotate():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file)
    if not ok:
        return jsonify({"error": err}), 400

    try:
        degrees = int(request.form.get("degrees", 90))
        if degrees not in (90, 180, 270):
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Rotation must be 90, 180, or 270 degrees."}), 400

    storage = _storage()
    filename = safe_upload_filename(file.filename, default_ext="pdf")
    upload_path = storage.save_upload(file, filename)

    output_filename = safe_pdf_filename(file.filename, prefix="rotated_")
    output_path = storage.result_path(output_filename)

    try:
        pdf_service.rotate(upload_path, output_path, degrees)
        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": clean_display_name(file.filename, "_rotated"),
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except PdfProcessingError as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Rotate operation failed")
        return jsonify({"error": "Rotation failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
