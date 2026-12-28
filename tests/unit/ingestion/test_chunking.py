from uuid import uuid4

from app.ingestion.chunkers.structure import chunk_document
from app.ingestion.preprocessors.normalize import extraction_quality, preprocess
from app.schemas.parsed_document import ParsedBlock, ParsedDocument


def test_chunking_keeps_page_section_and_block_provenance():
    document_id = str(uuid4())
    original = ParsedDocument(
        document_id=document_id, filename="manual.pdf", parser="docling", content="text",
        blocks=[
            ParsedBlock(block_id="a", block_type="text", text="caf\u0065\u0301 " * 70, page_number=1, section_path=["First"]),
            ParsedBlock(block_id="b", block_type="table", text="| Item | count |", page_number=1, section_path=["First"]),
            ParsedBlock(block_id="c", block_type="text", text="Closing notes", page_number=2, section_path=["Second"]),
        ],
    )
    processed = preprocess(original)
    chunks = chunk_document(processed, checksum="example", limit=128, overlap=20)
    assert [chunk.position for chunk in chunks] == list(range(len(chunks)))
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert all(0 < len(chunk.text) <= 128 for chunk in chunks)
    assert chunks[0].text.startswith("caf\u00e9") and chunks[0].source_block_ids == ["a"]
    assert chunks[-2].source_block_ids == ["b"] and chunks[-2].page_numbers == [1]
    assert chunks[-1].source_block_ids == ["c"] and chunks[-1].section_path == ["Second"]
    assert extraction_quality(processed)["table_blocks"] == 1


def test_quality_flags_empty_content():
    document = ParsedDocument(document_id="test", filename="empty", parser="text", content="   ")
    assert extraction_quality(document)["warnings"] == ["no_extractable_text"]
