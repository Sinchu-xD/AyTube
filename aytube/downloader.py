"""
aytube.downloader - Chunked Range downloads, range-resumption, ffmpeg muxing, and batching.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from .stream import StreamResult, _is_error_document
from .utils import _output_path, build_opener, safe_filename, show_progress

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
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)", re.IGNORECASE)
_UNSATISFIED_RANGE = re.compile(r"bytes \*/(\d+)", re.IGNORECASE)


def get_file_size(path: str) -> int:
    """Return file size in bytes if file exists, else 0."""
    return os.path.getsize(path) if os.path.isfile(path) else 0


def _download_filename(result: StreamResult, audio_only: bool) -> str:
    container = result.container or "mp4"
    is_audio = audio_only or result.mime_type.startswith("audio/")
    extension = "m4a" if is_audio and container == "mp4" else container
    return f"{safe_filename(result.title or result.video_id)}.{extension}"


def _download_output(result: StreamResult, output: str | None, audio_only: bool) -> str:
    return _output_path(output, _download_filename(result, audio_only))


def download(
    url_or_result: str | StreamResult,
    output: str | None = None,
    cookies_file: str | None = None,
    proxy: str | None = None,
    quality: str | int = "best",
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
            verify=True,
            timeout=timeout,
        )
        target_url = result.url

    audio_only = audio_only or result.mime_type.startswith("audio/")
    output = _download_output(result, output, audio_only)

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
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    opener = build_opener(cookies_file, proxy)
    pos = get_file_size(output) if resume_existing else 0
    mode = "r+b" if pos else "wb"
    total_size = known_size
    confirmed_size = None
    retry_403_delays = (0.7, 0.8, 0.9, 1.0, 1.1)

    with open(output, mode) as fp:
        fp.seek(pos)
        while True:
            start = pos
            end = start + chunk_size - 1
            if total_size > start:
                end = min(end, total_size - 1)
            headers = dict(_STREAM_HEADERS)
            headers["Range"] = f"bytes={pos}-{end}"

            resp = None
            for attempt in range(len(retry_403_delays) + 1):
                try:
                    req = urllib.request.Request(url, headers=headers)
                    resp = opener.open(req, timeout=timeout)
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code == 416:
                        content_range = exc.headers.get("Content-Range", "") if exc.headers else ""
                        unsatisfied = _UNSATISFIED_RANGE.fullmatch(content_range.strip())
                        if (
                            unsatisfied and 0 < pos == int(unsatisfied[1])
                            and confirmed_size in (None, pos)
                        ):
                            exc.close()
                            if not quiet:
                                print(f"\n  File is already complete: {output}")
                            return output
                        raise
                    if exc.code == 403 and "googlevideo.com" in url and attempt < len(retry_403_delays):
                        exc.close()
                        time.sleep(retry_403_delays[attempt])
                        continue
                    if exc.code in (500, 502, 503, 504) and attempt < 2:
                        exc.close()
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise
                except urllib.error.URLError:
                    if attempt < 2:
                        time.sleep(1.0 * (attempt + 1))
                        continue
                    raise

            assert resp is not None
            with resp:
                if _is_error_document(resp.headers):
                    raise OSError("Server returned an error document instead of media.")
                status = resp.getcode()
                length_header = resp.headers.get("Content-Length")
                response_length = int(length_header) if length_header is not None else None
                response_total = None
                if status == 206:
                    content_range = resp.headers.get("Content-Range", "")
                    bounds = _CONTENT_RANGE.fullmatch(content_range.strip())
                    if bounds is None:
                        raise OSError("Partial response is missing a valid Content-Range.")
                    range_start, range_end = int(bounds[1]), int(bounds[2])
                    if range_start != start or not start <= range_end <= end:
                        raise OSError("Server returned a different byte range than requested.")
                    expected_length = range_end - start + 1
                    if response_length is not None and response_length != expected_length:
                        raise OSError("Partial response length does not match its byte range.")
                    if bounds[3] != "*":
                        response_total = int(bounds[3])
                        if range_end >= response_total:
                            raise OSError("Partial response extends beyond the reported file size.")
                elif status == 200:
                    response_total = response_length
                    expected_length = response_length
                    if expected_length is None and total_size > 0:
                        expected_length = total_size
                else:
                    raise OSError(f"Unexpected HTTP {status} when downloading media.")

                if response_total is not None:
                    if confirmed_size is not None and confirmed_size != response_total:
                        raise OSError("Media size changed during download.")
                    confirmed_size = total_size = response_total

                if status == 200 and start:
                    # Server ignored Range and replayed from byte 0
                    fp.seek(0)
                    to_skip = start
                    while to_skip > 0:
                        discard = resp.read(min(65536, to_skip))
                        if not discard:
                            raise OSError("Full response ended before the resume position.")
                        if fp.read(len(discard)) != discard:
                            raise OSError("Existing file does not match the returned media.")
                        to_skip -= len(discard)
                    if expected_length is not None:
                        expected_length -= start

                remaining = expected_length
                while remaining is None or remaining > 0:
                    read_size = 65536 if remaining is None else min(65536, remaining)
                    buf = resp.read(read_size)
                    if not buf:
                        break
                    fp.write(buf)
                    pos += len(buf)
                    if remaining is not None:
                        remaining -= len(buf)
                    if not quiet:
                        show_progress(pos, total_size, title)

                if remaining:
                    raise OSError("Download ended before reaching the expected size.")
                if remaining == 0 and response_length is None and resp.read(1):
                    fp.truncate(start)
                    raise OSError("Response body exceeded the expected length.")

            if status == 200:
                if pos == 0:
                    raise OSError("The server returned an empty download.")
                break
            if confirmed_size is not None and pos == confirmed_size:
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
        verify=True,
        timeout=timeout,
    )

    suffix = os.path.splitext(output)[1]
    container = suffix.lower()
    audio_codec = audio_res.audio_codec.lower()
    mp4_family = container in (".mp4", ".m4v", ".mov")
    if container == ".webm" and not audio_codec.startswith(("opus", "vorbis")):
        audio_encoder = "libopus"
    elif mp4_family and not audio_codec.startswith(("mp4a", "aac")):
        audio_encoder = "aac"
    else:
        audio_encoder = "copy"

    output_dir = os.path.dirname(os.path.abspath(output))
    with tempfile.TemporaryDirectory(prefix=".aytube-mux-", dir=output_dir) as tmp_dir:
        v_tmp = os.path.join(tmp_dir, f"video.{result.container or 'mp4'}")
        a_tmp = os.path.join(tmp_dir, f"audio.{audio_res.container or 'm4a'}")
        muxed = os.path.join(tmp_dir, f"muxed{suffix}")
        if not quiet:
            print(f"Downloading video ({result.quality})...")
        download_with_resume(result.url, v_tmp, cookies_file, proxy, timeout, title="Video", quiet=quiet)

        if not quiet:
            print(f"Downloading audio ({audio_res.quality})...")
        download_with_resume(audio_res.url, a_tmp, cookies_file, proxy, timeout, title="Audio", quiet=quiet)

        if not quiet:
            print(f"Muxing streams into {output}...")

        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", v_tmp, "-i", a_tmp,
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", audio_encoder,
        ]
        if mp4_family:
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(muxed)
        proc = subprocess.run(cmd, capture_output=True, timeout=300)
        if proc.returncode != 0:
            error = proc.stderr.decode(errors="replace").strip().splitlines()
            raise RuntimeError(f"ffmpeg muxing failed: {' '.join(error[-3:])}")
        os.replace(muxed, output)

    return output


def batch_download(
    urls: list[str] | str,
    quality: str | int | None = None,
    audio_only: bool = False,
    cookies_file: str | None = None,
    proxy: str | None = None,
    output_dir: str | None = None,
    concurrent: int = 1,
    quiet: bool = False,
    timeout: int = 60,
) -> list[tuple[str, bool, Any]]:
    """
    Download multiple YouTube videos sequentially or concurrently.
    """
    if isinstance(urls, str):
        if os.path.isfile(urls):
            with open(urls, "r", encoding="utf-8") as source:
                entries = source.readlines()
        else:
            entries = urls.splitlines()
    else:
        entries = urls
    url_list = [url for entry in entries if (url := entry.strip()) and not url.startswith("#")]

    if not url_list:
        return []

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    results: list[tuple[str, bool, Any]] = []
    output_lock = threading.Lock()
    output_paths: dict[tuple[str, str], str] = {}
    reserved_paths: dict[str, threading.Lock] = {}

    def download_one(target_url: str) -> tuple[str, bool, Any]:
        try:
            from .extractor import get_stream_url

            result = get_stream_url(
                target_url, cookies_file=cookies_file, proxy=proxy, quality=quality,
                audio_only=audio_only, timeout=timeout,
            )
            filename = _download_filename(result, audio_only)
            base_path = os.path.join(output_dir, filename) if output_dir else filename
            key = (result.video_id, base_path)
            with output_lock:
                dest = output_paths.get(key)
                if dest is None:
                    dest = base_path
                    if dest in reserved_paths:
                        stem, suffix = os.path.splitext(base_path)
                        dest = f"{stem} [{result.video_id}]{suffix}"
                        while dest in reserved_paths:
                            stem, suffix = os.path.splitext(dest)
                            dest = f"{stem}_copy{suffix}"
                    output_paths[key] = dest
                    reserved_paths[dest] = threading.Lock()
                path_lock = reserved_paths[dest]
            with path_lock:
                path = download(
                    result, output=dest, cookies_file=cookies_file, proxy=proxy,
                    audio_only=audio_only, quiet=quiet, timeout=timeout,
                )
            return (target_url, True, path)
        except Exception as e:
            return (target_url, False, str(e))

    if concurrent <= 1:
        for i, u in enumerate(url_list, 1):
            if not quiet:
                print(f"\n[{i}/{len(url_list)}] Processing: {u}")
            res = download_one(u)
            results.append(res)
            if not quiet and res[1]:
                print(f"  OK: {res[2]}")
            elif not quiet:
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
