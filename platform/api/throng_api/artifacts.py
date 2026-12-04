"""Artifact metadata and centralized database-backed file access."""

from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select, text, update

from throng_api import outputs as out
from throng_api.file_storage import FileMetadata, FileStorage, SqliteFileStorage, StoredFile
from throng_api.models import (
    AgentTask,
    Artifact,
    CIRoute,
    CommandResult,
    FileRecord,
    Isolate,
    TaskArtifact,
    visible_uuid,
)
from throng_api.schemas import PaginationOffset, StorageText
from throng_api.security import (
    access_token_scheme,
    authenticate,
    owned,
    owned_filter,
    owner_values,
)
from throng_api.serialization import public

router = APIRouter(prefix="/v1", tags=["artifacts"], dependencies=[Depends(access_token_scheme)])

BINARY_CONTENT = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}
MAX_RANGES = 100
MALFORMED_RANGE = object()
BINARY_UPLOAD_DOCS = {
    "requestBody": {
        "description": "Raw file bytes (empty files are allowed).",
        "content": BINARY_CONTENT,
    }
}
BINARY_DOWNLOAD_RESPONSES = {
    200: {
        "description": "Original file bytes.",
        "content": BINARY_CONTENT,
        "headers": {
            "X-Content-SHA256": {
                "schema": {"type": "string"},
                "description": "SHA-256 checksum of the file.",
            }
        },
    }
}


async def receive_file(request):
    """Read one bounded binary request body into memory for database storage."""
    settings = request.app.state.settings
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > settings.max_artifact_bytes:
            raise HTTPException(413, "Artifact exceeds the configured size limit")
        body.extend(chunk)
    return bytes(body)


async def check_storage_quota(session, owner, size, settings):
    condition = (
        Artifact.user_id == owner["user_id"]
        if owner["user_id"]
        else Artifact.company_id == owner["company_id"]
    )
    used, count = (
        await session.execute(
            select(
                func.coalesce(func.sum(FileRecord.size_bytes), 0),
                func.count(Artifact.id),
            )
            .join(Artifact, Artifact.file_id == FileRecord.id)
            .where(condition)
        )
    ).one()
    if used + size > settings.max_owner_storage_bytes:
        raise HTTPException(409, "Owner artifact storage quota exceeded")
    if count >= settings.max_owner_artifacts:
        raise HTTPException(409, "Owner artifact count limit exceeded")


async def create_artifact(session, owner, filename, content):
    """Persist a file and its artifact ownership row in the caller's transaction."""
    file = await SqliteFileStorage(session).create(filename, content)
    artifact = Artifact(file_id=file.id, **owner)
    session.add(artifact)
    await session.flush()
    return artifact, file


async def delete_owned_artifacts(session, *, user_id=None, company_id=None):
    """Delete every artifact and blob owned by a departing user or company.

    Execution attachments are detached first so command and task history keeps
    working without the file.  State artifacts required by isolates or CI routes
    block the cleanup with an explicit conflict: silently removing them would
    leave execution history pointing at missing bytes.
    """
    condition = (
        Artifact.user_id == user_id if user_id is not None else Artifact.company_id == company_id
    )
    file_ids = list(await session.scalars(select(Artifact.file_id).where(condition)))
    if not file_ids:
        return
    if await session.scalar(
        select(Isolate.id)
        .join(Artifact, Artifact.id == Isolate.state_artifact_id)
        .where(condition)
        .limit(1)
    ):
        raise HTTPException(409, "Artifacts used by isolates must be released first")
    if await session.scalar(
        select(CIRoute.id)
        .join(Artifact, Artifact.id == CIRoute.state_artifact_id)
        .where(condition)
        .limit(1)
    ):
        raise HTTPException(409, "Artifacts used by CI routes must be released first")
    owned_artifacts = select(Artifact.id).where(condition).scalar_subquery()
    await session.execute(delete(TaskArtifact).where(TaskArtifact.artifact_id.in_(owned_artifacts)))
    await session.execute(
        update(CommandResult)
        .where(CommandResult.stdout_artifact_id.in_(owned_artifacts))
        .values(stdout_artifact_id=None)
    )
    await session.execute(
        update(CommandResult)
        .where(CommandResult.stderr_artifact_id.in_(owned_artifacts))
        .values(stderr_artifact_id=None)
    )
    await session.execute(
        update(AgentTask).where(AgentTask.artifact_id.in_(owned_artifacts)).values(artifact_id=None)
    )
    await session.execute(delete(Artifact).where(condition))
    await SqliteFileStorage(session).delete_many(file_ids)


def artifact_view(artifact, file: FileMetadata):
    """Combine an artifact's domain fields with its current file metadata."""
    return {
        **public(artifact),
        "filename": file.filename,
        "size_bytes": file.size_bytes,
        "sha256": file.sha256,
    }


async def artifact_views(storage: FileStorage, artifacts):
    """Serialize several artifacts without loading their BLOBs."""
    files = await storage.read_metadata_many(artifact.file_id for artifact in artifacts)
    views = []
    for artifact in artifacts:
        file = files.get(artifact.file_id)
        if file is None:
            raise HTTPException(503, "Artifact storage is unavailable")
        views.append(artifact_view(artifact, file))
    return views


def parse_byte_ranges(value, size):
    """Parse inclusive ranges, returning None, MALFORMED_RANGE, False or ranges."""
    if not value:
        return None
    try:
        unit, separator, spec = value.partition("=")
        if unit.strip().lower() != "bytes" or not separator:
            return MALFORMED_RANGE
        parts = spec.split(",")
        if len(parts) > MAX_RANGES:
            return MALFORMED_RANGE
        ranges = []
        for part in parts:
            part = part.strip()
            if part.startswith("-"):
                suffix = int(part[1:])
                if suffix <= 0:
                    return MALFORMED_RANGE
                if size == 0:
                    return False
                ranges.append((max(0, size - suffix), size - 1))
                continue
            start_text, dash, end_text = part.partition("-")
            if not dash:
                return MALFORMED_RANGE
            start = int(start_text)
            end = int(end_text) if end_text else size - 1
            if size == 0:
                return False
            if start < 0 or end < 0 or end < start:
                return MALFORMED_RANGE
            if start >= size:
                continue
            ranges.append((start, min(end, size - 1)))
        if not ranges:
            return False
        # Merge overlapping/adjacent ranges so a handful of requested ranges
        # cannot amplify a single artifact into an arbitrarily large response.
        ranges.sort()
        merged = [ranges[0]]
        for start, end in ranges[1:]:
            last_start, last_end = merged[-1]
            if start <= last_end + 1:
                merged[-1] = (last_start, max(last_end, end))
            else:
                merged.append((start, end))
        return merged
    except ValueError:
        return MALFORMED_RANGE


def artifact_download_response(file: StoredFile, range_header=None, if_range=None):
    """Return artifact bytes with original download, checksum and byte-range headers."""
    filename = (
        file.filename.replace("\\", "_").replace('"', "_").replace("\r", "_").replace("\n", "_")
    )
    disposition = (
        f'attachment; filename="{filename}"'
        if filename.isascii() and filename.isprintable()
        else f"attachment; filename*=utf-8''{quote(filename)}"
    )
    etag = f'"{file.sha256}"'
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": disposition,
        "ETag": etag,
        "Last-Modified": format_datetime(file.created_at, usegmt=True),
        "X-Content-SHA256": file.sha256,
    }
    if if_range is not None:
        value = if_range.strip()
        if value.startswith('W/"'):
            range_matches = False
        elif value.startswith('"'):
            range_matches = value.strip('"') == file.sha256
        else:
            try:
                range_matches = parsedate_to_datetime(value) == file.created_at.replace(
                    microsecond=0
                )
            except (TypeError, ValueError, OverflowError):
                range_matches = False
        if not range_matches:
            range_header = None
    requested = parse_byte_ranges(range_header, len(file.content))
    if requested is MALFORMED_RANGE:
        return Response("Malformed Range header", status_code=400, headers=headers)
    if requested is False:
        headers["Content-Range"] = f"bytes */{len(file.content)}"
        return Response(status_code=416, headers=headers)
    if requested is not None and len(requested) == 1:
        start, end = requested[0]
        headers["Content-Range"] = f"bytes {start}-{end}/{len(file.content)}"
        return Response(
            file.content[start : end + 1],
            status_code=206,
            media_type="application/octet-stream",
            headers=headers,
        )
    if requested is not None:
        boundary = uuid4().hex
        part_headers = [
            (
                f"--{boundary}\r\n"
                "Content-Type: application/octet-stream\r\n"
                f"Content-Range: bytes {start}-{end}/{len(file.content)}\r\n\r\n"
            ).encode()
            for start, end in requested
        ]
        trailer = f"--{boundary}--\r\n".encode()
        headers["Content-Length"] = str(
            sum(
                len(header) + end - start + 1 + 2
                for header, (start, end) in zip(part_headers, requested, strict=True)
            )
            + len(trailer)
        )

        async def chunks():
            for header, (start, end) in zip(part_headers, requested, strict=True):
                yield header
                yield file.content[start : end + 1]
                yield b"\r\n"
            yield trailer

        return StreamingResponse(
            chunks(),
            status_code=206,
            media_type=f"multipart/byteranges; boundary={boundary}",
            headers=headers,
        )
    return Response(
        file.content,
        media_type="application/octet-stream",
        headers=headers,
    )


@router.post(
    "/artifacts", status_code=201, response_model=out.Artifact, openapi_extra=BINARY_UPLOAD_DOCS
)
async def upload_artifact(
    request: Request,
    company_id: UUID | None = None,
    filename: Annotated[StorageText, Query(min_length=1, max_length=200)] = "state.tar",
):
    # Authenticate before accepting bytes; recheck permissions after the upload.
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request, "execute")
        await owner_values(session, principal, company_id)
    content = await receive_file(request)
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        owner = await owner_values(session, principal, company_id)
        safe_filename = Path(filename).name
        if not safe_filename:
            raise HTTPException(422, "Invalid artifact filename")
        await check_storage_quota(session, owner, len(content), request.app.state.settings)
        row, file = await create_artifact(session, owner, safe_filename, content)
        return artifact_view(row, file)


@router.get("/artifacts", response_model=list[out.Artifact])
async def list_artifacts(
    request: Request, limit: int = Query(100, ge=1, le=200), offset: PaginationOffset = 0
):
    async with request.app.state.db.read(snapshot=True) as session:
        principal = await authenticate(session, request)
        rows = (
            await session.scalars(
                select(Artifact)
                .where(owned_filter(Artifact, principal))
                .order_by(Artifact.id)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        return await artifact_views(SqliteFileStorage(session), rows)


@router.get("/artifacts/{artifact_id}", response_model=out.Artifact)
async def get_artifact(artifact_id: UUID, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        row = await owned(session, Artifact, artifact_id, await authenticate(session, request))
        file = await SqliteFileStorage(session).read_metadata(row.file_id)
        if file is None:
            raise HTTPException(503, "Artifact storage is unavailable")
        return artifact_view(row, file)


@router.get(
    "/artifacts/{artifact_id}/content",
    response_class=Response,
    responses=BINARY_DOWNLOAD_RESPONSES,
)
async def download_artifact(artifact_id: UUID, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        row = await owned(session, Artifact, artifact_id, await authenticate(session, request))
        file = await SqliteFileStorage(session).read(row.file_id)
        if file is None:
            raise HTTPException(503, "Artifact storage is unavailable")
        return artifact_download_response(
            file, request.headers.get("range"), request.headers.get("if-range")
        )


@router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact(artifact_id: UUID, request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "execute")
        row = await owned(session, Artifact, artifact_id, principal)
        file_id = row.file_id
        storage = SqliteFileStorage(session)
        key = visible_uuid(row.id).replace("-", "").replace("{", "").replace("}", "").lower()
        stored = (
            await session.scalars(
                text(
                    "SELECT id FROM artifacts WHERE lower(replace(replace("
                    "replace(replace(cast(id as varchar), 'urn:uuid:', ''), '-', ''), "
                    "'{', ''), '}', '')) = :key"
                ),
                {"key": key},
            )
        ).all()
        if len(stored) != 1:
            raise HTTPException(409, "Ambiguous stored artifact")
        await session.execute(text("DELETE FROM artifacts WHERE id = :id"), {"id": stored[0]})
        session.expunge(row)
        await session.flush()
        # FK restrictions prevent removing states/results still used by execution history.
        await storage.delete(file_id)
