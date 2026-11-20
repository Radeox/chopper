"""API endpoints for uploading, updating, and retrieving raw Markdown specs."""

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status

from app.auth import require_agent_api_key, require_session_or_api_key
from app.config import Settings
from app.schemas import SpecResponse
from app.storage import SpecStorage

router = APIRouter(prefix="/api/specs", tags=["specs"])


async def _read_and_validate_upload(file: UploadFile, max_bytes: int) -> bytes:
    content = await file.read(max_bytes + 1)
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File exceeds maximum allowed size.",
        )
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must be valid UTF-8 text.",
        ) from exc
    return content


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SpecResponse,
    dependencies=[Depends(require_agent_api_key)],
)
async def upload_spec(request: Request, file: UploadFile = File(...)) -> SpecResponse:
    settings: Settings = request.app.state.settings
    storage: SpecStorage = request.app.state.storage
    content = await _read_and_validate_upload(file, settings.max_upload_bytes)
    meta = storage.save_new(filename=file.filename, content=content)
    return SpecResponse.from_metadata(meta, base_url=settings.base_url)


@router.put(
    "/{spec_id}",
    response_model=SpecResponse,
    dependencies=[Depends(require_agent_api_key)],
)
async def update_spec(
    spec_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> SpecResponse:
    settings: Settings = request.app.state.settings
    storage: SpecStorage = request.app.state.storage
    content = await _read_and_validate_upload(file, settings.max_upload_bytes)
    meta = storage.update_existing(spec_id=spec_id, filename=file.filename, content=content)
    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Spec not found.",
        )
    return SpecResponse.from_metadata(meta, base_url=settings.base_url)


@router.get("/{spec_id}/raw", dependencies=[Depends(require_session_or_api_key)])
async def get_raw_spec(spec_id: str, request: Request) -> Response:
    storage: SpecStorage = request.app.state.storage
    result = storage.get_raw_bytes(spec_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Spec not found.",
        )
    _, raw_bytes = result
    return Response(
        content=raw_bytes,
        media_type="text/markdown; charset=utf-8",
    )
