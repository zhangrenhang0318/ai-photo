"""图片上传预签名接口出入参。"""

from __future__ import annotations

from pydantic import BaseModel


class PresignOut(BaseModel):
    uploadUrl: str
    contentType: str
    accessUrl: str
