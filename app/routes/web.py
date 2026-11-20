"""Web routes for GitHub-like Markdown HTML preview."""

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.auth import is_valid_session
from app.config import Settings
from app.renderer import extract_frontmatter, render_markdown
from app.storage import SpecStorage

router = APIRouter(tags=["web"])
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


@router.get("/s/{spec_id}", response_class=HTMLResponse)
async def preview_spec(spec_id: str, request: Request) -> Response:
    settings: Settings = request.app.state.settings
    if not is_valid_session(request, settings):
        next_param = quote(f"/s/{spec_id}", safe="/")
        return RedirectResponse(
            url=f"/login?next={next_param}",
            status_code=status.HTTP_302_FOUND,
        )

    storage: SpecStorage = request.app.state.storage
    result = storage.get_spec(spec_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Spec not found.",
        )

    meta, markdown_text = result
    frontmatter, body_markdown = extract_frontmatter(markdown_text)
    rendered_html = render_markdown(body_markdown)

    return _TEMPLATES.TemplateResponse(
        request=request,
        name="preview.html",
        context={
            "filename": meta.filename,
            "expires_at": meta.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
            "raw_url": f"/api/specs/{meta.id}/raw",
            "frontmatter": frontmatter,
            "rendered_html": rendered_html,
        },
    )
