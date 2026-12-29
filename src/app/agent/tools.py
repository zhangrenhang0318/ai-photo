"""Agent 自定义工具：联网搜索、收藏管理。

登录用户信息通过 Agent 执行上下文 `config["configurable"]` 注入，
工具内部直接读取 `user_id` / `username`，不把 user_id 暴露成模型参数。
"""

from __future__ import annotations

import html as html_lib
import logging
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from .. import config
from ..database import SessionLocal
from ..services import chat_service, favorite_service
from ..utils import to_iso

logger = logging.getLogger(__name__)

_TAVILY_URL = "https://api.tavily.com/search"
_DDG_URL = "https://html.duckduckgo.com/html/"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _user_context(config: RunnableConfig | None) -> tuple[int | None, str, str | None, int | None]:
    """从 Agent 上下文读取当前登录用户，绝不从模型参数读取。"""
    cfg: dict[str, Any] = {}
    if isinstance(config, dict):
        cfg = config.get("configurable") or {}
    raw_uid = cfg.get("user_id")
    try:
        user_id = int(raw_uid) if raw_uid is not None else None
    except (TypeError, ValueError):
        user_id = None
    username = str(cfg.get("username") or "").strip()
    thread_id = cfg.get("chat_thread_id") or cfg.get("thread_id")
    raw_mid = cfg.get("current_message_id")
    try:
        current_message_id = int(raw_mid) if raw_mid is not None else None
    except (TypeError, ValueError):
        current_message_id = None
    return user_id, username, str(thread_id) if thread_id else None, current_message_id


def _clean_text(raw: str, limit: int) -> str:
    text = re.sub(r"<[^>]+>", " ", raw or "")
    text = html_lib.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _format_results(results: list[dict[str, str]], provider: str) -> str:
    lines = [f"以下是联网搜索（{provider}）返回的资料："]
    for idx, item in enumerate(results, 1):
        title = _clean_text(item.get("title") or "无标题", 120)
        url = (item.get("url") or "").strip()
        snippet = _clean_text(item.get("content") or "", 400)
        lines.append(f"{idx}. {title}")
        if url:
            lines.append(f"   来源：{url}")
        if snippet:
            lines.append(f"   摘要：{snippet}")
    return "\n".join(lines)


async def _tavily_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    payload = {
        "api_key": config.TAVILY_API_KEY,
        "query": query,
        "max_results": max_results,
        "search_depth": "basic",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(_TAVILY_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()
    out: list[dict[str, str]] = []
    for item in data.get("results") or []:
        if isinstance(item, dict):
            out.append(
                {
                    "title": str(item.get("title") or ""),
                    "url": str(item.get("url") or ""),
                    "content": str(item.get("content") or ""),
                }
            )
    return out


def _clean_ddg_url(href: str) -> str:
    href = html_lib.unescape(href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    try:
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        if "uddg" in qs and qs["uddg"]:
            return unquote(qs["uddg"][0])
    except Exception:  # noqa: BLE001
        pass
    return href


async def _duckduckgo_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(
            _DDG_URL,
            params={"q": query},
            headers={"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
        )
        resp.raise_for_status()
        body = resp.text

    link_matches = re.findall(
        r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        body,
        re.S,
    )
    snippet_matches = re.findall(
        r'<a[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>',
        body,
        re.S,
    )
    results: list[dict[str, str]] = []
    for idx, (href, title_html) in enumerate(link_matches[:max_results]):
        snippet = snippet_matches[idx] if idx < len(snippet_matches) else ""
        results.append(
            {
                "title": _clean_text(title_html, 120),
                "url": _clean_ddg_url(href),
                "content": _clean_text(snippet, 400),
            }
        )
    return results


@tool
async def web_search(query: str) -> str:
    """联网搜索解题方法或相关知识点。

    当用户发来一道题目（文字或图片）需要解答时调用；query 传入简洁的题干关键词或知识点，
    例如 "一元二次方程 x²-5x+6=0 解法"。返回网页检索结果，供你组织解析并引用来源。
    """
    query = (query or "").strip()
    if not query:
        return "搜索关键词为空，请提供题目关键词。"

    results: list[dict[str, str]] = []
    provider = ""
    errors: list[str] = []

    if config.TAVILY_API_KEY:
        try:
            results = await _tavily_search(query)
            provider = "Tavily"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"tavily: {exc}")
            logger.warning("[web_search] Tavily 调用失败，尝试 DuckDuckGo：%s", exc)

    if not results:
        try:
            results = await _duckduckgo_search(query)
            provider = "DuckDuckGo"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"duckduckgo: {exc}")

    print(f"[web_search] query={query!r}, hits={len(results)}, provider={provider or 'none'}")
    if errors:
        logger.warning("[web_search] query=%r errors=%s", query, errors)

    if not results:
        return "联网搜索暂时没有返回结果，请结合已有知识解答，并在回答中说明未能检索到资料。"
    return _format_results(results, provider or "web")


@tool
async def add_favorite(
    config: RunnableConfig,
    question: str = "",
    answer: str = "",
    image_url: str | None = None,
) -> str:
    """把一道题加入当前登录用户的收藏。

    当用户说「把刚才这道题加入收藏 / 收藏这道题」时调用。通常不需要传 question/answer：
    工具会自动读取本会话最近一道题的题干、解析与图片。只有用户明确要求收藏另一道题时才手动传入。
    用户身份由系统上下文注入，不要在参数里填写 user_id。
    """
    user_id, username, thread_id, current_message_id = _user_context(config)
    if user_id is None:
        return "未获取到当前登录用户，无法加入收藏，请先登录后再试。"

    try:
        async with SessionLocal() as db:
            latest = await chat_service.get_latest_exchange(
                db, user_id, thread_id, exclude_message_id=current_message_id
            )
            if latest and (latest.get("question") or "").strip():
                q_final = latest["question"].strip()
                a_final = (latest.get("answer") or "").strip() or (answer or "").strip()
                img_final = latest.get("image_url") or image_url
            else:
                q_final = (question or "").strip()
                a_final = (answer or "").strip()
                img_final = image_url

            if not q_final and not a_final:
                return "当前对话里还没有可收藏的题目，请先发送题目并获取解析。"
            if not q_final:
                q_final = "图片题目"
            if not a_final:
                a_final = "（暂无解析内容）"

            fav = await favorite_service.add_favorite(
                db,
                user_id=user_id,
                question=q_final,
                answer=a_final,
                image_url=img_final,
                thread_id=thread_id,
            )
        who = username or f"用户 {user_id}"
        return f"已为 {who} 收藏本题（收藏 ID: {fav.id}）。"
    except Exception as exc:  # noqa: BLE001
        logger.exception("[add_favorite] 写入失败：%s", exc)
        return "加入收藏失败，请稍后重试。"


@tool
async def list_favorites(config: RunnableConfig) -> str:
    """查看当前登录用户的收藏列表。

    当用户说「查看我的收藏列表 / 我收藏了哪些题」时调用。用户身份由系统上下文注入。
    """
    user_id, username, _, _ = _user_context(config)
    if user_id is None:
        return "未获取到当前登录用户，无法查看收藏，请先登录后再试。"

    try:
        async with SessionLocal() as db:
            rows = await favorite_service.list_favorites(db, user_id)
        if not rows:
            return f"{username or '当前用户'} 还没有收藏任何题目。"
        lines = [f"{username or '当前用户'} 的收藏列表（共 {len(rows)} 条）："]
        for idx, fav in enumerate(rows, 1):
            question = re.sub(r"\s+", " ", fav.question or "").strip()
            if len(question) > 120:
                question = question[:120].rstrip() + "…"
            lines.append(f"{idx}. [ID {fav.id}] {question}（收藏于 {to_iso(fav.created_at)}）")
        return "\n".join(lines)
    except Exception as exc:  # noqa: BLE001
        logger.exception("[list_favorites] 查询失败：%s", exc)
        return "查询收藏列表失败，请稍后重试。"


@tool
async def delete_favorite(config: RunnableConfig, favorite_id: int) -> str:
    """删除当前登录用户收藏中的指定题目。

    当用户说「删除第 N 条收藏 / 取消收藏某题」时调用；favorite_id 是收藏列表中的 ID。
    """
    user_id, username, _, _ = _user_context(config)
    if user_id is None:
        return "未获取到当前登录用户，无法删除收藏，请先登录后再试。"

    try:
        async with SessionLocal() as db:
            ok = await favorite_service.delete_favorite(db, user_id, int(favorite_id))
        if not ok:
            return f"未找到 ID 为 {favorite_id} 的收藏（可能不存在或不属于 {username or '当前用户'}）。"
        return f"已删除收藏 ID {favorite_id}。"
    except Exception as exc:  # noqa: BLE001
        logger.exception("[delete_favorite] 删除失败：%s", exc)
        return "删除收藏失败，请稍后重试。"


@tool
async def clear_favorites(config: RunnableConfig) -> str:
    """清空当前登录用户的全部收藏。

    当用户说「清空我的收藏 / 删除全部收藏」时调用。
    """
    user_id, username, _, _ = _user_context(config)
    if user_id is None:
        return "未获取到当前登录用户，无法清空收藏，请先登录后再试。"

    try:
        async with SessionLocal() as db:
            deleted = await favorite_service.clear_favorites(db, user_id)
        return f"已清空 {username or '当前用户'} 的收藏，共删除 {deleted} 条。"
    except Exception as exc:  # noqa: BLE001
        logger.exception("[clear_favorites] 清空失败：%s", exc)
        return "清空收藏失败，请稍后重试。"


def build_tools() -> list:
    return [web_search, add_favorite, list_favorites, delete_favorite, clear_favorites]
