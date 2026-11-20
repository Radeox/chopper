"""Authentication web routes: login and logout."""

from pathlib import Path

from fastapi import APIRouter, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.auth import (
    SESSION_COOKIE_NAME,
    LoginRateLimiter,
    create_session_token,
    get_client_ip,
    is_valid_session,
    sanitize_next_url,
    verify_credentials,
)
from app.config import Settings

router = APIRouter(tags=["auth"])
_TEMPLATES = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


@router.get("/login", response_class=HTMLResponse)
async def login_page(
    request: Request,
    next: str | None = Query(default=None),
) -> Response:
    settings: Settings = request.app.state.settings
    safe_next = sanitize_next_url(next)

    if is_valid_session(request, settings):
        if safe_next and safe_next != "/login":
            return RedirectResponse(url=safe_next, status_code=status.HTTP_302_FOUND)
        return _TEMPLATES.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "authenticated": True,
                "username": settings.auth_username,
                "next_url": "",
                "error": None,
            },
        )

    return _TEMPLATES.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "authenticated": False,
            "username": "",
            "next_url": safe_next or "",
            "error": None,
        },
    )


@router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    next: str | None = Form(default=None),
) -> Response:
    settings: Settings = request.app.state.settings
    rate_limiter: LoginRateLimiter = request.app.state.login_rate_limiter
    client_ip = get_client_ip(request, settings)
    safe_next = sanitize_next_url(next)

    retry_after = rate_limiter.retry_after(client_ip)
    if retry_after is not None:
        return _TEMPLATES.TemplateResponse(
            request=request,
            name="login.html",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
            context={
                "authenticated": False,
                "username": username,
                "next_url": safe_next or "",
                "error": "Too many failed login attempts. Please try again later.",
            },
        )

    if not verify_credentials(username, password, settings):
        rate_limiter.record_failure(client_ip)
        return _TEMPLATES.TemplateResponse(
            request=request,
            name="login.html",
            status_code=status.HTTP_401_UNAUTHORIZED,
            context={
                "authenticated": False,
                "username": username,
                "next_url": safe_next or "",
                "error": "Invalid username or password.",
            },
        )

    rate_limiter.reset(client_ip)

    token = create_session_token(
        username=settings.auth_username,
        secret=settings.session_secret,
        ttl_seconds=settings.session_ttl_seconds,
    )
    redirect_target = safe_next if (safe_next and safe_next != "/login") else "/login"
    response = RedirectResponse(url=redirect_target, status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_seconds,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return response


@router.post("/logout")
async def logout_submit(request: Request) -> RedirectResponse:
    settings: Settings = request.app.state.settings
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return response
