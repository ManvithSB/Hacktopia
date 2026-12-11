"""Real local OCR engine using pytesseract + Tesseract.

This module performs actual pixel-based OCR on uploaded images.
It does NOT use image metadata, hardcoded strings, or external APIs.

Requirements:
    - Python package: pytesseract (pip install pytesseract)
    - System binary: Tesseract OCR (https://github.com/UB-Mannheim/tesseract/wiki)
"""

import io
import os
import warnings
from typing import Optional

import pytesseract
from PIL import Image, UnidentifiedImageError

from backend.protection import MAX_IMAGE_UPLOAD_BYTES

# Configure Tesseract path for Windows if not in PATH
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

# Supported image MIME types
SUPPORTED_TYPES = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/webp": "WEBP",
}

MAX_SIZE = MAX_IMAGE_UPLOAD_BYTES
MAX_IMAGE_WIDTH = 10_000
MAX_IMAGE_HEIGHT = 10_000
MAX_IMAGE_PIXELS = 20_000_000
OCR_TIMEOUT_SECONDS = 10
SUPPORTED_FORMATS = {"PNG", "JPEG", "WEBP"}


class TesseractUnavailableError(RuntimeError):
    pass


class OCRTimeoutError(TimeoutError):
    pass


class OCRProcessingError(RuntimeError):
    pass


class OCRBusyError(RuntimeError):
    pass


def _load_image(image_bytes: bytes) -> Image.Image:
    if len(image_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise ValueError("Image is too large. Maximum allowed size is 10 MB.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(image_bytes))
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        UnidentifiedImageError,
        ValueError,
    ):
        raise ValueError("Image is malformed or unreadable.") from None

    if img.format not in SUPPORTED_FORMATS:
        img.close()
        raise ValueError("Unsupported image format.")
    if (
        img.width > MAX_IMAGE_WIDTH
        or img.height > MAX_IMAGE_HEIGHT
        or img.width * img.height > MAX_IMAGE_PIXELS
    ):
        img.close()
        raise ValueError("Image dimensions exceed the supported limits.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img.load()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ):
        img.close()
        raise ValueError("Image is malformed or unreadable.") from None

    return img


def extract_text_from_image(image_bytes: bytes, language: Optional[str] = "en") -> str:
    """Extract text from image pixels using Tesseract OCR.

    Parameters:
        image_bytes: Raw image file data (PNG, JPEG, or WEBP).
        language: Language code (kept for API compatibility; Tesseract
                  uses its own language packs configured at system level).

    Returns:
        Extracted plain text stripped of leading/trailing whitespace.

    Raises:
        ValueError: If image is too large, unreadable, or OCR extracts no text.
        RuntimeError: If the Tesseract binary is not installed or not found.
    """
    img = _load_image(image_bytes)
    ocr_image = None
    try:
        try:
            ocr_image = img if img.mode in ("RGB", "L") else img.convert("RGB")
        except (OSError, ValueError):
            raise ValueError("Image is malformed or unreadable.") from None
        raw_text = pytesseract.image_to_string(
            ocr_image,
            timeout=OCR_TIMEOUT_SECONDS,
        )
    except pytesseract.TesseractNotFoundError:
        raise TesseractUnavailableError(
            "Tesseract OCR engine is unavailable."
        ) from None
    except RuntimeError as exc:
        if "timeout" in str(exc).casefold():
            raise OCRTimeoutError("OCR processing timed out.") from None
        raise OCRProcessingError("OCR processing failed.") from None
    finally:
        if ocr_image is not None and ocr_image is not img:
            ocr_image.close()
        img.close()

    text = raw_text.strip()
    if not text:
        raise ValueError("OCR could not extract any text from the image.")

    return text
