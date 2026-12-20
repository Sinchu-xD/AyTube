"""
aytube.utils - URL parsing, HTTP fetching, configuration, and helpers.
"""

from __future__ import annotations

import gzip
import hashlib
import http.client
import http.cookiejar
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any

# Regex patterns for YouTube video IDs
_RAW_ID_RE = re.compile(r'^[A-Za-z0-9_-]{11}$')

# Patterns to locate ytInitialPlayerResponse JSON in HTML
_INITIAL_PLAYER_RE = re.compile(
    r'ytInitialPlayerResponse\s*=\s*({.+?})\s*;\s*(?:var\s+meta|</script>|$)',
    re.DOTALL,
)
_FALLBACK_PLAYER_RE = re.compile(
    r'ytInitialPlayerResponse\s*=\s*({.+?})\s*;',
    re.DOTALL,
)

# Common names for exported Netscape cookies
_COOKIE_NAMES = (
    "cookies.txt",
    "cookie.txt",
    "cookies_file",
    "cookies",
    "youtube_cookies.txt",
    "youtube.com_cookies.txt",
)

_DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "identity",
    "Connection": "keep-alive",
}

# Configuration defaults
CONFIG_DIR = os.path.expanduser("~/.config/aytube")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
DEFAULT_CONFIG = {
    "cookies_file": "",
    "proxy": "",
    "default_quality": "best",
    "default_audio_only": False,
    "default_output_dir": ".",
    "default_timeout": 30,
    "verify_streams": True,
}


def extract_video_id(url: str) -> str | None:
    """
    Extract the 11-character YouTube video ID from any format or passthrough raw ID.

    Supports:
        - https://www.youtube.com/watch?v=dQw4w9WgXcQ
        - https://youtu.be/dQw4w9WgXcQ
        - https://www.youtube.com/shorts/dQw4w9WgXcQ
        - https://www.youtube.com/embed/dQw4w9WgXcQ
        - https://www.youtube.com/live/dQw4w9WgXcQ
        - https://www.youtube.com/v/dQw4w9WgXcQ
        - dQw4w9WgXcQ (direct 11-char ID)
    """
    if not url:
        return None
    url = url.strip()

    if _RAW_ID_RE.fullmatch(url):
        return url

    try:
        parsed = urllib.parse.urlsplit(url if "://" in url or url.startswith("//") else "//" + url)
        host = parsed.hostname
        if parsed.scheme not in ("", "http", "https") or parsed.username is not None:
            return None
        parts = parsed.path.strip("/").split("/")
        if host in {"youtu.be", "www.youtu.be"} and len(parts) == 1:
            candidate = parts[0]
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                      "youtube-nocookie.com", "www.youtube-nocookie.com"}:
            if parts == ["watch"]:
                candidate = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in {"v", "embed", "shorts", "live"}:
                candidate = parts[1]
            else:
                return None
        else:
            return None
    except ValueError:
        return None
    return candidate if _RAW_ID_RE.fullmatch(candidate) else None


def _require_video_id(url: str) -> str:
    video_id = extract_video_id(url)
    if not video_id:
        raise ValueError(f"Could not extract video ID from URL: {url}")
    return video_id


def find_cookies_path(cookies_file: str | None = None) -> str | None:
    """
    Locate valid cookies file from argument, environment, config, or standard locations.
    """
    if cookies_file:
        if not os.path.isfile(cookies_file) or not os.path.getsize(cookies_file):
            raise ValueError("The specified cookie file is missing or empty.")
        return os.path.abspath(cookies_file)

    for env_var in ("AYTUBE_COOKIES_FILE", "YOUTUBE_COOKIES_FILE", "AYTG_COOKIES_FILE"):
        env_path = os.environ.get(env_var, "").strip()
        if env_path and os.path.isfile(env_path) and os.path.getsize(env_path) > 0:
            return os.path.abspath(env_path)

    cfg = load_config()
    cfg_cookie = cfg.get("cookies_file")
    if cfg_cookie and os.path.isfile(cfg_cookie) and os.path.getsize(cfg_cookie) > 0:
        return os.path.abspath(cfg_cookie)

    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    search_dirs = [
        os.getcwd(),
        os.path.join(pkg_dir, ".."),
        CONFIG_DIR,
        os.path.expanduser("~"),
    ]

    for d in search_dirs:
        for name in _COOKIE_NAMES:
            candidate = os.path.normpath(os.path.join(d, name))
            if os.path.isfile(candidate) and os.path.getsize(candidate) > 0:
                return candidate
    return None


def _load_cookie_jar(path: str) -> http.cookiejar.MozillaCookieJar:
    policy = http.cookiejar.DefaultCookiePolicy(
        strict_ns_domain=http.cookiejar.DefaultCookiePolicy.DomainStrictNonDomain,
    )
    jar = http.cookiejar.MozillaCookieJar(policy=policy)
    try:
        jar.load(path, ignore_discard=True, ignore_expires=True)
    except (OSError, ValueError):
        raise ValueError("Could not load the Netscape cookie file.") from None
    # Netscape exporters use either zero or a blank expiry for session cookies.
    for cookie in jar:
        if cookie.expires == 0:
            cookie.expires = None
            cookie.discard = True
    jar.clear_expired_cookies()
    return jar


def load_cookie_data(cookies_file: str | None = None) -> tuple[str, str, str | None]:
    """Return currently valid cookies for requests to the YouTube site root."""
    cf = find_cookies_path(cookies_file)
    if not cf:
        return "", "", None
    cj = _load_cookie_jar(cf)
    pairs: list[str] = []
    cmap: dict[str, str] = {}
    for c in cj:
        if c.value and c.path == "/" and c.domain in {".youtube.com", "www.youtube.com", ".www.youtube.com"}:
            cmap[c.name] = c.value
            pairs.append(f"{c.name}={c.value}")

    cookie_hdr = "; ".join(pairs)
    sapisid = (
        cmap.get("SAPISID")
        or cmap.get("__Secure-3PAPISID")
        or cmap.get("__Secure-1PAPISID")
        or ""
    )
    visitor_id = cmap.get("VISITOR_INFO1_LIVE")
    return cookie_hdr, sapisid, visitor_id


def _cookie_cache_key(cookies_file: str | None) -> str:
    """Keep results separate across session changes, including cookie expiry."""
    header, _, _ = load_cookie_data(cookies_file)
    return hashlib.sha256(header.encode()).hexdigest() if header else ""


def build_sapisidhash(sapisid: str, origin: str = "https://www.youtube.com") -> str:
    """Compute YouTube SAPISIDHASH Authorization header value."""
    if not sapisid:
        return ""
    ts = str(int(time.time()))
    digest = hashlib.sha1(f"{ts} {sapisid} {origin}".encode("utf-8")).hexdigest()
    return f"SAPISIDHASH {ts}_{digest}"


def _create_ipv4_first_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Create TCP connection preferring IPv4 (AF_INET) before IPv6."""
    host, port = address
    err = None
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            infos = socket.getaddrinfo(host, port, family, socket.SOCK_STREAM)
        except OSError as exc:
            err = exc
            continue
        for af, socktype, proto, _, sa in infos:
            sock = None
            try:
                sock = socket.socket(af, socktype, proto)
                if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                    sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(sa)
                return sock
            except OSError as exc:
                err = exc
                if sock is not None:
                    sock.close()
    if err is not None:
        raise err
    raise OSError(f"getaddrinfo returns an empty list for {address}")


class _IPv4HTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _create_ipv4_first_connection


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _create_ipv4_first_connection


class _IPv4HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_IPv4HTTPConnection, req)


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext | None = None):
        super().__init__(context=context)

    def https_open(self, req):
        return self.do_open(_IPv4HTTPSConnection, req, context=self._context)


_ORIGIN_HEADERS = {
    "authorization", "cookie", "cookie2", "host", "origin", "proxy-authorization", "referer",
    "x-goog-authuser", "x-goog-visitor-id", "x-origin", "x-potoken",
}


def _http_origin(url: str) -> tuple[str, str, int]:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Expected an HTTP or HTTPS URL with a hostname.")
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.scheme, parsed.hostname, port


class _OriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and _http_origin(req.full_url) != _http_origin(newurl):
            for name in tuple(redirected.headers):
                if name.lower() in _ORIGIN_HEADERS:
                    redirected.remove_header(name)
        return redirected


def build_opener(cookies_file: str | None = None, proxy: str | None = None) -> urllib.request.OpenerDirector:
    """
    Build a standard urllib OpenerDirector with IPv4 preference, cookie jar, and proxy support.
    """
    handlers: list[Any] = [_IPv4HTTPHandler(), _IPv4HTTPSHandler(), _OriginRedirectHandler()]
    cf = find_cookies_path(cookies_file)
    if cf:
        handlers.append(urllib.request.HTTPCookieProcessor(_load_cookie_jar(cf)))

    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))

    return urllib.request.build_opener(*handlers)


_TLS_CTX = ssl.create_default_context()
_THREAD_CONNS = threading.local()


def _get_thread_pool() -> dict[tuple[str, str], http.client.HTTPConnection]:
    pool = getattr(_THREAD_CONNS, "conns", None)
    if pool is None:
        pool = {}
        _THREAD_CONNS.conns = pool
    return pool


def _close_thread_conn(key: tuple[str, str]) -> None:
    pool = _get_thread_pool()
    conn = pool.pop(key, None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def close_http_connections() -> None:
    """Close keep-alive HTTP connections cached on the current thread."""
    pool = getattr(_THREAD_CONNS, "conns", None)
    if not pool:
        return
    for conn in list(pool.values()):
        try:
            conn.close()
        except Exception:
            pass
    pool.clear()


def _decompress_body(payload: bytes, resp_hdrs: dict[str, str]) -> bytes:
    enc = resp_hdrs.get("content-encoding", "").lower().strip()
    if enc == "gzip":
        try:
            return gzip.decompress(payload)
        except Exception:
            return payload
    if enc == "deflate":
        try:
            return zlib.decompress(payload)
        except Exception:
            return payload
    return payload


def http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> tuple[int, dict[str, str], bytes]:
    """
    Perform an HTTP/HTTPS request using per-thread IPv4 keep-alive connections
    when no proxy is configured, with gzip decompression and auto-reconnect.
    """
    req_headers = dict(headers or {})
    req_headers.setdefault("Accept-Encoding", "gzip")
    origin = _http_origin(url)

    if proxy:
        opener = build_opener(cookies_file, proxy)
        req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
        with opener.open(req, timeout=timeout) as resp:
            status = resp.getcode()
            resp_hdrs = {k.lower(): v for k, v in resp.headers.items()}
            payload = _decompress_body(resp.read(), resp_hdrs)
        return status, resp_hdrs, payload

    current_url = url
    current_method = method
    current_body = body

    for _redirect in range(4):
        parsed = urllib.parse.urlparse(current_url)
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        key = (scheme, netloc)
        pool = _get_thread_pool()

        send_headers = dict(req_headers)
        send_headers.setdefault("Connection", "keep-alive")

        last_exc: Exception | None = None
        for attempt in range(2):
            conn = pool.get(key)
            if conn is None or conn.sock is None:
                if conn is not None:
                    _close_thread_conn(key)
                if scheme == "https":
                    conn = _IPv4HTTPSConnection(netloc, timeout=timeout, context=_TLS_CTX)
                else:
                    conn = _IPv4HTTPConnection(netloc, timeout=timeout)
                pool[key] = conn
            else:
                conn.timeout = timeout

            try:
                conn.request(current_method, path, body=current_body, headers=send_headers)
                resp = conn.getresponse()
                status = resp.status
                resp_hdrs = {k.lower(): v for k, v in resp.getheaders()}
                payload = _decompress_body(resp.read(), resp_hdrs)
                if resp.will_close or resp_hdrs.get("connection", "").lower() == "close":
                    _close_thread_conn(key)
                break
            except (http.client.HTTPException, OSError) as exc:
                last_exc = exc
                _close_thread_conn(key)
                if attempt == 0:
                    continue
                # Fallback to fresh urllib opener on second failure
                opener = build_opener(cookies_file, proxy)
                req = urllib.request.Request(
                    current_url, data=current_body, headers=req_headers, method=current_method
                )
                with opener.open(req, timeout=timeout) as uresp:
                    ur_hdrs = {k.lower(): v for k, v in uresp.headers.items()}
                    return uresp.getcode(), ur_hdrs, _decompress_body(uresp.read(), ur_hdrs)
        else:
            if last_exc:
                raise last_exc

        if status in (301, 302, 303, 307, 308) and resp_hdrs.get("location"):
            current_url = urllib.parse.urljoin(current_url, resp_hdrs["location"])
            next_origin = _http_origin(current_url)
            if next_origin != origin:
                req_headers = {
                    name: value for name, value in req_headers.items()
                    if name.lower() not in _ORIGIN_HEADERS
                }
            origin = next_origin
            if (status in (301, 302) and current_method == "POST") or (
                status == 303 and current_method != "HEAD"
            ):
                current_method = "GET"
                current_body = None
                req_headers = {
                    name: value for name, value in req_headers.items()
                    if name.lower() not in {"content-length", "content-type", "transfer-encoding"}
                }
            continue

        if status >= 400:
            raise urllib.error.HTTPError(current_url, status, "", resp_hdrs, None)
        return status, resp_hdrs, payload

    raise RuntimeError(f"Too many redirects fetching {url}")


def detect_bot_challenge(html: str) -> bool:
    """Check if YouTube returned a bot verification / captcha response."""
    if "Sign in to confirm you're not a bot" in html:
        return True
    if 'id="captcha"' in html or "/Captcha" in html:
        return True
    return False


def fetch_page(
    video_id: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> str:
    """
    Fetch the watch page HTML with exponential backoff on rate-limits.
    """
    if video_id.startswith(("http://", "https://")):
        url = video_id
    else:
        url = f"https://www.youtube.com/watch?v={video_id}"

    attempts: list[str | None] = []
    if _http_origin(url) == ("https", "www.youtube.com", 443):
        cf = find_cookies_path(cookies_file)
        if cf:
            attempts.append(cf)
    attempts.append(None)

    last_exc: Exception | None = None
    for i, c_path in enumerate(attempts):
        if i > 0:
            time.sleep(min(2 ** i, 8))
        try:
            hdrs = dict(_DEFAULT_HEADERS)
            hdrs["Accept-Encoding"] = "gzip"
            if c_path:
                c_hdr, _, _ = load_cookie_data(c_path)
                if c_hdr:
                    hdrs["Cookie"] = c_hdr
            _, _, raw = http_request(
                url, headers=hdrs, cookies_file=c_path, proxy=proxy, timeout=timeout
            )
            html = raw.decode("utf-8", errors="replace")

            if detect_bot_challenge(html):
                last_exc = RuntimeError(
                    "YouTube returned a bot verification challenge. "
                    "Provide a valid Netscape cookies.txt file."
                )
                continue
            return html
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code == 429:
                wait_time = min(2 ** (i + 2), 30)
                print(f"  Rate-limited (429), retrying in {wait_time}s...", file=sys.stderr)
                time.sleep(wait_time)
                continue
            if exc.code not in (403, 503):
                raise
        except urllib.error.URLError as exc:
            last_exc = exc

    if last_exc:
        if isinstance(last_exc, urllib.error.HTTPError) and last_exc.code == 429:
            raise ValueError(
                "Rate-limited by YouTube (HTTP 429). Use a proxy or cookies_file."
            ) from last_exc
        raise last_exc

    raise RuntimeError("Failed to fetch YouTube page.")


def get_player_response(html: str) -> dict:
    """
    Extract ytInitialPlayerResponse JSON object from HTML.
    """
    m = _INITIAL_PLAYER_RE.search(html) or _FALLBACK_PLAYER_RE.search(html)
    if not m:
        raise RuntimeError(
            "Could not find ytInitialPlayerResponse in page HTML. "
            "YouTube page structure may have changed."
        )

    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed to parse ytInitialPlayerResponse: {exc}") from exc


def extract_player_js_url(html: str) -> str:
    """Extract player JS URL from watch or TV page HTML."""
    m = re.search(r'"jsUrl"\s*:\s*"(/s/player/[^"]+\.js)"', html)
    if m:
        return "https://www.youtube.com" + m.group(1)

    m = re.search(r'["\'](/s/player/[^"\']+/[a-zA-Z0-9_-]+\.js)["\']', html)
    if m:
        return "https://www.youtube.com" + m.group(1)

    m = re.search(r'(/s/player/[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*\.js)', html)
    if m:
        return "https://www.youtube.com" + m.group(1)

    raise RuntimeError("Could not find player JS URL in YouTube watch page.")


_PLAYER_JS_CACHE: dict[str, str] = {}


def fetch_player_js(
    player_js_url: str,
    cookies_file: str | None = None,
    proxy: str | None = None,
    timeout: int = 30,
) -> str:
    """Fetch player JavaScript code (cached in memory per URL)."""
    cached = _PLAYER_JS_CACHE.get(player_js_url)
    if cached:
        return cached
    headers = {
        **_DEFAULT_HEADERS,
        "Accept": "*/*",
        "Accept-Encoding": "gzip",
        "Referer": "https://www.youtube.com/",
    }
    _, _, raw = http_request(
        player_js_url, headers=headers, cookies_file=cookies_file, proxy=proxy, timeout=timeout
    )
    code = raw.decode("utf-8", errors="replace")
    if code:
        _PLAYER_JS_CACHE[player_js_url] = code
    return code


# Config management

def load_config() -> dict:
    """Load settings from ~/.config/aytube/config.json with default fallbacks."""
    if not os.path.isfile(CONFIG_FILE):
        return dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        merged = dict(DEFAULT_CONFIG)
        if isinstance(data, dict):
            merged.update(data)
        return merged
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_CONFIG)


def save_config(config: dict) -> str:
    """Save configuration to disk."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    merged = dict(DEFAULT_CONFIG)
    merged.update(config)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)
    return CONFIG_FILE


def get_config(key: str, default: Any = None) -> Any:
    """Get single configuration key."""
    return load_config().get(key, default)


def set_config(key: str, value: Any) -> dict:
    """Set single configuration key and save."""
    cfg = load_config()
    cfg[key] = value
    save_config(cfg)
    return cfg


def show_config():
    """Print current configuration to stdout."""
    print("aytube configuration:")
    for k, v in load_config().items():
        print(f"  {k}: {v}")


def setup_wizard():
    """Interactive CLI setup for user settings."""
    cfg = load_config()
    print("=" * 45)
    print("  aytube Interactive Setup")
    print("=" * 45)

    c_path = input(f"Cookies file path [{cfg.get('cookies_file')}]: ").strip()
    if c_path:
        cfg["cookies_file"] = c_path

    proxy = input(f"Default proxy [{cfg.get('proxy')}]: ").strip()
    if proxy:
        cfg["proxy"] = proxy

    q = input(f"Default quality [{cfg.get('default_quality')}]: ").strip()
    if q:
        cfg["default_quality"] = q

    path = save_config(cfg)
    print(f"\nConfiguration saved to: {path}")


# String and formatting helpers

def _output_path(output: str | None, filename: str) -> str:
    if not output:
        return filename
    path = os.fspath(output)
    if os.path.isdir(path) or path.endswith(os.sep):
        os.makedirs(path, exist_ok=True)
        return os.path.join(path, filename)
    return path


def safe_filename(name: str, max_len: int = 100) -> str:
    """Sanitize arbitrary video titles for use as filesystem file names."""
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = re.sub(r"\s+", " ", name).strip()
    if len(name) > max_len:
        name = name[:max_len].rstrip()
    return name or "video"


def show_progress(downloaded: int, total: int, title: str = ""):
    """Render a clean single-line download progress bar."""
    if total > 0:
        pct = (downloaded / total) * 100
        bar_len = 30
        filled = int(bar_len * downloaded / total)
        bar = "█" * filled + "░" * (bar_len - filled)
        d_mb = downloaded / 1024 / 1024
        t_mb = total / 1024 / 1024
        t_disp = f" - {title[:20]}" if title else ""
        sys.stdout.write(f"\r  [{bar}] {pct:5.1f}% ({d_mb:5.1f}/{t_mb:5.1f}MB){t_disp}")
    else:
        d_mb = downloaded / 1024 / 1024
        sys.stdout.write(f"\r  {d_mb:6.1f} MB downloaded...")
    sys.stdout.flush()


def format_duration(seconds: int | float) -> str:
    """Format duration in seconds to MM:SS or HH:MM:SS."""
    sec = int(seconds or 0)
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
