from setuptools import setup, find_packages

setup(
    name="aytube",
    version="2.2.1",
    description="Zero-dependency Python YouTube video & audio downloader and direct stream URL extractor (4K/1080p/Opus, TVHTML5 + cookies, FFmpeg mux, CLI).",
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    author="ABHISHEK THAKUR",
    author_email="abhiyanshicreation@gmail.com",
    url="https://github.com/Sinchu-xD/AyTube",
    packages=find_packages(exclude=["tests", "tests.*", "examples", "aytube._debug*"]),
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
        "Intended Audience :: Developers",
        "Intended Audience :: End Users/Desktop",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Multimedia :: Video",
        "Topic :: Multimedia :: Sound/Audio",
        "Topic :: Internet :: WWW/HTTP",
        "Topic :: Utilities",
    ],
    keywords="youtube, youtube-downloader, youtube-video-downloader, youtube-audio-downloader, youtube-stream-extractor, youtube-api, youtube-dl, pytube, pytube-alternative, yt-dlp, yt-dlp-alternative, youtube-4k, youtube-1080p, youtube-mp4, youtube-mp3, youtube-opus, youtube-playlist, youtube-shorts, youtube-search, youtube-subtitles, youtube-cookies, innertube, stream-extractor, direct-stream-url, video-downloader, audio-downloader, zero-dependency, stdlib-only, cli",
    project_urls={
        "Homepage": "https://github.com/Sinchu-xD/AyTube",
        "Documentation": "https://github.com/Sinchu-xD/AyTube#readme",
        "Bug Reports": "https://github.com/Sinchu-xD/AyTube/issues",
        "Source": "https://github.com/Sinchu-xD/AyTube",
    },
)
