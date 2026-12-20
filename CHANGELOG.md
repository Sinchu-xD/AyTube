# Changelog

All notable changes to `aytube` are documented here.

## [2.2.5] - 2026-12-20

### Added

- Redesigned the docs around an RGB developer console with command presets, a Shell and Python builder, per-command checks, and run history.
- Added an opt-in local playground runner with real CLI output, status, timing, temporary file sizes, and optional cookie-file access. GitHub Pages supports interactive examples and browser service checks.
- Export existing YouTube captions as WebVTT or SRT through `aytube subs` and `download_subtitles()`.

### Fixed

- Update `_find_n_transform_call()` in `aytube/cipher.py` to support optional `var`/`let`/`const` declarations and mixed literal-integer or XOR-encoded arguments (`youtube.player.web_20261215_06_RC00` / `32ecd6ef-tv`), fixing GoogleVideo `403 Forbidden` failures on both `TVHTML5` and `WEB` streams.
- Support YouTube live links and validate video IDs consistently in Python, the CLI and the docs playground.
- Accept command options before or after the target and parse frame-rate suffixes such as `720p60` correctly.
- Ignore expired cookies, isolate cached results across session changes and report missing explicit cookie files.
- Prefer complete player responses and omit unresolved URLs from format listings. Report playback errors when YouTube denies access.
- Reject error documents and invalid byte ranges during verification. Check existing bytes when a server ignores a resume request.
- Parse modern search results and preserve internal `VL` sequences in playlist IDs.
- Use the advertised quality for portrait streams in format selection and listings, with the frame width as a fallback.
- Label saved playground examples, live metadata, browser checks, and real CLI runs distinctly.

## [2.2.4] - 2026-12-13

### Added
- `aytube --version` displays the installed version.
- GitHub Pages documentation in `docs/` with searchable CLI and Python references, copyable examples, troubleshooting, and a changelog.

### Fixed
- Decode signatures and `n` values from the current Web and TV player scripts, and avoid constructing URLs with unresolved signatures.
- Try the next Innertube player profile when a format has no usable URL or fails CDN verification, and refresh cached formats when verification fails.
- Honor exact audio itags, treat CLI `--format` as an exact itag even when the number looks like a resolution, and identify muxed streams accurately.
- Convert incompatible audio tracks when muxing WebM or MP4 and replace the destination only after FFmpeg succeeds.
- Scope download cookies to the request destination, strip credentials during cross-origin redirects, and preserve host-only cookie scope in the browser extension.
- Validate resumed download ranges, report incomplete responses, accept output directories, use container-matching audio extensions, and serialize/disambiguate concurrent batch collisions.
- Apply saved CLI settings, emit valid JSON for empty results, and return nonzero error statuses for unknown commands and failed batches.
- Read subscriber counts from the requested channel's header, fall back to lower-resolution thumbnails when needed, and report download failures in the browser extension.
- Keep cookie exporter icons in source distributions and package only the shipped extension files.

### Testing
- Expanded offline unit, feature, and regression suites (`tests/test_unit.py`, `tests/test_features.py`, `tests/test_regressions.py`).
- Live CLI smoke test (`tests/test_cli.sh`) checks structured JSON output, actual downloads, resume integrity, and batch output.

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
