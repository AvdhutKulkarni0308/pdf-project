import os
import uuid
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import validate_image_upload

convert_bp = Blueprint("convert", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@convert_bp.route("/convert", methods=["POST"])
def convert():
    file = request.files.get("image")
    ok, err = validate_image_upload(file)
    if not ok:
        return jsonify({"error": err}), 400

    storage = _storage()
    filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
    upload_path = storage.save_upload(file, filename)

    stem = os.path.splitext(secure_filename(file.filename))[0]
    output_filename = f"{stem}_{uuid.uuid4().hex}.pdf"
    output_path = storage.result_path(output_filename)

    try:
        pdf_bytes = pdf_service.convert_image(upload_path)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

        return jsonify({
            "success": True,
            "filename": output_filename,
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except Exception:
        current_app.logger.exception("Convert operation failed")
        return jsonify({"error": "Conversion failed. Please ensure the file is a valid image."}), 500
    finally:
        storage.delete(upload_path)
