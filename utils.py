"""Helper functions for safe file uploads, image resizing, and cleanup."""

import os
import re
import secrets
import uuid
from PIL import Image, ImageOps, UnidentifiedImageError
from flask import current_app
from werkzeug.datastructures import FileStorage

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB limit
MAX_IMAGE_WIDTH = 800
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def get_upload_folder() -> str:
    """Return the absolute path to static/uploads and ensure it exists."""
    upload_folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_folder, exist_ok=True)
    return upload_folder


def _get_file_size(file_storage: FileStorage) -> int:
    """Safely measure uploaded stream size in bytes without losing position."""
    stream = file_storage.stream
    pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(pos)
    return size


def save_uploaded_image(file_storage: FileStorage) -> str:
    """Validate, resize (max 800px wide), compress, and save an uploaded image.

    Returns the generated unique filename relative to static/uploads/.
    Raises ValueError with a user-friendly message if validation fails.
    """
    if not file_storage or not file_storage.filename:
        raise ValueError("Please choose an image file.")

    _, ext = os.path.splitext(file_storage.filename.lower())
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Only JPG, PNG, and WEBP images are allowed.")

    if _get_file_size(file_storage) > MAX_UPLOAD_BYTES:
        raise ValueError("Image size must be 5 MB or smaller.")

    try:
        # Verify the stream is a real image before processing
        file_storage.stream.seek(0)
        with Image.open(file_storage.stream) as probe:
            probe.verify()

        file_storage.stream.seek(0)
        image = Image.open(file_storage.stream)
        image = ImageOps.exif_transpose(image)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("The uploaded file is not a valid image.") from exc

    # Resize down to a maximum width of 800 px while keeping aspect ratio
    if image.width > MAX_IMAGE_WIDTH:
        ratio = MAX_IMAGE_WIDTH / float(image.width)
        new_height = max(1, int(round(image.height * ratio)))
        image = image.resize((MAX_IMAGE_WIDTH, new_height), Image.Resampling.LANCZOS)

    # Normalize output extension and color mode
    out_ext = ".jpg" if ext == ".jpeg" else ext
    filename = f"{uuid.uuid4().hex}{out_ext}"
    dest_path = os.path.join(get_upload_folder(), filename)

    if out_ext == ".jpg":
        if image.mode in ("RGBA", "LA", "P"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            alpha = image.convert("RGBA").split()[3]
            background.paste(image.convert("RGBA"), mask=alpha)
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        image.save(dest_path, format="JPEG", quality=82, optimize=True)
    elif out_ext == ".png":
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA")
        image.save(dest_path, format="PNG", optimize=True)
    else:
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA")
        image.save(dest_path, format="WEBP", quality=82, method=4)

    return filename


def save_uploaded_pdf(file_storage: FileStorage) -> str:
    """Validate and save an uploaded prospectus PDF up to 5 MB."""
    if not file_storage or not file_storage.filename:
        raise ValueError("Please choose a PDF file.")

    _, ext = os.path.splitext(file_storage.filename.lower())
    if ext != ".pdf":
        raise ValueError("Only PDF files are allowed for the prospectus.")

    if _get_file_size(file_storage) > MAX_UPLOAD_BYTES:
        raise ValueError("Prospectus PDF must be 5 MB or smaller.")

    file_storage.stream.seek(0)
    header = file_storage.stream.read(5)
    file_storage.stream.seek(0)
    if header != b"%PDF-":
        raise ValueError("The uploaded file is not a valid PDF document.")

    filename = f"prospectus_{uuid.uuid4().hex}.pdf"
    dest_path = os.path.join(get_upload_folder(), filename)
    file_storage.save(dest_path)
    return filename


def delete_uploaded_file(filename: str | None) -> None:
    """Delete an uploaded file safely if it lives inside static/uploads."""
    if not filename:
        return

    safe_name = os.path.basename(filename)
    upload_dir = os.path.abspath(get_upload_folder())
    target_path = os.path.abspath(os.path.join(upload_dir, safe_name))

    if os.path.commonpath([upload_dir, target_path]) != upload_dir:
        return

    if os.path.isfile(target_path):
        os.remove(target_path)


def sanitize_hex_color(value: str, fallback: str = "#1F3A93") -> str:
    """Return a valid 6-digit hex color string or the fallback accent color."""
    candidate = (value or "").strip()
    if HEX_COLOR_RE.match(candidate):
        return candidate.upper()
    return fallback


def normalize_phone_digits(phone: str) -> str:
    """Strip non-digits and return the last 10 phone digits for matching."""
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) > 10 else digits


_ONES = (
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_TENS = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)


def _two_digits_words(n: int) -> str:
    """Convert an integer 0..99 to English words."""
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return f"{_TENS[tens]} {_ONES[ones]}".strip()


def _int_to_indian_words(n: int) -> str:
    """Convert a non-negative integer into Indian numbering words."""
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crores, rem = divmod(n, 10_000_000)
    if crores:
        parts.append(f"{_int_to_indian_words(crores)} Crore")
    lakhs, rem = divmod(rem, 100_000)
    if lakhs:
        parts.append(f"{_two_digits_words(lakhs)} Lakh")
    thousands, rem = divmod(rem, 1_000)
    if thousands:
        parts.append(f"{_two_digits_words(thousands)} Thousand")
    hundreds, rem = divmod(rem, 100)
    if hundreds:
        parts.append(f"{_ONES[hundreds]} Hundred")
    if rem:
        parts.append(_two_digits_words(rem))
    return " ".join(parts)


def amount_in_words(amount: float) -> str:
    """Format an INR amount into Indian Rupees words for printable receipts."""
    rupees = max(0, int(round(amount)))
    return f"Rupees {_int_to_indian_words(rupees)} Only"


def generate_random_password(length: int = 8) -> str:
    """Generate a readable random alphanumeric password using secrets."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))
