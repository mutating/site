"""Serve the Intra UI and its same-origin API on a dedicated loopback port."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from throng_api.config import Settings
from throng_api.database import Database
from throng_api.tariff_variations import VariationEncodingError

from .auth import LIFETIME, Store, auth_path
from .routes import router

DIST = Path(__file__).resolve().parents[1] / "dist"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=256)
    code: str = Field(pattern=r"^[0-9]{6}$")

    @field_validator("password")
    @classmethod
    def encodable_password(cls, value):
        # JSON escapes may contain an unpaired surrogate that Argon2 cannot encode.
        value.get_secret_value().encode("utf-8")
        return value


def create_app(*, settings=None, origin=None, auth_db=None, dist=DIST):
    origin = (origin or os.environ.get("INTRA_ORIGIN", "https://intra.mutating.tech")).rstrip("/")
    url = urlsplit(origin)
    secure = url.scheme == "https"
    if not secure and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1")):
        raise ValueError("Intra requires HTTPS outside loopback")
    if not url.hostname or url.username or url.path or url.query or url.fragment:
        raise ValueError("Invalid Intra origin")
    cookie = "__Host-intra" if secure else "intra_dev"

    @asynccontextmanager
    async def lifespan(app):
        app.state.auth = await run_in_threadpool(Store, auth_db or auth_path())
        app.state.db = Database((settings or Settings()).database_url)
        try:
            await app.state.db.check()
            yield
        finally:
            await app.state.db.close()

    app = FastAPI(
        openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan, redirect_slashes=False
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        headers = request.headers
        if headers.get("host") != url.netloc:
            return Response(status_code=400)
        if request.method not in {"GET", "HEAD"} and (
            headers.get("origin") != origin or headers.get("x-requested-with") != "Intra"
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": (
                    "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                    "form-action 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
                ),
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "X-Robots-Tag": "noindex, nofollow",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Never echo request bodies (including passwords and OTPs) in validation errors.
        return JSONResponse({"detail": "Проверьте обязательные поля и формат значений."}, 422)

    @app.exception_handler(VariationEncodingError)
    @app.exception_handler(IntegrityError)
    async def conflict(request, exc):
        if isinstance(exc, VariationEncodingError) or (
            getattr(exc.orig.__cause__, "constraint_name", None) == "tariff_variation_encoding"
        ):
            return JSONResponse(
                {
                    "detail": "Проверьте длину названий и совместимость символов с кодировкой базы данных."
                },
                422,
            )
        return JSONResponse(
            {"detail": "Проверьте связи и уникальность времени публикации внутри типа."}, 409
        )

    def current_login(request: Request):
        login = request.app.state.auth.lookup(request.cookies.get(cookie))
        # A tab can miss a session change while its editor is open. The
        # cookie alone identifies the admin, the header is a precondition.
        if login and request.headers.get("x-intra-login", login) != login:
            raise HTTPException(412, "Вошёл другой администратор. Обновите страницу.")
        return login

    def authenticated(request: Request):
        login = current_login(request)
        if not login:
            raise HTTPException(401, "Войдите в Intra.")
        request.state.login = login
        return login

    @app.post("/api/login")
    def login(data: Login, response: Response):
        name = data.login.strip().lower()
        token = app.state.auth.authenticate(name, data.password.get_secret_value(), data.code)
        if not token:
            raise HTTPException(401, "Проверьте логин, пароль и код из приложения.")
        response.set_cookie(
            cookie, token, secure=secure, httponly=True, samesite="strict", max_age=LIFETIME
        )
        return {"login": name}

    @app.get("/api/session")
    def session(login=Depends(authenticated)):
        return {"login": login}

    @app.delete("/api/session")
    def logout(request: Request, response: Response):
        current_login(request)
        app.state.auth.logout(request.cookies.get(cookie, ""))
        response.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
        return {"ok": True}

    app.include_router(router, dependencies=[Depends(authenticated)])

    @app.get("/health/ready")
    async def ready():
        await app.state.db.check()
        return {"ok": True}

    app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False))

    @app.get("/")
    @app.get("/users")
    @app.get("/tariffs")
    def index():
        return FileResponse(dist / "index.html")

    return app
