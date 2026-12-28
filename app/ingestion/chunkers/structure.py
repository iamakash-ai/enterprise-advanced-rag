from collections.abc import Iterable

from app.ingestion.parsers.exceptions import DocumentParsingError
from app.schemas.ingestion import DocumentChunk
from app.schemas.parsed_document import ParsedBlock, ParsedDocument


def _split(text: str, limit: int, overlap: int) -> Iterable[str]:
    while len(text) > limit:
        boundary = max(text.rfind("\n", limit // 2, limit + 1), text.rfind(" ", limit // 2, limit + 1))
        end = boundary if boundary > overlap else limit
        yield text[:end].rstrip()
        text = text[end - overlap:].lstrip()
    if text:
        yield text


def chunk_document(
    document: ParsedDocument, *, checksum: str, limit: int, overlap: int, max_chunks: int = 5000
) -> list[DocumentChunk]:
    if not 0 <= overlap < limit // 2:
        raise ValueError("Chunk overlap must be less than half the chunk limit")

    blocks = document.blocks or ([ParsedBlock(
        block_id=f"{document.document_id}_content", block_type="text", text=document.content
    )] if document.content.strip() else [])
    chunks = []
    pending = []
    block_ids = []
    context = None
    size = 0

    def emit() -> None:
        nonlocal size
        if not pending:
            return
        section, page = context
        position = len(chunks)
        if position >= max_chunks:
            raise DocumentParsingError("Document exceeds the configured chunk limit")
        chunks.append(DocumentChunk(
            chunk_id=f"{document.document_id}:{position}", document_id=document.document_id,
            position=position, text="\n\n".join(pending), source_block_ids=block_ids.copy(),
            page_numbers=[page] if page is not None else [], section_path=list(section),
            source_sha256=checksum, parser=document.parser,
        ))
        pending.clear()
        block_ids.clear()
        size = 0

    for block in blocks:
        if not block.text:
            continue
        next_context = (tuple(block.section_path), block.page_number)
        is_table = block.block_type == "table"
        if context != next_context or is_table:
            emit()
        context = next_context
        for part in _split(block.text, limit, overlap if not is_table else 0):
            if size + len(part) + (2 if pending else 0) > limit:
                emit()
            size += len(part) + (2 if pending else 0)
            pending.append(part)
            if block.block_id not in block_ids:
                block_ids.append(block.block_id)
        if is_table:
            emit()
    emit()
    return chunks
