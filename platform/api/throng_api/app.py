import asyncio
import json
import math
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import IntegrityError

from throng_api import (
    __version__,
    accounts,
    agent_versions,
    agents,
    api_tokens,
    artifacts,
    avatars,
    benchmarks,
    browser,
    ci,
    ci_bindings,
    ci_controller,
    computers,
    connections,
    controller,
    direct,
    github,
    github_catalog,
    github_webhook,
    invitations,
    jobs,
    organization_directory,
    powercell,
    relay,
    resources,
    stun,
    tariffs,
    token_checks,
)
from throng_api.config import Settings
from throng_api.database import COMPUTER_POOL_CHECK_REVISION_HEADER, Database
from throng_api.models import utcnow
from throng_api.security import ORGANIZATION_HEADER, ORGANIZATION_MEMBERSHIP_HEADER
from throng_api.transport import ControlBodyLimit, ProtocolError, RequestLog


def create_app(settings: Settings | None = None, *, clock=utcnow):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        app.state.db = Database(settings.database_url)
        task = None
        ci_task = None
        stop = asyncio.Event()
        try:
            await app.state.db.check()
            if settings.controller_enabled:
                task = asyncio.create_task(controller.run(app, stop), name="throng-controller")
                ci_task = asyncio.create_task(
                    ci_controller.run(app, stop), name="github-ci-controller"
                )
            async with (
                stun.listener(settings.stun_host, settings.stun_port) as stun_address,
                relay.lifecycle(app),
            ):
                app.state.stun_address = stun_address
                yield
        finally:
            if task:
                # Finish the current transaction before disposing connections.
                # Cancelling an in-flight SQLite statement can retain its write lock.
                stop.set()
                await task
            if ci_task:
                stop.set()
                await ci_task
            await app.state.db.close()

    app = FastAPI(
        title="Throng API",
        version=__version__,
        lifespan=lifespan,
        description=(
            "Серверный API Throng с очередью и контроллером заданий.\n\n"
            "**Вход:** зарегистрируйтесь через `POST /v1/users`, затем отправьте "
            "email или ник и пароль в `POST /v1/auth/login`. В **Authorize → AccessToken** "
            "вставьте полученный `access_token`. Регистрация, вход и health доступны без токена.\n\n"
            "**Права:** `read` — чтение, `execute` — команды, изоляты и артефакты, "
            "`manage` — управление учётными записями и ресурсами. Дополнительно проверяются "
            "владелец ресурса и роль в компании (`creator`, `admin`, `user`).\n\n"
            "**Ресурсы:** CPU — millicores (1000 = ядро), память — байты. "
            "`occupied` означает резерв под изоляты и изменяется сервером. "
            "Каталог `/v1/resource-types` доступен только системному администратору "
            "с личным токеном; роль назначается CLI `throng-api system-admin <user-uuid>`. "
            "Владельцы и члены компаний читают свои сводки и историю через "
            "`/users/{id}/resources/*` и `/companies/{id}/resources/*`. "
            "История использует интервал `[from,to)` с часовым поясом и "
            "пагинацию `snapshot_revision` / `after_revision`.\n\n"
            "**Исполнение.** Запросите лимит через `GET /v1/artifacts/limit`, "
            "создайте изолят с параметрами `transfer`, получите `offer` агента "
            "и выберите `transport`. Передайте состояние и дождитесь `ready`. "
            "Команды, результаты и снимки передаются по выбранному каналу.\n\n"
            "**Агент:** используйте **Authorize → AgentCredential**, затем "
            "`POST /agent/v1/session`. Для операций активной сессии передавайте "
            "`X-Agent-Session` с её UUID. При сверке результата (`receipt`) укажите "
            "UUID исходной сессии задания. Heartbeat продлевает lease; задания выдаются "
            "исходящим long polling.\n\n"
            "Файлы передаются сырыми байтами (`application/octet-stream`). "
            "Плагин Throng, исполняющий агент, веб-интерфейс и админка реализуются отдельно."
        ),
    )
    app.state.settings = settings
    app.state.github = github.configure(settings)
    app.state.clock = clock
    app.state.last_controller_tick = None
    app.add_middleware(agents.VersionGate, settings=settings)
    app.add_middleware(ControlBodyLimit)
    app.add_middleware(RequestLog)

    @app.exception_handler(ProtocolError)
    async def protocol_error(request, exception):
        return JSONResponse(
            status_code=exception.status_code,
            content={"detail": exception.detail, "code": exception.code},
            headers=exception.headers,
        )

    app.add_middleware(browser.BrowserSessionMiddleware, settings=settings)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.browser_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-Requested-With",
            "Authorization",
            "Idempotency-Key",
            "X-Expected-User-Id",
        ],
        expose_headers=[
            "X-Total-Count",
            "X-Total-Unfiltered-Count",
            COMPUTER_POOL_CHECK_REVISION_HEADER,
            computers.COMPUTER_READ_ALLOWED_HEADER,
            computers.COMPUTER_POOL_ASSIGNED_HEADER,
            ORGANIZATION_HEADER,
            ORGANIZATION_MEMBERSHIP_HEADER,
        ],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exception):
        errors = exception.errors()
        if request.scope.get("endpoint") is connections.connect_computer and {
            ("body", "host_os"),
            ("body", "host_architecture"),
        } <= {tuple(error["loc"]) for error in errors if error["type"] == "missing"}:
            # Older agents treat HTTP 422 as a reason to cancel the saved attempt.
            return await protocol_error(
                request,
                ProtocolError(
                    "computer_host_inventory_required",
                    "Update Compute Agent to report the device OS and CPU architecture",
                    status_code=400,
                ),
            )
        # Validation diagnostics include the rejected input. Escape lone
        # surrogates so reporting malformed Unicode cannot itself become a 500.
        return Response(
            json.dumps(
                {
                    "detail": jsonable_encoder(
                        errors,
                        custom_encoder={
                            float: lambda value: value if math.isfinite(value) else None,
                            bytes: lambda value: value.decode("utf-8", errors="replace"),
                        },
                    )
                },
                ensure_ascii=True,
                allow_nan=False,
            ),
            status_code=422,
            media_type="application/json",
        )

    @app.exception_handler(404)
    async def resource_not_found(request, exception):
        # Lookup and ownership failures must not reveal resource existence
        # through different messages, including checks of a parent company.
        return JSONResponse(
            status_code=404,
            content={"detail": "Resource not found"},
            headers=exception.headers,
        )

    @app.exception_handler(IntegrityError)
    async def constraint_error(request, exception):
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Conflict: duplicate value, referenced resource, or database constraint"
            },
        )

    app.add_api_route(
        "/compute-releases/{name}",
        agent_versions.legacy_download,
        methods=["GET", "HEAD"],
        include_in_schema=False,
    )

    @app.get("/health/live", tags=["health"])
    async def live():
        return {"status": "ok", "version": __version__}

    @app.get("/health/ready", tags=["health"])
    async def ready(request: Request):
        # FastAPI caches endpoint callables. Resolve the current instance from
        # the request so that cache does not retain discarded app/database graphs.
        app = request.app
        settings = app.state.settings
        try:
            await app.state.db.check()
        except Exception as error:
            raise HTTPException(503, "Database unavailable") from error
        if settings.controller_enabled:
            last = app.state.last_controller_tick
            if last is None or (app.state.clock() - last).total_seconds() > max(
                10, settings.controller_interval * 5
            ):
                raise HTTPException(503, "Controller is not making progress")
        return {"status": "ready"}

    for router in (
        browser.router,
        avatars.router,
        avatars.company_router,
        accounts.public_router,
        accounts.router,
        tariffs.router,
        token_checks.router,
        api_tokens.router,
        invitations.router,
        organization_directory.router,
        computers.router,
        computers.public_router,
        benchmarks.router,
        benchmarks.agent_router,
        artifacts.router,
        jobs.router,
        direct.router,
        relay.router,
        agents.router,
        powercell.router,
        powercell.user_router,
        connections.router,
        connections.public_router,
        github.router,
        github.public_router,
        ci.router,
        ci_bindings.router,
        github_catalog.router,
        ci.public_router,
        github_webhook.router,
        resources.router,
    ):
        app.include_router(router)
    return app


app = create_app()
