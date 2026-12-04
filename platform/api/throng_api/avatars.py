"""Private, size-limited profile images normalized before storage."""

import io
import warnings
from typing import Literal
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select

from throng_api.file_storage import SqliteFileStorage
from throng_api.models import Company, User
from throng_api.outputs import CompanyAppearance
from throng_api.schemas import UserOut
from throng_api.security import access_token_scheme, authenticate, company_access, personal

router = APIRouter(
    prefix="/v1/users/me/avatar", tags=["accounts"], dependencies=[Depends(access_token_scheme)]
)
MAX_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 16_000_000
CompanyImage = Literal["avatar", "background"]
company_router = APIRouter(
    prefix="/v1", tags=["organizations"], dependencies=[Depends(access_token_scheme)]
)


def normalize_image(data, kind: CompanyImage = "avatar"):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as source:
                if (
                    source.format not in {"PNG", "JPEG", "WEBP"}
                    or getattr(source, "n_frames", 1) != 1
                ):
                    raise ValueError("Unsupported image")
                if source.width * source.height > MAX_PIXELS:
                    raise ValueError("Image dimensions are too large")
                source.load()
                picture = ImageOps.exif_transpose(source).convert("RGBA")
                if kind == "avatar":
                    picture = ImageOps.fit(picture, (512, 512))
                else:
                    picture.thumbnail((1600, 900), Image.Resampling.LANCZOS)
                output = io.BytesIO()
                # Encoding a new image also removes EXIF and other uploaded metadata.
                picture.save(output, format="WEBP", quality=85, exif=b"")
                return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise HTTPException(
            422, "Use a static PNG, JPEG or WebP image up to 16 megapixels"
        ) from error


async def read_image(request: Request, label="Image"):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, f"{label} must not exceed 2 MiB")
        body.extend(chunk)
    return bytes(body)


def image_response(data, label="Image"):
    if data is None:
        raise HTTPException(404, f"{label} not found")
    return Response(
        data,
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


async def save_image_file(session, current_file_id, filename, data):
    """Create or replace one image file while keeping its referenced id stable."""
    storage = SqliteFileStorage(session)
    if current_file_id and await storage.read_metadata(current_file_id):
        return await storage.update(current_file_id, filename=filename, content=data)
    return await storage.create(filename, data)


async def delete_image_file(session, file_id):
    """Delete an unreferenced image file inside the caller's transaction."""
    if file_id:
        await SqliteFileStorage(session).delete(file_id)


@router.put("", response_model=UserOut)
async def upload_avatar(request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request, "manage")
        personal(principal)
    data = await anyio.to_thread.run_sync(normalize_image, await read_image(request, "Avatar"))
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user = await session.get(User, personal(principal))
        file = await save_image_file(session, user.avatar_file_id, "avatar.webp", data)
        user.avatar_file_id = file.id
        user.avatar_version = file.sha256
        return user


@router.get("", response_class=Response, responses={200: {"content": {"image/webp": {}}}})
async def get_avatar(request: Request):
    async with request.app.state.db.read() as session:
        principal = await authenticate(session, request)
        file_id = await session.scalar(
            select(User.avatar_file_id).where(User.id == personal(principal))
        )
        file = await SqliteFileStorage(session).read(file_id) if file_id else None
        return image_response(file.content if file else None, "Avatar")


@router.delete("", status_code=204)
async def delete_avatar(request: Request):
    async with request.app.state.db.write() as session:
        principal = await authenticate(session, request, "manage")
        user = await session.get(User, personal(principal))
        file_id = user.avatar_file_id
        user.avatar_file_id = None
        user.avatar_version = None
        await session.flush()
        await delete_image_file(session, file_id)


async def authorize_company_image(session, request, company_id, write=False):
    principal = await authenticate(session, request, "manage" if write else "read")
    return await company_access(
        session, principal, company_id, permission="company.manage" if write else None
    )


@company_router.get(
    "/companies/{company_id}/images/{kind}",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
async def company_image(company_id: UUID, kind: CompanyImage, request: Request):
    async with request.app.state.db.read(snapshot=True) as session:
        member = await authorize_company_image(session, request, company_id)
        file_id = await session.scalar(
            select(getattr(Company, f"{kind}_file_id")).where(Company.id == member.company_id)
        )
        file = await SqliteFileStorage(session).read(file_id) if file_id else None
        return image_response(file.content if file else None)


async def save_company_image(company_id, kind, request, data):
    async with request.app.state.db.write() as session:
        member = await authorize_company_image(session, request, company_id, write=True)
        company = await session.get(Company, member.company_id)
        file_attr = f"{kind}_file_id"
        version_attr = f"{kind}_version"
        current_file_id = getattr(company, file_attr)
        if data is None:
            setattr(company, file_attr, None)
            setattr(company, version_attr, None)
            await session.flush()
            await delete_image_file(session, current_file_id)
        else:
            file = await save_image_file(session, current_file_id, f"{kind}.webp", data)
            setattr(company, file_attr, file.id)
            setattr(company, version_attr, file.sha256)
        return CompanyAppearance(
            avatar_version=company.avatar_version, background_version=company.background_version
        )


@company_router.put("/companies/{company_id}/images/{kind}", response_model=CompanyAppearance)
async def upload_company_image(company_id: UUID, kind: CompanyImage, request: Request):
    async with request.app.state.db.read() as session:
        await authorize_company_image(session, request, company_id, write=True)
    data = await anyio.to_thread.run_sync(normalize_image, await read_image(request), kind)
    return await save_company_image(company_id, kind, request, data)


@company_router.delete("/companies/{company_id}/images/{kind}", response_model=CompanyAppearance)
async def delete_company_image(company_id: UUID, kind: CompanyImage, request: Request):
    return await save_company_image(company_id, kind, request, None)
