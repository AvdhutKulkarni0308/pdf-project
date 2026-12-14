import uuid
from flask import Blueprint, request, jsonify, current_app

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import (
    validate_multi_image_upload,
    safe_upload_filename,
    safe_pdf_filename,
    clean_display_name,
)

convert_bp = Blueprint("convert", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@convert_bp.route("/convert", methods=["POST"])
def convert():
    files = request.files.getlist("images")
    if not files and "image" in request.files:
        files = [request.files.get("image")]

    ok, err = validate_multi_image_upload(files)
    if not ok:
        return jsonify({"error": err}), 400

    storage = _storage()
    upload_paths = []

    if len(files) == 1:
        output_filename = safe_pdf_filename(files[0].filename)
        display_name = clean_display_name(files[0].filename)
    else:
        output_filename = f"images_{uuid.uuid4().hex}.pdf"
        display_name = "images_combined.pdf"

    output_path = storage.result_path(output_filename)

    try:
        for file in files:
            filename = safe_upload_filename(file.filename)
            upload_paths.append(storage.save_upload(file, filename))

        pdf_bytes = pdf_service.convert_images(upload_paths)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": display_name,
            "page_count": len(files),
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Convert operation failed")
        return jsonify({"error": "Conversion failed. Please ensure all files are valid images."}), 500
    finally:
        for path in upload_paths:
            storage.delete(path)
