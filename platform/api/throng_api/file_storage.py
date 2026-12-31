"""Centralized binary file storage.

All API file bytes live in the same SQLAlchemy database as the rest of the
application.  The abstract contract keeps callers independent of the concrete
storage backend while the SQLite/SQLAlchemy implementation keeps file metadata
and bytes in the caller's transaction.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from throng_api.models import FileRecord

MAX_FILENAME_LENGTH = 200
DELETE_BATCH_SIZE = 500


def canonical_file_id(file_id: object) -> str | None:
    """Return a normalized UUID string, or ``None`` for an invalid identifier."""
    try:
        return str(UUID(str(file_id)))
    except (AttributeError, TypeError, ValueError):
        return None


def validate_filename(filename: str) -> str:
    """Reject names that cannot be represented safely by the storage contract."""
    if (
        not isinstance(filename, str)
        or not 1 <= len(filename) <= MAX_FILENAME_LENGTH
        or "\0" in filename
    ):
        raise ValueError(f"filename must contain 1 to {MAX_FILENAME_LENGTH} characters without NUL")
    return filename


def validate_content(content: bytes) -> bytes:
    """Require immutable bytes so the checksum describes exactly the stored value."""
    if not isinstance(content, bytes):
        raise TypeError("file content must be bytes")
    return content


@dataclass(frozen=True)
class FileMetadata:
    """Public file properties that do not require materializing the BLOB."""

    id: str
    filename: str
    sha256: str
    size_bytes: int
    created_at: datetime
    has_content: bool = field(default=True, kw_only=True)


@dataclass(frozen=True)
class StoredFile(FileMetadata):
    """A complete file including its raw bytes."""

    content: bytes


class FileStorage(ABC):
    """Full CRUD contract for files addressed by a unique UUID."""

    @abstractmethod
    async def create(self, filename: str, content: bytes) -> StoredFile:
        """Persist a new file and return it with its generated identity."""

    @abstractmethod
    async def read(self, file_id: object) -> StoredFile | None:
        """Read one complete file, or return ``None`` when it does not exist."""

    @abstractmethod
    async def read_metadata(self, file_id: object) -> FileMetadata | None:
        """Read one file's metadata without loading its raw bytes."""

    @abstractmethod
    async def read_metadata_many(self, file_ids: Iterable[object]) -> dict[str, FileMetadata]:
        """Read metadata for several files without loading their raw bytes."""

    @abstractmethod
    async def list(self, *, limit: int = 100, offset: int = 0) -> list[FileMetadata]:
        """List file metadata in stable id order."""

    @abstractmethod
    async def update(
        self,
        file_id: object,
        *,
        filename: str | None = None,
        content: bytes | None = None,
    ) -> FileMetadata:
        """Update selected file properties while preserving its identity."""

    @abstractmethod
    async def delete(self, file_id: object) -> bool:
        """Delete a file, returning whether a row was removed."""

    @abstractmethod
    async def delete_many(self, file_ids: Iterable[object]) -> int:
        """Delete several files in bounded batches, returning the removed count."""


class SqliteFileStorage(FileStorage):
    """SQLAlchemy-backed storage using the application's SQLite transaction.

    The deployment database is SQLite, but using the shared SQLAlchemy session
    keeps the implementation portable to the project's PostgreSQL test and
    migration paths.  Every operation participates in the caller's transaction,
    so a domain row and its file are committed or rolled back together.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _metadata(row: FileRecord, *, has_content: bool = True) -> FileMetadata:
        return FileMetadata(
            id=row.id,
            filename=row.filename,
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            created_at=row.created_at,
            has_content=has_content,
        )

    async def create(
        self, filename: str, content: bytes, *, checksum: str | None = None
    ) -> StoredFile:
        """Use the checksum computed by the server during upload, never a client header."""
        filename = validate_filename(filename)
        content = validate_content(content)
        row = FileRecord(
            filename=filename,
            sha256=checksum if checksum is not None else sha256(content).hexdigest(),
            size_bytes=len(content),
            content=content,
        )
        self.session.add(row)
        await self.session.flush()
        return StoredFile(**self._metadata(row).__dict__, content=content)

    async def _row(self, file_id: object) -> FileRecord | None:
        key = canonical_file_id(file_id)
        return await self.session.get(FileRecord, key) if key else None

    async def read(self, file_id: object) -> StoredFile | None:
        key = canonical_file_id(file_id)
        if key is None:
            return None
        row = (
            await self.session.execute(
                select(
                    FileRecord.id,
                    FileRecord.filename,
                    FileRecord.sha256,
                    FileRecord.size_bytes,
                    FileRecord.created_at,
                    FileRecord.content,
                ).where(FileRecord.id == key)
            )
        ).one_or_none()
        if row is None or row.content is None:
            return None
        return StoredFile(
            id=row.id,
            filename=row.filename,
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            created_at=row.created_at,
            content=row.content,
        )

    async def read_metadata(self, file_id: object) -> FileMetadata | None:
        key = canonical_file_id(file_id)
        if key is None:
            return None
        row = (
            await self.session.execute(
                select(
                    FileRecord.id,
                    FileRecord.filename,
                    FileRecord.sha256,
                    FileRecord.size_bytes,
                    FileRecord.created_at,
                    FileRecord.content.is_not(None).label("has_content"),
                ).where(FileRecord.id == key)
            )
        ).one_or_none()
        if row is None:
            return None
        return FileMetadata(
            id=row.id,
            filename=row.filename,
            sha256=row.sha256,
            size_bytes=row.size_bytes,
            created_at=row.created_at,
            has_content=row.has_content,
        )

    async def read_metadata_many(self, file_ids: Iterable[object]) -> dict[str, FileMetadata]:
        keys = sorted({key for file_id in file_ids if (key := canonical_file_id(file_id))})
        if not keys:
            return {}
        rows = await self.session.execute(
            select(
                FileRecord.id,
                FileRecord.filename,
                FileRecord.sha256,
                FileRecord.size_bytes,
                FileRecord.created_at,
                FileRecord.content.is_not(None).label("has_content"),
            )
            .where(FileRecord.id.in_(keys))
            .order_by(FileRecord.id)
        )
        return {
            row.id: FileMetadata(
                id=row.id,
                filename=row.filename,
                sha256=row.sha256,
                size_bytes=row.size_bytes,
                created_at=row.created_at,
                has_content=row.has_content,
            )
            for row in rows
        }

    async def list(self, *, limit: int = 100, offset: int = 0) -> list[FileMetadata]:
        if limit < 0 or offset < 0:
            raise ValueError("limit and offset must be non-negative")
        rows = await self.session.execute(
            select(
                FileRecord.id,
                FileRecord.filename,
                FileRecord.sha256,
                FileRecord.size_bytes,
                FileRecord.created_at,
                FileRecord.content.is_not(None).label("has_content"),
            )
            .order_by(FileRecord.id)
            .limit(limit)
            .offset(offset)
        )
        return [
            FileMetadata(
                id=row.id,
                filename=row.filename,
                sha256=row.sha256,
                size_bytes=row.size_bytes,
                created_at=row.created_at,
                has_content=row.has_content,
            )
            for row in rows
        ]

    async def update(
        self,
        file_id: object,
        *,
        filename: str | None = None,
        content: bytes | None = None,
    ) -> FileMetadata:
        row = await self._row(file_id)
        if row is None:
            raise FileNotFoundError(str(file_id))
        if filename is None and content is None:
            raise ValueError("update requires filename or content")
        if filename is not None:
            row.filename = validate_filename(filename)
        has_content = content is not None
        if content is not None:
            content = validate_content(content)
            row.content = content
            row.sha256 = sha256(content).hexdigest()
            row.size_bytes = len(content)
        else:
            # Avoid loading a potentially large deferred BLOB just to report
            # whether it is present.
            has_content = bool(
                await self.session.scalar(
                    select(FileRecord.content.is_not(None)).where(FileRecord.id == row.id)
                )
            )
        await self.session.flush()
        return self._metadata(row, has_content=has_content)

    async def delete(self, file_id: object) -> bool:
        row = await self._row(file_id)
        if row is None:
            return False
        await self.session.delete(row)
        await self.session.flush()
        return True

    async def delete_many(self, file_ids: Iterable[object]) -> int:
        keys = sorted({key for file_id in file_ids if (key := canonical_file_id(file_id))})
        removed = 0
        for start in range(0, len(keys), DELETE_BATCH_SIZE):
            batch = keys[start : start + DELETE_BATCH_SIZE]
            result = await self.session.execute(
                delete(FileRecord)
                .where(FileRecord.id.in_(batch))
                .execution_options(synchronize_session=False)
            )
            removed += max(result.rowcount, 0)
        return removed
