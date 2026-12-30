"""Intra's private, single-origin authentication store, independent of platform users."""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import time
from contextlib import closing, contextmanager
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.hashes import SHA1
from cryptography.hazmat.primitives.twofactor import InvalidToken
from cryptography.hazmat.primitives.twofactor.totp import TOTP

PASSWORDS = PasswordHasher()
DUMMY = PASSWORDS.hash(secrets.token_urlsafe())
LIFETIME = 8 * 3600
STEP = 30
LOGIN = re.compile(r"[a-z0-9][a-z0-9_.@+-]{0,99}")


def auth_path():
    default = Path.home() / ".local/state/mutating/intra/auth.db"
    return Path(os.environ.get("INTRA_AUTH_DB", default))


def authenticator(seed):
    return TOTP(seed, 6, SHA1(), STEP)


def counter(seed, code, now):
    """Allow a single step of clock skew, and remember the actual matched step."""
    token = authenticator(seed)
    for shift in (0, -STEP, STEP):
        try:
            token.verify(code.encode(), now + shift)
            return (now + shift) // STEP
        except InvalidToken:
            continue
    return None


def digest(token):
    return hashlib.sha256(token.encode()).digest()


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        key = path.with_suffix(".key")
        if not path.exists():
            try:
                with os.fdopen(
                    os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
                ) as file:
                    file.write(Fernet.generate_key())
            except FileExistsError:
                pass
        self.cipher = Fernet(key.read_bytes())
        path.touch(mode=0o600, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS admins (
                    login TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    seed BLOB NOT NULL,
                    last_step INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    digest BLOB PRIMARY KEY,
                    login TEXT NOT NULL REFERENCES admins(login) ON DELETE CASCADE,
                    expires INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sessions_login ON sessions(login);
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def enroll(self, login, password_hash, seed, code):
        """Check against the login server's clock before replacing any account."""
        code = "".join(code.split())
        if not re.fullmatch(r"[0-9]{6}", code):
            return False
        step = counter(seed, code, int(time.time()))
        if step is None:
            return False
        self.set_admin(login, password_hash, seed, step)
        return True

    def set_admin(self, login, password_hash, seed, last_step):
        if not LOGIN.fullmatch(login) or len(seed) != 20:
            raise ValueError("Invalid account")
        with self.connection() as db:
            # Removing the old record also revokes all sessions on reset.
            db.execute("DELETE FROM admins WHERE login=?", (login,))
            db.execute(
                "INSERT INTO admins VALUES (?, ?, ?, ?)",
                (login, password_hash, self.cipher.encrypt(seed), last_step),
            )

    def revoke(self, login):
        with self.connection() as db:
            db.execute("DELETE FROM admins WHERE login=?", (login,))

    def authenticate(self, login, password, code):
        with self.connection() as db:
            record = db.execute(
                "SELECT password_hash, seed FROM admins WHERE login=?", (login,)
            ).fetchone()
        try:
            PASSWORDS.verify(record[0] if record else DUMMY, password)
        except VerificationError:
            return None
        if not record:
            return None
        now = int(time.time())
        step = counter(self.cipher.decrypt(record[1]), code, now)
        if step is None:
            return None
        token = secrets.token_urlsafe(32)
        with self.connection() as db:
            # Atomic even if two browsers submit the same code, or the admin has
            # just been revoked/re-enrolled during the password check.
            result = db.execute(
                "UPDATE admins SET last_step=? WHERE login=? AND seed=? AND last_step<?",
                (step, login, record[1], step),
            )
            if not result.rowcount:
                return None
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), login, now + LIFETIME)
            )
        return token

    def lookup(self, token):
        if token:
            with self.connection() as db:
                row = db.execute(
                    "SELECT login FROM sessions WHERE digest=? AND expires>?",
                    (digest(token), int(time.time())),
                ).fetchone()
                if row:
                    return row[0]
        return None

    def logout(self, token):
        with self.connection() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))


if __name__ == "__main__":
    # Ansible installs this file before the first release. Never pass secrets in argv.
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["set", "revoke"])
    parser.add_argument("login")
    args = parser.parse_args()
    store = Store(auth_path())
    if args.action == "set":
        data = json.load(sys.stdin)
        if not store.enroll(args.login, data["hash"], base64.b64decode(data["seed"]), data["code"]):
            # Only a rejected code is retryable by the enrollment playbook.
            sys.exit(3)
    else:
        store.revoke(args.login)
