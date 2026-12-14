"""
validators.py
~~~~~~~~~~~~~
Reusable request-validation helpers.

Each function returns (ok: bool, error_message: str | None).
Callers only need to check the bool; they never touch Flask internals here.
"""

import os
from flask import current_app

ALLOWED_PDF_EXTENSIONS   = {"pdf"}
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}


def _extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _file_size(file) -> int:
    """Return the byte size of a Werkzeug FileStorage without reading it into RAM."""
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    return size


def validate_pdf_upload(file) -> tuple:
    """Validate a single PDF upload."""
    if not file or file.filename == "":
        return False, "No file selected."
    if _extension(file.filename) not in ALLOWED_PDF_EXTENSIONS:
        return False, "Invalid file type. Only PDF files are allowed."
    if _file_size(file) > current_app.config["MAX_FILE_SIZE"]:
        return False, "File exceeds the maximum allowed size (10 MB)."
    return True, None


def validate_image_upload(file) -> tuple:
    """Validate a single image upload."""
    if not file or file.filename == "":
        return False, "No file selected."
    if _extension(file.filename) not in ALLOWED_IMAGE_EXTENSIONS:
        return False, "Unsupported format. Allowed: JPG, PNG, WebP, GIF, BMP."
    if _file_size(file) > current_app.config["MAX_FILE_SIZE"]:
        return False, "File exceeds the maximum allowed size (10 MB)."
    return True, None


def validate_multi_pdf_upload(files) -> tuple:
    """Validate a list of PDF uploads (total size + per-file size)."""
    if not files or files[0].filename == "":
        return False, "No files selected."

    total_size = 0
    for file in files:
        if _extension(file.filename) not in ALLOWED_PDF_EXTENSIONS:
            return False, "Invalid file type. Only PDF files are allowed."
        size = _file_size(file)
        if size > current_app.config["MAX_FILE_SIZE"]:
            return False, "One of the files exceeds the maximum allowed size (10 MB per file)."
        total_size += size

    if total_size > current_app.config["MAX_TOTAL_SIZE"]:
        return False, "Total file size too large (max 50 MB)."

    return True, None
