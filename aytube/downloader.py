"""
aytube.downloader - Chunked Range downloads, range-resumption, ffmpeg muxing, and batching.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .stream import StreamResult
from .utils import build_opener, find_cookies_path, load_cookie_data, safe_filename, show_progress

_STREAM_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
    ),
    "Accept": "video/webm,video/mp4,video/*;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "identity",
    "Referer": "https://www.youtube.com/",
    "Origin": "https://www.youtube.com",
    "Sec-Fetch-Dest": "video",
    "Sec-Fetch-Mode": "no-cors",
    "Sec-Fetch-Site": "cross-site",
}

# Bounded HTTP Range size (2 MB) bypasses YouTube's un-ranged stream throttling
_DEFAULT_RANGE_CHUNK = 2 * 1024 * 1024


def get_file_size(path: str) -> int:
    """Return file size in bytes if file exists, else 0."""
    return os.path.getsize(path) if os.path.isfile(path) else 0


def _build_stream_headers(cookies_file: str | None) -> dict[str, str]:
    headers = dict(_STREAM_HEADERS)
    cookie_hdr, _, _ = load_cookie_data(cookies_file)
    if cookie_hdr:
        headers["Cookie"] = cookie_hdr
    return headers


def download(
    url_or_result: str | StreamResult,
    output: str | None = None,
    cookies_file: str | None = None,
    proxy: str | None = None,
    quality: str = "best",
    audio_only: bool = False,
    resume: bool = True,
    timeout: int = 60,
    quiet: bool = False,
) -> str:
    """
    Download a YouTube video or stream directly to disk.

    If video resolution is video-only (1080p, 1440p, 4K), automatically muxes
    with highest available audio track using ffmpeg.
    """
    from .extractor import get_stream_url

    if isinstance(url_or_result, StreamResult):
        result = url_or_result
        target_url = result.url
    else:
        result = get_stream_url(
            url_or_result,
            cookies_file=cookies_file,
            proxy=proxy,
            quality=quality,
            audio_only=audio_only,
            verify=False,
            timeout=timeout,
        )
        target_url = result.url

    if not output:
        name = safe_filename(result.title or result.video_id)
        ext = "m4a" if audio_only else (result.container or "mp4")
        output = f"{name}.{ext}"

    # Check if this is a video-only format that needs audio muxing
    if not audio_only and not result.audio_codec and shutil.which("ffmpeg"):
        return _download_and_mux(result, output, cookies_file, proxy, timeout, quiet)

    if resume:
        return download_with_resume(
            target_url,
            output,
            cookies_file=cookies_file,
            proxy=proxy,
            timeout=timeout,
            title=result.title if not quiet else "",
            quiet=quiet,
        )

    return _download_file(
        target_url,
        output,
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
        size=result.size,
        title=result.title if not quiet else "",
        quiet=quiet,
    )


def _download_ranged(
    url: str,
    output: str,
    *,
    cookies_file: str | None,
    proxy: str | None,
    timeout: int,
    chunk_size: int,
    known_size: int,
    resume_existing: bool,
    title: str,
    quiet: bool,
) -> str:
    """Download using bounded HTTP Range chunks for full CDN throughput and resumability."""
    cf = find_cookies_path(cookies_file)
    opener = build_opener(cf, proxy)
    base_headers = _build_stream_headers(cf)

    existing_size = get_file_size(output) if resume_existing else 0
    if known_size > 0 and existing_size >= known_size:
        if not quiet:
            print(f"  File is already complete: {output}")
        return output

    mode = "ab" if existing_size > 0 else "wb"
    pos = existing_size
    total_size = known_size
    range_step = max(chunk_size, _DEFAULT_RANGE_CHUNK)

    with open(output, mode) as fp:
        while True:
            end = (pos + range_step - 1) if total_size <= 0 else min(pos + range_step - 1, total_size - 1)
            headers = dict(base_headers)
            headers["Range"] = f"bytes={pos}-{end}"

            resp = None
            retry_403_delays = (0.7, 0.8, 0.9, 1.0, 1.1)
            for attempt in range(len(retry_403_delays) + 1):
                try:
                    req = urllib.request.Request(url, headers=headers)
                    resp = opener.open(req, timeout=timeout)
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code == 416:
                        if not quiet:
                            print(f"\n  File is already complete: {output}")
                        return output
                    if exc.code == 403 and "googlevideo.com" in url and attempt < len(retry_403_delays):
                        time.sleep(retry_403_delays[attempt])
                        continue
                    if exc.code in (500, 502, 503, 504) and attempt < 2:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise
                except urllib.error.URLError:
                    if attempt < 2:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise

            assert resp is not None
            try:
                status = resp.getcode()
                cr = resp.headers.get("Content-Range", "")
                if "/" in cr:
                    try:
                        total_size = int(cr.split("/")[-1])
                    except ValueError:
                        pass
                elif total_size <= 0:
                    cl = int(resp.headers.get("Content-Length", 0) or 0)
                    if cl > 0 and status == 200:
                        total_size = cl

                if status == 200 and pos > 0:
                    # Server ignored Range and replayed from byte 0
                    to_skip = pos
                    while to_skip > 0:
                        discard = resp.read(min(65536, to_skip))
                        if not discard:
                            break
                        to_skip -= len(discard)

                bytes_this_req = 0
                while True:
                    buf = resp.read(65536)
                    if not buf:
                        break
                    fp.write(buf)
                    bytes_this_req += len(buf)
                    pos += len(buf)
                    if not quiet:
                        show_progress(pos, total_size, title)
            finally:
                resp.close()

            if status == 200:
                break
            if total_size > 0 and pos >= total_size:
                break
            if bytes_this_req == 0:
                break

    if not quiet:
        sys.stdout.write("\n")
        sys.stdout.flush()

    return output


def download_with_resume(
    url: str,
    output: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 60,
    chunk_size: int = _DEFAULT_RANGE_CHUNK,
    title: str = "",
    quiet: bool = False,
) -> str:
    """
    Download with bounded HTTP Range requests for full speed and interrupted transfer continuation.
    """
    return _download_ranged(
        url,
        output,
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
        chunk_size=chunk_size,
        known_size=0,
        resume_existing=True,
        title=title,
        quiet=quiet,
    )


def _download_file(
    url: str,
    output: str,
    cookies_file: str | None,
    proxy: str | None,
    timeout: int,
    size: int = 0,
    title: str = "",
    quiet: bool = False,
) -> str:
    return _download_ranged(
        url,
        output,
        cookies_file=cookies_file,
        proxy=proxy,
        timeout=timeout,
        chunk_size=_DEFAULT_RANGE_CHUNK,
        known_size=size,
        resume_existing=False,
        title=title,
        quiet=quiet,
    )


def _download_and_mux(
    result: StreamResult,
    output: str,
    cookies_file: str | None,
    proxy: str | None,
    timeout: int,
    quiet: bool = False,
) -> str:
    """Download video and audio streams independently, then mux using ffmpeg."""
    from .extractor import get_stream_url

    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required to mux separate video and audio streams.")

    if not quiet:
        print("Resolving accompanying high-bitrate audio stream...")

    audio_res = get_stream_url(
        f"https://www.youtube.com/watch?v={result.video_id}",
        cookies_file=cookies_file,
        proxy=proxy,
        audio_only=True,
        quality="high",
        verify=False,
        timeout=timeout,
    )

    tmp_dir = tempfile.mkdtemp(prefix="aytube_mux_")
    v_tmp = os.path.join(tmp_dir, f"video.{result.container or 'mp4'}")
    a_tmp = os.path.join(tmp_dir, f"audio.{audio_res.container or 'm4a'}")

    try:
        if not quiet:
            print(f"Downloading video ({result.quality})...")
        download_with_resume(result.url, v_tmp, cookies_file, proxy, timeout, title="Video", quiet=quiet)

        if not quiet:
            print(f"Downloading audio ({audio_res.quality})...")
        download_with_resume(audio_res.url, a_tmp, cookies_file, proxy, timeout, title="Audio", quiet=quiet)

        if not quiet:
            print(f"Muxing streams into {output}...")

        cmd = [
            "ffmpeg", "-y", "-i", v_tmp, "-i", a_tmp,
            "-c", "copy", "-movflags", "+faststart",
            output,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg muxing failed: {proc.stderr.decode(errors='replace')[:200]}")
    finally:
        for p in (v_tmp, a_tmp):
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        try:
            os.rmdir(tmp_dir)
        except OSError:
            pass

    return output


def batch_download(
    urls: list[str] | str,
    quality: str | None = None,
    audio_only: bool = False,
    cookies_file: str | None = None,
    proxy: str | None = None,
    output_dir: str | None = None,
    concurrent: int = 1,
) -> list[tuple[str, bool, Any]]:
    """
    Download multiple YouTube videos sequentially or concurrently.
    """
    url_list: list[str] = []
    if isinstance(urls, str):
        if os.path.isfile(urls):
            with open(urls, "r", encoding="utf-8") as f:
                url_list = [l.strip() for l in f if l.strip() and not l.startswith("#")]
        elif "\n" in urls:
            url_list = [l.strip() for l in urls.split("\n") if l.strip() and not l.startswith("#")]
        else:
            url_list = [urls.strip()]
    else:
        url_list = list(urls)

    if not url_list:
        return []

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    results: list[tuple[str, bool, Any]] = []

    def download_one(target_url: str) -> tuple[str, bool, Any]:
        try:
            from .extractor import get_stream_url
            r = get_stream_url(target_url, cookies_file=cookies_file, proxy=proxy, quality=quality or "best", audio_only=audio_only)
            ext = "m4a" if audio_only else (r.container or "mp4")
            dest = os.path.join(output_dir, f"{safe_filename(r.title or r.video_id)}.{ext}") if output_dir else None
            path = download(r, output=dest, cookies_file=cookies_file, proxy=proxy, quality=quality or "best", audio_only=audio_only)
            return (target_url, True, path)
        except Exception as e:
            return (target_url, False, str(e))

    if concurrent <= 1:
        for i, u in enumerate(url_list, 1):
            print(f"\n[{i}/{len(url_list)}] Processing: {u}")
            res = download_one(u)
            results.append(res)
            if res[1]:
                print(f"  OK: {res[2]}")
            else:
                print(f"  FAILED: {res[2]}")
            if i < len(url_list):
                time.sleep(2)
        return results

    # Concurrent multithreaded download
    with ThreadPoolExecutor(max_workers=concurrent) as executor:
        future_to_url = {executor.submit(download_one, u): u for u in url_list}
        for future in as_completed(future_to_url):
            results.append(future.result())

    return results
