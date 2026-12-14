import os
import uuid
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import validate_pdf_upload

compress_bp = Blueprint("compress", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@compress_bp.route("/compress", methods=["POST"])
def compress():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file)
    if not ok:
        return jsonify({"error": err}), 400

    storage = _storage()
    filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    upload_path = storage.save_upload(file, filename)
    original_size = os.path.getsize(upload_path)

    output_filename = f"compressed_{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    output_path = storage.result_path(output_filename)

    try:
        pdf_service.compress(upload_path, output_path)
        compressed_size = storage.result_size(output_filename)
        reduction = round((1 - compressed_size / original_size) * 100, 1) if original_size > 0 else 0

        return jsonify({
            "success": True,
            "filename": output_filename,
            "size": compressed_size,
            "original_size": original_size,
            "reduction": reduction,
            "download_url": f"/api/download/{output_filename}",
        })

    except Exception:
        current_app.logger.exception("Compress operation failed")
        return jsonify({"error": "Compression failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
