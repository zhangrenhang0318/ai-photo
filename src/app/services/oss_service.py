"""图片上传：预签名直传。默认落地本地 uploads 目录；配置阿里云 OSS 后返回 OSS 预签名地址。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import time
import uuid
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlparse

import httpx

from .. import config

logger = logging.getLogger(__name__)

IMAGE_CONTENT_TYPES: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
_EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}
_KEY_RE = re.compile(r"^[A-Za-z0-9_\-./]+$")


class UploadError(Exception):
    """上传参数/签名/大小校验失败。"""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def oss_enabled() -> bool:
    return bool(
        config.OSS_ACCESS_KEY_ID
        and config.OSS_ACCESS_KEY_SECRET
        and config.OSS_BUCKET
        and config.OSS_ENDPOINT
    )


def sanitize_key(filename: str) -> str:
    """规范化对象键：限制在 photo-solver/ 目录下，防止路径穿越与非法字符。"""
    key = (filename or "").strip().replace("\\", "/")
    if not key or len(key) > 200 or "\x00" in key:
        raise UploadError(400, "文件名不合法")
    key = key.lstrip("/")
    if not key.startswith("photo-solver/"):
        key = f"photo-solver/{key}"
    if ".." in key.split("/") or not _KEY_RE.match(key):
        raise UploadError(400, "文件名不合法")
    ext = Path(key).suffix.lower()
    if ext not in IMAGE_CONTENT_TYPES:
        raise UploadError(400, "仅支持 JPG/PNG/WebP/GIF/BMP 图片")
    return key


def content_type_for_key(key: str) -> str:
    ext = Path(key).suffix.lower()
    if ext not in IMAGE_CONTENT_TYPES:
        raise UploadError(400, "仅支持 JPG/PNG/WebP/GIF/BMP 图片")
    return IMAGE_CONTENT_TYPES[ext]


def _local_signature(key: str, expires: int) -> str:
    message = f"local-upload:{key}:{expires}".encode()
    return hmac.new(config.JWT_SECRET.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _local_access_url(key: str, base_url: str) -> str:
    return f"{base_url}{config.UPLOAD_URL_PREFIX}/{quote(key, safe='/')}"


def _oss_presign(key: str, content_type: str) -> dict:
    endpoint = re.sub(r"^https?://", "", config.OSS_ENDPOINT).strip("/")
    host = f"{config.OSS_BUCKET}.{endpoint}"
    expires = int(time.time()) + config.PRESIGN_EXPIRE_SECONDS
    string_to_sign = f"PUT\n\n{content_type}\n{expires}\n/{config.OSS_BUCKET}/{key}"
    digest = hmac.new(
        config.OSS_ACCESS_KEY_SECRET.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    signature = base64.b64encode(digest).decode("ascii")
    query = urlencode(
        {
            "OSSAccessKeyId": config.OSS_ACCESS_KEY_ID,
            "Expires": expires,
            "Signature": signature,
        },
        quote_via=quote,
    )
    upload_url = f"https://{host}/{quote(key, safe='/')}?{query}"
    public_base = config.OSS_PUBLIC_BASE_URL or f"https://{host}"
    access_url = f"{public_base}/{quote(key, safe='/')}"
    return {"uploadUrl": upload_url, "contentType": content_type, "accessUrl": access_url}


def presign(filename: str, request_base_url: str) -> dict:
    key = sanitize_key(filename)
    content_type = content_type_for_key(key)
    if oss_enabled():
        return _oss_presign(key, content_type)

    base = (config.PUBLIC_BASE_URL or request_base_url).rstrip("/")
    expires = int(time.time()) + config.PRESIGN_EXPIRE_SECONDS
    sig = _local_signature(key, expires)
    query = urlencode(
        {"key": key, "expires": expires, "signature": sig},
        quote_via=quote,
        safe="/",
    )
    return {
        "uploadUrl": f"{base}/api/v1/oss/upload?{query}",
        "contentType": content_type,
        "accessUrl": _local_access_url(key, base),
    }


def verify_local_upload(key: str, expires: int, signature: str) -> str:
    """校验本地预签名；返回规范化 key。"""
    if expires < int(time.time()):
        raise UploadError(403, "上传地址已过期，请重新获取")
    key = sanitize_key(key)
    expected = _local_signature(key, expires)
    if not hmac.compare_digest(expected, (signature or "").strip()):
        raise UploadError(403, "上传签名无效")
    return key


def _upload_root() -> Path:
    return config.UPLOAD_DIR.resolve()


def save_upload_bytes(key: str, data: bytes) -> Path:
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise UploadError(413, "图片大小超过 10MB 限制")
    root = _upload_root()
    target = (root / key).resolve()
    if root not in target.parents:
        raise UploadError(400, "文件名不合法")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_bytes(data)
    tmp.replace(target)
    return target


def resolve_local_path(image_url: str) -> Path | None:
    """把 /uploads/...（或带域名的同路径地址）映射回本地文件。"""
    try:
        path = urlparse(image_url).path
    except Exception:  # noqa: BLE001
        return None
    prefix = f"{config.UPLOAD_URL_PREFIX}/"
    if not path.startswith(prefix):
        return None
    rel = unquote(path[len(prefix) :])
    root = _upload_root()
    try:
        candidate = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def _guess_mime(path: Path) -> str:
    return IMAGE_CONTENT_TYPES.get(path.suffix.lower(), "image/png")


async def to_model_image_url(image_url: str) -> str:
    """把题目图片转成多模态模型可读取的 URL：本地图片转 data URL，远程图片尝试下载转 data URL。"""
    if not image_url:
        return image_url
    if image_url.startswith("data:image/"):
        return image_url

    local = resolve_local_path(image_url)
    if local is not None:
        try:
            data = local.read_bytes()
            if len(data) <= config.MAX_UPLOAD_BYTES:
                encoded = base64.b64encode(data).decode("ascii")
                return f"data:{_guess_mime(local)};base64,{encoded}"
        except OSError as exc:
            logger.warning("[image] 读取本地图片失败：%s", exc)

    if image_url.startswith(("http://", "https://")):
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(image_url)
                resp.raise_for_status()
                data = resp.content
                if len(data) <= config.MAX_UPLOAD_BYTES:
                    mime = (resp.headers.get("content-type") or "image/png").split(";")[0].strip()
                    if not mime.startswith("image/"):
                        mime = "image/png"
                    encoded = base64.b64encode(data).decode("ascii")
                    return f"data:{mime};base64,{encoded}"
        except Exception as exc:  # noqa: BLE001
            logger.warning("[image] 下载远程图片失败，回退原始 URL：%s", exc)
    return image_url


def ingest_data_url(image_url: str | None) -> str | None:
    """兼容直接传 data:image/... 的调用方：落盘为本地图片并返回 /uploads/... 地址。"""
    if not image_url or not image_url.startswith("data:image/"):
        return image_url
    try:
        header, b64 = image_url.split(",", 1)
        mime = header[5:].split(";")[0].strip().lower()
        ext = _EXT_BY_MIME.get(mime, ".png")
        data = base64.b64decode(b64, validate=False)
    except Exception:  # noqa: BLE001
        raise UploadError(400, "图片数据不合法") from None
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise UploadError(413, "图片大小超过 10MB 限制")
    key = f"photo-solver/inline-{uuid.uuid4().hex}{ext}"
    save_upload_bytes(key, data)
    return f"{config.UPLOAD_URL_PREFIX}/{key}"
