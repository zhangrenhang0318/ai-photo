"""图片上传：预签名 + 本地 PUT 接收（无 OSS 配置时的直传方案）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from .. import config
from ..dependencies import CurrentUser
from ..services import oss_service
from ..services.oss_service import UploadError

router = APIRouter(prefix="/api/v1/oss", tags=["图片上传"])


@router.get("/presign")
async def presign(
    request: Request,
    _user: CurrentUser,
    filename: str = Query(..., min_length=1, max_length=300),
) -> dict[str, Any]:
    try:
        return oss_service.presign(filename, str(request.base_url))
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None


@router.put("/upload")
async def local_upload(
    request: Request,
    key: str = Query(...),
    expires: int = Query(...),
    signature: str = Query(...),
) -> dict[str, Any]:
    """接收浏览器预签名直传的文件字节（不经过 JWT，靠签名与有效期鉴权）。"""
    try:
        key = oss_service.verify_local_upload(key, expires, signature)
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None

    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if not content_type.startswith("image/"):
        raise HTTPException(400, "Content-Type 必须为图片类型")

    content_length = request.headers.get("content-length")
    if (
        content_length
        and content_length.isdigit()
        and int(content_length) > config.MAX_UPLOAD_BYTES
    ):
        raise HTTPException(413, "图片大小超过 10MB 限制")

    data = await request.body()
    if not data:
        raise HTTPException(400, "上传内容为空")
    try:
        oss_service.save_upload_bytes(key, data)
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None

    base = str(request.base_url).rstrip("/")
    return {"ok": True, "accessUrl": f"{base}{config.UPLOAD_URL_PREFIX}/{key}"}
