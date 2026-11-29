"""Server-side file type detection. The client's filename extension and Content-Type are not trusted
on their own: the bytes must match the declared type."""

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import AppError


@dataclass(frozen=True)
class FileType:
    extension: str
    content_type: str
    family: str  # text | csv | json | pdf | office | image


TYPES: dict[str, FileType] = {
    ".pdf": FileType(".pdf", "application/pdf", "pdf"),
    ".docx": FileType(".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "office"),
    ".xlsx": FileType(".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "office"),
    ".csv": FileType(".csv", "text/csv", "csv"),
    ".txt": FileType(".txt", "text/plain", "text"),
    ".md": FileType(".md", "text/markdown", "text"),
    ".json": FileType(".json", "application/json", "json"),
    ".png": FileType(".png", "image/png", "image"),
    ".jpg": FileType(".jpg", "image/jpeg", "image"),
    ".jpeg": FileType(".jpeg", "image/jpeg", "image"),
    ".webp": FileType(".webp", "image/webp", "image"),
    ".mp4": FileType(".mp4", "video/mp4", "video"),
    ".mov": FileType(".mov", "video/quicktime", "video"),
    ".webm": FileType(".webm", "video/webm", "video"),
}

DOCUMENT_FAMILIES = frozenset({"pdf", "office", "csv", "text", "json", "image"})
IMAGE_FAMILIES = frozenset({"image"})
EVIDENCE_FAMILIES = frozenset({"image", "video"})

MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # zip-bomb guard for DOCX/XLSX

TEXT_FAMILIES = {"text", "csv", "json"}


def _unsupported(detail: str) -> AppError:
    return AppError(415, "unsupported_file_type", detail, extra={"allowed_extensions": sorted(TYPES)})


def _is_utf8_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        # A multi-byte character may be cut at the end of the sample.
        return exc.start >= len(head) - 3
    return True


def detect(filename: str, path: Path, families: frozenset[str] = DOCUMENT_FAMILIES) -> FileType:
    """Return the file type, or raise 415 when the extension is not allowed here or the content disagrees."""
    ext = Path(filename).suffix.lower()
    ftype = TYPES.get(ext)
    if ftype is None or ftype.family not in families:
        allowed = sorted(e for e, t in TYPES.items() if t.family in families)
        raise AppError(415, "unsupported_file_type", f"Files of type “{ext or 'unknown'}” are not supported here",
                       extra={"allowed_extensions": allowed})  # fmt: skip
    with path.open("rb") as fh:
        head = fh.read(8192)
    mismatch = _unsupported(f"The file content does not match its “{ext}” extension")
    if ftype.family == "pdf" and not head.startswith(b"%PDF-"):
        raise mismatch
    if ftype.extension == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise mismatch
    if ftype.content_type == "image/jpeg" and not head.startswith(b"\xff\xd8\xff"):
        raise mismatch
    if ftype.extension == ".webp" and not (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        raise mismatch
    if ftype.extension in (".mp4", ".mov") and head[4:8] != b"ftyp":
        raise mismatch
    if ftype.extension == ".webm" and not head.startswith(bytes([0x1A, 0x45, 0xDF, 0xA3])):  # EBML header
        raise mismatch
    if ftype.family == "office":
        if not head.startswith(b"PK\x03\x04") or not zipfile.is_zipfile(path):
            raise mismatch
        prefix = "word/" if ext == ".docx" else "xl/"
        with zipfile.ZipFile(path) as zf:
            if not any(n.startswith(prefix) for n in zf.namelist()):
                raise mismatch
            if sum(i.file_size for i in zf.infolist()) > MAX_UNPACKED_BYTES:
                raise AppError(413, "file_too_large", "The file expands to more than 200 MB when opened")
    if ftype.family in TEXT_FAMILIES:
        if not _is_utf8_text(head):
            raise _unsupported("Text files must be UTF-8 encoded")
        if ftype.family == "json":
            try:
                json.loads(path.read_text(encoding="utf-8-sig"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise AppError(422, "invalid_json", "The JSON file could not be parsed") from exc
    return ftype


def safe_filename(name: str) -> str:
    """Keep only the final path component and strip control characters."""
    base = Path(name.replace("\\", "/")).name
    cleaned = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return cleaned[:255] or "upload"
