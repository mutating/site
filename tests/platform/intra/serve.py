"""Loopback-only disposable app for browser tests, with random per-run factors."""

import os
import tempfile
import time
from pathlib import Path

import uvicorn
from intra_server.app import create_app
from intra_server.auth import PASSWORDS, Store, authenticator

from throng_api.cli import migrate
from throng_api.config import Settings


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
        auth_db = directory / "auth.db"
        store = Store(auth_db)
        for name in ("chromium", "firefox", "webkit"):
            store.set_admin(name, PASSWORDS.hash(os.environ["INTRA_TEST_PASSWORD"]), seed, -1)
        app = create_app(settings=settings, origin="http://127.0.0.1:18129", auth_db=auth_db)

        # Only mounted by this disposable test process.
        @app.get("/test/code")
        def code():
            return {"code": authenticator(seed).generate(int(time.time())).decode()}

        uvicorn.run(app, host="127.0.0.1", port=18129, access_log=False)


if __name__ == "__main__":
    main()
