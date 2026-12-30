import base64
import json
import os
import secrets
import subprocess
import sys
from types import SimpleNamespace

from intra_server import auth


def test_enrollment_uses_login_clock_and_consumes_the_code(tmp_path, monkeypatch):
    now = 1_800_000_000
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now))
    store = auth.Store(tmp_path / "auth.db")
    password = secrets.token_urlsafe()
    password_hash = auth.PASSWORDS.hash(password)
    seed = bytes(range(20))
    token = auth.authenticator(seed)
    code = token.generate(now).decode()
    assert store.enroll("owner", password_hash, seed, code[:3] + " " + code[3:])
    assert store.authenticate("owner", password, code) is None

    now += auth.STEP
    session = store.authenticate("owner", password, token.generate(now).decode())
    assert session and store.lookup(session) == "owner"

    # A stale code from a workstation several minutes behind cannot reset access.
    stale = token.generate(now - 170).decode()
    assert not store.enroll("owner", password_hash, seed, stale)
    assert not store.enroll("owner", password_hash, seed, "invalid")
    assert store.lookup(session) == "owner"


def test_server_rejects_unverified_client_step(tmp_path):
    db = tmp_path / "auth.db"
    payload = {
        "hash": auth.PASSWORDS.hash(secrets.token_urlsafe()),
        "seed": base64.b64encode(secrets.token_bytes(20)).decode(),
        "step": 1,
        "code": "",
    }
    result = subprocess.run(
        [sys.executable, "-I", auth.__file__, "set", "owner"],
        env={**os.environ, "INTRA_AUTH_DB": str(db)},
        input=json.dumps(payload),
        capture_output=True,
        text=True,
    )
    assert result.returncode == 3
    assert not result.stdout and not result.stderr
    with auth.Store(db).connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0


def test_server_utility_enrolls_and_revokes_in_the_configured_store(tmp_path):
    path = tmp_path / "private/auth.db"
    seed = secrets.token_bytes(20)
    now = int(auth.time.time())
    payload = {
        "hash": auth.PASSWORDS.hash(secrets.token_urlsafe()),
        "seed": base64.b64encode(seed).decode(),
        "code": auth.authenticator(seed).generate(now).decode(),
    }

    def invoke(action, stdin):
        result = subprocess.run(
            [sys.executable, "-I", auth.__file__, action, "owner"],
            env={**os.environ, "INTRA_AUTH_DB": str(path)},
            input=stdin,
            capture_output=True,
            text=True,
            check=True,
        )
        assert not result.stdout and not result.stderr

    invoke("set", json.dumps(payload))
    store = auth.Store(path)
    with store.connection() as db:
        assert db.execute("SELECT login, last_step FROM admins").fetchone() == ("owner", now // 30)
    invoke("revoke", "")
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == 0
