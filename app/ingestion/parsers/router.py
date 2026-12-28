import logging
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from app.core.config import settings
from app.ingestion.parsers.base import DocumentParser
from app.ingestion.parsers.exceptions import ParserUnavailableError
from app.ingestion.parsers.pdf_parser import PDFParser, validate_pdf
from app.ingestion.parsers.text_parser import TextParser
from app.ingestion.parsers.html_parser import HTMLParser
from app.ingestion.parsers.office_parser import PPTXParser, XLSXParser
from app.ingestion.validators.docx_validator import validate_office
from app.schemas.parsed_document import ParsedDocument

logger = logging.getLogger(__name__)

ParserName = Literal["docling", "pypdf", "python-docx", "python-pptx", "openpyxl", "beautifulsoup", "text"]


def _load_docling() -> DocumentParser:
    from app.ingestion.parsers.docling_parser import DoclingParser

    return DoclingParser()


def _load_python_docx() -> DocumentParser:
    from app.ingestion.parsers.docx_parser import DOCXParser

    return DOCXParser()


_PARSER_FACTORIES: dict[ParserName, Callable[[], DocumentParser]] = {
    "docling": _load_docling,
    "pypdf": PDFParser,
    "python-docx": _load_python_docx,
    "text": TextParser,
    "python-pptx": PPTXParser,
    "openpyxl": XLSXParser,
    "beautifulsoup": HTMLParser,
}

_NATIVE_PROVIDERS: dict[str, ParserName] = {
    ".pdf": "pypdf", ".docx": "python-docx", ".pptx": "python-pptx",
    ".xlsx": "openpyxl", ".html": "beautifulsoup", ".md": "text",
}
_OVERRIDE_NAMES = {
    ".pdf": "PDF_PARSER", ".docx": "DOCX_PARSER", ".pptx": "PPTX_PARSER",
    ".xlsx": "XLSX_PARSER", ".html": "HTML_PARSER", ".md": "MD_PARSER",
}


def _select_parser(extension: str) -> ParserName:
    if extension == ".txt":
        return settings.TXT_PARSER

    if extension in _NATIVE_PROVIDERS:
        override = getattr(settings, _OVERRIDE_NAMES[extension])
        if override != "default":
            return override
        return "docling" if settings.PARSER_PROVIDER == "docling" else _NATIVE_PROVIDERS[extension]

    raise ValueError(f"Unsupported parser format: {extension}")


def _parse_with(
    provider: ParserName, file_path: Path, document_id: str, filename: str
) -> ParsedDocument:
    try:
        return _PARSER_FACTORIES[provider]().parse(file_path, document_id, filename)
    except ImportError as exc:
        raise ParserUnavailableError(f"Parser dependencies unavailable for {provider}") from exc


def parse_file(file_path: Path, document_id: str, filename: str) -> ParsedDocument:
    extension = file_path.suffix.lower()
    provider = _select_parser(extension)

    if extension in {".docx", ".pptx", ".xlsx"}:
        validate_office(file_path)
    elif extension == ".pdf" and provider == "docling":
        validate_pdf(file_path)

    try:
        return _parse_with(provider, file_path, document_id, filename)
    except ParserUnavailableError as exc:
        if provider != "docling" or not settings.PARSER_FALLBACK_ENABLED:
            raise

        result = _parse_with(_NATIVE_PROVIDERS[extension], file_path, document_id, filename)
        result.metadata["parser_fallback"] = {
            "from": provider,
            "to": result.parser,
            "reason": str(exc),
        }
        logger.warning(
            "%s parser fallback for document %s: %s", extension.lstrip(".").upper(), document_id, exc
        )
        return result
