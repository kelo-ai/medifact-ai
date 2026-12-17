"""Upload validation: size limit and magic-byte type detection."""
from __future__ import annotations

from medifact.config import MAX_UPLOAD_BYTES


class UploadError(Exception):
    pass


MAGIC = [
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"%PDF", "application/pdf"),
]


def sniff_mime(data: bytes) -> str | None:
    for sig, mime in MAGIC:
        if data.startswith(sig):
            return mime
    return None


def validate_upload(data: bytes, filename: str = "") -> str:
    """Return the verified mime type or raise UploadError."""
    if not data:
        raise UploadError("The file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("File is larger than 10 MB. Please upload a smaller file.")
    mime = sniff_mime(data)
    if not mime:
        raise UploadError("Only JPG, PNG or PDF files are allowed (file content did not match).")
    return mime
