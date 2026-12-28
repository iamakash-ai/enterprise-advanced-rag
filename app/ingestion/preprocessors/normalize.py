import re
import unicodedata

from app.schemas.parsed_document import ParsedDocument


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    normalized = "".join(ch for ch in normalized if ch in "\n\t" or unicodedata.category(ch) != "Cc")
    normalized = re.sub(r"(?m)^[ \t]*<!-- image -->[ \t]*$", "", normalized)
    return re.sub(r"\n{3,}", "\n\n", normalized).strip()


def preprocess(document: ParsedDocument) -> ParsedDocument:
    blocks = []
    for block in document.blocks:
        text = _normalize(block.text)
        if text:
            blocks.append(block.model_copy(update={
                "text": text,
                "section_path": [part for heading in block.section_path if (part := _normalize(heading))],
            }))
    return document.model_copy(update={"content": _normalize(document.content), "blocks": blocks})


def extraction_quality(document: ParsedDocument) -> dict:
    pages_with_text = sorted({
        block.page_number for block in document.blocks
        if block.page_number is not None and block.text.strip()
    })
    text_characters = sum(len(block.text.strip()) for block in document.blocks)
    if not document.blocks:
        text_characters = len(_normalize(document.content))
    warnings = [] if text_characters else ["no_extractable_text"]
    if set(document.metadata.get("ocr_candidate_pages", [])) - set(document.metadata.get("ocr_pages", [])):
        warnings.append("ocr_pages_without_text")
    return {
        "text_characters": text_characters,
        "block_count": len(document.blocks),
        "table_blocks": sum(block.block_type == "table" for block in document.blocks),
        "pages_with_text": pages_with_text,
        "warnings": warnings,
    }
