from functools import cache
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import settings
from app.ingestion.parsers.exceptions import DocumentParsingError, ParserUnavailableError
from app.schemas.parsed_document import ParsedDocument


def _image_pages(path: Path, document: ParsedDocument) -> set[int]:
    from app.ingestion.preprocessors.normalize import extraction_quality

    extracted = set(extraction_quality(document)["pages_with_text"])
    try:
        with path.open("rb") as source:
            reader = PdfReader(source)
            return {
                number for number, page in enumerate(reader.pages, 1)
                if number not in extracted and page.images.keys()
            }
    except PdfReadError as exc:
        raise DocumentParsingError("Unable to inspect PDF pages for OCR") from exc


@cache
def _ocr_converter(model_dir: Path, language: str):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import OcrMode, PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    files = {
        "det_model_path": "PP-OCRv6_det_small.onnx",
        "rec_model_path": "PP-OCRv6_rec_small.onnx",
        "cls_model_path": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        "rec_keys_path": "ppocrv6_dict.txt",
    }
    paths = {name: str(model_dir / filename) for name, filename in files.items()}
    if not all(Path(path).is_file() for path in paths.values()):
        raise ParserUnavailableError("Local RapidOCR model files are unavailable")

    options = PdfPipelineOptions(
        do_ocr=True, do_table_structure=False, enable_remote_services=False, document_timeout=120,
        ocr_options=RapidOcrOptions(backend="onnxruntime", lang=[language], mode=OcrMode.FULL_PAGE, **paths),
    )
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )


def enrich_scanned_pdf(path: Path, document: ParsedDocument) -> ParsedDocument:
    if path.suffix.lower() != ".pdf" or settings.OCR_PROVIDER == "disabled":
        return document
    candidates = _image_pages(path, document)
    if not candidates:
        return document
    if document.page_count and document.page_count > settings.OCR_MAX_PAGES:
        raise DocumentParsingError("PDF exceeds the configured OCR page limit")

    from docling.datamodel.base_models import ConversionStatus
    from docling.exceptions import ConversionError, SecurityError
    from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError

    from app.ingestion.parsers.docling_parser import _conversion_lock

    try:
        with _conversion_lock:
            converted = _ocr_converter(
                Path(settings.OCR_MODEL_DIR).expanduser(), settings.OCR_LANGUAGE,
            ).convert(str(path), max_num_pages=settings.OCR_MAX_PAGES)
    except (ImportError, HfHubHTTPError, LocalEntryNotFoundError) as exc:
        raise ParserUnavailableError("Local OCR dependencies or model files are unavailable") from exc
    except (ConversionError, SecurityError) as exc:
        raise DocumentParsingError("OCR could not convert the PDF") from exc

    if converted.status != ConversionStatus.SUCCESS:
        raise DocumentParsingError("OCR conversion did not complete")

    from app.schemas.parsed_document import ParsedBlock

    recovered = []
    for item, _ in converted.document.iterate_items():
        text = getattr(item, "text", "")
        provenance = getattr(item, "prov", [])
        if not text.strip() or not provenance or provenance[0].page_no not in candidates:
            continue
        recovered.append(ParsedBlock(
            block_id=f"{document.document_id}_ocr_{len(recovered)}", block_type="text",
            text=text, page_number=provenance[0].page_no, metadata={"ocr_provider": "rapidocr"},
        ))
    metadata = dict(document.metadata)
    pages = sorted({block.page_number for block in recovered})
    metadata.update(ocr_provider="rapidocr", ocr_candidate_pages=sorted(candidates), ocr_pages=pages)
    if not recovered:
        return document.model_copy(update={"metadata": metadata})
    blocks = sorted([*document.blocks, *recovered], key=lambda block: block.page_number or 0)
    return document.model_copy(update={
        "blocks": blocks, "metadata": metadata, "content": "\n\n".join(block.text for block in blocks),
    })
