from typing import Any

from pydantic import BaseModel, Field


class ParsedBlock(BaseModel):
    block_id: str
    block_type: str
    text: str
    page_number: int | None = None
    heading_level: int | None = None
    section_path: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ParsedDocument(BaseModel):
    document_id: str
    filename: str
    parser: str
    content: str
    blocks: list[ParsedBlock] = Field(default_factory=list)
    page_count: int | None = None
    metadata: dict = Field(default_factory=dict)
