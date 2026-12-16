from time import monotonic

from app.config import get_settings
from app.services.gemini import generate
from app.utils.errors import ServiceError


class GeminiEmbeddings:
    def __init__(self, model: str):
        self.model = model

    def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        deadline = monotonic() + 95
        vectors = []
        for start in range(0, len(texts), 25):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ServiceError(504, "Indexing timed out. Try a smaller upload.")
            requests = [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": task,
                }
                for text in texts[start : start + 25]
            ]
            result = generate(
                self.model,
                "batchEmbedContents",
                {"requests": requests},
                min(30, remaining),
            )
            try:
                batch = [item["values"] for item in result["embeddings"]]
                if len(batch) != len(requests):
                    raise ValueError
                vectors.extend(batch)
            except (KeyError, TypeError, ValueError):
                raise ServiceError(
                    502, "Gemini returned incomplete embeddings."
                ) from None
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


def get_embeddings() -> GeminiEmbeddings:
    return GeminiEmbeddings(get_settings().gemini_embedding_model)
