"""
pdf_service.py
~~~~~~~~~~~~~~
Pure business logic for all PDF operations.
No Flask imports — fully testable in isolation.
"""

import io
import math
import os
import shutil
import uuid
import zlib
import logging
from contextlib import ExitStack

import img2pdf
import pikepdf
from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)

COMPRESSION_PRESETS = {
    "low":    {"max_dim": 2200, "jpeg_quality": 85, "strip_piece_info": False},
    "medium": {"max_dim": 1600, "jpeg_quality": 72, "strip_piece_info": False},
    "high":   {"max_dim": 1100, "jpeg_quality": 52, "strip_piece_info": True},
}

_SKIP_FILTERS = {pikepdf.Name.CCITTFaxDecode, pikepdf.Name.JBIG2Decode}
_MIN_IMAGE_BYTES = 4096
_MIN_RECOMPRESS_BYTES = 8192
_MIN_IMAGE_PIXELS = 2500
_MAX_FLATE_PIXELS = 2_500_000


class PdfProcessingError(ValueError):
    """Raised when an input PDF cannot be processed (e.g., encrypted or corrupt)."""


def _open_pdf(path: str) -> pikepdf.Pdf:
    """Open a PDF file with user-friendly errors for locked or corrupt files."""
    try:
        return pikepdf.open(path)
    except pikepdf.PasswordError as exc:
        raise PdfProcessingError(
            "This PDF is password-protected and cannot be processed."
        ) from exc
    except pikepdf.PdfError as exc:
        raise PdfProcessingError(
            "Invalid or corrupted PDF file."
        ) from exc


def _save_compressed(pdf: pikepdf.Pdf, output_path: str, recompress_flate: bool = False) -> None:
    """Save a pikepdf document with object-stream and stream compression enabled."""
    save_kwargs = {
        "compress_streams": True,
        "object_stream_mode": pikepdf.ObjectStreamMode.generate,
    }
    if recompress_flate:
        save_kwargs["recompress_flate"] = True
        save_kwargs["stream_decode_level"] = pikepdf.StreamDecodeLevel.generalized
    pdf.save(output_path, **save_kwargs)


def _is_icc_with_n(colorspace, expected_n: int) -> bool:
    """Return True if *colorspace* is an ICCBased array with *expected_n* channels."""
    try:
        return (
            isinstance(colorspace, pikepdf.Array)
            and len(colorspace) >= 2
            and colorspace[0] == pikepdf.Name.ICCBased
            and int(colorspace[1].get("/N", 0)) == expected_n
        )
    except Exception:
        return False


def _has_skip_filter(obj: pikepdf.Stream) -> bool:
    flt = obj.get("/Filter")
    if isinstance(flt, pikepdf.Name):
        return flt in _SKIP_FILTERS
    if isinstance(flt, pikepdf.Array):
        return any(f in _SKIP_FILTERS for f in flt)
    return False


def _is_dct_filter(obj: pikepdf.Stream) -> bool:
    flt = obj.get("/Filter")
    if flt == pikepdf.Name.DCTDecode:
        return True
    if isinstance(flt, pikepdf.Array):
        return pikepdf.Name.DCTDecode in flt
    return False


def _prepare_resized_smask(smask_obj: pikepdf.Stream, scale: float):
    """Resize a soft-mask image stream proportionally and return (bytes, w, h) or None."""
    try:
        pdf_mask = pikepdf.PdfImage(smask_obj)
        with pdf_mask.as_pil_image() as mask_im:
            target_w = max(1, round(mask_im.width * scale))
            target_h = max(1, round(mask_im.height * scale))
            with mask_im.convert("L") as gray_mask:
                with gray_mask.resize((target_w, target_h), Image.Resampling.LANCZOS) as resized:
                    compressed = zlib.compress(resized.tobytes(), level=9)
                    return compressed, target_w, target_h
    except Exception:
        return None


def _encode_best_candidate(im: Image.Image, jpeg_quality: int, is_dct: bool):
    """Return (bytes, filter_name) for the smallest encoding of *im*."""
    jpg_buf = io.BytesIO()
    im.save(jpg_buf, format="JPEG", quality=jpeg_quality, optimize=True, progressive=True)
    best_bytes = jpg_buf.getvalue()
    best_filter = pikepdf.Name.DCTDecode

    # For non-JPEG sources (screenshots, charts, diagrams), lossless Flate can beat JPEG
    if not is_dct and (im.width * im.height) <= _MAX_FLATE_PIXELS:
        flate_bytes = zlib.compress(im.tobytes(), level=9)
        if len(flate_bytes) < len(best_bytes):
            best_bytes = flate_bytes
            best_filter = pikepdf.Name.FlateDecode

    return best_bytes, best_filter


def _optimize_single_image(
    obj: pikepdf.Stream,
    max_dim: int,
    jpeg_quality: int,
    smask_objgens: set,
) -> bool:
    """Downsample and/or recompress a single PDF image XObject if it shrinks the stream."""
    if obj.objgen in smask_objgens:
        return False
    if obj.get("/ImageMask") is True or "/Mask" in obj or "/Decode" in obj:
        return False
    if int(obj.get("/BitsPerComponent", 8)) == 1:
        return False
    if _has_skip_filter(obj):
        return False

    orig_len = len(obj.read_raw_bytes())
    if orig_len < _MIN_IMAGE_BYTES:
        return False

    is_dct = _is_dct_filter(obj)
    pdf_img = pikepdf.PdfImage(obj)

    with pdf_img.as_pil_image() as base_im, ExitStack() as stack:
        if base_im.mode == "1" or (base_im.width * base_im.height) <= _MIN_IMAGE_PIXELS:
            return False

        working_im = base_im
        resized = False
        smask_payload = None
        smask_obj = obj.get("/SMask")

        largest_side = max(base_im.width, base_im.height)
        if largest_side > max_dim:
            scale = max_dim / largest_side
            new_w = max(1, round(base_im.width * scale))
            new_h = max(1, round(base_im.height * scale))

            can_resize = True
            if isinstance(smask_obj, pikepdf.Stream):
                smask_payload = _prepare_resized_smask(smask_obj, scale)
                if smask_payload is None:
                    can_resize = False

            if can_resize and (new_w != base_im.width or new_h != base_im.height):
                working_im = stack.enter_context(
                    base_im.resize((new_w, new_h), Image.Resampling.LANCZOS)
                )
                resized = True

        if not resized and orig_len < _MIN_RECOMPRESS_BYTES:
            return False

        if working_im.mode == "P":
            working_im = stack.enter_context(working_im.convert("RGB"))
        elif working_im.mode in ("RGBA", "LA", "PA"):
            return False
        elif working_im.mode not in ("RGB", "L", "CMYK"):
            working_im = stack.enter_context(working_im.convert("RGB"))

        best_bytes, best_filter = _encode_best_candidate(working_im, jpeg_quality, is_dct)

        # Avoid lossy re-encoding at original dimensions unless savings are meaningful
        threshold = 0.92 if (not resized and is_dct and best_filter == pikepdf.Name.DCTDecode) else 0.97
        if len(best_bytes) >= orig_len * threshold:
            return False

        obj.write(best_bytes, filter=best_filter)
        obj["/Width"] = working_im.width
        obj["/Height"] = working_im.height
        obj["/BitsPerComponent"] = 8

        if working_im.mode == "L":
            obj["/ColorSpace"] = pikepdf.Name.DeviceGray
        elif working_im.mode == "CMYK":
            if not _is_icc_with_n(obj.get("/ColorSpace"), 4):
                obj["/ColorSpace"] = pikepdf.Name.DeviceCMYK
        else:
            if not _is_icc_with_n(obj.get("/ColorSpace"), 3):
                obj["/ColorSpace"] = pikepdf.Name.DeviceRGB

        if smask_payload is not None and isinstance(smask_obj, pikepdf.Stream):
            sm_bytes, sm_w, sm_h = smask_payload
            smask_obj.write(sm_bytes, filter=pikepdf.Name.FlateDecode)
            smask_obj["/Width"] = sm_w
            smask_obj["/Height"] = sm_h
            smask_obj["/BitsPerComponent"] = 8
            smask_obj["/ColorSpace"] = pikepdf.Name.DeviceGray

        return True


def merge(input_paths: list, output_path: str) -> None:
    """Merge a list of PDF file paths into a single output file."""
    merged = pikepdf.Pdf.new()
    try:
        for path in input_paths:
            with _open_pdf(path) as src:
                merged.pages.extend(src.pages)
        _save_compressed(merged, output_path)
        logger.info("Merged %d files → %s", len(input_paths), output_path)
    finally:
        merged.close()


def split(input_path: str, page_number: int, output_folder: str) -> tuple:
    """
    Split a PDF after *page_number*.

    Returns:
        (filename_part1, filename_part2)

    Raises:
        ValueError: if the PDF has fewer than 2 pages or page_number is out of range.
    """
    with _open_pdf(input_path) as src:
        total_pages = len(src.pages)
        if total_pages < 2:
            raise ValueError("PDF must have at least 2 pages to split.")
        if page_number < 1 or page_number >= total_pages:
            raise ValueError(
                f"Invalid page number. Enter a value between 1 and {total_pages - 1}."
            )

        uid = uuid.uuid4().hex
        name1 = f"part1_{uid}.pdf"
        name2 = f"part2_{uid}.pdf"

        part1 = pikepdf.Pdf.new()
        part2 = pikepdf.Pdf.new()
        try:
            part1.pages.extend(src.pages[:page_number])
            part2.pages.extend(src.pages[page_number:])
            _save_compressed(part1, os.path.join(output_folder, name1))
            _save_compressed(part2, os.path.join(output_folder, name2))
        finally:
            part1.close()
            part2.close()

    logger.info("Split %s at page %d → %s, %s", input_path, page_number, name1, name2)
    return name1, name2


def _remove_key(dictionary, key: str) -> None:
    if key in dictionary:
        del dictionary[key]


def compress(input_path: str, output_path: str, level: str = "medium") -> dict:
    """
    Compress a PDF by stripping unused resources, optimizing embedded images,
    and recompressing PDF streams and object streams via pikepdf/QPDF.

    Guarantees output is never larger than the input PDF.
    """
    preset = COMPRESSION_PRESETS.get(level)
    if preset is None:
        raise ValueError("Invalid compression level. Choose low, medium, or high.")

    original_size = os.path.getsize(input_path)
    optimized_images = 0

    with _open_pdf(input_path) as pdf:
        for page in pdf.pages:
            _remove_key(page.obj, "/Thumb")
            if preset["strip_piece_info"]:
                _remove_key(page.obj, "/PieceInfo")

        if preset["strip_piece_info"]:
            _remove_key(pdf.Root, "/PieceInfo")

        pdf.remove_unreferenced_resources()

        smask_objgens = set()
        image_objects = []
        seen_objgens = set()

        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Stream):
                continue
            if obj.get("/Subtype") != pikepdf.Name.Image:
                continue
            if obj.objgen not in seen_objgens:
                seen_objgens.add(obj.objgen)
                image_objects.append(obj)
            smask = obj.get("/SMask")
            if isinstance(smask, pikepdf.Stream):
                smask_objgens.add(smask.objgen)

        for obj in image_objects:
            try:
                if _optimize_single_image(
                    obj,
                    max_dim=preset["max_dim"],
                    jpeg_quality=preset["jpeg_quality"],
                    smask_objgens=smask_objgens,
                ):
                    optimized_images += 1
            except Exception as exc:
                logger.debug("Skipped image object %s during compression: %s", obj.objgen, exc)

        pdf.remove_unreferenced_resources()
        _save_compressed(pdf, output_path, recompress_flate=True)

    compressed_size = os.path.getsize(output_path)
    already_optimized = False
    if compressed_size >= original_size:
        shutil.copyfile(input_path, output_path)
        compressed_size = original_size
        already_optimized = True

    logger.info(
        "Compressed %s (level=%s, images_optimized=%d): %d → %d bytes",
        input_path,
        level,
        optimized_images,
        original_size,
        compressed_size,
    )
    return {
        "original_size": original_size,
        "compressed_size": compressed_size,
        "images_optimized": optimized_images,
        "already_optimized": already_optimized,
    }


def _prepare_image_for_pdf(image_path: str) -> tuple:
    """
    Validate and normalize an image path for img2pdf.

    Returns (source_path, temp_path_or_none). Caller must remove temp_path if set.
    """
    with Image.open(image_path) as raw_image:
        orig_format = raw_image.format
        orientation = raw_image.getexif().get(274, 1)  # 274 = EXIF Orientation
        is_animated = getattr(raw_image, "is_animated", False)
        has_alpha = (
            raw_image.mode in ("RGBA", "LA", "PA")
            or (raw_image.mode == "P" and "transparency" in raw_image.info)
        )
        needs_reencode = (
            orig_format not in ("JPEG", "PNG")
            or orientation != 1
            or is_animated
            or has_alpha
            or raw_image.mode not in ("RGB", "L", "1", "CMYK")
        )

        if not needs_reencode:
            return image_path, None

        with ExitStack() as stack:
            if is_animated:
                raw_image.seek(0)
            img = stack.enter_context(ImageOps.exif_transpose(raw_image))

            if img.mode in ("RGBA", "LA", "PA") or (
                img.mode == "P" and "transparency" in img.info
            ):
                rgba = stack.enter_context(img.convert("RGBA"))
                bg = stack.enter_context(Image.new("RGB", rgba.size, (255, 255, 255)))
                bg.paste(rgba, mask=rgba.getchannel("A"))
                out_img = bg
            elif img.mode not in ("RGB", "L", "1", "CMYK"):
                out_img = stack.enter_context(img.convert("RGB"))
            else:
                out_img = img

            stem = os.path.splitext(image_path)[0]
            if orig_format == "JPEG" and out_img.mode in ("RGB", "L", "CMYK"):
                temp_path = f"{stem}_tmp_{uuid.uuid4().hex}.jpg"
                out_img.save(temp_path, "JPEG", quality=92, optimize=True)
            else:
                temp_path = f"{stem}_tmp_{uuid.uuid4().hex}.png"
                out_img.save(temp_path, "PNG", optimize=True)
            return temp_path, temp_path


def convert_images(image_paths: list) -> bytes:
    """
    Convert one or more image files into a single multi-page PDF.

    Handles EXIF orientation, alpha compositing onto white, animated images
    (first frame), and non-JPEG/PNG formats. Always cleans up temporary files.
    """
    if not image_paths:
        raise ValueError("Please provide at least one image.")

    temp_paths = []
    source_paths = []
    try:
        for path in image_paths:
            src, tmp = _prepare_image_for_pdf(path)
            source_paths.append(src)
            if tmp:
                temp_paths.append(tmp)

        pdf_bytes = img2pdf.convert(source_paths)
        logger.info("Converted %d image(s) → PDF (%d bytes)", len(image_paths), len(pdf_bytes))
        return pdf_bytes
    finally:
        for tmp in temp_paths:
            if os.path.exists(tmp):
                os.remove(tmp)


def convert_image(image_path: str) -> bytes:
    """Convert a single image file to PDF bytes."""
    return convert_images([image_path])


def rotate(input_path: str, output_path: str, degrees: int) -> None:
    """Rotate every page in a PDF by *degrees* (90, 180, or 270)."""
    if degrees not in (90, 180, 270):
        raise ValueError("Rotation must be 90, 180, or 270 degrees.")
    with _open_pdf(input_path) as pdf:
        for page in pdf.pages:
            page.rotate(degrees, True)
        _save_compressed(pdf, output_path)
    logger.info("Rotated %s by %d° → %s", input_path, degrees, output_path)


def protect(input_path: str, output_path: str, password: str, mode: str = "encrypt") -> None:
    """Encrypt (add AES-256 password) or decrypt (unlock) a PDF."""
    if not password:
        raise ValueError("Please enter a password.")
    if mode not in ("encrypt", "decrypt"):
        raise ValueError("Invalid mode. Choose encrypt or decrypt.")

    if mode == "encrypt":
        with _open_pdf(input_path) as pdf:
            pdf.save(
                output_path,
                compress_streams=True,
                object_stream_mode=pikepdf.ObjectStreamMode.generate,
                encryption=pikepdf.Encryption(user=password, owner=password, R=6),
            )
        logger.info("Protected %s with AES-256 → %s", input_path, output_path)
        return

    try:
        with pikepdf.open(input_path, password=password) as pdf:
            _save_compressed(pdf, output_path)
    except pikepdf.PasswordError as exc:
        raise PdfProcessingError("Incorrect password. Unable to unlock this PDF.") from exc
    except pikepdf.PdfError as exc:
        raise PdfProcessingError("Invalid or corrupted PDF file.") from exc
    logger.info("Unlocked %s → %s", input_path, output_path)


def parse_page_selection(spec: str, total_pages: int) -> list:
    """Parse a 1-based page selection like '1-3, 5, 8' into a list of page numbers."""
    if not spec or not spec.strip():
        raise ValueError("Please specify pages or ranges (e.g., 1-3, 5).")

    selected = []
    for raw_part in spec.split(","):
        part = raw_part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = int(bounds[0].strip())
                end = int(bounds[1].strip())
            except ValueError as exc:
                raise ValueError(f"Invalid page range '{part}'.") from exc
            if start < 1 or end > total_pages:
                raise ValueError(f"Page range '{part}' is out of bounds (1–{total_pages}).")
            if start > end:
                raise ValueError(f"Invalid range '{part}'. Start page must be ≤ end page.")
            selected.extend(range(start, end + 1))
        else:
            try:
                page_num = int(part)
            except ValueError as exc:
                raise ValueError(f"Invalid page number '{part}'.") from exc
            if page_num < 1 or page_num > total_pages:
                raise ValueError(f"Page {page_num} is out of bounds (1–{total_pages}).")
            selected.append(page_num)

    if not selected:
        raise ValueError("Please specify at least one valid page number.")
    return selected


def organize(input_path: str, output_path: str, pages_spec: str, mode: str = "extract") -> dict:
    """Extract or delete specified pages from a PDF."""
    if mode not in ("extract", "delete"):
        raise ValueError("Invalid mode. Choose extract or delete.")

    with _open_pdf(input_path) as src:
        total_pages = len(src.pages)
        parsed = parse_page_selection(pages_spec, total_pages)

        if mode == "extract":
            keep_pages = parsed
        else:
            to_delete = set(parsed)
            keep_pages = [p for p in range(1, total_pages + 1) if p not in to_delete]
            if not keep_pages:
                raise ValueError("Cannot delete all pages from the PDF.")

        out_pdf = pikepdf.Pdf.new()
        try:
            for p_num in keep_pages:
                out_pdf.pages.append(src.pages[p_num - 1])
            _save_compressed(out_pdf, output_path)
            result_pages = len(out_pdf.pages)
        finally:
            out_pdf.close()

    logger.info(
        "Organized %s (mode=%s, spec=%s): %d → %d pages",
        input_path,
        mode,
        pages_spec,
        total_pages,
        result_pages,
    )
    return {"original_pages": total_pages, "result_pages": result_pages}


_WATERMARK_COLORS = {
    "gray": (0.45, 0.45, 0.45),
    "red":  (0.85, 0.15, 0.18),
    "blue": (0.15, 0.35, 0.85),
    "dark": (0.10, 0.10, 0.15),
}


def _escape_pdf_literal(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_vector_watermark_page(
    overlay_pdf: pikepdf.Pdf,
    width: float,
    height: float,
    text: str,
    position: str,
    opacity: float,
    rgb: tuple,
):
    """Create a transparent vector watermark page of size (width, height)."""
    ov_page = overlay_pdf.add_blank_page(page_size=(width, height))
    gs = overlay_pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.ExtGState, ca=opacity, CA=opacity)
    )
    font = overlay_pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name("/Helvetica-Bold"),
            Encoding=pikepdf.Name.WinAnsiEncoding,
        )
    )
    ov_page["/Resources"] = pikepdf.Dictionary(
        Font=pikepdf.Dictionary(F1=font),
        ExtGState=pikepdf.Dictionary(GS1=gs),
    )

    if position == "footer":
        fs = max(12.0, min(22.0, width * 0.03))
        text_w = len(text) * fs * 0.56
        tx = max(20.0, width - text_w - 28.0)
        ty = 24.0
        angle = 0.0
    else:
        angle = math.radians(45) if position == "diagonal" else 0.0
        span = (math.hypot(width, height) * 0.55) if position == "diagonal" else (width * 0.78)
        fs = max(14.0, min(68.0, span / max(1.0, len(text) * 0.56)))
        text_w = len(text) * fs * 0.56
        text_h = fs * 0.72
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        cx, cy = width / 2.0, height / 2.0
        tx = cx + (-text_w / 2.0) * cos_a - (-text_h / 2.0) * sin_a
        ty = cy + (-text_w / 2.0) * sin_a + (-text_h / 2.0) * cos_a

    cos_a, sin_a = math.cos(angle), math.sin(angle)
    r, g, b = rgb
    escaped = _escape_pdf_literal(text)
    stream_str = (
        f"q /GS1 gs {r:.3f} {g:.3f} {b:.3f} rg "
        f"BT /F1 {fs:.2f} Tf "
        f"{cos_a:.5f} {sin_a:.5f} {-sin_a:.5f} {cos_a:.5f} {tx:.2f} {ty:.2f} Tm "
        f"({escaped}) Tj ET Q"
    )
    ov_page["/Contents"] = overlay_pdf.make_stream(stream_str.encode("latin-1"))
    return ov_page


def _load_unicode_font(size: int):
    """Load a TrueType font capable of rendering Unicode text, or default font."""
    candidates = (
        "Nirmala.ttc",
        "segoeui.ttf",
        "arial.ttf",
        "DejaVuSans-Bold.ttf",
        "DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _build_raster_watermark_page(
    overlay_pdf: pikepdf.Pdf,
    width: float,
    height: float,
    text: str,
    position: str,
    opacity: float,
    rgb: tuple,
):
    """Fallback transparent watermark page for non-Latin1 Unicode text."""
    scale = 2
    img_w = max(200, int(round(width * scale)))
    img_h = max(200, int(round(height * scale)))

    with Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0)) as canvas:
        font = _load_unicode_font(48)
        draw_text = text
        if isinstance(font, ImageFont.ImageFont) and not hasattr(font, "path"):
            draw_text = text.encode("latin-1", "replace").decode("latin-1")

        alpha = int(round(opacity * 255))
        rgba_color = (int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255), alpha)

        text_layer = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        try:
            t_draw = ImageDraw.Draw(text_layer)
            bbox = t_draw.textbbox((0, 0), draw_text, font=font)
            tw, th = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
            txt_img = Image.new("RGBA", (tw + 24, th + 24), (0, 0, 0, 0))
            ImageDraw.Draw(txt_img).text((12 - bbox[0], 12 - bbox[1]), draw_text, fill=rgba_color, font=font)

            target_w = int(img_w * (0.28 if position == "footer" else 0.65))
            ratio = target_w / txt_img.width
            scaled_txt = txt_img.resize(
                (max(1, target_w), max(1, int(txt_img.height * ratio))),
                Image.Resampling.LANCZOS,
            )
            if position == "diagonal":
                rotated = scaled_txt.rotate(45, expand=True, resample=Image.Resampling.BICUBIC)
                px = (img_w - rotated.width) // 2
                py = (img_h - rotated.height) // 2
                canvas.paste(rotated, (px, py), rotated)
                rotated.close()
            elif position == "footer":
                px = max(20, img_w - scaled_txt.width - 40)
                py = max(20, img_h - scaled_txt.height - 30)
                canvas.paste(scaled_txt, (px, py), scaled_txt)
            else:
                px = (img_w - scaled_txt.width) // 2
                py = (img_h - scaled_txt.height) // 2
                canvas.paste(scaled_txt, (px, py), scaled_txt)

            scaled_txt.close()
            txt_img.close()
        finally:
            text_layer.close()

        rgb_img = canvas.convert("RGB")
        alpha_img = canvas.getchannel("A")
        try:
            ov_page = overlay_pdf.add_blank_page(page_size=(width, height))
            im_obj = pikepdf.Stream(overlay_pdf, zlib.compress(rgb_img.tobytes(), level=9))
            im_obj["/Type"] = pikepdf.Name.XObject
            im_obj["/Subtype"] = pikepdf.Name.Image
            im_obj["/Width"] = img_w
            im_obj["/Height"] = img_h
            im_obj["/ColorSpace"] = pikepdf.Name.DeviceRGB
            im_obj["/BitsPerComponent"] = 8
            im_obj["/Filter"] = pikepdf.Name.FlateDecode

            smask = pikepdf.Stream(overlay_pdf, zlib.compress(alpha_img.tobytes(), level=9))
            smask["/Type"] = pikepdf.Name.XObject
            smask["/Subtype"] = pikepdf.Name.Image
            smask["/Width"] = img_w
            smask["/Height"] = img_h
            smask["/ColorSpace"] = pikepdf.Name.DeviceGray
            smask["/BitsPerComponent"] = 8
            smask["/Filter"] = pikepdf.Name.FlateDecode
            im_obj["/SMask"] = overlay_pdf.make_indirect(smask)

            ov_page["/Resources"] = pikepdf.Dictionary(
                XObject=pikepdf.Dictionary(WM=overlay_pdf.make_indirect(im_obj))
            )
            ov_page["/Contents"] = overlay_pdf.make_stream(
                f"q {width:.2f} 0 0 {height:.2f} 0 0 cm /WM Do Q".encode("ascii")
            )
            return ov_page
        finally:
            rgb_img.close()
            alpha_img.close()


def watermark(
    input_path: str,
    output_path: str,
    text: str,
    position: str = "diagonal",
    opacity: float = 0.3,
    color: str = "gray",
) -> None:
    """Stamp a transparent text watermark onto every page of a PDF."""
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Please enter watermark text.")
    if len(clean_text) > 80:
        raise ValueError("Watermark text must be 80 characters or fewer.")
    if position not in ("diagonal", "center", "footer"):
        raise ValueError("Invalid watermark position.")
    if not (0.05 <= opacity <= 0.9):
        raise ValueError("Opacity must be between 0.05 and 0.9.")
    rgb = _WATERMARK_COLORS.get(color)
    if rgb is None:
        raise ValueError("Invalid watermark color.")

    try:
        clean_text.encode("latin-1")
        is_latin1 = True
    except UnicodeEncodeError:
        is_latin1 = False

    with _open_pdf(input_path) as pdf, pikepdf.Pdf.new() as overlay_pdf:
        cache = {}
        for page in pdf.pages:
            box = page.cropbox
            w = max(1.0, float(box[2]) - float(box[0]))
            h = max(1.0, float(box[3]) - float(box[1]))
            key = (round(w, 2), round(h, 2))
            if key not in cache:
                if is_latin1:
                    cache[key] = _build_vector_watermark_page(
                        overlay_pdf, w, h, clean_text, position, opacity, rgb
                    )
                else:
                    cache[key] = _build_raster_watermark_page(
                        overlay_pdf, w, h, clean_text, position, opacity, rgb
                    )
            page.add_overlay(cache[key])

        _save_compressed(pdf, output_path)
    logger.info("Watermarked %s (position=%s) → %s", input_path, position, output_path)
