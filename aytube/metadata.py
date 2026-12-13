"""
aytube.metadata - Video metadata, subtitles, chapters, channel info, and thumbnails.
"""

from __future__ import annotations

import html as html_module
import json
import re
import time
from typing import Any
from urllib.error import HTTPError

from .innertube import (
    _INNERTUBE_URL,
    _WEB_CLIENT_VERSION,
    _WEB_USER_AGENT,
    CLIENT_PROFILES,
    _build_api_headers,
    fetch_next_response,
    fetch_related,
    get_tv_player_context,
)
from .utils import (
    _http_origin,
    _output_path,
    extract_video_id,
    fetch_page,
    format_duration,
    get_player_response,
    http_request,
    load_cookie_data,
)

_CACHE_TTL = 300.0
_META_CACHE: dict[tuple[str, str, str], tuple[dict[str, Any], float]] = {}
_CHAPTERS_CACHE: dict[tuple[str, str, str], tuple[list[dict[str, Any]], float]] = {}
_CHANNEL_CACHE: dict[tuple[str, str, str], tuple[dict[str, Any], float]] = {}


def _fetch_player_meta(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Fetch player response JSON for metadata/captions via keep-alive Innertube, with HTML fallback."""
    key = (video_id, cookies_file or "", proxy or "")
    now = time.time()
    cached = _META_CACHE.get(key)
    if cached and now - cached[1] < _CACHE_TTL:
        return cached[0]

    pr: dict[str, Any] = {}
    try:
        tv_ctx = get_tv_player_context(cookies_file=cookies_file, proxy=proxy, timeout=min(timeout, 10))
        body: dict[str, Any] = {
            "videoId": video_id,
            "context": {"client": CLIENT_PROFILES["WEB"]},
            "contentCheckOk": True,
            "racyCheckOk": True,
        }
        if tv_ctx and tv_ctx.get("sts"):
            body["playbackContext"] = {
                "contentPlaybackContext": {"signatureTimestamp": int(tv_ctx["sts"])}
            }
        headers = _build_api_headers(
            cookies_file,
            user_agent=_WEB_USER_AGENT,
            client_name_id="1",
            client_version=_WEB_CLIENT_VERSION,
        )
        _, _, raw = http_request(
            _INNERTUBE_URL,
            method="POST",
            headers=headers,
            body=json.dumps(body).encode("utf-8"),
            cookies_file=cookies_file,
            proxy=proxy,
            timeout=timeout,
        )
        data = json.loads(raw.decode("utf-8"))
        if data.get("videoDetails"):
            pr = data
    except Exception:
        pr = {}

    if not pr:
        page_html = fetch_page(video_id, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
        pr = get_player_response(page_html)

    if pr.get("videoDetails"):
        _META_CACHE[key] = (pr, now)
    return pr


def get_metadata(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Extract video metadata without downloading stream payloads."""
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from URL: {url}")

    pr = _fetch_player_meta(video_id, cookies_file=cookies_file, proxy=proxy, timeout=timeout)

    vd = pr.get("videoDetails", {})
    ps = pr.get("playabilityStatus", {})
    mf = pr.get("microformat", {}).get("playerMicroformatRenderer", {})

    length_sec = int(vd.get("lengthSeconds", 0) or 0)
    thumbs = vd.get("thumbnail", {}).get("thumbnails", [])
    thumbnail = thumbs[-1].get("url") if thumbs else ""

    return {
        "video_id": video_id,
        "title": vd.get("title", ""),
        "description": vd.get("shortDescription", ""),
        "thumbnail": thumbnail,
        "thumbnail_urls": [t.get("url") for t in thumbs if t.get("url")],
        "duration": format_duration(length_sec),
        "duration_seconds": length_sec,
        "view_count": int(vd.get("viewCount", 0) or 0),
        "channel_name": vd.get("author", ""),
        "channel_id": vd.get("channelId", ""),
        "upload_date": vd.get("uploadDate") or mf.get("uploadDate", ""),
        "is_live": vd.get("isLive", False),
        "is_private": vd.get("isPrivate", False),
        "playability_status": ps.get("status", ""),
        "playability_reason": ps.get("reason", ""),
        "keywords": vd.get("keywords", []),
        "is_age_restricted": vd.get("isAgeRestricted", False),
    }


def list_subtitles(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, list[dict[str, Any]]]:
    """List available closed caption and subtitle tracks for a video."""
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from URL: {url}")

    pr = _fetch_player_meta(video_id, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
    captions_data = pr.get("captions", {}).get("playerCaptionsTracklistRenderer", {})
    caption_tracks = captions_data.get("captionTracks", [])

    if not caption_tracks and "captions" not in pr:
        try:
            page_html = fetch_page(video_id, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
            pr_html = get_player_response(page_html)
            caption_tracks = (
                pr_html.get("captions", {})
                .get("playerCaptionsTracklistRenderer", {})
                .get("captionTracks", [])
            )
        except Exception:
            pass

    results: dict[str, list[dict[str, Any]]] = {}
    for track in caption_tracks:
        code = track.get("languageCode", "")
        name_obj = track.get("name", {})
        name = name_obj.get("simpleText") or (
            name_obj.get("runs", [{}])[0].get("text", code) if name_obj.get("runs") else code
        )
        t_url = track.get("baseUrl", "")
        is_auto = track.get("kind", "") == "asr"
        is_translated = track.get("isTranslated", False)

        if code not in results:
            results[code] = []

        results[code].append({
            "url": t_url,
            "lang": code,
            "lang_name": name,
            "is_auto": is_auto,
            "is_translated": is_translated,
        })

    return results


def get_thumbnails(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> list[dict[str, Any]]:
    """Return standard YouTube thumbnail URL variants for a video ID."""
    vid = extract_video_id(video_id) or video_id
    base_url = f"https://i.ytimg.com/vi/{vid}"
    standard = [
        {"url": f"{base_url}/default.jpg", "width": 120, "height": 90, "type": "default"},
        {"url": f"{base_url}/mqdefault.jpg", "width": 320, "height": 180, "type": "medium"},
        {"url": f"{base_url}/hqdefault.jpg", "width": 480, "height": 360, "type": "high"},
        {"url": f"{base_url}/sddefault.jpg", "width": 640, "height": 480, "type": "standard"},
        {"url": f"{base_url}/maxresdefault.jpg", "width": 1280, "height": 720, "type": "maxres"},
        {"url": f"{base_url}/hq720.jpg", "width": 1280, "height": 720, "type": "hq720"},
    ]
    webp = []
    for t in standard:
        webp_url = t["url"].replace("/vi/", "/vi_webp/").rsplit(".", 1)[0] + ".webp"
        webp.append({
            "url": webp_url,
            "width": t["width"],
            "height": t["height"],
            "type": t["type"] + "_webp",
        })
    return standard + webp


def download_thumbnail(
    video_id: str,
    output: str | None = None,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    prefer_webp: bool = False,
) -> str:
    """Download highest resolution thumbnail image to disk."""
    vid = extract_video_id(video_id) or video_id
    thumbs = get_thumbnails(vid, cookies_file, proxy, timeout)

    ext = "webp" if prefer_webp else "jpg"
    candidates = [item for item in thumbs if item["url"].endswith(f".{ext}")]
    candidates.sort(key=lambda item: (item["width"], item["height"]), reverse=True)
    for index, item in enumerate(candidates):
        try:
            _, _, raw = http_request(
                item["url"],
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.youtube.com/"},
                cookies_file=cookies_file,
                proxy=proxy,
                timeout=timeout,
            )
            break
        except HTTPError as exc:
            if exc.code not in (404, 410) or index == len(candidates) - 1:
                raise
            exc.close()

    output = _output_path(output, f"{vid}_thumb.{ext}")
    with open(output, "wb") as f:
        f.write(raw)

    return output


def _extract_chapters_from_obj(root: Any) -> list[dict[str, Any]]:
    chapters: list[dict[str, Any]] = []
    seen_ch: set[tuple[str, int]] = set()

    def _walk(obj: Any):
        if isinstance(obj, dict):
            if "chapterRenderer" in obj:
                cr = obj["chapterRenderer"]
                t = cr.get("title", {}).get("simpleText", "") or (
                    cr.get("title", {}).get("runs", [{}])[0].get("text", "")
                )
                st_ms = cr.get("timeRangeStartMillis", 0)
                sec = int(st_ms // 1000)
                key = (t, sec)
                if t and key not in seen_ch:
                    seen_ch.add(key)
                    chapters.append({
                        "title": t,
                        "start_time": sec,
                        "start_time_formatted": format_duration(sec),
                    })
                return
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(root)
    return chapters


def _parse_chapters_from_description(desc: str) -> list[dict[str, Any]]:
    ts_pattern = re.compile(r"^(\d{1,2}:)?(\d{1,2}):(\d{2})\s+(.+)", re.MULTILINE)
    parsed: list[dict[str, Any]] = []
    for m in ts_pattern.finditer(desc):
        h = int(m.group(1)[:-1]) if m.group(1) else 0
        minutes = int(m.group(2))
        sec = int(m.group(3))
        title = m.group(4).strip()
        total_sec = h * 3600 + minutes * 60 + sec
        parsed.append({
            "title": title,
            "start_time": total_sec,
            "start_time_formatted": format_duration(total_sec),
        })
    return parsed


def get_chapters(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> list[dict[str, Any]]:
    """Extract chapter markers and timestamps from player data, next API, or description."""
    vid = extract_video_id(video_id) or video_id
    cache_key = (vid, cookies_file or "", proxy or "")
    now = time.time()
    cached = _CHAPTERS_CACHE.get(cache_key)
    if cached and now - cached[1] < _CACHE_TTL:
        return cached[0]

    # 1. If metadata is already cached in memory, check it in ~0ms first
    cached_meta = _META_CACHE.get(cache_key)
    if cached_meta and now - cached_meta[1] < _CACHE_TTL:
        pr_cached = cached_meta[0]
        items = pr_cached.get("chapters", {}).get("playerAttachableChaptersRenderer", [])
        if items:
            res = _extract_chapters_from_obj(items)
            if res:
                _CHAPTERS_CACHE[cache_key] = (res, now)
                return res
        desc_cached = pr_cached.get("videoDetails", {}).get("shortDescription", "")
        desc_chapters = _parse_chapters_from_description(desc_cached) if desc_cached else []
        if desc_chapters:
            _CHAPTERS_CACHE[cache_key] = (desc_chapters, now)
            return desc_chapters

    # 2. Fast Innertube /next API (shares _NEXT_CACHE with get_related_videos)
    try:
        next_data = fetch_next_response(
            vid,
            cookies_file=cookies_file,
            proxy=proxy,
            timeout=timeout,
        )
        res = _extract_chapters_from_obj(next_data) if next_data else []
        if res:
            _CHAPTERS_CACHE[cache_key] = (res, now)
            return res
    except Exception:
        pass

    # 3. Description timestamps / attachable chapters from player JSON
    try:
        pr = _fetch_player_meta(vid, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
        items = pr.get("chapters", {}).get("playerAttachableChaptersRenderer", [])
        if items:
            res = _extract_chapters_from_obj(items)
            if res:
                _CHAPTERS_CACHE[cache_key] = (res, now)
                return res
        desc = pr.get("videoDetails", {}).get("shortDescription", "")
        desc_chapters = _parse_chapters_from_description(desc) if desc else []
        if desc_chapters:
            _CHAPTERS_CACHE[cache_key] = (desc_chapters, now)
            return desc_chapters
    except Exception:
        pass

    # 3. Watch HTML fallback
    try:
        page_html = fetch_page(vid, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
        yt_data_m = re.search(r"ytInitialData\s*=\s*({.+?});\s*</script>", page_html, re.DOTALL)
        if yt_data_m:
            res = _extract_chapters_from_obj(json.loads(yt_data_m.group(1)))
            if res:
                _CHAPTERS_CACHE[cache_key] = (res, now)
                return res
    except Exception:
        pass

    _CHAPTERS_CACHE[cache_key] = ([], now)
    return []


def get_related_videos(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_results: int = 20,
) -> list[dict[str, Any]]:
    """Extract recommended related videos for a given video."""
    vid = extract_video_id(video_id) or video_id
    return fetch_related(vid, cookies_file=cookies_file, proxy=proxy, timeout=timeout, max_results=max_results)


def _channel_subscriber_count(page_html: str) -> str:
    marker = re.search(r"\bytInitialData\s*=\s*", page_html)
    if not marker:
        return ""
    try:
        data, _ = json.JSONDecoder().raw_decode(page_html, marker.end())
    except json.JSONDecodeError:
        return ""

    header = data.get("header", {})
    legacy = header.get("c4TabbedHeaderRenderer", {}).get("subscriberCountText", {})
    if legacy.get("simpleText"):
        return legacy["simpleText"]
    if legacy.get("runs"):
        return "".join(run.get("text", "") for run in legacy["runs"])

    content = header.get("pageHeaderRenderer", {}).get("content", {}).get("pageHeaderViewModel", {})
    metadata = content.get("metadata", {}).get("contentMetadataViewModel", {})
    for row in metadata.get("metadataRows", []):
        for part in row.get("metadataParts", []):
            label = part.get("accessibilityLabel") or part.get("text", {}).get("content", "")
            match = re.search(r"\b\d[\d.,]*(?:\s*(?:[KMB]|thousand|million|billion))?\s+subscribers?\b", label, re.I)
            if match:
                return match[0]
    return ""


def get_channel_info(
    channel_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Fetch channel name, subscriber count, avatar, and description."""
    cache_key = (channel_id, cookies_file or "", proxy or "")
    now = time.time()
    cached = _CHANNEL_CACHE.get(cache_key)
    if cached and now - cached[1] < _CACHE_TTL:
        return cached[0]

    if channel_id.startswith(("http://", "https://")):
        url = channel_id
    elif channel_id.startswith("UC"):
        url = f"https://www.youtube.com/channel/{channel_id}"
    elif channel_id.startswith("@"):
        url = f"https://www.youtube.com/{channel_id}"
    else:
        url = f"https://www.youtube.com/c/{channel_id}"

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/138.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": "https://www.youtube.com/",
    }
    if _http_origin(url) == ("https", "www.youtube.com", 443):
        cookie_hdr, _, _ = load_cookie_data(cookies_file)
        if cookie_hdr:
            headers["Cookie"] = cookie_hdr

    _, _, raw = http_request(url, headers=headers, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
    page_html = raw.decode("utf-8", errors="replace")

    info: dict[str, Any] = {"channel_id": channel_id, "url": url}

    og_title = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', page_html)
    if og_title:
        info["name"] = html_module.unescape(og_title.group(1))

    og_image = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page_html)
    if og_image:
        info["thumbnail"] = html_module.unescape(og_image.group(1))

    og_desc = re.search(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', page_html)
    if og_desc:
        info["description"] = html_module.unescape(og_desc.group(1))

    subscriber_count = _channel_subscriber_count(page_html)
    if subscriber_count:
        info["subscriber_count"] = subscriber_count

    _CHANNEL_CACHE[cache_key] = (info, now)
    return info


def get_channel_avatar(
    channel_id: str,
    output: str | None = None,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> str:
    """Download channel avatar profile image."""
    info = get_channel_info(channel_id, cookies_file, proxy, timeout)
    thumb_url = info.get("thumbnail")
    if not thumb_url:
        raise ValueError(f"Could not locate avatar for channel: {channel_id}")

    clean_name = channel_id.replace("/", "_").replace("@", "").replace(":", "")
    output = _output_path(output, f"{clean_name}_avatar.jpg")

    _, _, raw = http_request(
        thumb_url,
        headers={"User-Agent": "Mozilla/5.0"},
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
    )
    with open(output, "wb") as f:
        f.write(raw)
    return output


def bypass_age_check(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> dict[str, Any] | None:
    """Attempt embed player query for age-restricted video streams."""
    vid = extract_video_id(video_id) or video_id
    embed_url = f"https://www.youtube.com/embed/{vid}"
    try:
        html_code = fetch_page(embed_url, cookies_file=cookies_file, proxy=proxy, timeout=timeout)
        pr = get_player_response(html_code)
        sd = pr.get("streamingData", {})
        if sd.get("formats") or sd.get("adaptiveFormats"):
            return pr
    except Exception:
        pass
    return None
