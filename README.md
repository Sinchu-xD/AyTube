<div align="center">

<a href="https://github.com/Sinchu-xD/AyTube">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/banner.svg" alt="AyTube - Pure-Stdlib YouTube Stream Extractor &amp; Range Downloader" width="100%"/>
</a>

<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/pypi/v/aytube?style=flat-square&logo=pypi&logoColor=white&color=ef4444" alt="PyPI"/></a>
<a href="https://pepy.tech/projects/aytube"><img src="https://img.shields.io/pepy/dt/aytube?style=flat-square&logo=pypi&logoColor=white&label=Total%20Downloads&color=f59e0b" alt="Total Downloads"/></a>
<a href="https://github.com/Sinchu-xD/AyTube"><img src="https://img.shields.io/badge/GitHub-Sinchu--xD%2FAyTube-10b981?style=flat-square&logo=github&logoColor=white" alt="GitHub"/></a>
<a href="https://pypi.org/project/aytube/"><img src="https://img.shields.io/badge/Python-3.10%2B-38bdf8?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"/></a>
<a href="https://github.com/Sinchu-xD/AyTube/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-a78bfa?style=flat-square" alt="MIT"/></a>

<sub><a href="https://sinchu-xd.github.io/AyTube/">Docs Site</a> &middot; <a href="#quick-start">Quick Start</a> &middot; <a href="#cli">CLI Reference</a> &middot; <a href="#python-api">Python API</a> &middot; <a href="#changelog">Changelog</a></sub>

</div>

<div align="center">
  <img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/features.svg" alt="AyTube Feature Cards" width="100%"/>
</div>

## Quick Start

AyTube is a Python library and CLI to extract direct YouTube stream URLs, download video and audio, and inspect metadata. It supports Python 3.10+ with no Python runtime dependencies. FFmpeg combines separate video and audio tracks when available. Node.js runs player JavaScript transforms when required.

```bash
python -m pip install -U aytube
aytube --version
aytube --help
```

Install the current source from GitHub with pip.

```bash
python -m pip install "git+https://github.com/Sinchu-xD/AyTube.git"
```

```bash
aytube list dQw4w9WgXcQ
aytube get dQw4w9WgXcQ -q 1080p
aytube download dQw4w9WgXcQ -q 1080p -o video.mp4
aytube download dQw4w9WgXcQ -a -q high -o downloads/
```

Use an 11-character video ID or a YouTube watch, Shorts, live, embed or youtu.be link. A bare video ID or URL runs `download`. Options can go before or after the video ID. You can also run every command with `python -m aytube`.

## CLI

| Command | Example | Purpose |
| --- | --- | --- |
| `get` | `aytube get dQw4w9WgXcQ -f 251 --json` | Return a direct stream URL or its JSON metadata |
| `list` | `aytube list dQw4w9WgXcQ -a --json` | List available itags, codecs and formats |
| `download` | `aytube download dQw4w9WgXcQ -q 720p -o downloads/` | Save video or audio |
| `resume` | `aytube resume dQw4w9WgXcQ -f 18 -o video.mp4` | Continue a partial file with the same itag and output path |
| `batch` | `aytube batch urls.txt -q 720p -n 3 -o downloads/ --json` | Download one URL or ID per line |
| `info` | `aytube info dQw4w9WgXcQ --json` | Read video metadata |
| `subs` | `aytube subs dQw4w9WgXcQ --json` | List caption tracks or save one as WebVTT or SRT |
| `search` | `aytube search "lofi hip hop" -N 5 --json` | Find videos by query |
| `thumb` | `aytube thumb dQw4w9WgXcQ -o thumbnail.jpg` | Download a thumbnail |
| `chapters` | `aytube chapters dQw4w9WgXcQ --json` | List chapter markers |
| `related` | `aytube related dQw4w9WgXcQ -N 5 --json` | Find related videos |
| `setup` | `aytube setup` | Set the default cookie path, proxy and quality |
| `show` | `aytube show` | Print current settings |

| Option | Behavior |
| --- | --- |
| `-q, --quality` | Video quality such as `best`, `2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`. Audio presets with `-a` are `high`, `medium`, and `low`. |
| `-a, --audio` | Filter to audio-only formats. |
| `-f, --format` | Request an exact itag in `get`, `download`, `resume`, or `batch`. Takes precedence over quality. |
| `-o, --output` | Output path. Use a directory for `batch`. End a new directory path in a separator to have AyTube create it for a single download. |
| `--lang` | Select the caption language for `subs` export, such as `en` or `es-419`. |
| `--subtitle-format` | Export an existing caption track with `subs` as `vtt` or `srt`. An output filename ending in `.vtt` or `.srt` also selects its format. |
| `-c, --cookies` | Path to a Netscape-format cookie file. |
| `-p, --proxy` | HTTP or HTTPS proxy URL. |
| `-j, --json` | Structured results for `get`, `list`, `info`, `subs`, `search`, `chapters`, `related`, and `batch`. |
| `-n, --concurrent` | Batch workers. Default is 1. |
| `-N, --max-results` | Limit search or related results. Default is 20. |
| `--no-verify` | Skip CDN reachability checks in `get` and `resume`. |
| `--quiet` | Suppress download progress. |
| `-v, --verbose` | Print error tracebacks. |
| `-h, --help` / `--version` | Show the command usage or the installed version. |

Formats vary by video. Use `list` before choosing an itag. It shows formats with resolved URLs. Use `get` to check whether the CDN serves the selected stream. A label such as `720p60` targets 720p resolution. For a specific frame rate, choose an exact itag. AyTube keeps the chosen audio container when it generates a filename. For a download that combines separate tracks, rerun `download` to retry. Use `resume` for a partial single-stream file.

| Common itags | Format |
| --- | --- |
| `401` / `313` | 2160p video in MP4 / WebM |
| `400` / `271` | 1440p video in MP4 / WebM |
| `137` / `248` | 1080p video in MP4 / WebM |
| `136` / `135` | 720p / 480p video in MP4 |
| `18` | 360p video with AAC audio in MP4 |
| `251` / `140` / `249` | Opus in WebM, AAC in M4A, or lower-bitrate Opus in WebM |

```bash
printf '%s\n' dQw4w9WgXcQ jNQXAC9IVRw > urls.txt
aytube batch urls.txt -q 720p -n 3 -o downloads/ --json
```

Batch files accept blank lines and comments starting with `#`. A batch exits with an error if any item fails or the file has no entries.

```bash
aytube subs dQw4w9WgXcQ --lang en --subtitle-format srt -o captions.srt
```

## Python API

```python
from aytube import download, get_stream_url, list_formats, search

video_id = "dQw4w9WgXcQ"
formats = list_formats(video_id)
stream = get_stream_url(video_id, quality="1080p")
audio = get_stream_url(video_id, quality=251, audio_only=True)
path = download(video_id, output="downloads/", quality="720p")
results = search("lofi hip hop", max_results=5)
```

| Area | Public API |
| --- | --- |
| Stream extraction | `get_stream_url`, `list_formats`, `verify_stream`, `extract_video_id`, `StreamResult` |
| Downloads | `download`, `download_with_resume`, `batch_download`, `get_file_size` |
| Discovery | `search`, `list_playlist`, `get_related_videos` |
| Metadata | `get_metadata`, `list_subtitles`, `download_subtitles`, `get_chapters`, `get_channel_info`, `bypass_age_check` |
| Images | `get_thumbnails`, `download_thumbnail`, `get_channel_avatar` |
| Settings | `find_cookies_path`, `load_config`, `save_config`, `get_config`, `set_config`, `setup_wizard`, `show_config` |

The Python API also accepts `cookies_file`, `proxy` and `timeout` on network operations. `get_stream_url` returns a `StreamResult` with the direct URL, itag, quality, codecs and size when available. [Runnable Python examples](https://github.com/Sinchu-xD/AyTube/tree/main/examples)

## Configuration and cookies

Use `aytube setup` and `aytube show` to manage settings in `~/.config/aytube/config.json`. An explicit `--cookies` file must exist and be nonempty. When omitted, AyTube checks environment variables, saved settings and common filenames in standard locations. Expired cookies are ignored. A blank or zero expiry denotes a session cookie. Export Netscape cookies from your own browser session and keep the file private. [Cookie exporter installation](https://github.com/Sinchu-xD/AyTube/blob/main/extension/README.md)

```bash
aytube get dQw4w9WgXcQ -c "/path/to/cookies.txt"
AYTUBE_COOKIES_FILE="/path/to/cookies.txt" aytube info dQw4w9WgXcQ
aytube get dQw4w9WgXcQ -p "http://127.0.0.1:8080"
```

## Changelog

- **2.2.4** — Web and TV player signature handling, CDN verification and profile fallback, cookie-safe redirects, validated Range resumes, exact CLI itags, WebM and MP4 audio muxing, `aytube --version`, and the docs site.
- **2.2.3** — Gzip + keep-alive everywhere, fast `MWEB` search/next caches, and shared metadata caches.
- **2.2.2** — Stdlib keep-alive HTTPS pool, self-healing warm Node worker, parallel oEmbed prefetch, and `--no-verify`.

[Full changelog](https://github.com/Sinchu-xD/AyTube/blob/main/CHANGELOG.md)

## Documentation site

The docs include every CLI command and option, copyable Shell and Python examples, browser diagnostics, and a command playground. GitHub Pages runs the interactive examples and browser checks. The local playground executes the real CLI and shows stdout, stderr, exit status, timing, and temporary file sizes. [AyTube documentation](https://sinchu-xd.github.io/AyTube/)

```bash
python examples/docs_playground.py
```

From the checkout, run the command above and open `http://127.0.0.1:8765/#playground`. Network-dependent commands need YouTube access. The local checks use temporary files. For videos that require sign-in, start the runner with `--cookies /path/to/cookies.txt` to use a local Netscape cookie file. Copy the generated command to use a custom proxy or output path.

The static site lives in [`docs/`](https://github.com/Sinchu-xD/AyTube/tree/main/docs) and has no build step. On GitHub, the Pages publishing source is **Deploy from a branch**, **main**, **/docs**. [GitHub Pages publishing settings](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

## Testing

```bash
python -m unittest discover -v
PYTHONPATH=. python tests/test_stream.py
PYTHONPATH=. bash tests/test_cli.sh
```

The unittest suite uses offline fixtures. The stream and shell suites need live access to YouTube and its media CDN. If needed, pass `--cookies /path/to/cookies.txt` or `--proxy URL` to the shell suite.

<details>
<summary>How AyTube works and compares</summary>

<img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/pipeline.svg" alt="AyTube extraction and download pipeline" width="100%"/>
<img src="https://raw.githubusercontent.com/Sinchu-xD/AyTube/main/assets/comparison.svg" alt="AyTube, pytube and yt-dlp comparison" width="100%"/>

</details>

---

<div align="center">
  <sub>MIT License &middot; Maintained by <a href="https://github.com/Sinchu-xD">ABHISHEK THAKUR</a></sub>
</div>
