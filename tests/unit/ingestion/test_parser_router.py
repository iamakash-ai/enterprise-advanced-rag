import pytest

from app.ingestion.parsers import router
from app.ingestion.parsers.exceptions import DocumentParsingError, ParserUnavailableError
from app.schemas.parsed_document import ParsedDocument


class DoclingStub:
    def parse(self, file_path, document_id, filename):
        return ParsedDocument(
            document_id=document_id, filename=filename, parser="docling", content="mock PDF"
        )


@pytest.mark.parametrize(
    ("default_provider", "override", "expected"),
    [
        ("docling", "default", "docling"),
        ("native", "default", "pypdf"),
        ("docling", "pypdf", "pypdf"),
        ("native", "docling", "docling"),
    ],
)
def test_pdf_provider_precedence(
    tmp_path, monkeypatch, parser_settings, pdf_bytes, default_provider, override, expected
):
    monkeypatch.setenv("PARSER_PROVIDER", default_provider)
    monkeypatch.setenv("PDF_PARSER", override)
    monkeypatch.setattr(router, "settings", type(parser_settings)(_env_file=None))
    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", DoclingStub)
    path = tmp_path / "document.PDF"
    path.write_bytes(pdf_bytes())

    result = router.parse_file(path, "test", "document.PDF")

    assert result.parser == expected
    assert "parser_fallback" not in result.metadata


@pytest.mark.parametrize("fallback_enabled", [True, False])
def test_missing_parser_dependency_obeys_fallback_setting(
    tmp_path, monkeypatch, parser_settings, pdf_bytes, fallback_enabled
):
    def missing_dependency():
        raise ImportError("test-only internal path")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", missing_dependency)
    parser_settings.PARSER_FALLBACK_ENABLED = fallback_enabled
    path = tmp_path / "document.pdf"
    path.write_bytes(pdf_bytes())

    if fallback_enabled:
        result = router.parse_file(path, "test", path.name)
        assert result.parser == "pypdf"
        assert "test-only" not in result.metadata["parser_fallback"]["reason"]
    else:
        with pytest.raises(ParserUnavailableError, match="Parser dependencies unavailable for docling"):
            router.parse_file(path, "test", path.name)


@pytest.mark.parametrize("error", [DocumentParsingError("invalid input"), RuntimeError("bug")])
def test_nonavailability_errors_do_not_trigger_fallback(
    tmp_path, monkeypatch, parser_settings, pdf_bytes, error
):
    class FailingParser:
        def parse(self, *args):
            raise error

    def unexpected_fallback():
        pytest.fail("PyPDF should not run for this failure")

    monkeypatch.setitem(router._PARSER_FACTORIES, "docling", FailingParser)
    monkeypatch.setitem(router._PARSER_FACTORIES, "pypdf", unexpected_fallback)
    path = tmp_path / "document.pdf"
    path.write_bytes(pdf_bytes())

    with pytest.raises(type(error), match=str(error)):
        router.parse_file(path, "test", path.name)


def test_unknown_format_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Unsupported parser format"):
        router.parse_file(tmp_path / "unknown.bin", "test", "unknown.bin")
