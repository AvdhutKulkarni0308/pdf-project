"""
pdf_service.py
~~~~~~~~~~~~~~
Pure business logic for all PDF operations.
No Flask imports — fully testable in isolation.
"""

import os
import uuid
import logging

import img2pdf
from PIL import Image
from PyPDF2 import PdfMerger, PdfReader, PdfWriter

logger = logging.getLogger(__name__)


def merge(input_paths: list, output_path: str) -> None:
    """Merge a list of PDF file paths into a single output file."""
    merger = PdfMerger()
    try:
        for path in input_paths:
            merger.append(path)
        merger.write(output_path)
        logger.info("Merged %d files → %s", len(input_paths), output_path)
    finally:
        merger.close()


def split(input_path: str, page_number: int, output_folder: str) -> tuple:
    """
    Split a PDF at *page_number*.

    Returns:
        (filename_part1, filename_part2)

    Raises:
        ValueError: if page_number is out of range.
    """
    reader = PdfReader(input_path)
    total_pages = len(reader.pages)

    if page_number < 1 or page_number >= total_pages:
        raise ValueError(
            f"Invalid page number. Enter a value between 1 and {total_pages - 1}."
        )

    uid = uuid.uuid4().hex
    name1 = f"part1_{uid}.pdf"
    name2 = f"part2_{uid}.pdf"

    writer1 = PdfWriter()
    for i in range(page_number):
        writer1.add_page(reader.pages[i])

    writer2 = PdfWriter()
    for i in range(page_number, total_pages):
        writer2.add_page(reader.pages[i])

    with open(os.path.join(output_folder, name1), "wb") as f:
        writer1.write(f)
    with open(os.path.join(output_folder, name2), "wb") as f:
        writer2.write(f)

    logger.info("Split %s at page %d → %s, %s", input_path, page_number, name1, name2)
    return name1, name2


def compress(input_path: str, output_path: str) -> None:
    """Compress a PDF by re-writing it through PyPDF2."""
    reader = PdfReader(input_path)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
    logger.info("Compressed %s → %s", input_path, output_path)


def convert_image(image_path: str) -> bytes:
    """
    Convert an image file to PDF bytes.

    Handles RGBA → RGB conversion and non-JPEG/PNG formats.
    The temporary conversion file is always cleaned up, even on error.
    """
    image = Image.open(image_path)
    if image.mode == "RGBA":
        image = image.convert("RGB")

    temp_path = image_path
    if image.format not in ["JPEG", "PNG"]:
        temp_path = os.path.splitext(image_path)[0] + "_tmp.jpg"
        image.save(temp_path, "JPEG")

    try:
        pdf_bytes = img2pdf.convert(temp_path)
        logger.info("Converted image %s → PDF (%d bytes)", image_path, len(pdf_bytes))
        return pdf_bytes
    finally:
        if temp_path != image_path and os.path.exists(temp_path):
            os.remove(temp_path)


def rotate(input_path: str, output_path: str, degrees: int) -> None:
    """Rotate every page in a PDF by *degrees* (90, 180, or 270)."""
    reader = PdfReader(input_path)
    writer = PdfWriter()
    for page in reader.pages:
        page.rotate(degrees)
        writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
    logger.info("Rotated %s by %d° → %s", input_path, degrees, output_path)
