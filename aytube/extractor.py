"""
aytube.extractor - Stream extraction, format selection, and caching.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from collections.abc import Iterator
from typing import Any

from .cipher import (
    extract_key,
    has_cipher,
    has_n_parameter,
    solve_formats,
)
from .innertube import _iter_player_responses, fetch_playlist
from .stream import (
    _ITAG_TYPE_MAP,
    _video_resolution,
    StreamResult,
    codec_from_mime,
    find_best_stream,
    is_video_only,
    parse_mime_type,
    verify_stream,
)
from .utils import (
    _cookie_cache_key,
    _require_video_id,
    detect_bot_challenge,
    extract_player_js_url,
    fetch_page,
    fetch_player_js,
    find_cookies_path,
    get_player_response,
    http_request,
)

# In-memory format cache (TTL 300s) to reduce redundant requests
_FORMAT_CACHE: dict[
    tuple[str, str | None, str | None, str], tuple[list[dict], dict[int, int], float, str, bool]
] = {}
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

    return solve_formats(all_formats, js_code, aes_key=html_key)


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
) -> tuple[list[dict], dict[int, int], str, bool]:
    streaming_data = player_response.get("streamingData", {})
    video_details = player_response.get("videoDetails", {})
    playability = player_response.get("playabilityStatus", {})

    title = video_details.get("title") or ""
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
        all_formats = _process_formats_html(all_formats, html or "", cookies, proxy, timeout)

    if not title and not cookies and video_details.get("videoId"):
        title = _fetch_oembed_title(video_details["videoId"], proxy=proxy, timeout=timeout)
    return all_formats, itag_content_length, title, is_live


def _stream_candidates(
    video_id: str, cookies: str | None, proxy: str | None, timeout: int, method: str,
) -> Iterator[tuple[str, dict, str | None, str | None]]:
    if method in ("auto", "innertube"):
        for response, player_js in _iter_player_responses(video_id, cookies, proxy, timeout):
            yield "innertube", response, player_js, None
    if method in ("auto", "html"):
        response, html = _fetch_html_player(video_id, cookies, proxy, timeout)
        yield "html", response, None, html


def _resolved_candidates(
    video_id: str, cookies: str | None, proxy: str | None, timeout: int, method: str,
) -> Iterator[tuple[list[dict], dict[int, int], str, bool]]:
    """Prefer complete player responses. Keep partial responses as a last resort."""
    partial = []
    error = None
    yielded = False
    try:
        for source, response, player_js, html in _stream_candidates(video_id, cookies, proxy, timeout, method):
            try:
                formats, lengths, title, live = _resolve_formats_from_response(
                    response, fetch_method=source, player_js=player_js, html=html,
                    cookies=cookies, proxy=proxy, timeout=timeout,
                )
            except (RuntimeError, ValueError) as exc:
                error = exc
                continue
            direct = [fmt for fmt in formats if fmt.get("url")]
            if not direct:
                error = ValueError("No formats with direct URLs available.")
            elif len(direct) < len(formats):
                partial.append((direct, lengths, title, live))
            else:
                yielded = True
                yield direct, lengths, title, live
    except (OSError, RuntimeError, ValueError) as exc:
        error = exc

    if not yielded and not partial and error:
        raise error
    yield from sorted(partial, key=lambda entry: len(entry[0]), reverse=True)


def get_stream_url(
    url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    quality: str | int | None = None,
    audio_only: bool = False,
    verify: bool = True,
    timeout: int = 30,
    method: str = "auto",
) -> StreamResult:
    """
    Extract direct Google Video stream URL from a YouTube URL or video ID.

    Pass an integer quality to request an exact itag. With verify=True, raise
    RuntimeError if a non-live stream cannot be verified.
    """
    video_id = _require_video_id(url)
    if method not in ("auto", "innertube", "html"):
        raise ValueError("Method must be auto, innertube or html.")
    cookies = find_cookies_path(cookies_file)

    # 1. Cache hit check
    cache_key = (video_id, _cookie_cache_key(cookies), proxy, method)
    cached = _FORMAT_CACHE.get(cache_key)
    if cached:
        cached_formats, cached_cl, cached_ts, cached_title, cached_live = cached
        if time.monotonic() - cached_ts < _CACHE_TTL:
            try:
                result = find_best_stream(
                    cached_formats, quality=quality, audio_only=audio_only,
                    is_live=cached_live, itag_content_length=cached_cl,
                )
            except ValueError:
                pass
            else:
                result.title = cached_title
                result.video_id = video_id
                if not verify or cached_live:
                    return result
                checked_size = verify_stream(result.url, cookies_file=cookies, proxy=proxy, timeout=timeout)
                if checked_size > 0:
                    result.size = result.size or checked_size
                    return result

    title_box = [""]
    title_thread: threading.Thread | None = None
    if method in ("auto", "innertube") and cookies:
        def _bg_title():
            title_box[0] = _fetch_oembed_title(video_id, cookies=cookies, proxy=proxy, timeout=timeout)

        title_thread = threading.Thread(target=_bg_title, daemon=True)
        title_thread.start()

    last_error: Exception | None = None
    verification_error: RuntimeError | None = None
    try:
        for formats, lengths, title, is_live in _resolved_candidates(video_id, cookies, proxy, timeout, method):
            try:
                result = find_best_stream(
                    formats, quality=quality, audio_only=audio_only, is_live=is_live, itag_content_length=lengths,
                )
            except (ValueError, RuntimeError) as exc:
                last_error = exc
                continue
            if verify and not is_live:
                checked_size = verify_stream(result.url, cookies_file=cookies, proxy=proxy, timeout=timeout)
                if checked_size <= 0:
                    verification_error = RuntimeError(
                        f"Could not verify the YouTube stream for {video_id} (itag {result.itag})."
                    )
                    continue
                result.size = result.size or checked_size
            if not title and title_thread is not None:
                title_thread.join(timeout=2.0)
                title = title_box[0]
            result.title = title
            result.video_id = video_id
            _FORMAT_CACHE[cache_key] = (formats, lengths, time.monotonic(), title, is_live)
            return result
    except (OSError, RuntimeError, ValueError) as exc:
        last_error = exc

    raise verification_error or last_error or RuntimeError("Failed to retrieve YouTube player response.")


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
    video_id = _require_video_id(url)

    cookies = find_cookies_path(cookies_file)
    all_formats: list[dict] = []

    for formats, _, _, _ in _resolved_candidates(video_id, cookies, proxy, timeout, "auto"):
        if not audio_only or any(fmt.get("mimeType", "").startswith("audio/") for fmt in formats):
            all_formats = formats
            break

    results = []
    for fmt in all_formats:
        mime, codecs = parse_mime_type(fmt.get("mimeType", ""))
        itag = fmt.get("itag", 0)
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
            resolution = _video_resolution(fmt)
            quality_label = f"{resolution}p" if resolution else fmt.get("qualityLabel", "")

        is_hdr = any(hdr in (codecs or "").lower() for hdr in ["hdr", "bt2020", "smpte2084"])
        is_vo = is_video_only(fmt)

        results.append({
            "itag": itag,
            "quality": quality_label,
            "container": mime,
            "video_codec": codec_from_mime(codecs, "video") or fmt.get("video_codec") or fmt.get("videoCodec", ""),
            "audio_codec": "" if is_vo else (
                codec_from_mime(codecs, "audio") or fmt.get("audio_codec") or fmt.get("audioCodec", "")
            ),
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
