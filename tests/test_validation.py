"""Offline checks for input handling, session changes and partial responses."""

import importlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import HTTPCookieProcessor, Request

from aytube import __main__ as cli
from aytube import downloader, extractor, innertube, metadata, stream, utils
from aytube.__main__ import build_parser
from examples.docs_playground import build_args
from tests.test_regressions import Response

VIDEO = "H1Ivmpwup-I"
LOW = {"itag": 18, "height": 360, "url": "https://cdn.example/low", "mimeType": "video/mp4"}
HD = {**LOW, "itag": 136, "height": 720, "url": "https://cdn.example/hd"}
FULL_HD = {**LOW, "itag": 137, "height": 1080, "url": "https://cdn.example/full-hd"}


class TestInputs(unittest.TestCase):
    def test_cli_accepts_options_before_target_and_literal_search_terms(self):
        with patch("sys.argv", ["aytube", "get", "-q", "720p", VIDEO]), \
             patch.object(cli, "_handle_get") as get:
            cli.main()
            self.assertEqual(get.call_args.args[0], VIDEO)
            self.assertEqual(get.call_args.args[1].quality, "720p")
        with patch("sys.argv", ["aytube", "-N", "2", "--", "search", "--literal"]), \
             patch.object(cli, "_handle_search") as search:
            cli.main()
            self.assertEqual(search.call_args.args[0], "--literal")
            self.assertEqual(search.call_args.args[1].max_results, 2)

    def test_youtube_urls_and_ids(self):
        for url in (
            f"https://youtube.com/live/{VIDEO}?t=5",
            f"https://youtube.com/shorts/{VIDEO}?si=example",
            f"m.youtube.com/watch?list=abc&v={VIDEO}",
            f"https://www.youtube-nocookie.com/embed/{VIDEO}",
            f"youtu.be/{VIDEO}",
        ):
            with self.subTest(url=url):
                self.assertEqual(utils.extract_video_id(url), VIDEO)
                self.assertEqual(build_args({"command": "info", "target": url}, Path("."))[1], VIDEO)

    def test_invalid_inputs_do_not_reach_media_helpers(self):
        for value in (
            f"https://youtube.com.example/watch?v={VIDEO}",
            f"https://youtu.be/{VIDEO}extra",
            f"https://youtube.com/shorts/{VIDEO}/other",
            "https://youtube.com/watch?v=abcde%2Fghijk",
            "invalid",
        ):
            with self.subTest(value=value):
                self.assertIsNone(utils.extract_video_id(value))
                with self.assertRaises(ValueError):
                    metadata.get_thumbnails(value)

    def test_dash_prefixed_video_in_local_playground(self):
        value = "-1234567890"
        args = build_args({"command": "resume", "target": value}, Path("."))
        self.assertEqual(utils.extract_video_id(build_parser().parse_args(args).url), value)

    def test_fps_suffix_is_not_part_of_resolution(self):
        for quality in ("720p60", "HD720", "720p"):
            self.assertEqual(stream.find_best_stream([LOW, HD, FULL_HD], quality).itag, 136)
        with self.assertRaisesRegex(ValueError, "Unknown video quality"):
            stream.find_best_stream([LOW, HD], "typo")

    def test_playlist_preserves_internal_vl(self):
        with patch.object(innertube, "http_request", return_value=(200, {}, b"{}")) as request, \
             patch.object(utils, "find_cookies_path", return_value=None):
            for value in ("PLabcVLdef", "VLPLabcVLdef"):
                innertube.fetch_playlist(value)
                self.assertEqual(json.loads(request.call_args.kwargs["body"])["browseId"], "VLPLabcVLdef")

    def test_search_parses_modern_and_legacy_results_once(self):
        search = importlib.import_module("aytube.search")
        data = [{"lockupViewModel": {"contentId": VIDEO, "metadata": {
            "lockupMetadataViewModel": {"title": {"content": "Short"}},
        }}}, {"videoRenderer": {"videoId": VIDEO}}, {"videoRenderer": {"videoId": "dQw4w9WgXcQ"}}]
        items = search._parse_video_renderers(data, 10)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["title"], "Short")


class TestSessions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "cookies.txt"

    def test_expired_and_path_scoped_cookies(self):
        self.path.write_text(
            "# Netscape HTTP Cookie File\n"
            ".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tsession\n"
            ".youtube.com\tTRUE\t/\tTRUE\t100\tSAPISID\ttemporary\n"
            ".youtube.com\tTRUE\t/private\tTRUE\t\tOTHER\tprivate\n"
        )
        with patch("time.time", return_value=99):
            self.assertEqual(utils.load_cookie_data(self.path)[1], "temporary")
        with patch("time.time", return_value=101):
            self.assertEqual(utils.load_cookie_data(self.path), ("SID=session", "", None))
            handler = next(h for h in utils.build_opener(self.path).handlers if isinstance(h, HTTPCookieProcessor))
            request = handler.https_request(Request("https://www.youtube.com/watch"))
            self.assertEqual(request.get_header("Cookie"), "SID=session")

    def test_missing_explicit_path_does_not_select_other_credentials(self):
        with self.assertRaisesRegex(ValueError, "missing or empty"):
            utils.load_cookie_data(self.path)

    def test_replacing_an_automatically_discovered_file_invalidates_metadata(self):
        def player(*args, **kwargs):
            title = kwargs["headers"]["Cookie"]
            return 200, {}, json.dumps({"videoDetails": {"title": title}}).encode()

        with patch.dict("os.environ", {"AYTUBE_COOKIES_FILE": str(self.path)}), \
             patch.object(metadata, "_META_CACHE", {}), \
             patch.object(metadata, "get_tv_player_context", return_value=None), \
             patch.object(metadata, "http_request", side_effect=player) as request:
            for value in ("first", "second", "second"):
                self.path.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t\tSID\t" + value + "\n")
                self.assertEqual(metadata.get_metadata(VIDEO)["title"], "SID=" + value)
            self.assertEqual(request.call_count, 2)


class TestFormatFallback(unittest.TestCase):
    def setUp(self):
        self.partial = {"streamingData": {"formats": [LOW, {**HD, "url": ""}]}}
        self.complete = {"streamingData": {"formats": [LOW, HD]}}
        for context in (patch.object(extractor, "_FORMAT_CACHE", {}),
                        patch.object(extractor, "find_cookies_path", return_value=None),
                        patch.object(utils, "find_cookies_path", return_value=None)):
            context.start()
            self.addCleanup(context.stop)

    def test_prefer_complete_response_and_keep_cached_url_private(self):
        candidates = [(self.partial, None), (self.complete, None)]
        with patch.object(extractor, "_iter_player_responses", return_value=candidates):
            result = extractor.get_stream_url(VIDEO, quality="720p", verify=False)
            self.assertEqual(result.itag, 136)
            result.raw["url"] = "changed"
            self.assertEqual(extractor.get_stream_url(VIDEO, verify=False).url, HD["url"])
            self.assertEqual([item["url"] for item in extractor.list_formats(VIDEO)], [LOW["url"], HD["url"]])

    def test_only_resolved_urls_survive_failed_fallback(self):
        with patch.object(extractor, "_iter_player_responses", return_value=[(self.partial, None)]), \
             patch.object(extractor, "_fetch_html_player", side_effect=OSError("offline")):
            self.assertEqual([item["itag"] for item in extractor.list_formats(VIDEO)], [18])

    def test_sign_in_error_is_reported_instead_of_empty_formats(self):
        denied = {"playabilityStatus": {"status": "LOGIN_REQUIRED", "reason": "Sign in"}}
        with patch.object(extractor, "_iter_player_responses", return_value=[]), \
             patch.object(extractor, "_fetch_html_player", return_value=(denied, "")):
            with self.assertRaisesRegex(ValueError, "Sign in"):
                extractor.list_formats(VIDEO)


class TestMediaResponses(unittest.TestCase):
    def test_reject_error_pages_bad_ranges_and_empty_bodies(self):
        cases = [
            (200, b"html", {"Content-Length": "4", "Content-Type": "text/html; charset=UTF-8"}, 0),
            (200, b"", {"Content-Length": "12"}, 0),
            (206, b"x", {"Content-Length": "1", "Content-Range": "bytes 1-1/10"}, 0),
            (206, b"x", {"Content-Length": "1", "Content-Range": "bytes 0-3/10"}, 0),
            (206, b"a", {"Content-Length": "4", "Content-Range": "bytes 0-3/10"}, 0),
            (206, b"abcd", {"Content-Length": "4", "Content-Range": "bytes 0-3/10"}, 10),
            (200, b"abcd", {"Content-Length": "4", "Content-Type": "audio/mp4"}, 4),
        ]
        with patch.object(stream, "build_opener") as opener:
            for status, body, headers, expected in cases:
                with self.subTest(status=status, headers=headers):
                    opener.return_value.open.return_value = Response(status, body, headers)
                    self.assertEqual(stream.verify_stream(LOW["url"]), expected)

    def test_ignored_range_cannot_append_unrelated_bytes(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(downloader, "build_opener") as opener:
            path = Path(folder) / "partial"
            path.write_bytes(b"ab")
            opener.return_value.open.return_value = Response(200, b"xyzw", {"Content-Length": "4"})
            with self.assertRaisesRegex(OSError, "does not match"):
                downloader.download_with_resume(LOW["url"], path, quiet=True)
            self.assertEqual(path.read_bytes(), b"ab")
