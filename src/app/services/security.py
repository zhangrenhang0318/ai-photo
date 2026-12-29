"""安全相关：密码哈希（PBKDF2-SHA256）与 JWT（HS256），仅依赖标准库。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from .. import config

_PBKDF2_ALGO = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 260_000


class TokenError(Exception):
    """JWT 缺失、格式错误、签名不对或已过期。"""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    try:
        return base64.urlsafe_b64decode(text + padding)
    except Exception as exc:  # noqa: BLE001
        raise TokenError("token 编码不合法") from exc


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"{_PBKDF2_ALGO}${_PBKDF2_ITERATIONS}${_b64url_encode(salt)}${_b64url_encode(digest)}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algo, iterations_s, salt_s, digest_s = password_hash.split("$")
        if algo != _PBKDF2_ALGO:
            return False
        salt = _b64url_decode(salt_s)
        expected = _b64url_decode(digest_s)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations_s))
        return hmac.compare_digest(actual, expected)
    except Exception:  # noqa: BLE001
        return False


def create_access_token(user_id: int, username: str = "") -> str:
    """生成 HS256 JWT，payload 含 sub（字符串用户 id）与 exp（Unix 时间戳）。"""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "username": username,
        "iat": now,
        "exp": now + config.JWT_EXPIRE_DAYS * 24 * 3600,
    }
    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> dict:
    """校验并解析 JWT；任何问题统一抛 TokenError。"""
    if not token or token.count(".") != 2:
        raise TokenError("token 格式不合法")
    header_b64, payload_b64, signature_b64 = token.split(".")
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except TokenError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise TokenError("token 内容不合法") from exc
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise TokenError("token 算法不支持")
    if not isinstance(payload, dict):
        raise TokenError("token 内容不合法")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected = hmac.new(config.JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    actual = _b64url_decode(signature_b64)
    if not hmac.compare_digest(actual, expected):
        raise TokenError("token 签名不正确")

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp <= time.time():
        raise TokenError("token 已过期")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.isdigit():
        raise TokenError("token 缺少用户信息")
    return payload
