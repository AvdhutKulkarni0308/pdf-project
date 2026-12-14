"""
validators.py
~~~~~~~~~~~~~
Reusable request-validation helpers.

Each function returns (ok: bool, error_message: str | None).
Callers only need to check the bool; they never touch Flask internals here.
"""

import os
import uuid
from flask import current_app
from werkzeug.utils import secure_filename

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


def safe_upload_filename(original_filename: str, default_ext: str = "") -> str:
    """Generate a unique, filesystem-safe upload filename preserving extension."""
    ext = _extension(original_filename or "")
    cleaned = secure_filename(original_filename or "")
    stem = os.path.splitext(cleaned)[0] if "." in cleaned else ""
    if not stem:
        stem = "file"
    suffix = f".{ext}" if ext else (f".{default_ext}" if default_ext else "")
    return f"{uuid.uuid4().hex}_{stem}{suffix}"


def safe_pdf_filename(original_filename: str, prefix: str = "") -> str:
    """Generate a unique, filesystem-safe output filename ending in .pdf."""
    cleaned = secure_filename(original_filename or "")
    stem = os.path.splitext(cleaned)[0] if "." in cleaned else ""
    if not stem:
        stem = "document"
    return f"{prefix}{uuid.uuid4().hex}_{stem}.pdf"


def clean_display_name(original_filename: str, suffix: str = "") -> str:
    """Return a clean human-friendly PDF filename without internal UUID prefixes."""
    base = os.path.basename((original_filename or "").replace("\\", "/"))
    stem = os.path.splitext(base)[0].strip() if base else ""
    if not stem:
        stem = "document"
    return f"{stem}{suffix}.pdf"


def validate_pdf_upload(file, max_size: int = None) -> tuple:
    """Validate a single PDF upload."""
    if not file or file.filename == "":
        return False, "No file selected."
    if _extension(file.filename) not in ALLOWED_PDF_EXTENSIONS:
        return False, "Invalid file type. Only PDF files are allowed."
    limit = max_size if max_size is not None else current_app.config["MAX_FILE_SIZE"]
    if _file_size(file) > limit:
        limit_mb = max(1, limit // (1024 * 1024))
        return False, f"File exceeds the maximum allowed size ({limit_mb} MB)."
    return True, None


def validate_image_upload(file) -> tuple:
    """Validate a single image upload."""
    if not file or file.filename == "":
        return False, "No file selected."
    if _extension(file.filename) not in ALLOWED_IMAGE_EXTENSIONS:
        return False, "Unsupported format. Allowed: JPG, PNG, WebP, GIF, BMP."
    limit = current_app.config["MAX_FILE_SIZE"]
    if _file_size(file) > limit:
        limit_mb = max(1, limit // (1024 * 1024))
        return False, f"File exceeds the maximum allowed size ({limit_mb} MB)."
    return True, None


def validate_multi_image_upload(files) -> tuple:
    """Validate one or more image uploads (total size + per-file size)."""
    if not files or any(not f or not f.filename for f in files):
        return False, "No image files selected."

    total_size = 0
    max_file_size = current_app.config["MAX_FILE_SIZE"]
    max_total_size = current_app.config["MAX_TOTAL_SIZE"]
    for file in files:
        if _extension(file.filename) not in ALLOWED_IMAGE_EXTENSIONS:
            return False, "Unsupported format. Allowed: JPG, PNG, WebP, GIF, BMP."
        size = _file_size(file)
        if size > max_file_size:
            limit_mb = max(1, max_file_size // (1024 * 1024))
            return False, f"One of the images exceeds the maximum allowed size ({limit_mb} MB per file)."
        total_size += size

    if total_size > max_total_size:
        total_mb = max(1, max_total_size // (1024 * 1024))
        return False, f"Total image size too large (max {total_mb} MB)."

    return True, None


def validate_multi_pdf_upload(files) -> tuple:
    """Validate a list of PDF uploads (total size + per-file size)."""
    if not files or any(not f or not f.filename for f in files):
        return False, "No files selected."

    total_size = 0
    max_file_size = current_app.config["MAX_FILE_SIZE"]
    max_total_size = current_app.config["MAX_TOTAL_SIZE"]
    for file in files:
        if _extension(file.filename) not in ALLOWED_PDF_EXTENSIONS:
            return False, "Invalid file type. Only PDF files are allowed."
        size = _file_size(file)
        if size > max_file_size:
            return False, "One of the files exceeds the maximum allowed size (10 MB per file)."
        total_size += size

    if total_size > max_total_size:
        return False, "Total file size too large (max 50 MB)."

    return True, None
