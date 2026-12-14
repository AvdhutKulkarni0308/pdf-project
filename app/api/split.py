from flask import Blueprint, request, jsonify, current_app

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import (
    validate_pdf_upload,
    safe_upload_filename,
    clean_display_name,
)

split_bp = Blueprint("split", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@split_bp.route("/split", methods=["POST"])
def split():
    file = request.files.get("file")
    ok, err = validate_pdf_upload(file)
    if not ok:
        return jsonify({"error": err}), 400

    try:
        page_number = int(request.form.get("page", 0))
        if page_number < 1:
            raise ValueError
    except (ValueError, TypeError):
        return jsonify({"error": "Please enter a valid page number (integer ≥ 1)."}), 400

    storage = _storage()
    filename = safe_upload_filename(file.filename, default_ext="pdf")
    upload_path = storage.save_upload(file, filename)

    try:
        name1, name2 = pdf_service.split(upload_path, page_number, current_app.config["RESULT_FOLDER"])

        return jsonify({
            "success": True,
            "files": [
                {
                    "filename": name1,
                    "display_name": clean_display_name(file.filename, "_part1"),
                    "size": storage.result_size(name1),
                    "download_url": f"/api/download/{name1}",
                },
                {
                    "filename": name2,
                    "display_name": clean_display_name(file.filename, "_part2"),
                    "size": storage.result_size(name2),
                    "download_url": f"/api/download/{name2}",
                },
            ],
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        current_app.logger.exception("Split operation failed")
        return jsonify({"error": "Split failed. Please ensure the file is a valid PDF."}), 500
    finally:
        storage.delete(upload_path)
