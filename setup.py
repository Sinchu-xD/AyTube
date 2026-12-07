from pathlib import Path
from setuptools import find_packages, setup

README = (Path(__file__).resolve().parent / "README.md").read_text(encoding="utf-8")

setup(
    name="aytube",
    version="2.2.3",
    description=(
        "Zero-dependency Python YouTube video & audio downloader and direct stream URL "
        "extractor (4K/1080p/Opus, TVHTML5 + cookies, 2 MB Range chunks, FFmpeg mux & CLI)."
    ),
    long_description=README,
    long_description_content_type="text/markdown",
    author="ABHISHEK THAKUR",
    author_email="abhiyanshicreation@gmail.com",
    url="https://github.com/Sinchu-xD/AyTube",
    packages=find_packages(include=["aytube*"], exclude=["tests", "tests.*", "examples", "aytube._debug*"]),
    python_requires=">=3.10",
    install_requires=[],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "pytest-cov",
            "black",
            "ruff",
        ],
    },
    entry_points={
        "console_scripts": [
            "aytube=aytube.__main__:main",
        ],
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Environment :: Console",
        "Intended Audience :: Developers",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Multimedia :: Sound/Audio",
        "Topic :: Multimedia :: Video",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Utilities",
    ],
    keywords=(
        "youtube, youtube-downloader, youtube downloader, youtube-video-downloader, "
        "youtube video downloader, youtube-audio-downloader, youtube audio downloader, "
        "youtube-stream-extractor, youtube stream extractor, youtube-api, youtube-dl, "
        "pytube, pytube-alternative, pytube alternative, yt-dlp, yt-dlp-alternative, "
        "yt-dlp alternative, youtube-4k, youtube-1080p, youtube-mp4, youtube-mp3, "
        "youtube-opus, youtube-playlist, youtube-shorts, youtube-search, youtube-subtitles, "
        "youtube-chapters, youtube-cookies, innertube, tvhtml5, stream-extractor, "
        "direct-stream-url, video-downloader, audio-downloader, media-downloader, "
        "ffmpeg-mux, zero-dependency, stdlib-only, cli"
    ),
    project_urls={
        "Homepage": "https://github.com/Sinchu-xD/AyTube",
        "Repository": "https://github.com/Sinchu-xD/AyTube",
        "Documentation": "https://github.com/Sinchu-xD/AyTube#readme",
        "PyPI": "https://pypi.org/project/aytube/",
        "Changelog": "https://github.com/Sinchu-xD/AyTube/blob/main/CHANGELOG.md",
        "Issues": "https://github.com/Sinchu-xD/AyTube/issues",
    },
)
