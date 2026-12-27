from pydantic import BaseModel, Field


class ParsedBlock(BaseModel):
    block_id: str
    block_type: str
    text: str
    page_number: int | None = None


class ParsedDocument(BaseModel):
    document_id: str
    filename: str
    parser: str
    content: str
    blocks: list[ParsedBlock] = Field(default_factory=list)
    page_count: int | None = None
    metadata: dict = Field(default_factory=dict)
