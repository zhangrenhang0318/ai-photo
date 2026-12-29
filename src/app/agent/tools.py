"""Agent 自定义工具：联网搜索。"""

from __future__ import annotations

import html as html_lib
import logging
import re
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from langchain_core.tools import tool

from .. import config

logger = logging.getLogger(__name__)

_TAVILY_URL = "https://api.tavily.com/search"
_DDG_URL = "https://html.duckduckgo.com/html/"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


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


def build_tools() -> list:
    return [web_search]
