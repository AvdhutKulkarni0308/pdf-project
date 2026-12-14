import re
from flask import Blueprint, current_app, request, send_from_directory

download_bp = Blueprint("download", __name__)

_UNSAFE_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def _sanitize_download_name(raw_name: str) -> str:
    """Sanitize a user-supplied download filename while keeping spaces and readability."""
    cleaned = _UNSAFE_NAME_CHARS.sub("", raw_name).strip().strip(".")
    if not cleaned:
        return ""
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    if len(cleaned) > 180:
        stem = cleaned[:-4][:176].rstrip()
        cleaned = f"{stem}.pdf"
    return cleaned


@download_bp.route("/download/<filename>")
def download_file(filename):
    custom_name = _sanitize_download_name(request.args.get("name", ""))
    kwargs = {"as_attachment": True}
    if custom_name:
        kwargs["download_name"] = custom_name

    return send_from_directory(
        current_app.config["RESULT_FOLDER"],
        filename,
        **kwargs,
    )
