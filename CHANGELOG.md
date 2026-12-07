# Changelog

All notable changes to `aytube` are documented here.

## [2.2.3] - 2026-12-07

### Improved
- **Gzip & Keep-Alive Everywhere:** Added `Accept-Encoding: gzip` + stdlib `zlib` decompression in `http_request()`, switched `fetch_page()` and `fetch_player_js()` (with `_PLAYER_JS_CACHE`) to keep-alive sockets, and removed HTML watch scraping from hot metadata/caption/search paths.
- **Fast Search (`MWEB` + Shared Parser):** Switched `search()` to lightweight unauthenticated `MWEB` `/youtubei/v1/search` JSON (~116 KB vs ~1.9 MB personalized `WEB`, ~354-427 ms uncached, `0.005 ms` cached), falling back to `WEB` Innertube and HTML `/results`.
- **Faster Metadata, Chapters, Related & Playlists:** Switched `get_metadata()` and `list_subtitles()` to shared `_META_CACHE` keep-alive Innertube `/player` (~318 ms cold), `get_chapters()` and `get_related_videos()` to shared `_NEXT_CACHE` + `MWEB` `/next` (`fetch_next_response`), and added TTL caches for `get_channel_info()` and `fetch_playlist()`.

## [2.2.2] - 2026-12-07

### Improved
- **Stdlib Keep-Alive HTTPS Pool:** Added per-thread IPv4 keep-alive connections (`http_request()`) with automatic socket eviction and reconnect on `RemoteDisconnected` / transient errors, cutting extraction latency to ~215–245 ms without external libraries.
- **Self-Healing Warm Node Worker:** Reuses a lock-guarded `vm.createContext` Node worker across calls and auto-regenerates missing cache files or respawns crashed workers (with one-shot fallback).
- **Parallel oEmbed Prefetch & 403 Polling:** Overlaps `/oembed` title fetch with authenticated `TVHTML5` `/player` calls, switches GoogleVideo `403` activation retries to `[0.7, 0.8, 0.9, 1.0, 1.1]`s steps, and adds `--no-verify` to `aytube get`.

## [2.2.1] - 2026-12-07

### Fixed
- **TVHTML5 & Cookie Auth:** Added `SAPISIDHASH` authorization headers, `TVHTML5` `signatureTimestamp` caching, and `AYTUBE_COOKIES_FILE` / `YOUTUBE_COOKIES_FILE` env var support so music videos and age-restricted streams work reliably with cookies.
- **Signature & `n` Deciphering:** Replaced broken legacy cipher handling with self-contained runtime extraction for YouTube's `tv-player-ias.js` (`sig` + `n`) and Web `base.js` (`vm` d-table ops), cached under `~/.cache/aytube/`.
- **Download Throughput:** Switched `download_with_resume()` and `_download_file()` to bounded 2 MB HTTP `Range` chunks, eliminating un-ranged stream throttling (~78 KB/s -> full CDN speed) and retrying on GoogleVideo 403 activation delays.
- **IPv4 Consistency:** Added scoped IPv4-first socket handlers in `build_opener()` to avoid IPv6 bot blocks and CDN IP mismatches.
- **Playlist, Related & Chapters:** Added `lockupViewModel` parsing to `fetch_playlist()`, recursive `itemSectionRenderer` traversal to `fetch_related()`, and `chapterRenderer` extraction from `ytInitialData` in `get_chapters()`.
- **Verification Fallback:** `verify_stream()` now retries once after 2.8s on GoogleVideo 403, and `get_stream_url()` falls back to HTML scraping if Innertube verification fails.

## [2.2.0] - 2026-10-28

### Changed
- Reorganized the package into modular files (`utils.py`, `stream.py`, `extractor.py`, `cipher.py`, `downloader.py`, `metadata.py`, `innertube.py`, `search.py`, `__main__.py`).
- Added offline unit tests, live stream tests, CLI integration tests, and runnable examples.
- Added 1-click YouTube cookie exporter extension in `extension/`.

## [2.1.0] - 2025-09-03

### Added
- In-memory per-video format cache (5 min TTL) in `get_stream_url()`.
- Retry backoff for YouTube rate limits (429/403/503) and Innertube fallback.

## [2.0.0] - 2025-01-15

### Added
- Pure stdlib YouTube stream extractor and CLI (`get`, `list`, `download`, `info`, `search`, `batch`, `resume`).
- Netscape `cookies.txt` auto-discovery and HTTP/HTTPS proxy support.
