"""Web routes for GitHub-like Markdown HTML preview."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.renderer import render_markdown
from app.storage import SpecStorage

router = APIRouter(tags=["web"])
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


@router.get("/s/{spec_id}", response_class=HTMLResponse)
async def preview_spec(spec_id: str, request: Request) -> HTMLResponse:
    storage: SpecStorage = request.app.state.storage
    result = storage.get_spec(spec_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Spec not found.",
        )

    meta, markdown_text = result
    rendered_html = render_markdown(markdown_text)

    return _TEMPLATES.TemplateResponse(
        request=request,
        name="preview.html",
        context={
            "filename": meta.filename,
            "expires_at": meta.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
            "raw_url": f"/api/specs/{meta.id}/raw",
            "rendered_html": rendered_html,
        },
    )
