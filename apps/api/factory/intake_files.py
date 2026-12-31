"""Turn uploaded files into text. Files are checked, stored outside the web root and never executed."""

import base64
import binascii
import io
import re
import uuid
import zipfile
from pathlib import Path

from .schemas import UploadedFile
from .settings import get_settings, get_thresholds


class UploadError(ValueError):
    pass


def read_upload(f: UploadedFile, project_id: str) -> tuple[str, Path]:
    limits = get_thresholds()["uploads"]
    ext = Path(f.name).suffix.lower()
    if ext not in limits["extensions"]:
        raise UploadError(f"{f.name}: this file type is not supported. Use TXT, MD, PDF, DOCX, PNG or JPG.")
    if len(f.content_base64) > limits["max_bytes"] * 4 / 3 + 8:
        raise UploadError(f"{f.name}: the file is larger than {limits['max_bytes'] // 1048576} MB.")
    try:
        raw = base64.b64decode(f.content_base64, validate=True)
    except binascii.Error as exc:
        raise UploadError(f"{f.name}: the upload was damaged. Try again.") from exc
    signatures = {
        ".pdf": b"%PDF-",
        ".docx": b"PK\x03\x04",
        ".png": b"\x89PNG\r\n\x1a\n",
        ".jpg": b"\xff\xd8\xff",
        ".jpeg": b"\xff\xd8\xff",
    }
    if len(raw) > limits["max_bytes"] or not raw.startswith(signatures.get(ext, b"")):
        raise UploadError("Invalid file signature or size.")
    if ext in (".txt", ".md") and (b"\x00" in raw or raw.startswith(tuple(signatures.values()))):
        raise UploadError("Expected plain text.")
    text = _extract(f.name, ext, raw)
    folder = get_settings().artifacts / project_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(raw)
    return text, path


def _extract(name: str, ext: str, raw: bytes) -> str:
    try:
        if ext in (".txt", ".md"):
            text = raw.decode("utf-8")
        elif ext == ".pdf":
            from pypdf import PdfReader

            pages = PdfReader(io.BytesIO(raw)).pages
            if len(pages) > 200:
                raise UploadError("Too many pages.")
            text = "\n".join(p.extract_text() or "" for p in pages)
        elif ext == ".docx":
            text = _docx(raw)
        else:
            text = _ocr(name, raw)
    except UploadError:
        raise
    except Exception as exc:
        raise UploadError(f"{name}: the file could not be read.") from exc
    if not text.strip():
        raise UploadError(f"{name}: no text was found in this file.")
    return re.sub(r"\n{3,}", "\n\n", text)[:60_000]


def _docx(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist()) > 100 * 1048576:
            raise UploadError("The document is too large when unpacked.")
    import docx

    doc = docx.Document(io.BytesIO(raw))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    return "\n".join([p.text for p in doc.paragraphs] + cells)


def _ocr(name: str, raw: bytes) -> str:
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise UploadError(f"{name}: reading images needs pytesseract, which is not installed.") from exc
    return str(pytesseract.image_to_string(Image.open(io.BytesIO(raw)), timeout=15))
