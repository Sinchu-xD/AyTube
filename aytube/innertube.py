"""
aytube.innertube - YouTube internal API client (v1/player, browse, next).

Direct access to YouTube's client endpoints with SAPISIDHASH cookie auth
and TVHTML5 / ANDROID_VR / WEB client profiles.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .utils import _cookie_cache_key, build_sapisidhash, http_request, load_cookie_data

_INNERTUBE_URL = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
_BROWSE_URL = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false"
_NEXT_URL = "https://www.youtube.com/youtubei/v1/next?prettyPrint=false"
_YT_ORIGIN = "https://www.youtube.com"

_TV_USER_AGENT = (
    "Mozilla/5.0 (SMART-TV; Linux; Tizen 2.4.0) AppleWebKit/538.1 "
    "(KHTML, like Gecko) Version/2.4.0 TV Safari/538.1"
)
_WEB_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
)
_MWEB_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/138.0.0.0 Mobile Safari/537.36"
)
_TV_CLIENT_VERSION = "5.20260707"
_WEB_CLIENT_VERSION = "2.20260708.00.00"

_TV_CACHE_TTL = 6 * 3600.0
_DATA_CACHE_TTL = 120.0
_CACHE_DIR = Path(os.path.expanduser("~/.cache/aytube"))
_TV_PLAYER_MEM: dict[str, Any] | None = None
_PLAYLIST_CACHE: dict[tuple[str, int, str, str], tuple[list[dict], float]] = {}
_NEXT_CACHE: dict[tuple[str, str, str], tuple[dict[str, Any], float]] = {}

# Client profiles for Innertube
CLIENT_PROFILES = {
    "TV": {
        "clientName": "TVHTML5",
        "clientVersion": _TV_CLIENT_VERSION,
        "deviceMake": "Samsung",
        "deviceModel": "UKS9800",
        "userAgent": _TV_USER_AGENT,
        "osName": "Tizen",
        "osVersion": "2.4.0",
        "hl": "en",
        "timeZone": "UTC",
        "utcOffsetMinutes": 0,
    },
    "ANDROID_VR": {
        "clientName": "ANDROID_VR",
        "clientVersion": "1.56.21",
        "deviceModel": "Quest 3",
        "hl": "en",
        "gl": "US",
    },
    "WEB": {
        "clientName": "WEB",
        "clientVersion": _WEB_CLIENT_VERSION,
        "hl": "en",
        "gl": "US",
    },
    "MWEB": {
        "clientName": "MWEB",
        "clientVersion": _WEB_CLIENT_VERSION,
        "hl": "en",
        "gl": "US",
    },
    "IOS": {
        "clientName": "IOS",
        "clientVersion": "20.10.4",
        "deviceModel": "iPhone16,2",
        "hl": "en",
        "gl": "US",
    },
}


def _build_public_headers(
    *,
    user_agent: str = _MWEB_USER_AGENT,
    client_name_id: str = "2",
    client_version: str = _WEB_CLIENT_VERSION,
    origin: str = "https://m.youtube.com",
) -> dict[str, str]:
    return {
        "User-Agent": user_agent,
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Content-Type": "application/json",
        "Origin": origin,
        "X-Youtube-Client-Name": client_name_id,
        "X-Youtube-Client-Version": client_version,
    }


def _build_api_headers(
    cookies_file: str | None = None,
    *,
    user_agent: str = _WEB_USER_AGENT,
    client_name_id: str | None = None,
    client_version: str | None = None,
) -> dict[str, str]:
    headers = {
        "User-Agent": user_agent,
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Content-Type": "application/json",
        "Origin": _YT_ORIGIN,
        "X-Origin": _YT_ORIGIN,
        "Referer": f"{_YT_ORIGIN}/",
    }
    if client_name_id:
        headers["X-Youtube-Client-Name"] = client_name_id
    if client_version:
        headers["X-Youtube-Client-Version"] = client_version

    cookie_hdr, sapisid, visitor_id = load_cookie_data(cookies_file)
    if cookie_hdr:
        headers["Cookie"] = cookie_hdr
        headers["X-Goog-Authuser"] = "0"
    if sapisid:
        auth = build_sapisidhash(sapisid, _YT_ORIGIN)
        if auth:
            headers["Authorization"] = auth
    if visitor_id:
        headers["X-Goog-Visitor-Id"] = visitor_id

    return headers


def get_tv_player_context(
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 20,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """
    Fetch and cache TVHTML5 player JS URL, signatureTimestamp (sts), and JS code.
    """
    global _TV_PLAYER_MEM
    now = time.time()
    cache_file = _CACHE_DIR / "tv_player.json"

    if not force_refresh and _TV_PLAYER_MEM is not None:
        if now - float(_TV_PLAYER_MEM.get("saved_at", 0.0)) < _TV_CACHE_TTL:
            return _TV_PLAYER_MEM

    if not force_refresh and cache_file.is_file():
        try:
            disk = json.loads(cache_file.read_text(encoding="utf-8"))
            if (
                now - float(disk.get("saved_at", 0.0)) < _TV_CACHE_TTL
                and disk.get("sts")
                and disk.get("js_code")
            ):
                _TV_PLAYER_MEM = disk
                return disk
        except Exception:
            pass

    cookie_hdr, _, _ = load_cookie_data(cookies_file)
    tv_hdrs = {"User-Agent": _TV_USER_AGENT}
    if cookie_hdr:
        tv_hdrs["Cookie"] = cookie_hdr

    try:
        _, _, tv_raw = http_request(
            f"{_YT_ORIGIN}/tv", headers=tv_hdrs, cookies_file=cookies_file, proxy=proxy, timeout=timeout
        )
        tv_html = tv_raw.decode("utf-8", errors="replace")

        m_js = re.search(r'"jsUrl"\s*:\s*"([^"]+)"', tv_html)
        if not m_js:
            return None
        js_path = m_js.group(1)

        _, _, js_raw = http_request(
            f"{_YT_ORIGIN}{js_path}",
            headers={"User-Agent": _TV_USER_AGENT},
            cookies_file=cookies_file,
            proxy=proxy,
            timeout=timeout,
        )
        js_code = js_raw.decode("utf-8", errors="replace")

        m_sts = re.search(r"signatureTimestamp:(\d+)", js_code)
        if not m_sts:
            return None
        sts = int(m_sts.group(1))
    except Exception:
        return None

    record = {
        "js_path": js_path,
        "sts": sts,
        "js_code": js_code,
        "saved_at": now,
    }
    _TV_PLAYER_MEM = record
    try:
        os.makedirs(_CACHE_DIR, exist_ok=True)
        tmp = f"{cache_file}.tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(record, fp)
        os.replace(tmp, cache_file)
    except Exception:
        pass

    return record


def _has_formats(resp: dict[str, Any]) -> bool:
    sd = resp.get("streamingData", {})
    fmts = sd.get("formats", []) + sd.get("adaptiveFormats", [])
    return any(f.get("url") or f.get("signatureCipher") or f.get("cipher") for f in fmts)


def _iter_player_responses(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    client: dict | None = None,
    po_token: str | None = None,
) -> Iterator[tuple[dict, str | None]]:
    """Yield the responses from the configured player profiles in priority order."""
    cookie_hdr, _, _ = load_cookie_data(cookies_file)

    if client:
        profiles = [client]
    elif cookie_hdr:
        profiles = [
            CLIENT_PROFILES["TV"],
            CLIENT_PROFILES["ANDROID_VR"],
            CLIENT_PROFILES["WEB"],
        ]
    else:
        # Without cookies, try ANDROID_VR (pre-signed) then TVHTML5, then WEB
        profiles = [
            CLIENT_PROFILES["ANDROID_VR"],
            CLIENT_PROFILES["TV"],
            CLIENT_PROFILES["WEB"],
        ]

    for profile in profiles:
        cname = profile.get("clientName", "")
        is_tv = cname == "TVHTML5"
        player_js: str | None = None

        body: dict[str, Any] = {
            "videoId": video_id,
            "context": {"client": profile},
            "contentCheckOk": True,
            "racyCheckOk": True,
        }

        if is_tv:
            tv_ctx = get_tv_player_context(cookies_file=cookies_file, proxy=proxy, timeout=timeout)
            if not tv_ctx:
                continue
            player_js = tv_ctx["js_code"]
            body["playbackContext"] = {
                "contentPlaybackContext": {
                    "html5Preference": "HTML5_PREF_WANTS",
                    "signatureTimestamp": int(tv_ctx["sts"]),
                }
            }
            headers = _build_api_headers(
                cookies_file,
                user_agent=_TV_USER_AGENT,
                client_name_id="7",
                client_version=_TV_CLIENT_VERSION,
            )
        elif cname == "WEB":
            headers = _build_api_headers(
                cookies_file,
                user_agent=_WEB_USER_AGENT,
                client_name_id="1",
                client_version=_WEB_CLIENT_VERSION,
            )
        else:
            headers = _build_api_headers(cookies_file)

        if po_token:
            body["params"] = "2AMEFdEtp8LaSRkgM6vJk66AKvGjJQDz0qFhYnVwWS1KQlJhU0pM"
            body["cpn"] = "default"
            headers["X-PoToken"] = po_token

        data = json.dumps(body).encode("utf-8")

        try:
            _, _, raw = http_request(
                _INNERTUBE_URL,
                method="POST",
                headers=headers,
                body=data,
                cookies_file=cookies_file,
                proxy=proxy,
                timeout=timeout,
            )
            response_data = json.loads(raw.decode("utf-8"))
            if (
                is_tv and not _has_formats(response_data)
                and response_data.get("playabilityStatus", {}).get("reason", "").startswith("The page needs")
            ):
                tv_ctx = get_tv_player_context(
                    cookies_file=cookies_file, proxy=proxy, timeout=timeout, force_refresh=True
                )
                if tv_ctx:
                    player_js = tv_ctx["js_code"]
                    body["playbackContext"]["contentPlaybackContext"]["signatureTimestamp"] = int(tv_ctx["sts"])
                    _, _, raw2 = http_request(
                        _INNERTUBE_URL,
                        method="POST",
                        headers=headers,
                        body=json.dumps(body).encode("utf-8"),
                        cookies_file=cookies_file,
                        proxy=proxy,
                        timeout=timeout,
                    )
                    response_data = json.loads(raw2.decode("utf-8"))
        except Exception:
            continue
        yield response_data, player_js


def fetch_player_response_with_js(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    client: dict | None = None,
    po_token: str | None = None,
) -> tuple[dict, str | None]:
    """Fetch the first player response with formats and its accompanying player JS."""
    last_response: dict = {}
    for response, player_js in _iter_player_responses(video_id, cookies_file, proxy, timeout, client, po_token):
        if _has_formats(response):
            return response, player_js
        last_response = response
    return last_response, None


def fetch_player_response(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    client: dict | None = None,
    po_token: str | None = None,
) -> dict:
    """
    Fetch player response JSON with streamingData formats.
    """
    resp, _ = fetch_player_response_with_js(
        video_id,
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
        client=client,
        po_token=po_token,
    )
    return resp


def _parse_lockup_view_model(lockup: dict[str, Any], seen: set[str]) -> dict[str, Any] | None:
    """Parse modern YouTube lockupViewModel payload into a normalized video dict."""
    cmd = (
        lockup.get("rendererContext", {})
        .get("commandContext", {})
        .get("onTap", {})
        .get("innertubeCommand", {})
    )
    vid = cmd.get("watchEndpoint", {}).get("videoId") or lockup.get("contentId")
    if not vid:
        overlays = lockup.get("contentImage", {}).get("thumbnailViewModel", {}).get("overlays", [])
        for ov in overlays:
            badges = ov.get("thumbnailBottomOverlayViewModel", {}).get("badges", [])
            for b in badges:
                vid = b.get("thumbnailBadgeViewModel", {}).get("animationActivationTargetId")
                if vid:
                    break
            if vid:
                break
    if not vid or not isinstance(vid, str) or len(vid) != 11 or vid in seen:
        return None
    seen.add(vid)

    meta = lockup.get("metadata", {}).get("lockupMetadataViewModel", {})
    title = meta.get("title", {}).get("content", "")
    rows = meta.get("metadata", {}).get("contentMetadataViewModel", {}).get("metadataRows", [])
    channel = ""
    views = ""
    if len(rows) > 0:
        parts0 = rows[0].get("metadataParts", [])
        if parts0:
            channel = parts0[0].get("text", {}).get("content", "")
    if len(rows) > 1:
        parts1 = rows[1].get("metadataParts", [])
        if parts1:
            views = parts1[0].get("text", {}).get("content", "")

    sources = (
        lockup.get("contentImage", {})
        .get("thumbnailViewModel", {})
        .get("image", {})
        .get("sources", [])
    )
    thumb = sources[-1].get("url", "") if sources else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

    duration = ""
    overlays = lockup.get("contentImage", {}).get("thumbnailViewModel", {}).get("overlays", [])
    for ov in overlays:
        badges = ov.get("thumbnailBottomOverlayViewModel", {}).get("badges", [])
        for b in badges:
            t = b.get("thumbnailBadgeViewModel", {}).get("text")
            if t and ":" in t:
                duration = t
                break

    return {
        "video_id": vid,
        "title": title or f"Video {vid}",
        "url": f"https://www.youtube.com/watch?v={vid}",
        "channel": channel,
        "thumbnail": thumb,
        "duration": duration,
        "view_count": views,
    }


def _run_text(obj: Any) -> str:
    """Extract text from either {'simpleText': ...} or {'runs': [{'text': ...}]}."""
    if not isinstance(obj, dict):
        return ""
    simple = obj.get("simpleText")
    if isinstance(simple, str) and simple:
        return simple
    runs = obj.get("runs")
    if isinstance(runs, list) and runs:
        return "".join(r.get("text", "") for r in runs if isinstance(r, dict))
    return ""


def _parse_video_context_renderer(vc: dict[str, Any], seen: set[str]) -> dict | None:
    """Parse an MWEB videoWithContextRenderer or desktop videoRenderer dict."""
    vid = vc.get("videoId")
    if not isinstance(vid, str) or len(vid) != 11 or vid in seen:
        return None
    seen.add(vid)
    title = _run_text(vc.get("headline")) or _run_text(vc.get("title"))
    channel = (
        _run_text(vc.get("shortBylineText"))
        or _run_text(vc.get("longBylineText"))
        or _run_text(vc.get("ownerText"))
    )
    duration = _run_text(vc.get("lengthText"))
    views = (
        _run_text(vc.get("viewCountText"))
        or _run_text(vc.get("shortViewCountText"))
    )
    thumbs = vc.get("thumbnail", {}).get("thumbnails", [])
    thumb = thumbs[-1].get("url") if thumbs and isinstance(thumbs[-1], dict) else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    return {
        "video_id": vid,
        "title": title or f"Video {vid}",
        "url": f"https://www.youtube.com/watch?v={vid}",
        "channel": channel,
        "thumbnail": thumb,
        "duration": duration,
        "view_count": views,
    }


def fetch_playlist(
    playlist_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_results: int = 100,
) -> list[dict]:
    """
    Fetch videos belonging to a playlist via Innertube browse API.
    """
    clean_id = playlist_id.removeprefix("VL")
    browse_id = f"VL{clean_id}"
    cache_key = (browse_id, max_results, _cookie_cache_key(cookies_file), proxy or "")
    now = time.time()
    cached = _PLAYLIST_CACHE.get(cache_key)
    if cached and now - cached[1] < _DATA_CACHE_TTL:
        return cached[0]

    headers = _build_api_headers(
        cookies_file,
        user_agent=_WEB_USER_AGENT,
        client_name_id="1",
        client_version=_WEB_CLIENT_VERSION,
    )

    body = {
        "browseId": browse_id,
        "context": {"client": CLIENT_PROFILES["WEB"]},
        "params": "wAEB",
    }

    try:
        _, _, raw = http_request(
            _BROWSE_URL,
            method="POST",
            headers=headers,
            body=json.dumps(body).encode("utf-8"),
            cookies_file=cookies_file,
            proxy=proxy,
            timeout=timeout,
        )
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return []

    videos: list[dict] = []
    seen: set[str] = set()

    def walk(obj: Any):
        if len(videos) >= max_results:
            return
        if isinstance(obj, dict):
            if "lockupViewModel" in obj:
                item = _parse_lockup_view_model(obj["lockupViewModel"], seen)
                if item:
                    item["position"] = len(videos) + 1
                    videos.append(item)
                return
            for rkey in ("playlistVideoRenderer", "playlistPanelVideoRenderer"):
                if rkey in obj:
                    pvr = obj[rkey]
                    vid = pvr.get("videoId")
                    if isinstance(vid, str) and len(vid) == 11 and vid not in seen:
                        seen.add(vid)
                        videos.append({
                            "video_id": vid,
                            "title": _find_text(pvr) or f"Video {vid}",
                            "url": f"https://www.youtube.com/watch?v={vid}",
                            "position": len(videos) + 1,
                            "thumbnail": _find_thumb(pvr) or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        })
                    return
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    res = videos[:max_results]
    if res:
        _PLAYLIST_CACHE[cache_key] = (res, now)
    return res


def fetch_next_response(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Fetch and cache Innertube /next payload using lightweight MWEB (or WEB with cookies)."""
    cache_key = (video_id, _cookie_cache_key(cookies_file), proxy or "")
    now = time.time()
    cached = _NEXT_CACHE.get(cache_key)
    if cached and now - cached[1] < _DATA_CACHE_TTL:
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
            {"videoId": video_id, "context": {"client": CLIENT_PROFILES["MWEB"]}},
            None,
        ))
    attempts.append((
        _build_api_headers(
            cookies_file,
            user_agent=_WEB_USER_AGENT,
            client_name_id="1",
            client_version=_WEB_CLIENT_VERSION,
        ),
        {"videoId": video_id, "context": {"client": CLIENT_PROFILES["WEB"]}},
        cookies_file,
    ))

    for headers, payload, cfile in attempts:
        try:
            st, _, raw = http_request(
                _NEXT_URL,
                method="POST",
                headers=headers,
                body=json.dumps(payload).encode("utf-8"),
                cookies_file=cfile,
                proxy=proxy,
                timeout=timeout,
            )
            if st == 200 and raw:
                data = json.loads(raw.decode("utf-8"))
                if data:
                    _NEXT_CACHE[cache_key] = (data, now)
                    return data
        except Exception:
            continue
    return {}


def fetch_related(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_results: int = 20,
) -> list[dict]:
    """
    Fetch related/recommended videos for a given video ID via Innertube next API.
    Supports MWEB videoWithContextRenderer, lockupViewModel, and compactVideoRenderer payloads.
    """
    data = fetch_next_response(
        video_id,
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
    )
    if not data:
        return []

    videos: list[dict] = []
    seen: set[str] = {video_id}

    secondary = (
        data.get("contents", {})
        .get("twoColumnWatchNextResults", {})
        .get("secondaryResults", {})
        .get("secondaryResults", {})
        .get("results", [])
    )

    def _walk_related(obj: Any):
        if len(videos) >= max_results:
            return
        if isinstance(obj, dict):
            vc = obj.get("videoWithContextRenderer")
            if vc:
                parsed = _parse_video_context_renderer(vc, seen)
                if parsed:
                    videos.append(parsed)
                return
            lockup = obj.get("lockupViewModel")
            if lockup:
                parsed = _parse_lockup_view_model(lockup, seen)
                if parsed:
                    videos.append(parsed)
                return
            cvr = obj.get("compactVideoRenderer")
            if cvr:
                parsed = _parse_video_context_renderer(cvr, seen)
                if parsed:
                    videos.append(parsed)
                return
            for v in obj.values():
                _walk_related(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk_related(item)

    _walk_related(secondary or data)

    if not videos:
        def walk(obj: Any):
            if len(videos) >= max_results:
                return
            if isinstance(obj, dict):
                vid = obj.get("videoId")
                if isinstance(vid, str) and len(vid) == 11 and vid not in seen:
                    seen.add(vid)
                    title = _find_text(obj)
                    thumb = _find_thumb(obj)
                    channel = _find_channel(obj)
                    length = obj.get("lengthText", {}).get("simpleText", "") or obj.get("lengthSeconds", "")
                    views = obj.get("viewCountText", {}).get("simpleText", "") or obj.get("shortViewCountText", {}).get("simpleText", "")
                    videos.append({
                        "video_id": vid,
                        "title": title or f"Video {vid}",
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "channel": channel,
                        "thumbnail": thumb,
                        "duration": length,
                        "view_count": views,
                    })
                    return
                for v in obj.values():
                    walk(v)
            elif isinstance(obj, list):
                for item in obj:
                    walk(item)

        walk(data)

    return videos[:max_results]


def _find_text(obj: dict) -> str:
    for k in ("title", "simpleText", "text", "content"):
        val = obj.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            t = _find_text(val)
            if t:
                return t
    runs = obj.get("runs", [])
    if runs and isinstance(runs, list) and isinstance(runs[0], dict):
        return runs[0].get("text", "")
    return ""


def _find_thumb(obj: dict) -> str:
    val = obj.get("thumbnail") or obj.get("thumbnails")
    if isinstance(val, dict):
        thumbs = val.get("thumbnails", [])
        if thumbs and isinstance(thumbs[-1], dict):
            return thumbs[-1].get("url", "")
    elif isinstance(val, list) and val:
        last = val[-1]
        if isinstance(last, dict):
            return last.get("url", "")
    return ""


def _find_channel(obj: dict) -> str:
    for k in ("longBylineText", "shortBylineText", "ownerText"):
        val = obj.get(k)
        if isinstance(val, dict):
            runs = val.get("runs", [])
            if runs and isinstance(runs[0], dict):
                return runs[0].get("text", "")
    return ""


def is_available() -> bool:
    """Test if Innertube endpoint is accessible."""
    try:
        status, _, _ = http_request(
            _INNERTUBE_URL,
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            body=json.dumps({"context": {"client": CLIENT_PROFILES["ANDROID_VR"]}, "videoId": "dQw4w9WgXcQ"}).encode(),
            timeout=8,
        )
        return status == 200
    except Exception:
        return False
