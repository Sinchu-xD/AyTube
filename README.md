<div align="center">

<a href="https://github.com/Sinchu-xD/AyTube">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/banner.svg" alt="AyTube - Pure-Stdlib YouTube Stream Extractor &amp; Range Downloader" width="100%"/>
</a>

<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/pypi/v/aytube?style=flat-square&logo=pypi&logoColor=white&color=ef4444" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytube"><img src="https://img.shields.io/pepy/dt/aytube?style=flat-square&logo=pypi&logoColor=white&label=Total%20Downloads&color=f59e0b" alt="Total Downloads"/></a>
<a href="https://github.com/Sinchu-xD/AyTube"><img src="https://img.shields.io/badge/GitHub-Sinchu--xD%2FAyTube-10b981?style=flat-square&logo=github&logoColor=white" alt="GitHub"/></a>
<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/badge/Python-3.10%2B-38bdf8?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"/></a>
<a href="https://github.com/Sinchu-xD/AyTube/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-a78bfa?style=flat-square" alt="MIT"/></a>

<sub><a href="#quick-start">Quick Start</a> &middot; <a href="#comparison">Comparison</a> &middot; <a href="#pipeline">Pipeline</a> &middot; <a href="#cli">CLI &amp; Cookies</a> &middot; <a href="#reference">API &amp; Reference</a></sub>

</div>

<div align="center">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/features.svg" alt="AyTube Feature Cards" width="100%"/>
</div>

<a id="quick-start"></a>

### Quick Start

```bash
pip install -U aytube
```

```python
from aytube import download, get_stream_url, search

# 4K / 1080p / audio stream URLs (auto-discovers cookies.txt)
video = get_stream_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ", quality="1080p")
audio = get_stream_url("dQw4w9WgXcQ", audio_only=True, quality="high")

# Bounded 2 MB Range downloads (auto-muxes 1080p/4K with ffmpeg if installed)
download("https://www.youtube.com/watch?v=dQw4w9WgXcQ", quality="1080p", output="video.mp4")
download("https://www.youtube.com/watch?v=dQw4w9WgXcQ", audio_only=True, output="audio.m4a")

# Search YouTube
results = search("lofi hip hop", max_results=5)
```

<a id="comparison"></a>
<div align="center">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/comparison.svg" alt="aytube vs pytube vs yt-dlp Comparison" width="100%"/>
</div>

<a id="pipeline"></a>
<div align="center">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/pipeline.svg" alt="AyTube Extraction and Download Pipeline" width="100%"/>
</div>

<a id="cli"></a>
<div align="center">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/cli_cookies.svg" alt="AyTube CLI and Cookie Auto-Discovery" width="100%"/>
</div>

<a id="reference"></a>

### Reference & Docs

<details>
<summary><strong>Metadata, Subtitles, Chapters, Playlists &amp; Proxy</strong></summary>

```python
from aytube import (
    get_channel_info,
    get_chapters,
    get_metadata,
    get_related_videos,
    get_stream_url,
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

# Explicit cookies & proxy
stream = get_stream_url("kJQP7kiw5Fk", cookies_file="cookies.txt", proxy="http://user:pass@host:8080")
```

</details>

<details>
<summary><strong>CLI Flags &amp; Common Stream Itags</strong></summary>

| Flag | Short | Description |
|:---|:---|:---|
| `--quality` | `-q` | `best`, `2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`, `high`, `medium`, `low` |
| `--audio` | `-a` | Audio-only stream |
| `--output` | `-o` | Output file or directory |
| `--cookies` | `-c` | Netscape `cookies.txt` path |
| `--proxy` | `-p` | HTTP / HTTPS proxy URL |
| `--format` | `-f` | Target itag (e.g. `137`, `251`) |
| `--json` | `-j` | JSON output |
| `--concurrent` | `-n` | Worker count for `batch` |
| `--max-results` | `-N` | Limit for `search` / `related` |
| `--quiet` / `--verbose` | ` ` / `-v` | Suppress progress / show tracebacks |

| ITAG | Quality | Container | Video | Audio | Type |
|:---:|:---|:---:|:---:|:---:|:---|
| `401` / `313` | 2160p (4K) | MP4 / WebM | AV1 / VP9 | - | DASH Video |
| `400` / `271` | 1440p (2K) | MP4 / WebM | AV1 / VP9 | - | DASH Video |
| `137` / `248` | 1080p | MP4 / WebM | H.264 / VP9 | - | DASH Video |
| `136` / `135` | 720p / 480p | MP4 | H.264 | - | DASH Video |
| `18` | 360p | MP4 | H.264 | AAC | Muxed |
| `251` / `140` / `249` | High / Med / Low | WebM / MP4 | - | Opus / AAC | Audio only |

</details>

<details>
<summary><strong>Browser Cookie Extension, Tests &amp; Project Structure</strong></summary>

- **1-Click Cookie Extension:** Load [`extension/`](https://github.com/Sinchu-xD/AyTube/tree/main/extension) (or `extension/extension.zip` in Kiwi Browser on Android) to export `cookies.txt` locally. Details in [extension/README.md](https://github.com/Sinchu-xD/AyTube/blob/main/extension/README.md).
- **Run tests locally:**
  ```bash
  python3 -m unittest discover -v tests
  PYTHONPATH=. python3 tests/test_stream.py
  PYTHONPATH=. bash tests/test_cli.sh
  ```
- **Source layout:** `aytube/` (`__init__.py`, `__main__.py`, `cipher.py`, `downloader.py`, `extractor.py`, `innertube.py`, `metadata.py`, `search.py`, `stream.py`, `utils.py`), `assets/`, `extension/`, `examples/`, `tests/`.

</details>

---

<div align="center">
  <sub>MIT License &middot; Maintained by <a href="https://github.com/Sinchu-xD">ABHISHEK THAKUR</a></sub>
</div>
