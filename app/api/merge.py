import uuid
from flask import Blueprint, request, jsonify, current_app

from app.core import pdf_service
from app.core.pdf_service import PdfProcessingError
from app.core.storage import StorageService
from app.core.validators import validate_multi_pdf_upload, safe_upload_filename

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
    output_filename = f"merged_{uuid.uuid4().hex}.pdf"
    output_path = storage.result_path(output_filename)

    try:
        for file in files:
            filename = safe_upload_filename(file.filename, default_ext="pdf")
            upload_paths.append(storage.save_upload(file, filename))

        pdf_service.merge(upload_paths, output_path)

        return jsonify({
            "success": True,
            "filename": output_filename,
            "display_name": "merged.pdf",
            "size": storage.result_size(output_filename),
            "download_url": f"/api/download/{output_filename}",
        })

    except PdfProcessingError as exc:
        storage.delete(output_path)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        storage.delete(output_path)
        current_app.logger.exception("Merge operation failed")
        return jsonify({"error": "Merge failed. Please ensure all files are valid PDFs."}), 500

    finally:
        for path in upload_paths:
            storage.delete(path)
