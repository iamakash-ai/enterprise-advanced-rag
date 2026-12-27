import logging

from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.ingestion.pipelines.parsing_pipeline import (
    parse_document,
)
from app.ingestion.parsers.exceptions import (
    DocumentParsingError,
    EncryptedDocumentError,
    ParserUnavailableError,
)
from app.schemas.parsed_document import ParsedDocument


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/documents",
    tags=["Document Parsing"],
)


@router.post(
    "/{document_id}/parse",
    response_model=ParsedDocument,
)
async def parse_uploaded_document(document_id: UUID):

    try:

        return await parse_document(document_id)

    except FileNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Document not found",
        )

    except EncryptedDocumentError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except ParserUnavailableError as exc:

        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except DocumentParsingError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except ValueError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except ImportError:

        logger.exception("Parser dependency unavailable")

        raise HTTPException(
            status_code=503,
            detail="Parser dependency unavailable",
        )

    except Exception:

        logger.exception("Unexpected parsing error")

        raise HTTPException(
            status_code=500,
            detail="Document parsing failed",
        )