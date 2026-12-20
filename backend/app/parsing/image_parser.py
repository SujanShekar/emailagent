import io
import logging
import shutil
from typing import Tuple

logger = logging.getLogger(__name__)

# Security caps to prevent memory exhaustion / decompression bombs
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_IMAGE_PIXELS = 25_000_000  # 25 megapixels

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif")


def is_local_ocr_available() -> bool:
    """Return True if the offline Tesseract OCR binary is installed locally."""
    return shutil.which("tesseract") is not None


def extract_image_text_in_memory(
    raw_bytes: bytes,
    filename: str = "",
) -> Tuple[str, bool]:
    """
    Validate and extract text from image attachments strictly in memory using
    Pillow + local offline Tesseract OCR (if installed).
    Never writes files to disk and never calls any cloud/external API.

    Returns:
        (extracted_text, requires_ocr)
    """
    if not raw_bytes or len(raw_bytes) > MAX_IMAGE_SIZE:
        if len(raw_bytes) > MAX_IMAGE_SIZE:
            logger.warning(f"Image attachment '{filename}' rejected: exceeds {MAX_IMAGE_SIZE} bytes.")
        return "", False

    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            if not is_local_ocr_available():
                logger.info(
                    f"Image attachment '{filename}' validated ({img.size[0]}x{img.size[1]}), "
                    "but local 'tesseract' binary is not installed. Flagging REQUIRES_OCR."
                )
                return "", True

            import pytesseract

            text = pytesseract.image_to_string(img)
            cleaned = (text or "").strip()
            if cleaned:
                return cleaned, False
            return "", True
    except Exception as e:
        logger.warning(f"Failed to process in-memory image attachment '{filename}': {e}")
        return "", True
