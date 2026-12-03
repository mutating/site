"""Retire persisted Power Cell enrollment material from an upgraded origin."""

from __future__ import annotations

import errno
import fcntl
import os
import re
import stat
import subprocess
import sys
import time
import urllib.request
from contextlib import ExitStack
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile

ENV_HEADER = re.compile(
    r"(?<![^\r\n])[ \t\f\v]*(?:(?:export[ \t]+)?(?P<name>[\w.-]+)[ \t\f\v]*=|[#;])"
)
BARE_PART = r"(?:\\.|[^\\\r\n])*\\?"
VALUE_PART = re.compile(
    rf"""[ \t\f\v]*(?:
        '(?P<single>[^']*)(?:'|\Z)
        |"(?P<double>(?:\\.|[^"\\])*\\?)(?:"|\Z)
        |(?P<bare>{BARE_PART})
    )""",
    re.DOTALL | re.VERBOSE,
)
BARE_TOKEN = re.compile(r"\\(?:[\r\n]|(?P<escaped>[^\r\n])|\Z)|(?P<plain>[^\\])")
CONTINUED_COMMENT = re.compile(BARE_PART, re.DOTALL)
COMMENT_LINE = re.compile(r"[^\r\n]*")
LINE_END = re.compile(r"\r\n|[\r\n]|\Z")
SECRET_FILE = ".enrollment-secret"
ANSIBLE_BACKUP_SUFFIX = re.compile(
    r"\.[0-9]+\.[0-9]{4}-[0-9]{2}-[0-9]{2}@[0-9]{2}:[0-9]{2}:[0-9]{2}~"
)


def bare_value(contents: str) -> str:
    """Decode escapes and trim only unescaped trailing whitespace."""
    value = []
    end = 0
    for token in BARE_TOKEN.finditer(contents):
        plain = token["plain"]
        value.append((token["escaped"] or "") if plain is None else plain)
        if plain is None or plain not in " \t\f\v":
            end = len(value)
    return "".join(value[:end])


def environment_entries(contents: str, *, legacy_comments: bool = False):
    """Find complete records using the EnvironmentFile value boundaries."""
    position = 0
    while header := ENV_HEADER.search(contents, position):
        position = header.end()
        name = header["name"]
        if name is None:
            comment = CONTINUED_COMMENT if legacy_comments else COMMENT_LINE
            position = LINE_END.match(
                contents, comment.match(contents, position).end()
            ).end()
            if legacy_comments:
                # A later service manager could interpret a continued line as an assignment.
                start = header.start()
                for key, value, first, last in environment_entries(
                    contents[start:position]
                ):
                    yield key, value, start + first, start + last
            continue
        value = []
        while True:
            part = VALUE_PART.match(contents, position)
            position = part.end()
            if part["bare"] is not None:
                value.append(bare_value(part["bare"]))
                break
            if part["single"] is not None:
                value.append(part["single"])
            else:
                value.append(
                    re.sub(
                        r'\\(?:\n|(["\\$`])|\Z)',
                        lambda match: match[1] or "",
                        part["double"],
                    )
                )
        position = LINE_END.match(contents, position).end()
        yield name, "".join(value), header.start(), position


def is_retired(name: str) -> bool:
    name = name.casefold()
    return name == "throng_enrollment_secret" or name.startswith("throng_powercell_")


def clean_environment(
    contents: str, *, legacy_comments: bool = False
) -> tuple[str, set[Path]]:
    """Keep the original spelling of unaffected EnvironmentFile entries."""
    retained = []
    start = 0
    storage = set()
    for name, value, first, last in environment_entries(
        contents, legacy_comments=legacy_comments
    ):
        if is_retired(name):
            retained.append(contents[start:first])
            # Older systemd versions continue comments across an escaped newline.
            if contents.endswith(("\\\n", "\\\r"), 0, first):
                ending = (
                    "\r\n"
                    if contents.endswith("\r\n", first, last)
                    else contents[last - 1 : last]
                )
                if ending in ("\n", "\r", "\r\n"):
                    retained.append(ending)
            start = last
        elif name.casefold() == "throng_storage_path" and value:
            storage.add(Path(value).parent)
    retained.append(contents[start:])
    return "".join(retained), storage


def replace_environment(path: Path, cleaned: str) -> None:
    """Publish the cleaned file atomically with the original ownership and mode."""
    original = path.stat()
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        candidate = Path(temporary.name)
        try:
            temporary.write(cleaned.encode("utf-8"))
            temporary.flush()
            os.fchown(temporary.fileno(), original.st_uid, original.st_gid)
            os.fchmod(temporary.fileno(), stat.S_IMODE(original.st_mode))
            candidate.replace(path)
        finally:
            candidate.unlink(missing_ok=True)


def unlink_secret_through(directory: Path, parts: tuple[str, ...]) -> bool:
    """Keep the unlink anchored to directories opened without following symlinks."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as opened:
        descriptor = None
        try:
            for part in (directory, *parts):
                descriptor = os.open(part, flags, dir_fd=descriptor)
                opened.callback(os.close, descriptor)
            os.unlink(SECRET_FILE, dir_fd=descriptor)
        except OSError as error:
            if error.errno not in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                raise
            return False
    return True


def remove_release_secret(release: Path, parent: Path, managed: Path) -> bool:
    parts = ("platform", "api", *parent.parts)
    if unlink_secret_through(release, parts):
        return True
    # The old service could use a release path pointing into its writable state.
    try:
        alias = release.joinpath(*parts).resolve(strict=True).relative_to(managed)
    except (FileNotFoundError, NotADirectoryError, RuntimeError, ValueError):
        return False
    return unlink_secret_through(managed, alias.parts)


def cleanup(
    environment: Path, managed: Path, releases: Path, *, legacy_comments: bool = False
) -> bool:
    managed = managed.resolve()
    backups = (
        path
        for path in environment.parent.glob(f"{environment.name}.*~")
        if ANSIBLE_BACKUP_SUFFIX.fullmatch(path.name[len(environment.name) :])
        and not path.is_symlink()
        and path.is_file()
    )
    changed = False
    absolute = {managed}
    relative = {Path("data")}
    for source in (environment, *backups):
        try:
            path = source.resolve(strict=True)
            original = path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            continue
        cleaned, configured_paths = clean_environment(
            original, legacy_comments=legacy_comments
        )
        if cleaned != original:
            replace_environment(path, cleaned)
            changed = True
        for configured in configured_paths:
            (absolute if configured.is_absolute() else relative).add(configured)
    for directory in absolute:
        try:
            (directory / SECRET_FILE).unlink()
        except FileNotFoundError:
            continue
        changed = True
    for release in releases.glob("*"):
        for parent in relative:
            changed = remove_release_secret(release, parent, managed) or changed
    return changed


def wait_for_platform() -> None:
    urls = ("http://127.0.0.1:8000/health/ready", "http://127.0.0.1:8001/login")
    deadline = time.monotonic() + 60
    while True:
        try:
            for url in urls:
                with urllib.request.urlopen(url, timeout=2) as response:
                    if response.status != 200:
                        break
            else:
                return
        except (OSError, HTTPException):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(
                "API and dashboard did not become ready after credential cleanup"
            )
        time.sleep(1)


def refresh_service(
    service: str, environment: Path, proc: Path = Path("/proc")
) -> bool:
    """Refresh an active unit that still has a retired entry in its environment."""
    pid = subprocess.check_output(
        ["systemctl", "show", "--property=MainPID", "--value", service], text=True
    ).strip()
    if pid == "0":
        return False
    pid = str(int(pid))

    def read_if_alive(path: Path) -> bytes:
        try:
            return path.read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            return b""

    # The launcher can load dotenv values only into its two service processes.
    children = (
        read_if_alive(proc / pid / "task" / pid / "children").decode("ascii").split()
    )
    for process in [pid, *children]:
        entries = read_if_alive(proc / process / "environ").split(b"\0")
        if any(
            is_retired(entry.partition(b"=")[0].decode("ascii", "replace"))
            for entry in entries
        ):
            if not environment.is_file():
                raise FileNotFoundError(environment)
            subprocess.run(["systemctl", "try-restart", service], check=True)
            wait_for_platform()
            return True
    return False


def legacy_environment_comments() -> bool:
    version = subprocess.check_output(
        ["systemctl", "show", "--property=Version", "--value"], text=True
    ).strip()
    release = re.match(r"v?([0-9]+)", version)
    if release is None:
        raise RuntimeError("Cannot determine the running systemd version")
    return int(release[1]) < 254


def main(arguments: list[str]) -> None:
    environment, managed, releases = map(Path, arguments[:3])
    unit = arguments[3:]
    with ExitStack() as opened:
        if unit and releases.parent.is_dir():
            lock = opened.enter_context((releases.parent / "deploy.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        removed = cleanup(
            environment,
            managed,
            releases,
            legacy_comments=bool(unit) and legacy_environment_comments(),
        )
        refreshed = bool(unit) and refresh_service(unit[0], environment)
    if removed or refreshed:
        print("removed")


if __name__ == "__main__":
    main(sys.argv[1:])
