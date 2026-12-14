import uuid
from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename

from app.core import pdf_service
from app.core.storage import StorageService
from app.core.validators import validate_multi_pdf_upload

merge_bp = Blueprint("merge", __name__)


def _storage():
    return StorageService(current_app.config["UPLOAD_FOLDER"], current_app.config["RESULT_FOLDER"])


@merge_bp.route("/merge", methods=["POST"])
def merge():
    files = request.files.getlist("files")

    if len(files) < 2:
        return jsonify({"error": "Please select at least 2 PDF files to merge."}), 400

    ok, err = validate_multi_pdf_upload(files)
    if not ok:
        return jsonify({"error": err}), 400

    storage = _storage()
    upload_paths = []

    try:
        for file in files:
            filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"
            upload_paths.append(storage.save_upload(file, filename))

        output_filename = f"merged_{uuid.uuid4().hex}.pdf"
        output_path = storage.result_path(output_filename)
        pdf_service.merge(upload_paths, output_path)

        return jsonify({
            "success": True,
            "filename": output_filename,
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except Exception:
        current_app.logger.exception("Merge operation failed")
        return jsonify({"error": "Merge failed. Please ensure all files are valid PDFs."}), 500

    finally:
        for path in upload_paths:
            storage.delete(path)
