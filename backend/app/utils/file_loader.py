import zipfile
import zlib
from io import BytesIO
from pathlib import PurePosixPath, PureWindowsPath

import pypdf
from fastapi import UploadFile
from langchain_core.documents import Document

from app.config import get_settings
from app.utils.errors import InvalidUpload, ServiceError

ALLOWED_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".txt",
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".css",
    ".html",
    ".pdf",
}
IGNORED_PARTS = {
    "node_modules",
    ".git",
    "__pycache__",
    "dist",
    "build",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
}
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024
MAX_ENTRIES = 10000
MAX_PAGES = 500


def extract_pdf_text(data: bytes) -> str:
    try:
        reader = pypdf.PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise InvalidUpload("Encrypted PDFs are unsupported.")
        if len(reader.pages) > MAX_PAGES:
            raise ServiceError(413, "PDF exceeds the 500 page limit.")
        pages = []
        total = 0
        for index, page in enumerate(reader.pages, start=1):
            content = page.extract_text() or ""
            total += len(content)
            if total > get_settings().max_upload_chunks * get_settings().chunk_size:
                raise ServiceError(413, "Too much PDF text. Upload a smaller document.")
            if content.strip():
                pages.append(f"--- Page {index} ---\n{content}")
        return "\n\n".join(pages)
    except ServiceError:
        raise
    except Exception:
        raise InvalidUpload(
            "Could not read PDF. Check that the file is valid."
        ) from None


def _path(name: str) -> PurePosixPath:
    path = PurePosixPath(name.replace("\\", "/"))
    if (
        PureWindowsPath(name).anchor
        or path.is_absolute()
        or ".." in path.parts
        or len(name) > 512
        or any(ord(c) < 32 for c in name)
    ):
        raise InvalidUpload("Unsafe file path detected.")
    return path


def _read_document(path, data):
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = extract_pdf_text(data)
    elif b"\x00" in data:
        return None
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
    if text.strip():
        return Document(
            page_content=text, metadata={"source": str(path), "file_type": suffix}
        )


def load_documents_from_upload(file: UploadFile) -> list[Document]:
    settings = get_settings()
    path = _path(file.filename or "")
    suffix = path.suffix.lower()
    if suffix != ".zip" and suffix not in ALLOWED_EXTENSIONS:
        raise InvalidUpload("Unsupported file type.")
    limit = settings.max_upload_size_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ServiceError(
            413, f"Upload exceeds {settings.max_upload_size_mb} MB limit."
        )
    if suffix == ".zip":
        return load_documents_from_zip_bytes(data)
    document = _read_document(PurePosixPath(path.name), data)
    return [document] if document else []


def load_documents_from_zip_bytes(data: bytes) -> list[Document]:
    settings = get_settings()
    budget = settings.max_upload_chunks * settings.chunk_size
    documents = []
    seen = set()
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if (
                len(entries) > MAX_ENTRIES
                or sum(m.file_size for m in entries) > MAX_UNCOMPRESSED_BYTES
            ):
                raise ServiceError(
                    413, "Archive exceeds entry or expanded size limits."
                )
            for member in entries:
                path = _path(member.filename)
                if member.is_dir() or any(
                    part.lower() in IGNORED_PARTS for part in path.parts
                ):
                    continue
                if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                    continue
                if path in seen or member.flag_bits & 1:
                    raise InvalidUpload("Duplicate or encrypted ZIP entry.")
                seen.add(path)
                document = _read_document(path, archive.read(member))
                if document:
                    budget -= len(document.page_content)
                    if budget < 0 or len(documents) >= settings.max_upload_chunks:
                        raise ServiceError(
                            413, "Too much content. Upload a smaller archive."
                        )
                    documents.append(document)
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        EOFError,
        UnicodeError,
        zlib.error,
        OSError,
    ):
        raise InvalidUpload("Invalid or unsupported ZIP archive.") from None
    return documents
