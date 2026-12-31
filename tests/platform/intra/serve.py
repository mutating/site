"""Loopback-only disposable app for browser tests, with random per-run factors."""

import asyncio
import os
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from intra_server.app import create_app
from intra_server.auth import PASSWORDS, Store, authenticator

from throng_api.cli import migrate
from throng_api.config import Settings
from throng_api.database import Database
from throng_api.models import User


async def seed_users(settings):
    db = Database(settings.database_url)
    names = [
        "Анна Соколова",
        "Лев Котов",
        "София Волкова",
        "Глеб Морозов",
        "Елена Белова",
        "Максим Громов",
        "Дина Новикова",
        "Денис Серов",
        "Лидия Сидорова",
        "Борис Орлов",
        "Ольга Лебедева",
        "Иван Кузнецов",
    ]
    async with db.write() as session:
        for index, name in enumerate(names):
            first, last = name.split()
            nickname = f"member{index}" if index % 3 != 1 else None
            session.add(
                User(
                    first_name=first,
                    last_name=last,
                    nickname=nickname,
                    email=f"user{index}@example.org",
                    password_hash="unused",
                    created_at=datetime(2026, 12, 15, tzinfo=UTC) - timedelta(days=index),
                )
            )
    await db.close()


def main():
    seed = bytes.fromhex(os.environ["INTRA_TEST_SEED"])
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{directory}/platform.db",
            storage_path=directory / "files",
            _env_file=None,
        )
        migrate(settings)
        asyncio.run(seed_users(settings))
        auth_db = directory / "auth.db"
        store = Store(auth_db)
        # Independent identities let browser scenarios run within the same TOTP interval.
        password_hash = PASSWORDS.hash(os.environ["INTRA_TEST_PASSWORD"])
        for browser in ("chromium", "firefox", "webkit"):
            for suffix in (
                "",
                "-users",
                "-login",
                "-directory",
                "-history",
                "-previous",
                "-next",
                "-conflict",
                "-variations",
                "-variation-fields",
                "-variation-mode",
                "-variation-retry",
                "-variation-draft",
                "-retry",
                "-plan-retry",
                "-billing",
                "-clock",
                "-overlap",
                "-switched",
                "-original",
                "-replacement",
                "-boundary",
                "-leaving",
                "-concurrent",
                "-removed",
                "-saving",
                "-labels",
                "-zero-width",
                "-same-type",
                "-unnamed",
                "-multiline",
            ):
                store.set_admin(browser + suffix, password_hash, seed, -1)
        app = create_app(settings=settings, origin="http://127.0.0.1:18129", auth_db=auth_db)

        # Only mounted by this disposable test process.
        @app.get("/test/code")
        def code():
            return {"code": authenticator(seed).generate(int(time.time())).decode()}

        uvicorn.run(app, host="127.0.0.1", port=18129, access_log=False)


if __name__ == "__main__":
    main()
