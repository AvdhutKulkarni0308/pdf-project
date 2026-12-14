from flask import Blueprint, current_app, send_from_directory

download_bp = Blueprint("download", __name__)


@download_bp.route("/download/<filename>")
def download_file(filename):
    return send_from_directory(
        current_app.config["RESULT_FOLDER"],
        filename,
        as_attachment=True,
    )
