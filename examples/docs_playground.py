"""Serve the AyTube docs and an opt-in, loopback-only CLI playground."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aytube import __version__

DEFAULT_VIDEO = "dQw4w9WgXcQ"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
MEDIA = {"get", "download", "resume", "batch"}
JSON_COMMANDS = {"get", "list", "info", "subs", "search", "chapters", "related", "batch"}
CONFIG_COMMANDS = {"setup", "show", "help", "version"}
COMMANDS = MEDIA | JSON_COMMANDS | CONFIG_COMMANDS | {"thumb"}
TRANSFER_COMMANDS = {"download", "resume", "batch"}
QUALITIES = {"best", "2160p", "1440p", "1080p", "720p", "480p", "360p", "high", "medium", "low"}
RUN_LOCK = Lock()
MAX_REQUEST = 4096
MAX_STDOUT_BYTES = 1024 * 1024
MAX_STDERR_BYTES = 64 * 1024

# The child uses the same CLI entry point as the installed command. It only
# reads configuration and writes files inside the scratch directory.
CHILD = """
import os
import sys
from pathlib import Path
from urllib.request import Request

checkout = sys.argv.pop(1)
cookie_path = sys.argv.pop(1)
sys.path.insert(0, checkout)
from aytube import get_stream_url, utils
from aytube.__main__ import build_parser, main
from aytube.downloader import _STREAM_HEADERS

scratch = Path.cwd()
utils.CONFIG_DIR = str(scratch / "config")
utils.CONFIG_FILE = str(scratch / "config" / "config.json")
utils.save_config({"default_timeout": 12})
cookies = scratch / "runner-cookies.txt"
try:
    cookie_data = Path(cookie_path).read_bytes() if cookie_path else b"# Netscape HTTP Cookie File\\n"
    if not cookie_data.strip():
        sys.exit("Error: The runner cookie file is empty.")
    cookies.write_bytes(cookie_data)
except OSError:
    sys.exit("Error: Could not read or prepare the runner cookie file.")
os.environ["AYTUBE_COOKIES_FILE"] = str(cookies)

def seed_partial_download():
    args = build_parser().parse_args()
    stream = get_stream_url(
        args.url, quality=args.format if args.format is not None else args.quality,
        audio_only=args.audio, verify=not args.no_verify, timeout=12,
    )
    request = Request(stream.url, headers={**_STREAM_HEADERS, "Range": "bytes=0-1023"})
    with utils.build_opener().open(request, timeout=12) as response:
        prefix = response.read(1024)
    if not prefix:
        raise RuntimeError("The selected stream did not return bytes to resume.")
    Path(args.output).write_bytes(prefix)
    print(f"Prepared a {len(prefix)}-byte partial file for the resume check.", flush=True)

if sys.argv[1] == "resume":
    try:
        seed_partial_download()
    except (OSError, RuntimeError, ValueError) as error:
        if "--verbose" in sys.argv:
            raise
        sys.exit(f"Error: {error}")

main()
"""


def video_id(value: str) -> str:
    if VIDEO_ID.fullmatch(value):
        return value
    url = urlsplit(value)
    if url.scheme not in {"https", "http"} or url.username is not None or url.password is not None:
        raise ValueError("Enter a YouTube video ID or URL.")
    host = url.hostname
    parts = url.path.strip("/").split("/")
    if host == "youtu.be" and len(parts) == 1:
        candidate = parts[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parts == ["watch"]:
            candidate = parse_qs(url.query).get("v", [""])[0]
        elif len(parts) == 2 and parts[0] in {"embed", "shorts", "live", "v"}:
            candidate = parts[1]
        else:
            candidate = ""
    else:
        candidate = ""
    if not VIDEO_ID.fullmatch(candidate):
        raise ValueError("Enter a YouTube video ID or URL.")
    return candidate


def bounded_int(value, minimum: int, maximum: int, label: str) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer from {minimum} to {maximum}.")
    return value


def build_args(payload: dict, scratch: Path) -> list[str]:
    if not isinstance(payload, dict):
        raise ValueError("Expected a command object.")
    command = payload.get("command")
    if not isinstance(command, str) or command not in COMMANDS:
        raise ValueError("Choose a documented AyTube command.")
    if command in {"help", "version"}:
        return [f"--{command}"]
    args = [command]
    if command in CONFIG_COMMANDS:
        return args

    target = payload.get("target", DEFAULT_VIDEO)
    if not isinstance(target, str) or not target.strip() or len(target) > 1200:
        raise ValueError("Enter a video, search query, or a list of up to three videos.")
    target = target.strip()
    if command == "search":
        if len(target) > 180:
            raise ValueError("Use a search query under 180 characters.")
        # The option terminator makes dash-prefixed search queries positional.
        search_target = target
    elif command == "batch":
        entries = [entry.strip() for entry in re.split(r"[,\n]", target) if entry.strip()]
        if not 1 <= len(entries) <= 3:
            raise ValueError("Use up to three comma-separated video IDs or URLs for a batch check.")
        ids = [video_id(entry) for entry in entries]
        (scratch / "urls.txt").write_text("\n".join(ids) + "\n", encoding="utf-8")
        args.append("urls.txt")
    else:
        args.append(video_id(target))

    if command in MEDIA:
        itag = payload.get("itag")
        quality = payload.get("quality", "")
        if itag is not None:
            args.extend(["--format", str(bounded_int(itag, 1, 9999, "Itag"))])
        elif isinstance(quality, str) and quality in QUALITIES:
            args.extend(["--quality", quality])
        elif quality != "":
            raise ValueError("Choose an available quality preset.")
        elif command in TRANSFER_COMMANDS:
            args.extend(["--format", "140" if payload.get("audio") is True else "18"])

    if command in MEDIA | {"list"} and payload.get("audio") is True:
        args.append("--audio")
    if command in {"get", "resume"} and payload.get("noVerify") is True:
        args.append("--no-verify")
    if command in JSON_COMMANDS and payload.get("json") is True:
        args.append("--json")
    if command in {"search", "related"}:
        args.extend(["--max-results", str(bounded_int(payload.get("limit", 5), 1, 50, "Result limit"))])
    if command == "batch":
        args.extend(["--concurrent", str(bounded_int(payload.get("workers", 2), 1, 3, "Worker count"))])
    output = {"download": "downloads/", "resume": "resumed-stream", "batch": "downloads/", "thumb": "thumbnail.jpg"}
    if command in output:
        args.extend(["--output", output[command]])
        if payload.get("quiet") is True:
            args.append("--quiet")
    if payload.get("verbose") is True:
        args.append("--verbose")
    if command == "search":
        # argparse expects both positional arguments after the options in this case.
        args = [*args[1:], "--", command, search_target]
    return args


def read_output(path: Path, limit: int) -> str:
    with path.open("rb") as stream:
        content = stream.read(limit + 1)
    output = content[:limit].decode("utf-8", errors="replace")
    return output if len(content) <= limit else output + f"\n[Output clipped after {limit:,} bytes.]"


def run_command(payload: dict, cookies_file: Path | None = None) -> dict:
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="aytube-docs-") as folder:
        scratch = Path(folder)
        args = build_args(payload, scratch)
        stdout_path = scratch / "stdout.txt"
        stderr_path = scratch / "stderr.txt"
        timeout = 150 if payload["command"] in TRANSFER_COMMANDS else 45
        with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
            try:
                result = subprocess.run(
                    [sys.executable, "-c", CHILD, str(ROOT), str(cookies_file or ""), *args],
                    cwd=scratch, input=b"\n\n\n", stdout=stdout, stderr=stderr,
                    timeout=timeout, check=False,
                )
                returncode = result.returncode
                timeout_message = ""
            except subprocess.TimeoutExpired:
                returncode = 124
                timeout_message = f"\nThe command exceeded its {timeout}-second time limit."
        output_files = [
            {"name": path.relative_to(scratch).as_posix(), "bytes": path.stat().st_size}
            for path in sorted(scratch.rglob("*"))
            if path.is_file() and (path.parent.name == "downloads" or path.name in {"thumbnail.jpg", "resumed-stream"})
        ]
        return {
            "source": "local-cli",
            "argv": ["aytube", *args],
            "stdout": read_output(stdout_path, MAX_STDOUT_BYTES),
            "stderr": read_output(stderr_path, MAX_STDERR_BYTES) + timeout_message,
            "exitCode": returncode,
            "elapsedMs": round((time.monotonic() - start) * 1000),
            "files": output_files,
        }


class PlaygroundHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, cookies_file: Path | None = None, **kwargs):
        self.cookies_file = cookies_file
        super().__init__(*args, **kwargs)

    def local_request(self) -> bool:
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def json_response(self, data, status=HTTPStatus.OK):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local_request():
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if self.path == "/api/playground/status":
            self.json_response({
                "source": "local-cli", "version": __version__,
                "node": shutil.which("node") is not None,
                "ffmpeg": shutil.which("ffmpeg") is not None,
                "cookiesEnabled": self.cookies_file is not None,
            })
        else:
            super().do_GET()

    def send_head(self):
        path = urlsplit(self.path).path
        if not self.local_request() or path not in {"/", "/index.html", "/styles.css", "/docs.js", "/playground.js"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return None
        return super().send_head()

    def do_POST(self):
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if self.path != "/api/playground/run":
            self.json_response({"error": "Unknown playground endpoint."}, HTTPStatus.NOT_FOUND)
            return
        if not self.local_request() or self.headers.get("Origin") != origin:
            self.json_response({"error": "Open this playground on its local address."}, HTTPStatus.FORBIDDEN)
            return
        if self.headers.get_content_type() != "application/json":
            self.json_response({"error": "Expected JSON input."}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MAX_REQUEST:
                raise ValueError
            payload = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError):
            self.json_response({"error": "Invalid playground request."}, HTTPStatus.BAD_REQUEST)
            return
        if not RUN_LOCK.acquire(blocking=False):
            self.json_response({"error": "A command is running. Wait for it to finish."}, HTTPStatus.CONFLICT)
            return
        try:
            answer = run_command(payload, self.cookies_file)
        except ValueError as error:
            self.json_response({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            return
        except OSError:
            self.json_response({"error": "Could not start the local CLI or write its temporary files."}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        finally:
            RUN_LOCK.release()
        self.json_response(answer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cookies", type=Path, metavar="FILE", help="Use a local Netscape cookie file for CLI checks")
    options = parser.parse_args()
    if not 0 <= options.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    cookies_file = options.cookies.expanduser().resolve() if options.cookies else None
    if cookies_file and not cookies_file.is_file():
        parser.error("--cookies requires an existing Netscape cookie file")
    handler = partial(PlaygroundHandler, directory=ROOT / "docs", cookies_file=cookies_file)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", options.port), handler)
    except OSError as error:
        parser.exit(1, f"Could not start the AyTube playground on 127.0.0.1:{options.port}: {error}\n")
    with server:
        print(f"AyTube docs playground: http://127.0.0.1:{server.server_port}/#playground", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
