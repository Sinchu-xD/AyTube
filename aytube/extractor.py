"""
aytube.extractor - Stream extraction, format selection, and caching.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from typing import Any

from .cipher import (
    extract_key,
    has_cipher,
    has_n_parameter,
    resolve_signature_format,
    solve_formats,
)
from .innertube import fetch_player_response_with_js, fetch_playlist
from .stream import (
    _ITAG_TYPE_MAP,
    StreamResult,
    codec_from_mime,
    find_best_stream,
    parse_mime_type,
    verify_stream,
)
from .utils import (
    detect_bot_challenge,
    extract_player_js_url,
    extract_video_id,
    fetch_page,
    fetch_player_js,
    find_cookies_path,
    get_player_response,
    http_request,
)

# In-memory format cache (TTL 300s) to reduce redundant requests
_FORMAT_CACHE: dict[str, tuple[list[dict], dict[int, int], float, str]] = {}
_CACHE_TTL = 300


def _fetch_oembed_title(video_id: str, cookies: str | None = None, proxy: str | None = None, timeout: int = 8) -> str:
    """Fetch video title via YouTube's public oEmbed endpoint when player response omits it."""
    try:
        url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        status, _, raw = http_request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            cookies_file=cookies,
            proxy=proxy,
            timeout=min(timeout, 8),
        )
        if status == 200:
            data = json.loads(raw.decode("utf-8"))
            return str(data.get("title") or "")
    except Exception:
        pass
    return ""


def _process_formats_html(
    all_formats: list[dict],
    html: str,
    cookies: str | None,
    proxy: str | None,
    timeout: int,
) -> list[dict]:
    """Decipher signatureCipher and n-parameter URLs via HTML + player JS."""
    needs_c = has_cipher(all_formats)
    needs_n = has_n_parameter(all_formats)
    js_code: str | None = None
    html_key = extract_key(html=html) if html else None

    if needs_c or needs_n or html_key:
        try:
            player_js_url = extract_player_js_url(html)
            js_code = fetch_player_js(player_js_url, cookies_file=cookies, proxy=proxy, timeout=timeout)
        except Exception:
            js_code = None

    solve_formats(all_formats, js_code, aes_key=html_key)
    for fmt in all_formats:
        if not fmt.get("url"):
            fmt["url"] = resolve_signature_format(fmt)

    return all_formats


def _fetch_html_player(
    video_id: str,
    cookies_file: str | None,
    proxy: str | None,
    timeout: int,
) -> tuple[dict, str]:
    """Fetch watch page HTML and parse ytInitialPlayerResponse."""
    cookies = find_cookies_path(cookies_file)
    last_exc: Exception | None = None

    for attempt in range(2):
        try:
            html = fetch_page(video_id, cookies_file=cookies, proxy=proxy, timeout=timeout)
            if detect_bot_challenge(html):
                if attempt == 0 and not cookies:
                    cookies = find_cookies_path(cookies_file)
                    if cookies:
                        time.sleep(1)
                        continue
                raise RuntimeError("YouTube returned a bot verification challenge. Netscape cookies are required.")
            return get_player_response(html), html
        except Exception as exc:
            last_exc = exc
            if attempt == 0 and not cookies:
                cookies = find_cookies_path(cookies_file)
                if cookies:
                    time.sleep(1)
                    continue
            raise

    raise last_exc or RuntimeError("Failed to fetch YouTube page.")


def _resolve_formats_from_response(
    player_response: dict,
    *,
    fetch_method: str,
    player_js: str | None,
    html: str | None,
    cookies: str | None,
    proxy: str | None,
    timeout: int,
    prefetched_title: str = "",
) -> tuple[list[dict], dict[int, int], str, bool]:
    streaming_data = player_response.get("streamingData", {})
    video_details = player_response.get("videoDetails", {})
    playability = player_response.get("playabilityStatus", {})

    vid = video_details.get("videoId", "")
    title = video_details.get("title", "") or prefetched_title or (
        _fetch_oembed_title(vid, cookies=cookies, proxy=proxy, timeout=timeout) if vid else ""
    )
    is_live = bool(video_details.get("isLive", False))

    formats = streaming_data.get("formats", [])
    adaptive_formats = streaming_data.get("adaptiveFormats", [])
    all_formats = [dict(f) for f in formats] + [dict(f) for f in adaptive_formats]

    if not all_formats:
        status = playability.get("status", "")
        reason = playability.get("reason", "Unknown reason")
        if status in ("AGE_CHECK_REQUIRED", "AGE_VERIFICATION_REQUIRED"):
            raise ValueError("Age-restricted video. Netscape cookies file required.")
        if status == "LIVE_STREAM_OFFLINE":
            raise ValueError("This live stream is currently offline.")
        if status == "UNPLAYABLE":
            raise ValueError(f"Video is unplayable: {reason}")
        raise ValueError(f"Cannot play this video: {reason}")

    itag_content_length: dict[int, int] = {}
    for fmt in all_formats:
        itag = fmt.get("itag")
        cl = fmt.get("contentLength")
        if itag and cl:
            itag_content_length[itag] = int(cl)

    if fetch_method == "innertube":
        if player_js or has_cipher(all_formats) or has_n_parameter(all_formats):
            solve_formats(all_formats, player_js)
        else:
            for fmt in all_formats:
                fmt.pop("sp", None)
                fmt.pop("s", None)
                if not fmt.get("url"):
                    fmt["url"] = resolve_signature_format(fmt)
    else:
        all_formats = _process_formats_html(all_formats, html or "", cookies, proxy, timeout)

    return all_formats, itag_content_length, title, is_live


def get_stream_url(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    quality: str | None = None,
    audio_only: bool = False,
    verify: bool = True,
    timeout: int = 30,
    method: str = "auto",
) -> StreamResult:
    """
    Extract direct Google Video stream URL from a YouTube URL or video ID.
    """
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from URL: {url}")

    cookies = find_cookies_path(cookies_file)

    # 1. Cache hit check
    cache_key = f"{video_id}:{cookies or ''}:{proxy or ''}:{method}"
    now = time.time()
    cached = _FORMAT_CACHE.get(cache_key)
    if cached:
        cached_formats, cached_cl, cached_ts, cached_title = cached
        if now - cached_ts < _CACHE_TTL:
            result = find_best_stream(
                cached_formats, quality=quality, audio_only=audio_only, is_live=False, itag_content_length=cached_cl
            )
            result.title = cached_title
            result.video_id = video_id
            if result.itag and result.itag in cached_cl:
                result.size = cached_cl[result.itag]
            return result

    use_html = method in ("auto", "html")
    use_innertube = method in ("auto", "innertube")

    player_response = None
    player_js = None
    html = None
    fetch_method = None

    title_box = [""]
    title_thread: threading.Thread | None = None
    if use_innertube and cookies:
        def _bg_title():
            title_box[0] = _fetch_oembed_title(video_id, cookies=cookies, proxy=proxy, timeout=timeout)

        title_thread = threading.Thread(target=_bg_title, daemon=True)
        title_thread.start()

    # Priority 1: Innertube API (TVHTML5 with SAPISIDHASH + cipher/n solver, or ANDROID_VR)
    if use_innertube:
        try:
            resp, pjs = fetch_player_response_with_js(video_id, cookies_file=cookies, proxy=proxy, timeout=timeout)
            sd = resp.get("streamingData", {})
            fmts = sd.get("formats", []) + sd.get("adaptiveFormats", [])
            if any(f.get("url") or f.get("signatureCipher") or f.get("cipher") for f in fmts):
                player_response = resp
                player_js = pjs
                fetch_method = "innertube"
        except Exception:
            player_response = None

    # Priority 2: HTML scraping fallback
    if not player_response and use_html:
        player_response, html = _fetch_html_player(video_id, cookies, proxy, timeout)
        fetch_method = "html"

    if not player_response or not fetch_method:
        raise RuntimeError("Failed to retrieve YouTube player response.")

    if title_thread is not None and not player_response.get("videoDetails", {}).get("title"):
        title_thread.join(timeout=2.0)

    all_formats, itag_content_length, title, is_live = _resolve_formats_from_response(
        player_response,
        fetch_method=fetch_method,
        player_js=player_js,
        html=html,
        cookies=cookies,
        proxy=proxy,
        timeout=timeout,
        prefetched_title=title_box[0],
    )

    result = find_best_stream(
        all_formats, quality=quality, audio_only=audio_only, is_live=is_live, itag_content_length=itag_content_length
    )
    result.title = title
    result.video_id = video_id

    # Reachability verification if requested
    if verify and result.url and not is_live:
        checked_size = verify_stream(result.url, cookies_file=cookies, proxy=proxy, timeout=timeout)
        if checked_size > 0 and result.size == 0:
            result.size = checked_size
        elif checked_size == 0 and method == "auto" and fetch_method == "innertube" and use_html:
            # Fallback to HTML extraction if innertube stream URL returned 403/unreachable
            try:
                html_resp, html_page = _fetch_html_player(video_id, cookies, proxy, timeout)
                h_fmts, h_cl, h_title, h_live = _resolve_formats_from_response(
                    html_resp,
                    fetch_method="html",
                    player_js=None,
                    html=html_page,
                    cookies=cookies,
                    proxy=proxy,
                    timeout=timeout,
                )
                h_res = find_best_stream(
                    h_fmts, quality=quality, audio_only=audio_only, is_live=h_live, itag_content_length=h_cl
                )
                h_res.title = h_title or title
                h_res.video_id = video_id
                if h_res.url and verify_stream(h_res.url, cookies_file=cookies, proxy=proxy, timeout=timeout) > 0:
                    all_formats = h_fmts
                    itag_content_length = h_cl
                    title = h_res.title
                    result = h_res
            except Exception:
                pass

    if any(f.get("url") for f in all_formats):
        _FORMAT_CACHE[cache_key] = (all_formats, itag_content_length, time.time(), title)

    return result


def list_formats(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    audio_only: bool = False,
    timeout: int = 30,
) -> list[dict[str, Any]]:
    """
    List all available video and audio streams for a video.
    """
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from URL: {url}")

    cookies = find_cookies_path(cookies_file)
    all_formats: list[dict] = []

    try:
        resp, pjs = fetch_player_response_with_js(video_id, cookies_file=cookies, proxy=proxy, timeout=timeout)
        sd = resp.get("streamingData", {})
        innertube_fmts = sd.get("formats", []) + sd.get("adaptiveFormats", [])
        if any(f.get("url") or f.get("signatureCipher") or f.get("cipher") for f in innertube_fmts):
            all_formats = [dict(f) for f in innertube_fmts]
            if pjs or has_cipher(all_formats) or has_n_parameter(all_formats):
                solve_formats(all_formats, pjs)
    except Exception:
        pass

    if not all_formats:
        page_html = fetch_page(video_id, cookies_file=cookies, proxy=proxy, timeout=timeout)
        pr = get_player_response(page_html)
        sd = pr.get("streamingData", {})
        raw_fmts = sd.get("formats", []) + sd.get("adaptiveFormats", [])
        all_formats = [dict(f) for f in raw_fmts]
        try:
            all_formats = _process_formats_html(all_formats, page_html, cookies, proxy, timeout)
        except Exception:
            for fmt in all_formats:
                if not fmt.get("url"):
                    fmt["url"] = resolve_signature_format(fmt)

    results = []
    for fmt in all_formats:
        mime, codecs = parse_mime_type(fmt.get("mimeType", ""))
        itag = fmt.get("itag", 0)
        height = fmt.get("height", 0) or 0
        ftype = "audio" if fmt.get("mimeType", "").startswith("audio") else "video"

        if audio_only and ftype != "audio":
            continue

        size = int(fmt.get("contentLength", 0) or 0)
        bitrate = fmt.get("bitrate", 0) or 0
        fps = fmt.get("fps", 0) or 0

        if ftype == "audio":
            mapped = _ITAG_TYPE_MAP.get(itag)
            if mapped and mapped[0] == "audio":
                quality_label = mapped[2]
            else:
                aq = fmt.get("audioQuality", "")
                quality_label = "high" if "high" in aq.lower() else "medium" if "medium" in aq.lower() else "low"
        else:
            quality_label = f"{height}p" if height else fmt.get("qualityLabel", "")

        is_hdr = any(hdr in (codecs or "").lower() for hdr in ["hdr", "bt2020", "smpte2084"])
        is_vo = fmt.get("audioCodec") == "none" or (ftype == "video" and not fmt.get("audioCodec"))

        results.append({
            "itag": itag,
            "quality": quality_label,
            "container": mime,
            "video_codec": codec_from_mime(codecs, "video") or fmt.get("video_codec") or fmt.get("videoCodec", ""),
            "audio_codec": codec_from_mime(codecs, "audio") or fmt.get("audio_codec") or fmt.get("audioCodec", ""),
            "mime_type": fmt.get("mimeType", ""),
            "size": size,
            "bitrate": bitrate,
            "fps": fps,
            "is_hdr": is_hdr,
            "is_video_only": is_vo,
            "url": fmt.get("url", ""),
            "raw": fmt,
        })

    return results


def list_playlist(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
    max_results: int = 100,
) -> list[dict[str, Any]]:
    """List videos in a YouTube playlist."""
    playlist_id = url
    if "list=" in url:
        parsed = urllib.parse.urlparse(url)
        params = urllib.parse.parse_qs(parsed.query)
        playlist_id = params.get("list", [url])[0]

    return fetch_playlist(playlist_id, cookies_file=cookies_file, proxy=proxy, timeout=timeout, max_results=max_results)
