<div align="center">

<a href="https://github.com/Sinchu-xD/AyTube">
  <img src="assets/banner.svg" alt="AyTube - Pure-Stdlib YouTube Stream Extractor &amp; Range Downloader" width="100%"/>
</a>

<br/>

<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/pypi/v/aytube?style=flat-square&logo=pypi&logoColor=white&color=ef4444" alt="PyPI Version"/></a>
<a href="https://pepy.tech/projects/aytube"><img src="https://img.shields.io/pepy/dt/aytube?style=flat-square&logo=pypi&logoColor=white&label=Total%20Downloads&color=f59e0b" alt="Total Downloads"/></a>
<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/pypi/dm/aytube?style=flat-square&label=Monthly&color=fb7185" alt="Monthly Downloads"/></a>
<a href="https://github.com/Sinchu-xD/AyTube"><img src="https://img.shields.io/github/stars/Sinchu-xD/AyTube?style=flat-square&logo=github&color=10b981" alt="GitHub Stars"/></a>
<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/pypi/pyversions/aytube?style=flat-square&logo=python&logoColor=white&color=38bdf8" alt="Python Versions"/></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-a78bfa?style=flat-square" alt="MIT License"/></a>

<p>
  <sub>
    <a href="#install">Install</a> &middot;
    <a href="#quick-start">Quick Start</a> &middot;
    <a href="#pipeline">Pipeline</a> &middot;
    <a href="#cli">CLI</a> &middot;
    <a href="#cookies">Cookies &amp; Extension</a> &middot;
    <a href="#formats">Formats</a> &middot;
    <a href="#tests">Tests</a>
  </sub>
</p>

</div>

<div align="center">
  <img src="assets/features.svg" alt="AyTube Feature Cards" width="100%"/>
</div>

<a id="install"></a>

## Install

`aytube` runs on Python 3.10+ using only the standard library (zero pip dependencies). `node` is optional for deciphering obfuscated player signatures, and `ffmpeg` is optional for muxing 1080p/4K video with audio.

```bash
pip install -U aytube
```

Or install from source:

```bash
git clone https://github.com/Sinchu-xD/AyTube.git
cd AyTube
pip install -e .
```

---

<a id="quick-start"></a>

## Quick Start

```python
from aytube import download, get_stream_url, search

# Resolve direct CDN stream URL (supports 4K, 1080p, 720p, 480p, 360p)
video = get_stream_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ", quality="1080p")
print(video.title, video.quality, video.size)
print(video.url)

# High-bitrate audio (Opus / AAC)
audio = get_stream_url("dQw4w9WgXcQ", audio_only=True, quality="high")

# Download using 2 MB Range chunks (auto-muxes audio for 1080p/4K when ffmpeg is installed)
download("https://www.youtube.com/watch?v=dQw4w9WgXcQ", quality="1080p", output="video.mp4")
download("https://www.youtube.com/watch?v=dQw4w9WgXcQ", audio_only=True, output="audio.m4a")

# Search YouTube
hits = search("lofi hip hop", max_results=5)
```

<details>
<summary><strong>Metadata, Subtitles, Chapters, Playlists &amp; Related Videos</strong></summary>

```python
from aytube import (
    get_channel_info,
    get_chapters,
    get_metadata,
    get_related_videos,
    list_formats,
    list_playlist,
    list_subtitles,
)

meta = get_metadata("dQw4w9WgXcQ")
formats = list_formats("dQw4w9WgXcQ")
subs = list_subtitles("dQw4w9WgXcQ")
chapters = get_chapters("rfscVS0vtbw")
related = get_related_videos("dQw4w9WgXcQ", max_results=10)
playlist = list_playlist("https://www.youtube.com/playlist?list=PLMC9KNkIncKtPzgY-5rmhvj7fax8fdxoj")
channel = get_channel_info("@RickAstleyYT")
```

</details>

<details>
<summary><strong>Comparison with pytube and yt-dlp</strong></summary>

| Feature | `aytube` | `pytube` | `yt-dlp` |
|:---|:---:|:---:|:---:|
| **Python Dependencies** | `0` (Stdlib only) | `0` | Multiple + external solver |
| **Package Footprint** | `< 80 KB` | `~100 KB` | `~15+ MB` |
| **TVHTML5 + SAPISIDHASH Auth** | Built-in | No | Yes |
| **Bounded Range Downloads** | 2 MB chunks | Single stream | Fragmented |
| **Cookie Auto-Discovery** | Automatic | No | Manual `--cookies` |
| **403 URL Activation Retry** | Built-in | No | Manual retries |
| **FFmpeg Auto-Mux (1080p/4K)** | Built-in | No | Built-in |
| **1-Click Cookie Extension** | Bundled in `extension/` | No | Separate extensions |

</details>

---

<a id="pipeline"></a>

## How Extraction Works

<div align="center">
  <img src="assets/pipeline.svg" alt="AyTube Extraction and Download Pipeline" width="100%"/>
</div>

1. **Client selection & IPv4:** When cookies are present, `aytube` queries `TVHTML5` with `SAPISIDHASH` authorization and a cached `signatureTimestamp` over IPv4-first connections so music videos and age-gated videos resolve cleanly. Without cookies, it tries `ANDROID_VR` first and falls back to `TVHTML5` or watch HTML.
2. **Runtime cipher + `n` solving:** Extracts a small cached solver bundle from YouTube's player script per revision to transform both `signatureCipher` and `n` parameters without shipping external JS AST packages.
3. **Range verification & chunked downloads:** Verifies reachability via `Range: bytes=0-1024` (with a 2.8s retry for GoogleVideo CDN activation delays) and downloads files in bounded 2 MB `Range` chunks to bypass un-ranged throttling.

---

<a id="cli"></a>

## CLI Usage

```bash
aytube get "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -q 1080p
aytube get "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -a -j
aytube list "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
aytube download "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -q 720p -o video.mp4
aytube download "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -a -o audio.m4a
aytube resume "https://www.youtube.com/watch?v=dQw4w9WgXcQ" -o video.mp4
aytube search "lofi beats" -N 5
aytube info "dQw4w9WgXcQ"
aytube subs "dQw4w9WgXcQ"
aytube chapters "rfscVS0vtbw"
aytube related "dQw4w9WgXcQ"
aytube thumb "dQw4w9WgXcQ" -o thumb.jpg
aytube batch urls.txt -q 720p -n 4
```

<details>
<summary><strong>All CLI Flags</strong></summary>

| Flag | Short | Description |
|:---|:---|:---|
| `--quality` | `-q` | `best`, `2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`, `high`, `medium`, `low` |
| `--audio` | `-a` | Select audio-only stream |
| `--output` | `-o` | Output file or directory |
| `--cookies` | `-c` | Path to Netscape `cookies.txt` |
| `--proxy` | `-p` | HTTP / HTTPS proxy URL |
| `--format` | `-f` | Specific itag (e.g. `137`, `251`) |
| `--json` | `-j` | JSON output |
| `--concurrent` | `-n` | Worker count for `batch` |
| `--max-results` | `-N` | Result limit for `search` / `related` |
| `--quiet` | | Hide progress output |
| `--verbose` | `-v` | Print full tracebacks |

</details>

---

<a id="cookies"></a>

## Cookies, Proxy & Browser Extension

`aytube` checks these locations automatically, in order:
1. Explicit `cookies_file=` argument or `-c` CLI flag
2. Environment variables: `AYTUBE_COOKIES_FILE`, `YOUTUBE_COOKIES_FILE`, `AYTG_COOKIES_FILE`
3. Saved config in `~/.config/aytube/config.json` (`aytube setup`)
4. Current directory, package directory, `~/.config/aytube/`, and `~` for `cookies.txt`, `cookie.txt`, `cookies_file`, `youtube_cookies.txt`

```python
from aytube import get_stream_url

res = get_stream_url(
    "https://www.youtube.com/watch?v=kJQP7kiw5Fk",
    cookies_file="cookies.txt",
    proxy="http://user:pass@host:8080",
    quality="1080p",
)
```

Need a `cookies.txt` file? Load the browser extension in [`extension/`](extension/) (or `extension/extension.zip` for Kiwi Browser on Android) to export YouTube session cookies locally in one click. See [extension/README.md](extension/README.md) for setup steps.

---

<a id="formats"></a>

<details>
<summary><strong>Common Stream Itags &amp; Repository Layout</strong></summary>

| ITAG | Quality | Container | Video | Audio | Type |
|:---:|:---|:---:|:---:|:---:|:---|
| `401` | 2160p (4K) | MP4 | AV1 | - | Video (DASH) |
| `313` | 2160p (4K) | WebM | VP9 | - | Video (DASH) |
| `400` | 1440p (2K) | MP4 | AV1 | - | Video (DASH) |
| `271` | 1440p (2K) | WebM | VP9 | - | Video (DASH) |
| `137` | 1080p | MP4 | H.264 | - | Video (DASH) |
| `248` | 1080p | WebM | VP9 | - | Video (DASH) |
| `136` | 720p | MP4 | H.264 | - | Video (DASH) |
| `135` | 480p | MP4 | H.264 | - | Video (DASH) |
| `18` | 360p | MP4 | H.264 | AAC | Muxed |
| `251` | High (~160k) | WebM | - | Opus | Audio only |
| `140` | Medium (~128k) | MP4 | - | AAC | Audio only |
| `249` | Low (~50k) | WebM | - | Opus | Audio only |

```text
AyTube/
├── aytube/
│   ├── __init__.py      # Public API exports
│   ├── __main__.py      # CLI entry point (13 commands)
│   ├── cipher.py        # Signature + n-parameter solver
│   ├── downloader.py    # 2 MB Range downloads, resume, FFmpeg muxing, batch
│   ├── extractor.py     # Format selection, verification, and TTL cache
│   ├── innertube.py     # TVHTML5 / ANDROID_VR / WEB client, playlists, related
│   ├── metadata.py      # Metadata, captions, chapters, thumbnails, channels
│   ├── search.py        # Search scraper
│   ├── stream.py        # StreamResult, itag map, Range verification
│   └── utils.py         # URL parser, IPv4 handlers, cookies, config
├── assets/              # SVG logo, banner, feature cards, pipeline diagram
├── extension/           # Browser extension for 1-click Netscape cookie export
├── examples/            # Runnable Python examples
├── tests/               # Offline unit tests, live stream tests, CLI tests
├── CHANGELOG.md
├── pyproject.toml
└── setup.py
```

</details>

---

<a id="tests"></a>

## Running Tests

```bash
python3 -m unittest discover -v tests
PYTHONPATH=. python3 tests/test_stream.py
PYTHONPATH=. bash tests/test_cli.sh
```

---

## License

MIT License (see [LICENSE](LICENSE)). Maintained by [ABHISHEK THAKUR](https://github.com/Sinchu-xD).
