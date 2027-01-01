"""What every PDF download shares."""

from typing import Annotated, Any

from fastapi import Query, Response

UtcOffset = Annotated[int, Query(ge=-720, le=840, description="Minutes the reader is ahead of UTC")]
PDF_RESPONSE: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}}}}


def pdf_response(name: str, content: bytes) -> Response:
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store, private"})
