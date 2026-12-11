"""Tests for the real OCR pipeline (pytesseract + Tesseract).

These tests generate images programmatically with rendered text and verify
that actual pixel-based OCR extracts the text and feeds it into the
Message Shield pipeline.

NOTE: These tests REQUIRE the Tesseract binary to be installed on the system.
      If Tesseract is not installed, tests will be skipped (not faked).
"""

import io
import os
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Check whether Tesseract is available before importing test client
# ---------------------------------------------------------------------------
_tesseract_available = True
_skip_reason = ""
try:
    import pytesseract
    if os.name == 'nt':
        common_paths = [
            r'C:\Program Files\Tesseract-OCR\tesseract.exe',
            r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe',
            r'C:\Users\JATHAN\AppData\Local\Tesseract-OCR\tesseract.exe'
        ]
        for path in common_paths:
            if os.path.exists(path):
                pytesseract.pytesseract.tesseract_cmd = path
                break
    pytesseract.get_tesseract_version()
except Exception as exc:
    _tesseract_available = False
    _skip_reason = f"Tesseract not available: {exc}"

from fastapi.testclient import TestClient
from fastapi import HTTPException

from backend.main import _read_upload_limited, app, rate_limiter
from backend.protection import MAX_IMAGE_UPLOAD_BYTES

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helpers: Generate test images with real rendered text
# ---------------------------------------------------------------------------
def _get_font(size: int = 40):
    """Return a TrueType font. Falls back to Pillow default if none found."""
    # Try common Windows fonts first
    for name in ["arial.ttf", "verdana.ttf", "calibri.ttf", "consola.ttf"]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    # Try common Linux paths
    for path in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
    ]:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    # Absolute fallback – Pillow built-in bitmap font
    return ImageFont.load_default()


def create_image_with_text(text: str, fmt: str = "PNG", size=(1200, 200)) -> bytes:
    """Create an image with the given text rendered as pixels.

    Args:
        text: The text to render onto the image.
        fmt: Image format – "PNG", "JPEG", or "WEBP".
        size: (width, height) tuple.

    Returns:
        Raw image bytes in the requested format.
    """
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    font = _get_font(36)
    draw.text((20, 40), text, fill="black", font=font)

    buf = io.BytesIO()
    save_kwargs = {}
    if fmt == "JPEG":
        # JPEG doesn't support RGBA
        save_kwargs["quality"] = 95
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


def create_blank_image(fmt: str = "PNG", size=(200, 200)) -> bytes:
    """Create a blank white image with no text."""
    img = Image.new("RGB", size, color="white")
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------
@unittest.skipUnless(_tesseract_available, _skip_reason)
class TestOCRPipeline(unittest.TestCase):
    """Tests that require a working Tesseract installation."""

    def setUp(self):
        rate_limiter.reset()

    # ------------------------------------------------------------------
    # 1. Real PNG with scam text → OCR → Message Shield signals
    # ------------------------------------------------------------------
    def test_png_scam_text(self):
        text = "URGENT your bank account will be blocked complete KYC now"
        img_bytes = create_image_with_text(text, fmt="PNG")
        resp = client.post(
            "/analyze/image",
            files={"image": ("scam.png", img_bytes, "image/png")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # The extracted text should contain key scam phrases
        extracted = data["extracted_text"].lower()
        self.assertIn("urgent", extracted)
        self.assertIn("bank", extracted)
        # Message Shield must have detected signals
        self.assertTrue(len(data["signals"]) > 0, "Expected at least one signal")
        self.assertEqual(data["input_source"], "image")
        self.assertIn("reasons", data)
        self.assertIn("risk_level", data)

    # ------------------------------------------------------------------
    # 2. Real JPEG with scam text
    # ------------------------------------------------------------------
    def test_jpeg_scam_text(self):
        text = "You won a lottery prize claim now send payment"
        img_bytes = create_image_with_text(text, fmt="JPEG")
        resp = client.post(
            "/analyze/image",
            files={"image": ("scam.jpg", img_bytes, "image/jpeg")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        extracted = data["extracted_text"].lower()
        self.assertIn("lottery", extracted)
        self.assertTrue(len(data["signals"]) > 0, "Expected at least one signal")
        self.assertEqual(data["input_source"], "image")

    # ------------------------------------------------------------------
    # 3. Real WEBP with scam text
    # ------------------------------------------------------------------
    def test_webp_scam_text(self):
        text = "URGENT send money immediately or account blocked"
        img_bytes = create_image_with_text(text, fmt="WEBP")
        resp = client.post(
            "/analyze/image",
            files={"image": ("scam.webp", img_bytes, "image/webp")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        extracted = data["extracted_text"].lower()
        self.assertIn("urgent", extracted)
        self.assertEqual(data["input_source"], "image")

    # ------------------------------------------------------------------
    # 4. OCR output reaches Message Shield and produces reasons
    # ------------------------------------------------------------------
    def test_ocr_feeds_message_shield(self):
        text = "Dear customer your account is suspended verify KYC immediately"
        img_bytes = create_image_with_text(text, fmt="PNG")
        resp = client.post(
            "/analyze/image",
            files={"image": ("kyc.png", img_bytes, "image/png")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        # Must have signals AND corresponding reasons
        self.assertTrue(len(data["signals"]) > 0)
        self.assertGreaterEqual(len(data["reasons"]), len(data["signals"]))
        # Coverage should indicate OCR path
        self.assertEqual(data["coverage"]["message"], "checked_via_ocr")
        self.assertEqual(data["coverage"]["qr"], "unsupported")
        self.assertEqual(data["risk_level"], "SUSPICIOUS")
        self.assertTrue(any("QR" in reason for reason in data["reasons"]))

    # ------------------------------------------------------------------
    # 5. Multilingual explanations on OCR output
    # ------------------------------------------------------------------
    def test_ocr_multilingual_hindi(self):
        text = "URGENT your bank account will be blocked complete KYC now"
        img_bytes = create_image_with_text(text, fmt="PNG")
        resp = client.post(
            "/analyze/image",
            files={"image": ("scam_hi.png", img_bytes, "image/png")},
            data={"language": "hi"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(len(data["reasons"]) > 0)
        # Hindi reasons should NOT be English (basic sanity)
        # They should contain Hindi Unicode characters if signals were found
        if data["signals"]:
            for reason in data["reasons"]:
                # At minimum, it should not be the signal key itself
                self.assertNotEqual(reason, data["signals"][0])

    # ------------------------------------------------------------------
    # 6. Blank image – no readable text → 400
    # ------------------------------------------------------------------
    def test_blank_image_no_text(self):
        img_bytes = create_blank_image(fmt="PNG")
        resp = client.post(
            "/analyze/image",
            files={"image": ("blank.png", img_bytes, "image/png")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("OCR could not extract any text", resp.json()["detail"])


class TestOCRValidation(unittest.TestCase):
    """Validation tests that do NOT require Tesseract (format/size checks)."""

    def setUp(self):
        rate_limiter.reset()

    # ------------------------------------------------------------------
    # 7. Unsupported format → 400
    # ------------------------------------------------------------------
    def test_unsupported_format(self):
        resp = client.post(
            "/analyze/image",
            files={"image": ("test.txt", b"hello world", "text/plain")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Unsupported image format", resp.json()["detail"])

    # ------------------------------------------------------------------
    # 8. Image > 10 MB → 400
    # ------------------------------------------------------------------
    def test_large_image_rejected(self):
        # Create a minimal valid PNG header + enough padding to exceed 10 MB
        # We use raw bytes rather than generating a real huge image (faster)
        img = Image.new("RGB", (100, 100), color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        small_png = buf.getvalue()
        # Pad to just over 10 MB
        padded = small_png + b"\x00" * (10 * 1024 * 1024 + 1)
        resp = client.post(
            "/analyze/image",
            files={"image": ("huge.png", padded, "image/png")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Image is too large", resp.json()["detail"])

    # ------------------------------------------------------------------
    # 9. Empty upload → 400
    # ------------------------------------------------------------------
    def test_empty_image(self):
        resp = client.post(
            "/analyze/image",
            files={"image": ("empty.png", b"", "image/png")},
            data={"language": "en"},
        )
        self.assertEqual(resp.status_code, 400)

    def test_malformed_image_is_rejected_without_internal_details(self):
        resp = client.post(
            "/analyze/image",
            files={"image": ("broken.png", b"not a PNG", "image/png")},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["detail"], "Image is malformed or unreadable.")

    def test_oversized_image_read_is_bounded(self):
        class FakeUpload:
            requested_bytes = None

            async def read(self, size):
                self.requested_bytes = size
                return b"x" * size

        upload = FakeUpload()
        with self.assertRaises(HTTPException) as context:
            import asyncio

            asyncio.run(_read_upload_limited(upload))
        self.assertEqual(upload.requested_bytes, MAX_IMAGE_UPLOAD_BYTES + 1)
        self.assertEqual(context.exception.status_code, 400)

    def test_tesseract_timeout_returns_gateway_timeout(self):
        image_bytes = create_image_with_text("test", fmt="PNG")
        with patch(
            "backend.engine.ocr.pytesseract.image_to_string",
            side_effect=RuntimeError("Tesseract process timeout"),
        ) as ocr_call:
            resp = client.post(
                "/analyze/image",
                files={"image": ("test.png", image_bytes, "image/png")},
            )

        self.assertEqual(resp.status_code, 504)
        self.assertEqual(resp.json()["detail"], "OCR processing timed out.")
        self.assertEqual(ocr_call.call_args.kwargs["timeout"], 10)

    def test_missing_tesseract_returns_service_unavailable(self):
        import pytesseract

        image_bytes = create_image_with_text("test", fmt="PNG")
        with patch(
            "backend.engine.ocr.pytesseract.image_to_string",
            side_effect=pytesseract.TesseractNotFoundError(),
        ):
            resp = client.post(
                "/analyze/image",
                files={"image": ("test.png", image_bytes, "image/png")},
            )

        self.assertEqual(resp.status_code, 503)
        self.assertEqual(
            resp.json()["detail"],
            "OCR service is temporarily unavailable.",
        )

    def test_internal_ocr_error_is_sanitized(self):
        image_bytes = create_image_with_text("test", fmt="PNG")
        with patch(
            "backend.engine.ocr.pytesseract.image_to_string",
            side_effect=RuntimeError("private internal detail"),
        ):
            resp = client.post(
                "/analyze/image",
                files={"image": ("test.png", image_bytes, "image/png")},
            )

        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.json()["detail"], "OCR processing failed.")
        self.assertNotIn("private internal detail", resp.text)

    def test_large_dimensions_are_rejected_before_decode(self):
        class HugeImage:
            format = "PNG"
            width = 10_001
            height = 10_001
            closed = False

            def close(self):
                self.closed = True

        huge_image = HugeImage()
        with patch("backend.engine.ocr.Image.open", return_value=huge_image):
            resp = client.post(
                "/analyze/image",
                files={"image": ("huge.png", b"header", "image/png")},
            )

        self.assertEqual(resp.status_code, 400)
        self.assertEqual(
            resp.json()["detail"],
            "Image dimensions exceed the supported limits.",
        )
        self.assertTrue(huge_image.closed)


if __name__ == "__main__":
    unittest.main()
