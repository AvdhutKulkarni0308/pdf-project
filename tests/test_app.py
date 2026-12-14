import io
import os
import shutil
import tempfile
import unittest

import img2pdf
import pikepdf
from PIL import Image

from app import create_app


def _make_blank_pdf(pages: int = 1) -> bytes:
    buf = io.BytesIO()
    with pikepdf.new() as pdf:
        for _ in range(pages):
            pdf.add_blank_page()
        pdf.save(buf)
    return buf.getvalue()


def _make_heavy_image_pdf() -> bytes:
    """Create a realistic multi-image PDF (high-res JPEG + uncompressed RGB + SMask)."""
    # High-res photo-like JPEG (2400x1800)
    noise = Image.effect_noise((800, 600), 40).convert("RGB").resize((2400, 1800))
    jpg_buf = io.BytesIO()
    noise.save(jpg_buf, format="JPEG", quality=95)
    base_pdf = img2pdf.convert(jpg_buf.getvalue())

    # Add a second page with an uncompressed RGB image + SMask alpha channel
    with pikepdf.open(io.BytesIO(base_pdf)) as pdf:
        page = pdf.add_blank_page(page_size=(612, 792))
        w, h = 1800, 1200
        raw_rgb = os.urandom(w * h * 3) if False else (b"\x20\x60\xb0" * (w * h))
        img_stream = pikepdf.Stream(pdf, raw_rgb)
        img_stream["/Type"] = pikepdf.Name.XObject
        img_stream["/Subtype"] = pikepdf.Name.Image
        img_stream["/Width"] = w
        img_stream["/Height"] = h
        img_stream["/ColorSpace"] = pikepdf.Name.DeviceRGB
        img_stream["/BitsPerComponent"] = 8

        smask = pikepdf.Stream(pdf, b"\xc0" * (w * h))
        smask["/Type"] = pikepdf.Name.XObject
        smask["/Subtype"] = pikepdf.Name.Image
        smask["/Width"] = w
        smask["/Height"] = h
        smask["/ColorSpace"] = pikepdf.Name.DeviceGray
        smask["/BitsPerComponent"] = 8
        img_stream["/SMask"] = pdf.make_indirect(smask)

        # Also add an unreferenced large stream to verify orphan removal
        orphan = pikepdf.Stream(pdf, b"X" * 50000)
        pdf.make_indirect(orphan)

        page["/Resources"] = pikepdf.Dictionary(
            XObject=pikepdf.Dictionary(Im1=pdf.make_indirect(img_stream))
        )
        page["/Contents"] = pikepdf.Stream(pdf, b"q 400 0 0 300 100 200 cm /Im1 Do Q")

        out = io.BytesIO()
        pdf.save(out, compress_streams=False)
        return out.getvalue()


class PdfToolkitTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="pdf_toolkit_test_")
        self.app = create_app("testing")
        self.app.config["UPLOAD_FOLDER"] = os.path.join(self.tmpdir, "uploads")
        self.app.config["RESULT_FOLDER"] = os.path.join(self.tmpdir, "results")
        os.makedirs(self.app.config["UPLOAD_FOLDER"], exist_ok=True)
        os.makedirs(self.app.config["RESULT_FOLDER"], exist_ok=True)
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_index_renders(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Compress PDF", res.data)
        self.assertIn(b"Multi-Image to PDF", res.data)
        self.assertIn(b"Protect &amp; Unlock PDF", res.data)
        self.assertIn(b"Organize Pages", res.data)
        self.assertIn(b"Watermark PDF", res.data)
        self.assertIn(b'data-level="medium"', res.data)

    def test_compress_reduces_heavy_pdf_across_levels(self):
        heavy_pdf = _make_heavy_image_pdf()
        sizes = {}

        for level in ("low", "medium", "high"):
            res = self.client.post(
                "/api/compress",
                data={
                    "file": (io.BytesIO(heavy_pdf), "report.pdf"),
                    "level": level,
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(res.status_code, 200, res.get_json())
            data = res.get_json()
            self.assertTrue(data["success"])
            self.assertFalse(data["already_optimized"])
            self.assertGreater(data["reduction"], 50.0)
            self.assertTrue(data["filename"].endswith(".pdf"))
            self.assertEqual(data["display_name"], "report_compressed.pdf")
            sizes[level] = data["size"]

            dl = self.client.get(data["download_url"] + "?name=My%20Compressed%20Notes")
            self.assertEqual(dl.status_code, 200)
            self.assertIn("My Compressed Notes.pdf", dl.headers.get("Content-Disposition", ""))
            dl_data = dl.data
            dl.close()
            with pikepdf.open(io.BytesIO(dl_data)) as out_pdf:
                self.assertEqual(len(out_pdf.pages), 2)
                # Verify SMask and parent image dimensions stay matched
                im1 = out_pdf.pages[1]["/Resources"]["/XObject"]["/Im1"]
                self.assertEqual(int(im1["/Width"]), int(im1["/SMask"]["/Width"]))
                self.assertEqual(int(im1["/Height"]), int(im1["/SMask"]["/Height"]))

        self.assertLessEqual(sizes["high"], sizes["medium"])
        self.assertLessEqual(sizes["medium"], sizes["low"])
        self.assertLess(sizes["low"], len(heavy_pdf))
        # Uploads folder must be cleaned up immediately
        self.assertEqual(os.listdir(self.app.config["UPLOAD_FOLDER"]), [])

    def test_compress_never_inflates_tiny_pdf(self):
        tiny_pdf = _make_blank_pdf(1)
        res = self.client.post(
            "/api/compress",
            data={"file": (io.BytesIO(tiny_pdf), "tiny.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertLessEqual(data["size"], data["original_size"])
        self.assertGreaterEqual(data["reduction"], 0.0)

    def test_compress_rejects_invalid_level_and_locked_pdf(self):
        tiny_pdf = _make_blank_pdf(1)
        res = self.client.post(
            "/api/compress",
            data={"file": (io.BytesIO(tiny_pdf), "tiny.pdf"), "level": "ultra"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 400)

        locked_buf = io.BytesIO()
        with pikepdf.open(io.BytesIO(tiny_pdf)) as pdf:
            pdf.save(
                locked_buf,
                encryption=pikepdf.Encryption(user="secret", owner="owner", R=6),
            )
        res2 = self.client.post(
            "/api/compress",
            data={"file": (io.BytesIO(locked_buf.getvalue()), "locked.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res2.status_code, 400)
        self.assertIn("password-protected", res2.get_json()["error"].lower())

    def test_compress_non_ascii_filename_keeps_pdf_extension(self):
        tiny_pdf = _make_blank_pdf(1)
        res = self.client.post(
            "/api/compress",
            data={"file": (io.BytesIO(tiny_pdf), "文档.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["filename"].endswith(".pdf"))

    def test_merge_and_download(self):
        p1 = _make_blank_pdf(2)
        p2 = _make_blank_pdf(3)
        res = self.client.post(
            "/api/merge",
            data={
                "files": [
                    (io.BytesIO(p1), "a.pdf"),
                    (io.BytesIO(p2), "b.pdf"),
                ]
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        dl = self.client.get(data["download_url"])
        self.assertEqual(dl.status_code, 200)
        dl_data = dl.data
        dl.close()
        with pikepdf.open(io.BytesIO(dl_data)) as merged:
            self.assertEqual(len(merged.pages), 5)

    def test_split_and_validation(self):
        p3 = _make_blank_pdf(3)
        res = self.client.post(
            "/api/split",
            data={"file": (io.BytesIO(p3), "three.pdf"), "page": "2"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        files = res.get_json()["files"]
        self.assertEqual(len(files), 2)

        dl1 = self.client.get(files[0]["download_url"])
        dl2 = self.client.get(files[1]["download_url"])
        d1, d2 = dl1.data, dl2.data
        dl1.close()
        dl2.close()
        with pikepdf.open(io.BytesIO(d1)) as f1, pikepdf.open(io.BytesIO(d2)) as f2:
            self.assertEqual(len(f1.pages), 2)
            self.assertEqual(len(f2.pages), 1)

        p1 = _make_blank_pdf(1)
        res_single = self.client.post(
            "/api/split",
            data={"file": (io.BytesIO(p1), "one.pdf"), "page": "1"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_single.status_code, 400)
        self.assertIn("at least 2 pages", res_single.get_json()["error"])

    def test_rotate(self):
        p2 = _make_blank_pdf(2)
        res = self.client.post(
            "/api/rotate",
            data={"file": (io.BytesIO(p2), "rot.pdf"), "degrees": "90"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        dl = self.client.get(res.get_json()["download_url"])
        dl_data = dl.data
        dl.close()
        with pikepdf.open(io.BytesIO(dl_data)) as rotated:
            for page in rotated.pages:
                self.assertEqual(int(page.get("/Rotate", 0)), 90)

    def test_convert_multi_images_including_rgba_and_webp(self):
        rgba_buf = io.BytesIO()
        Image.new("RGBA", (120, 80), (255, 0, 0, 128)).save(rgba_buf, "PNG")

        pal_buf = io.BytesIO()
        p_img = Image.new("RGBA", (100, 100), (0, 128, 255, 0)).convert("P")
        p_img.save(pal_buf, "PNG", transparency=0)

        webp_buf = io.BytesIO()
        Image.new("RGB", (100, 100), (10, 200, 50)).save(webp_buf, "WEBP")

        res = self.client.post(
            "/api/convert",
            data={
                "images": [
                    (io.BytesIO(rgba_buf.getvalue()), "alpha.png"),
                    (io.BytesIO(pal_buf.getvalue()), "pal.png"),
                    (io.BytesIO(webp_buf.getvalue()), "pic.webp"),
                ]
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        data = res.get_json()
        self.assertEqual(data["display_name"], "images_combined.pdf")
        self.assertEqual(data["page_count"], 3)

        dl = self.client.get(data["download_url"])
        try:
            dl_data = dl.data
        finally:
            dl.close()
        with pikepdf.open(io.BytesIO(dl_data)) as pdf:
            self.assertEqual(len(pdf.pages), 3)
        self.assertEqual(os.listdir(self.app.config["UPLOAD_FOLDER"]), [])

    def test_protect_and_unlock_pdf(self):
        p2 = _make_blank_pdf(2)
        res = self.client.post(
            "/api/protect",
            data={"file": (io.BytesIO(p2), "secret.pdf"), "mode": "encrypt", "password": "mypassword"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200, res.get_json())
        enc_data = res.get_json()
        self.assertEqual(enc_data["display_name"], "secret_protected.pdf")

        dl_enc = self.client.get(enc_data["download_url"])
        try:
            encrypted_bytes = dl_enc.data
        finally:
            dl_enc.close()

        with self.assertRaises(pikepdf.PasswordError):
            pikepdf.open(io.BytesIO(encrypted_bytes))

        # Wrong password rejected with 400
        res_bad = self.client.post(
            "/api/protect",
            data={"file": (io.BytesIO(encrypted_bytes), "secret.pdf"), "mode": "decrypt", "password": "wrong"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_bad.status_code, 400)

        # Correct password unlocks cleanly
        res_ok = self.client.post(
            "/api/protect",
            data={"file": (io.BytesIO(encrypted_bytes), "secret.pdf"), "mode": "decrypt", "password": "mypassword"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_ok.status_code, 200, res_ok.get_json())
        dec_data = res_ok.get_json()
        self.assertEqual(dec_data["display_name"], "secret_unlocked.pdf")

        dl_dec = self.client.get(dec_data["download_url"])
        try:
            unlocked_bytes = dl_dec.data
        finally:
            dl_dec.close()
        with pikepdf.open(io.BytesIO(unlocked_bytes)) as unlocked:
            self.assertEqual(len(unlocked.pages), 2)

    def test_organize_extract_and_delete_pages(self):
        p5 = _make_blank_pdf(5)
        res_ext = self.client.post(
            "/api/organize",
            data={"file": (io.BytesIO(p5), "deck.pdf"), "mode": "extract", "pages": "5, 1-2"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_ext.status_code, 200, res_ext.get_json())
        ext_data = res_ext.get_json()
        self.assertEqual(ext_data["original_pages"], 5)
        self.assertEqual(ext_data["result_pages"], 3)
        self.assertEqual(ext_data["display_name"], "deck_extracted.pdf")

        res_del = self.client.post(
            "/api/organize",
            data={"file": (io.BytesIO(p5), "deck.pdf"), "mode": "delete", "pages": "2, 4-5"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_del.status_code, 200, res_del.get_json())
        self.assertEqual(res_del.get_json()["result_pages"], 2)

        # Cannot delete all pages
        res_empty = self.client.post(
            "/api/organize",
            data={"file": (io.BytesIO(p5), "deck.pdf"), "mode": "delete", "pages": "1-5"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res_empty.status_code, 400)

    def test_watermark_vector_and_unicode_fallback(self):
        p2 = _make_blank_pdf(2)
        for text, pos, col in (
            ("CONFIDENTIAL", "diagonal", "red"),
            ("Draft © 2026 — नमस्ते", "footer", "blue"),
        ):
            res = self.client.post(
                "/api/watermark",
                data={
                    "file": (io.BytesIO(p2), "contract.pdf"),
                    "text": text,
                    "position": pos,
                    "opacity": "0.3",
                    "color": col,
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(res.status_code, 200, res.get_json())
            data = res.get_json()
            self.assertEqual(data["display_name"], "contract_watermarked.pdf")

            dl = self.client.get(data["download_url"])
            try:
                dl_data = dl.data
            finally:
                dl.close()
            with pikepdf.open(io.BytesIO(dl_data)) as out_pdf:
                self.assertEqual(len(out_pdf.pages), 2)


    def test_download_sanitizes_custom_name(self):
        tiny_pdf = _make_blank_pdf(1)
        res = self.client.post(
            "/api/compress",
            data={"file": (io.BytesIO(tiny_pdf), "BI-ISE-B58.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["display_name"], "BI-ISE-B58_compressed.pdf")

        dl = self.client.get(data["download_url"] + "?name=../evil:name*.pdf")
        try:
            self.assertEqual(dl.status_code, 200)
            disposition = dl.headers.get("Content-Disposition", "")
            self.assertIn("evilname.pdf", disposition)
            self.assertNotIn("/", disposition)
            self.assertNotIn("..", disposition)
        finally:
            dl.close()


if __name__ == "__main__":
    unittest.main()
