"""
aytube.search - YouTube search query parser (Innertube JSON + HTML fallback).
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from typing import Any

from .innertube import (
    _MWEB_USER_AGENT,
    _WEB_CLIENT_VERSION,
    _WEB_USER_AGENT,
    CLIENT_PROFILES,
    _build_api_headers,
    _build_public_headers,
    _parse_lockup_view_model,
    _parse_video_context_renderer,
)
from .utils import _cookie_cache_key, http_request, load_cookie_data

_SEARCH_URL = "https://www.youtube.com/youtubei/v1/search?prettyPrint=false"
_SEARCH_CACHE_TTL = 120.0
_SEARCH_CACHE: dict[tuple[str, int, str, str], tuple[list[dict[str, Any]], float]] = {}


def _parse_video_renderers(data: Any, max_results: int) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(obj: Any):
        if len(results) >= max_results:
            return
        if isinstance(obj, dict):
            if obj.get("lockupViewModel"):
                parsed = _parse_lockup_view_model(obj["lockupViewModel"], seen)
                if parsed:
                    results.append(parsed)
                return
            for key in ("videoWithContextRenderer", "videoRenderer"):
                renderer = obj.get(key)
                if renderer:
                    parsed = _parse_video_context_renderer(renderer, seen)
                    if parsed:
                        results.append(parsed)
                    return
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    return results[:max_results]


def search(
    query: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_results: int = 20,
) -> list[dict[str, Any]]:
    """Search YouTube videos by keyword or phrase."""
    cache_key = (query, max_results, _cookie_cache_key(cookies_file), proxy or "")
    now = time.time()
    cached = _SEARCH_CACHE.get(cache_key)
    if cached and now - cached[1] < _SEARCH_CACHE_TTL:
        return cached[0]

    attempts: list[tuple[dict[str, str], dict[str, Any], str | None]] = []
    if not cookies_file:
        attempts.append((
            _build_public_headers(
                user_agent=_MWEB_USER_AGENT,
                client_name_id="2",
                client_version=_WEB_CLIENT_VERSION,
                origin="https://m.youtube.com",
            ),
            {
                "query": query,
                "params": "EgIQAQ%3D%3D",
                "context": {"client": CLIENT_PROFILES["MWEB"]},
            },
            None,
        ))
    attempts.append((
        _build_api_headers(
            cookies_file,
            user_agent=_WEB_USER_AGENT,
            client_name_id="1",
            client_version=_WEB_CLIENT_VERSION,
        ),
        {
            "query": query,
            "params": "EgIQAQ%3D%3D",
            "context": {"client": CLIENT_PROFILES["WEB"]},
        },
        cookies_file,
    ))

    results: list[dict[str, Any]] = []
    for headers, body, cfile in attempts:
        try:
            _, _, raw = http_request(
                _SEARCH_URL,
                method="POST",
                headers=headers,
                body=json.dumps(body).encode("utf-8"),
                cookies_file=cfile,
                proxy=proxy,
                timeout=timeout,
            )
            data = json.loads(raw.decode("utf-8"))
            results = _parse_video_renderers(data, max_results) if data else []
            if results:
                break
        except Exception:
            continue

    # 2. HTML fallback if Innertube returned empty
    if not results:
        search_url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
        html_headers = {
            "User-Agent": _WEB_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Referer": "https://www.youtube.com/",
        }
        cookie_hdr, _, _ = load_cookie_data(cookies_file)
        if cookie_hdr:
            html_headers["Cookie"] = cookie_hdr
        try:
            _, _, raw_html = http_request(
                search_url,
                headers=html_headers,
                cookies_file=cookies_file,
                proxy=proxy,
                timeout=timeout,
            )
            page_html = raw_html.decode("utf-8", errors="replace")
            m = re.search(r"ytInitialData\s*=\s*({.+?});\s*</script>", page_html, re.DOTALL)
            if not m:
                m = re.search(r"ytInitialData\s*=\s*({.+?});", page_html, re.DOTALL)
            if m:
                data = json.loads(m.group(1))
                results = _parse_video_renderers(data, max_results)
        except Exception:
            results = []

    if results:
        _SEARCH_CACHE[cache_key] = (results, now)
    return results
