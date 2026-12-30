"""Exercise the Intra enrollment CLI against temporary data only."""

import base64
import json
import os
import runpy
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit
from xml.etree import ElementTree

import admin
import pytest
import qrcode
from intra_server import auth


@pytest.fixture
def cli(tmp_path, monkeypatch):
    db = tmp_path / "private" / "auth.db"
    monkeypatch.setenv("INTRA_AUTH_DB", str(db))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    def run(*args):
        monkeypatch.setattr(sys, "argv", [admin.__file__, *args])
        mask = os.umask(0o022)
        try:
            runpy.run_path(admin.__file__, run_name="__main__")
        finally:
            os.umask(mask)
        assert not list(tmp_path.glob("intra-*"))

    return run, db


@pytest.fixture
def qr(monkeypatch):
    """Capture only this test's provisioning URI, preserving real SVG rendering."""
    original = qrcode.make
    seeds = []

    def make(uri, **kwargs):
        parsed = urlsplit(uri)
        assert (parsed.scheme, parsed.netloc) == ("otpauth", "totp")
        assert unquote(parsed.path) == "/Intra:owner"
        params = parse_qs(parsed.query)
        seeds.append(base64.b32decode(params.pop("secret")[0]))
        assert params == {
            "issuer": ["Intra"],
            "algorithm": ["SHA1"],
            "digits": ["6"],
            "period": ["30"],
        }
        return original(uri, **kwargs)

    monkeypatch.setattr(qrcode, "make", make)
    return seeds


@pytest.mark.parametrize(
    "args",
    [
        ("set", "owner"),
        ("--local", "set", "owner", "--", "-i", "localhost,"),
        ("--local", "set", "invalid login"),
        ("revoke", "-"),
        ("--local", "revoke", "a" * 101),
    ],
)
def test_reject_out_of_scope_invocations(cli, args):
    run, db = cli
    with pytest.raises(SystemExit) as exc:
        run(*args)
    assert exc.value.code == 2
    assert not db.exists()


@pytest.mark.parametrize("length,blank", [(14, False), (257, False), (15, True), (15, False)])
def test_bad_password_or_confirmation_creates_no_enrollment(
    cli, monkeypatch, tmp_path, length, blank
):
    run, db = cli
    answers = iter([" " * length if blank else "x" * length, "different"])
    monkeypatch.setattr(admin.getpass, "getpass", lambda _: next(answers))
    with pytest.raises(SystemExit, match="длина|не совпали"):
        run("--local", "set", "owner")
    assert not db.exists() and not list(tmp_path.glob("intra-*"))


@pytest.mark.parametrize("relative", [False, True])
def test_local_enrollment_retries_with_one_qr_then_revokes(
    cli, qr, monkeypatch, tmp_path, capsys, relative
):
    run, db = cli
    if relative:
        # The documented CLI and server share the platform/api working directory.
        cwd = tmp_path / "platform/api"
        cwd.mkdir(parents=True)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("INTRA_AUTH_DB", "private/auth.db")
        db = cwd / "private/auth.db"
    now = 1_800_000_000
    monkeypatch.setattr(auth, "time", SimpleNamespace(time=lambda: now))
    password = secrets.token_hex(8)[:15]
    answers = iter([password, password, "incomplete", None])

    def respond(_):
        answer = next(answers)
        if answer != password:
            (image,) = tmp_path.glob("intra-*/intra.svg")
            assert ElementTree.parse(image).getroot().tag.endswith("}svg")
            assert not (stat.S_IMODE(image.stat().st_mode) & 0o077)
        return answer or auth.authenticator(qr[0]).generate(now).decode()

    monkeypatch.setattr(admin.getpass, "getpass", respond)
    run("--local", "set", "OwNeR")
    assert len(qr) == 1
    output = capsys.readouterr().out
    assert "следующего кода" in output
    assert password not in output and "otpauth://" not in output
    assert db.is_file() and db.samefile(auth.auth_path())
    store = auth.Store(auth.auth_path())
    token = auth.authenticator(qr[0])
    assert store.authenticate("owner", password, token.generate(now).decode()) is None
    now += auth.STEP
    session = store.authenticate("owner", password, token.generate(now).decode())
    assert store.lookup(session) == "owner"

    # Cancelling a replacement after three invalid codes must preserve the old access.
    answers = iter([password, password, "x", "y", "z"])
    with pytest.raises(SystemExit, match="не изменена"):
        run("--local", "set", "OWNER")
    assert len(qr) == 2 and qr[0] != qr[1]
    assert not list(tmp_path.glob("intra-*"))
    assert store.lookup(session) == "owner"
    run("--local", "revoke", "OWNER")
    assert store.lookup(session) is None


@pytest.mark.parametrize("action,fail", [("set", False), ("set", True), ("revoke", False)])
def test_ansible_handoff_and_cleanup(cli, qr, monkeypatch, capsys, action, fail):
    run, db = cli
    password = secrets.token_hex(128)
    answers = iter([password, password] if action == "set" else [])
    monkeypatch.setattr(admin.getpass, "getpass", lambda _: next(answers))
    files = []
    inventory_args = ["-i", "localhost,", "-c", "local"]

    def play(argv, *, check):
        assert check and argv[:-1] == [
            "ansible-playbook",
            *inventory_args,
            str(admin.PLAYBOOK),
            "-e",
        ]
        variables = json.loads(argv[-1])
        path = Path(variables.pop("intra_enrollment_file"))
        files.append(path)
        assert variables == {"intra_action": action, "intra_login": "owner"}
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        data = json.loads(path.read_text())
        if action == "set":
            assert set(data) == {"hash", "seed"}
            assert auth.PASSWORDS.verify(data["hash"], password)
            assert base64.b64decode(data["seed"]) == qr[0]
            assert path.with_name("intra.svg").is_file()
            assert all(value not in str(argv) for value in (password, *data.values()))
        else:
            assert not data and not qr
        if fail:
            raise subprocess.CalledProcessError(2, argv)
        Path(str(path) + ".applied").touch(mode=0o600)

    monkeypatch.setattr(admin.subprocess, "run", play)
    if fail:
        with pytest.raises(subprocess.CalledProcessError):
            run(action, "Owner", "--", *inventory_args)
    else:
        run(action, "Owner", "--", *inventory_args)
    assert len(files) == 1 and not files[0].parent.exists()
    assert not db.exists()
    output = capsys.readouterr().out
    assert ("следующего кода" in output) == (action == "set" and not fail)
    assert password not in output and "otpauth://" not in output


@pytest.mark.parametrize("action", ["set", "revoke"])
def test_play_without_matched_hosts_is_not_success(cli, monkeypatch, capsys, action):
    run, db = cli
    password = secrets.token_urlsafe()
    monkeypatch.setattr(admin.getpass, "getpass", lambda _: password)
    monkeypatch.setattr(
        admin.subprocess, "run", lambda argv, check: subprocess.CompletedProcess(argv, 0)
    )
    with pytest.raises(SystemExit, match="Ansible не подтвердил"):
        run(action, "owner", "--", "-i", "empty.ini")
    assert "следующего кода" not in capsys.readouterr().out
    assert not db.exists()
