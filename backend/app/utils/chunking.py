from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings
from app.utils.errors import ServiceError

CODE_SEPARATORS = [
    "\nclass ",
    "\ndef ",
    "\nfunction ",
    "\nconst ",
    "\nexport ",
    "\n\n",
    "\n",
    " ",
    "",
]


def chunk_documents(documents):
    settings = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=CODE_SEPARATORS,
    )
    chunks = []
    for document in documents:
        if (
            len(document.page_content)
            > settings.max_upload_chunks * settings.chunk_size
        ):
            raise ServiceError(413, "Too much text. Upload a smaller file.")
        chunks.extend(splitter.split_documents([document]))
        if len(chunks) > settings.max_upload_chunks:
            raise ServiceError(
                413, "Too many chunks. Upload a smaller selection of files."
            )
    return chunks
