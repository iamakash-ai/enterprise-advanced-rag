from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as ZlibError

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

from app.ingestion.parsers.exceptions import DocumentParsingError, EncryptedDocumentError

MAX_ARCHIVE_MEMBERS = 10_000
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
MAX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_PACKAGE_XML_BYTES = 1024 * 1024

_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_TYPE_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_OFFICE_DOCUMENT_TYPES = {
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument",
}
_MAIN_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
}


def _validate_main_part(archive: ZipFile, extension: str, kind: str) -> None:
    package_parts = ("_rels/.rels", "[Content_Types].xml")
    if any(archive.getinfo(name).file_size > MAX_PACKAGE_XML_BYTES for name in package_parts):
        raise DocumentParsingError(f"{kind} package metadata exceeds the allowed size")

    relationships, content_types = (
        fromstring(archive.read(name), forbid_dtd=True) for name in package_parts
    )
    main_links = [
        link for link in relationships.findall(f"{_REL_NS}Relationship")
        if link.get("Type") in _OFFICE_DOCUMENT_TYPES
    ]
    if len(main_links) != 1 or main_links[0].get("TargetMode", "Internal") != "Internal":
        raise DocumentParsingError(f"{kind} must contain one internal main document")

    main_part = main_links[0].get("Target", "").removeprefix("/")
    if not main_part or archive.getinfo(main_part).is_dir():
        raise DocumentParsingError(f"{kind} is missing its main document part")

    part_types = {
        entry.get("PartName"): entry.get("ContentType")
        for entry in content_types.findall(f"{_TYPE_NS}Override")
    }
    default_types = {
        entry.get("Extension"): entry.get("ContentType")
        for entry in content_types.findall(f"{_TYPE_NS}Default")
    }
    main_type = part_types.get(f"/{main_part}", default_types.get(Path(main_part).suffix[1:]))
    if main_type != _MAIN_TYPES[extension]:
        expected = "Word DOCX" if extension == ".docx" else kind
        raise DocumentParsingError(f"Package does not contain a {expected} document")


def validate_docx(file_path: Path) -> None:
    validate_office(file_path)


def validate_office(file_path: Path) -> None:
    """Check the Office container before handing it to either provider."""
    extension = file_path.suffix.lower()
    kind = extension[1:].upper()
    try:
        with ZipFile(file_path) as archive:
            members = archive.infolist()
            if (
                len(members) > MAX_ARCHIVE_MEMBERS
                or sum(member.file_size for member in members) > MAX_EXPANDED_BYTES
                or any(member.file_size > MAX_MEMBER_BYTES for member in members)
            ):
                raise DocumentParsingError(f"{kind} archive exceeds expansion limits")

            if any(member.flag_bits & 1 for member in members):
                raise EncryptedDocumentError(f"Encrypted {kind} files are not supported")

            if len({member.filename for member in members}) != len(members) or any(
                member.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for member in members
            ):
                raise DocumentParsingError(f"{kind} archive contains unsupported entries")

            _validate_main_part(archive, extension, kind)
    except (BadZipFile, KeyError, ParseError, DefusedXmlException, ZlibError, EOFError) as exc:
        raise DocumentParsingError(f"Invalid or corrupted {kind} package") from exc
