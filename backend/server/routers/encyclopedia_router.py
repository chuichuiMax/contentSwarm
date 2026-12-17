from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from server.utils.auth_middleware import get_db, get_required_user
from yuxi.services.encyclopedia_recognize_service import (
    add_encyclopedia_gallery_images,
    create_encyclopedia_gallery,
    create_encyclopedia_share,
    delete_encyclopedia_file,
    delete_encyclopedia_gallery_image,
    get_encyclopedia_share,
    list_encyclopedia_files,
    render_encyclopedia_missing_page,
    render_encyclopedia_share_page,
    save_recognized_encyclopedia_file,
)
from yuxi.storage.postgres.models_business import User
from yuxi.utils.upload_utils import read_upload_with_limit

encyclopedia = APIRouter(prefix="/encyclopedia", tags=["encyclopedia"])
encyclopedia_public_router = APIRouter(tags=["encyclopedia"])
MAX_FILE_BYTES = 300 * 1024 * 1024
MAX_GALLERY_IMAGE_BYTES = 100 * 1024 * 1024


class EncyclopediaGalleryBody(BaseModel):
    name: str = ""
    description: str = ""


class EncyclopediaShareBody(BaseModel):
    title: str = ""
    parts: list = Field(default_factory=list)
    sheets: list = Field(default_factory=list)


@encyclopedia.get("/files")
async def list_files(
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    return await list_encyclopedia_files(db)


@encyclopedia.post("/galleries")
async def create_gallery(
    body: EncyclopediaGalleryBody,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await create_encyclopedia_gallery(db, current_user, body.name, body.description)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@encyclopedia.post("/files/{item_id}/images")
async def upload_gallery_images(
    item_id: str,
    files: list[UploadFile] = File(...),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    try:
        payloads = []
        for upload in files:
            data = await read_upload_with_limit(
                upload,
                max_size_bytes=MAX_GALLERY_IMAGE_BYTES,
                too_large_message="单张图片不能超过 100MB",
            )
            payloads.append((upload.filename or "image", data))
        return await add_encyclopedia_gallery_images(db, item_id, payloads)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@encyclopedia.post("/files")
async def create_file(
    file: UploadFile = File(...),
    name: str = Form(...),
    file_type: str = Form("word"),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await read_upload_with_limit(
            file,
            max_size_bytes=MAX_FILE_BYTES,
            too_large_message="文件不能超过 300MB",
        )
        return await save_recognized_encyclopedia_file(
            db,
            current_user,
            name=name,
            file_type=file_type,
            filename=file.filename or name,
            data=data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@encyclopedia.post("/shares")
async def create_share(
    body: EncyclopediaShareBody,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await create_encyclopedia_share(db, current_user, body.title, body.parts, body.sheets)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@encyclopedia_public_router.get("/share/encyclopedia/{share_id}", response_class=HTMLResponse)
async def encyclopedia_share_page(share_id: str, db: AsyncSession = Depends(get_db)):
    try:
        share = await get_encyclopedia_share(db, share_id)
    except ValueError as exc:
        return HTMLResponse(render_encyclopedia_missing_page(str(exc)), status_code=404)
    return HTMLResponse(render_encyclopedia_share_page(share), headers={"Cache-Control": "no-store"})


@encyclopedia.get("/shares/{share_id}")
async def read_share(
    share_id: str,
    db: AsyncSession = Depends(get_db),
):
    try:
        return await get_encyclopedia_share(db, share_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@encyclopedia.delete("/files/{item_id}/images")
async def remove_gallery_image(
    item_id: str,
    url: str = Query(..., min_length=1),
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    try:
        return await delete_encyclopedia_gallery_image(db, item_id, url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@encyclopedia.delete("/files/{item_id}")
async def remove_file(
    item_id: str,
    current_user: User = Depends(get_required_user),
    db: AsyncSession = Depends(get_db),
):
    del current_user
    try:
        return await delete_encyclopedia_file(db, item_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
