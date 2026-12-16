from typing import Literal

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field

from app.services.rag_pipeline import answer_question

router = APIRouter(prefix="/query", tags=["query"])


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=2, max_length=4000)
    k: int | None = Field(default=None, ge=1, le=10, strict=True)
    history: list[HistoryEntry] | None = Field(default=None, max_length=6)


@router.post("")
def query(request: QueryRequest, x_workspace_revision: str | None = Header(None)):
    kwargs = request.model_dump(exclude_none=True)
    if x_workspace_revision is not None:
        kwargs["expected"] = x_workspace_revision
    return answer_question(**kwargs)
