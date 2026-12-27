class DocumentParsingError(Exception):
    """Raised when document parsing fails."""


class EncryptedDocumentError(DocumentParsingError):
    """Raised when a document is encrypted."""


class ParserUnavailableError(DocumentParsingError):
    """Raised when a parser dependency is unavailable."""