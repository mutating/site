"""Use isolated administrator stores and a deterministic clock for login boundaries."""

import secrets
import stat
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from intra_server import auth

NOW = 1_800_000_000
SEED = bytes(range(20))


def code(now=NOW):
    return auth.authenticator(SEED).generate(now).decode()


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=NOW)
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: clock.now))
    return clock


@pytest.fixture
def owner(tmp_path, clock):
    store = auth.Store(tmp_path / "private/auth.db")
    password = secrets.token_urlsafe()
    store.set_admin("owner", auth.PASSWORDS.hash(password), SEED, -1)
    return store, password


@pytest.mark.parametrize("offset", [-2, -1, 0, 1, 2])
def test_totp_window_remembers_actual_matching_interval(offset):
    instant = NOW + offset * 30
    expected = instant // 30 if -1 <= offset <= 1 else None
    assert auth.counter(SEED, code(instant), NOW) == expected


def test_persistence_expiry_and_storage(owner, clock):
    store, password = owner
    key = store.path.with_suffix(".key")
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
    for file in (store.path, key):
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
    token = store.authenticate("owner", password, code())
    assert token
    with store.connection() as db:
        password_hash, encrypted = db.execute("SELECT password_hash, seed FROM admins").fetchone()
        assert password_hash.startswith("$argon2") and encrypted != SEED
        digest, expires = db.execute("SELECT digest, expires FROM sessions").fetchone()
        assert digest == auth.digest(token) and expires == NOW + 8 * 3600

    reopened = auth.Store(store.path)
    clock.now = expires - 1
    assert reopened.lookup(token) == "owner"
    clock.now += 1
    assert reopened.lookup(token) is None
    assert reopened.authenticate("owner", password, code(clock.now))
    with reopened.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_interrupted_initialization_retains_key(tmp_path):
    path = tmp_path / "auth.db"
    key = path.with_suffix(".key")
    key.write_bytes(auth.Fernet.generate_key())
    before = key.read_bytes()
    auth.Store(path)
    assert key.read_bytes() == before
    key.unlink()
    with pytest.raises(FileNotFoundError):
        auth.Store(path)
    assert not key.exists()


def test_invalid_account_does_not_replace_existing_sessions(owner):
    store, password = owner
    session = store.authenticate("owner", password, code())
    for login, seed in (("bad name", SEED), ("owner", SEED[:-1])):
        with pytest.raises(ValueError, match="Invalid account"):
            store.set_admin(login, auth.PASSWORDS.hash(password), seed, -1)
    assert store.lookup(session) == "owner"


def test_unknown_admin_and_invalid_code_create_no_sessions(owner, monkeypatch):
    store, password = owner
    # Even successful dummy password verification must not grant access.
    monkeypatch.setattr(auth, "DUMMY", auth.PASSWORDS.hash(password))
    assert store.authenticate("absent", password, code()) is None
    assert store.authenticate("owner", password, code(NOW - 90)) is None
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert store.authenticate("owner", password, code())


def test_simultaneous_submissions_consume_one_code_once(owner, monkeypatch):
    store, password = owner
    ready = Barrier(2, timeout=10)
    counter = auth.counter

    def simultaneous_check(*args):
        # Both logins must have read the same account before either can commit.
        ready.wait()
        return counter(*args)

    monkeypatch.setattr(auth, "counter", simultaneous_check)
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(
            workers.map(lambda _: store.authenticate("owner", password, code()), range(2))
        )
    assert results.count(None) == 1
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


@pytest.mark.parametrize("change", ["reset", "revoke"])
def test_account_change_during_login_prevents_a_stale_session(owner, monkeypatch, change):
    store, password = owner
    verify = auth.PASSWORDS.verify
    replacement = secrets.token_urlsafe()
    new_hash = auth.PASSWORDS.hash(replacement)
    new_seed = secrets.token_bytes(20)

    def verify_during_change(*args):
        valid = verify(*args)
        if change == "reset":
            store.set_admin("owner", new_hash, new_seed, -1)
        else:
            store.revoke("owner")
        return valid

    with monkeypatch.context() as patch:
        patch.setattr(auth, "PASSWORDS", SimpleNamespace(verify=verify_during_change))
        assert store.authenticate("owner", password, code()) is None
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    if change == "reset":
        fresh = auth.authenticator(new_seed).generate(NOW).decode()
        assert store.lookup(store.authenticate("owner", replacement, fresh)) == "owner"


def test_logout_and_reset_scope_across_two_admins(owner, clock):
    store, password = owner
    store.set_admin("second", auth.PASSWORDS.hash(password), SEED, -1)
    other = store.authenticate("second", password, code())
    first = store.authenticate("owner", password, code())
    second = store.authenticate("owner", password, code(NOW + 30))
    assert first and second and first != second
    store.logout(first)
    assert store.lookup(first) is None
    assert store.lookup(second) == "owner"
    clock.now += 30
    assert store.authenticate("owner", password, code(clock.now)) is None
    clock.now += 30
    third = store.authenticate("owner", password, code(clock.now))
    assert third
    store.set_admin(
        "owner", auth.PASSWORDS.hash(secrets.token_urlsafe()), secrets.token_bytes(20), -1
    )
    assert store.lookup(second) is None and store.lookup(third) is None
    assert store.lookup(other) == "second"
    store.revoke("second")
    assert store.lookup(other) is None
