import uuid
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import validate_pdf_upload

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
    filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    upload_path = storage.save_upload(file, filename)

    output_filename = f"rotated_{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    output_path = storage.result_path(output_filename)

    try:
        pdf_service.rotate(upload_path, output_path, degrees)
        return jsonify({
            "success": True,
            "filename": output_filename,
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except Exception:
        current_app.logger.exception("Rotate operation failed")
        return jsonify({"error": "Rotation failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
