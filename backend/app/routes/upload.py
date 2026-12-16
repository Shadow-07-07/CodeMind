from fastapi import APIRouter, File, Header, UploadFile

from app.services.retriever import (
    clear_vector_store,
    create_or_update_vector_store,
)
from app.utils.chunking import chunk_documents
from app.utils.errors import InvalidUpload
from app.utils.file_loader import load_documents_from_upload

router = APIRouter(prefix="/upload", tags=["upload"])


@router.post("")
def upload_file(
    file: UploadFile = File(...),
    reset: bool = False,
    x_workspace_revision: str | None = Header(None),
):
    documents = load_documents_from_upload(file)
    if not documents:
        raise InvalidUpload("No supported readable files found.")
    chunks = chunk_documents(documents)
    workspace = create_or_update_vector_store(
        chunks, reset=reset, expected=x_workspace_revision
    )
    return {
        "message": "Upload indexed successfully.",
        "filename": file.filename,
        "documents": len(documents),
        "chunks": len(chunks),
        "reset": reset,
        "workspace": workspace,
    }


@router.post("/reset")
def reset_index(x_workspace_revision: str | None = Header(None)):
    return {
        "message": "Index cleared.",
        "cleared": clear_vector_store(x_workspace_revision),
    }
