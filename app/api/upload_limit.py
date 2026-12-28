from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from app.ingestion.validators.file_validator import MAX_FILE_SIZE

# Allow multipart headers and boundaries in addition to the file budget.
MAX_UPLOAD_BODY = MAX_FILE_SIZE + 1024 * 1024


class BoundedUploadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            length = request.headers.get("content-length")
            if length and length.isascii() and length.isdecimal() and (
                len(length) > 20 or int(length) > MAX_UPLOAD_BODY
            ):
                raise HTTPException(413, "Multipart upload exceeds the request size limit")

            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > MAX_UPLOAD_BODY:
                    # Starlette closes all spooled files when its multipart parser sees this error.
                    raise MultiPartException("Multipart upload exceeds the request size limit")
                return message

            limited_request = Request(request.scope, receive=receive)
            try:
                return await handler(limited_request)
            except StarletteHTTPException as exc:
                if received > MAX_UPLOAD_BODY:
                    raise HTTPException(413, "Multipart upload exceeds the request size limit") from exc
                raise

        return handle
