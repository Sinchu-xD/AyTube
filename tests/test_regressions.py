"""Offline coverage for redirects, stream verification, and download integrity."""

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request

from aytube import cipher, downloader, extractor, utils
from aytube.stream import StreamResult


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools required")
class TestMuxedDownloads(unittest.TestCase):
    @staticmethod
    def ffmpeg(*args):
        return subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-threads", "1", *args],
            check=True, capture_output=True, timeout=20,
        )

    def test_muxes_incompatible_audio_and_keeps_video(self):
        encoders = self.ffmpeg("-encoders").stdout.decode()
        scenarios = (
            ("webm", "libvpx-vp9", "vp9", "m4a", "aac", "mp4a.40.2", "opus"),
            ("mp4", "mpeg4", "mpeg4", "webm", "libopus", "opus", "aac"),
        )
        for container, video_encoder, video_codec, audio_ext, audio_encoder, audio_codec, output_codec in scenarios:
            with self.subTest(container=container), tempfile.TemporaryDirectory() as directory:
                if any(encoder not in encoders for encoder in (video_encoder, audio_encoder, "libopus")):
                    self.skipTest("FFmpeg fixture encoders unavailable")
                folder = Path(directory)
                video = folder / f"video.{container}"
                audio = folder / f"audio.{audio_ext}"
                output = folder / f"combined.{container}"
                self.ffmpeg("-f", "lavfi", "-i", "color=black:s=32x32:d=0.25", "-c:v", video_encoder, video)
                self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=0.25", "-c:a", audio_encoder, audio)
                selected_video = StreamResult(url=str(video), container=container, video_codec=video_codec)
                selected_audio = StreamResult(url=str(audio), container=audio_ext, audio_codec=audio_codec)

                with patch.object(extractor, "get_stream_url", return_value=selected_audio), \
                     patch.object(downloader, "download_with_resume", side_effect=self.copy_fixture):
                    self.assertEqual(downloader.download(selected_video, output=str(output), quiet=True), str(output))

                probe = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_streams", "-of", "json", output], timeout=20,
                )
                codecs = {stream["codec_type"]: stream["codec_name"] for stream in json.loads(probe)["streams"]}
                self.assertEqual(codecs, {"video": video_codec, "audio": output_codec})

    def test_failed_mux_preserves_the_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.mp4"
            output.write_bytes(b"original")
            invalid = Path(directory) / "invalid.mp4"
            invalid.write_bytes(b"invalid media")
            video = StreamResult(url=str(invalid), container="mp4", video_codec="avc1")
            audio = StreamResult(url=str(invalid), container="mp4", audio_codec="mp4a")
            with patch.object(extractor, "get_stream_url", return_value=audio), \
                 patch.object(downloader, "download_with_resume", side_effect=self.copy_fixture):
                with self.assertRaisesRegex(RuntimeError, "ffmpeg muxing failed"):
                    downloader.download(video, output=str(output), quiet=True)
            self.assertEqual(output.read_bytes(), b"original")
            self.assertEqual(set(Path(directory).iterdir()), {output, invalid})

    @staticmethod
    def copy_fixture(url, output, *args, **kwargs):
        return shutil.copyfile(url, output)


class Response(io.BytesIO):
    def __init__(self, status, body=b"", headers=None):
        super().__init__(body)
        self.status = status
        self.headers = headers or {}
        self.will_close = False

    def getcode(self):
        return self.status

    def getheaders(self):
        return list(self.headers.items())


class TestRedirectCredentials(unittest.TestCase):
    def test_cookie_file_scopes_cookies_to_their_domains(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cookies.txt"
            path.write_text(
                "# Netscape HTTP Cookie File\n"
                ".youtube.com\tTRUE\t/\tTRUE\t\tSAPISID\tyoutube-fixture\n"
                "cdn.example\tFALSE\t/\tTRUE\t\tSAPISID\tother-fixture\n",
                encoding="utf-8",
            )
            cookie, sapisid, _ = utils.load_cookie_data(str(path))
            self.assertEqual((cookie, sapisid), ("SAPISID=youtube-fixture", "youtube-fixture"))
            opener = utils.build_opener(str(path))
            handler = next(item for item in opener.handlers if isinstance(item, HTTPCookieProcessor))

        allowed = handler.https_request(Request("https://cdn.example/"))
        outside = handler.https_request(Request("https://sub.cdn.example/"))
        self.assertEqual(allowed.get_header("Cookie"), "SAPISID=other-fixture")
        self.assertIsNone(outside.get_header("Cookie"))

    def test_keepalive_keeps_credentials_on_origin_and_drops_them_on_redirect(self):
        origin = Mock(sock=object())
        origin.getresponse.side_effect = [
            Response(302, headers={"Location": "/next"}),
            Response(302, headers={"Location": "https://other.example/media"}),
        ]
        target = Mock(sock=object())
        target.getresponse.return_value = Response(200, b"ok")
        headers = {"aUthORIZATION": "fixture", "COOKIE": "id=fixture", "Accept": "text/plain"}
        self.addCleanup(utils.close_http_connections)

        with patch.object(utils, "_IPv4HTTPSConnection", side_effect=[origin, target]):
            status, _, body = utils.http_request("https://origin.example/start", headers=headers)

        self.assertEqual((status, body), (200, b"ok"))
        self.assertEqual(origin.request.call_args.kwargs["headers"]["COOKIE"], "id=fixture")
        forwarded = target.request.call_args.kwargs["headers"]
        self.assertEqual(forwarded["Accept"], "text/plain")
        self.assertTrue({"authorization", "cookie"}.isdisjoint(name.lower() for name in forwarded))

    def test_urllib_opener_drops_credentials_on_port_or_scheme_change(self):
        with patch.object(utils, "find_cookies_path", return_value=None):
            opener = utils.build_opener()
        handler = next(item for item in opener.handlers if isinstance(item, HTTPRedirectHandler))
        request = Request("https://origin.example/start", headers={
            "Authorization": "fixture", "Cookie": "id=fixture", "Accept": "text/plain",
        })

        same_origin = handler.redirect_request(request, None, 302, "", {}, "https://origin.example:443/next")
        self.assertEqual(same_origin.get_header("Authorization"), "fixture")
        for destination in ("http://origin.example/next", "https://origin.example:8443/next"):
            with self.subTest(destination=destination):
                redirected = handler.redirect_request(request, None, 302, "", {}, destination)
                self.assertEqual(dict(redirected.header_items()), {"Accept": "text/plain"})


class TestCachedStreamVerification(unittest.TestCase):
    def setUp(self):
        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.object(extractor, "_FORMAT_CACHE", {}))
        context.enter_context(patch.object(extractor, "find_cookies_path", return_value=None))
        self.fetch = context.enter_context(patch.object(extractor, "_iter_player_responses"))
        self.verify = context.enter_context(patch.object(extractor, "verify_stream"))

    @staticmethod
    def player_response(url):
        return {"streamingData": {"formats": [{
            "itag": 18,
            "url": url,
            "height": 360,
            "mimeType": 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
        }]}}, None

    def test_verify_checks_cached_format_without_refetching_player(self):
        url = "https://cdn.example/cached"
        self.fetch.return_value = [self.player_response(url)]
        self.verify.return_value = 1234

        extractor.get_stream_url("dQw4w9WgXcQ", method="innertube", verify=False)
        self.verify.assert_not_called()
        result = extractor.get_stream_url("dQw4w9WgXcQ", method="innertube")

        self.assertEqual((result.url, result.size), (url, 1234))
        self.verify.assert_called_once_with(url, cookies_file=None, proxy=None, timeout=30)
        self.fetch.assert_called_once()

    def test_failed_cached_url_refreshes_formats(self):
        old_url = "https://cdn.example/old"
        new_url = "https://cdn.example/new"
        self.fetch.side_effect = [[self.player_response(old_url)], [self.player_response(new_url)]]
        self.verify.side_effect = [0, 1234]

        extractor.get_stream_url("dQw4w9WgXcQ", method="innertube", verify=False)
        result = extractor.get_stream_url("dQw4w9WgXcQ", method="innertube")

        self.assertEqual(result.url, new_url)
        self.assertEqual([call.args[0] for call in self.verify.call_args_list], [old_url, new_url])

    def test_fails_when_url_cannot_be_verified(self):
        self.fetch.return_value = [self.player_response("https://cdn.example/unavailable")]
        self.verify.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "Could not verify"):
            extractor.get_stream_url("dQw4w9WgXcQ", method="innertube")

    def test_rejected_innertube_candidate_uses_the_next_profile(self):
        rejected = "https://cdn.example/tv"
        working = "https://cdn.example/alternate"
        self.fetch.return_value = [self.player_response(rejected), self.player_response(working)]
        self.verify.side_effect = [0, 1234]

        result = extractor.get_stream_url("dQw4w9WgXcQ", method="innertube")

        self.assertEqual((result.url, result.size), (working, 1234))
        self.assertEqual([call.args[0] for call in self.verify.call_args_list], [rejected, working])


class TestCurrentPlayerCipher(unittest.TestCase):
    web_player = """\
var _yt_player = {};
(function(g) {
    g.d = 'split}join}}rev}drop}swap}length}n}set}reverse}splice'.split('}');
    var tools = {
        rev:function(a){a[g.d[9]]()},
        drop:function(a,b){a[g.d[10]](0,b)},
        swap:function(a,b){var first=a[0];a[0]=a[b%a[g.d[6]]];a[b%a[g.d[6]]]=first}
    };
    var sign = function(a,b,c) {
        var k=b^a,v,out;
        v=c[g.d[k^10]](g.d[k^8]),tools[g.d[k^9]](v,k^4),tools[g.d[k^14]](v,2),
        tools[g.d[k^9]](v,k^4),out=v[g.d[k^11]](g.d[k^8]);
        return out;
    };
    var transform = function(a,b,input) { return input.slice(1)+String(a+b); };
    var setParameter = function(a,b,c,e) {
        var x=b^a,v=transform(x^3,x^2,c);e[g.d[x^13]](g.d[x^2],v);
    };
})(_yt_player);
"""

    def test_web_player_signature_operations(self):
        table = cipher._web_string_table(self.web_player)
        self.assertIsNotNone(table)
        ops = cipher._extract_web_cipher_ops(self.web_player, table)
        self.assertIsNotNone(ops)
        self.assertEqual(cipher._build_python_cipher(ops)("abcdefg"), "abcde")

    def test_tv_call_uses_its_own_table_and_arguments(self):
        source = "var result=transform(x^3,x^2,c);target[table[x^13]](table[x^2],result);"
        table = cipher._web_string_table(self.web_player)
        self.assertEqual(cipher._find_n_transform_call(source, table, "table"), ("transform", 6, 7))

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_web_player_uses_python_signature_and_native_n_function(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(cipher, "_CACHE_DIR", Path(directory)):
            self.addCleanup(cipher.close_cipher_workers)
            solver = cipher._PlayerSolver(self.web_player)
            self.assertEqual(solver.solve_batch([("abcdefg", "abc")]), [("abcde", "bc13")])

    def test_an_unresolved_signature_is_not_published_as_a_stream_url(self):
        fmt = {"itag": 18, "signatureCipher": "s=wrapped&sp=sig&url=https%3A%2F%2Fcdn.example%2Fmedia"}
        cipher.solve_formats([fmt], None)
        self.assertNotIn("url", fmt)


class TestDownloads(unittest.TestCase):
    url = "https://cdn.example/media"

    def setUp(self):
        context = ExitStack()
        self.addCleanup(context.close)
        directory = context.enter_context(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "media.bin"
        self.opener = context.enter_context(patch.object(downloader, "build_opener")).return_value

    def resume(self):
        return downloader.download_with_resume(self.url, str(self.path), chunk_size=4, quiet=True)

    def range_error(self, size):
        return HTTPError(self.url, 416, "Range Not Satisfiable", {"Content-Range": f"bytes */{size}"}, io.BytesIO())

    def test_416_rejects_empty_or_wrong_sized_output(self):
        for initial in (b"", b"abcde"):
            with self.subTest(initial=initial):
                self.path.write_bytes(initial)
                self.opener.open.side_effect = self.range_error(4)
                with self.assertRaises(HTTPError):
                    self.resume()
                self.assertEqual(self.path.read_bytes(), initial)

    def test_416_accepts_an_exact_size_match(self):
        self.path.write_bytes(b"abcd")
        self.opener.open.side_effect = self.range_error(4)
        self.assertEqual(self.resume(), str(self.path))
        self.assertEqual(self.path.read_bytes(), b"abcd")

    def test_resume_appends_the_requested_ranges(self):
        self.path.write_bytes(b"ab")
        self.opener.open.side_effect = [
            Response(206, b"cdef", {"Content-Range": "bytes 2-5/7", "Content-Length": "4"}),
            Response(206, b"g", {"Content-Range": "bytes 6-6/7", "Content-Length": "1"}),
        ]

        self.assertEqual(self.resume(), str(self.path))
        self.assertEqual(self.path.read_bytes(), b"abcdefg")
        requests = [call.args[0] for call in self.opener.open.call_args_list]
        self.assertEqual([request.get_header("Range") for request in requests], ["bytes=2-5", "bytes=6-6"])

    def test_resume_accepts_a_server_that_ignores_range(self):
        self.path.write_bytes(b"ab")
        self.opener.open.return_value = Response(200, b"abcd", {"Content-Length": "4"})
        self.assertEqual(self.resume(), str(self.path))
        self.assertEqual(self.path.read_bytes(), b"abcd")

    def test_truncated_response_is_reported_and_partial_bytes_can_be_resumed(self):
        self.opener.open.return_value = Response(206, b"ab", {"Content-Range": "bytes 0-3/4"})
        with self.assertRaisesRegex(OSError, "expected size"):
            self.resume()
        self.assertEqual(self.path.read_bytes(), b"ab")

    def test_wrong_range_does_not_modify_existing_bytes(self):
        self.path.write_bytes(b"ab")
        self.opener.open.return_value = Response(206, b"abcd", {"Content-Range": "bytes 0-3/4"})
        with self.assertRaisesRegex(OSError, "different byte range"):
            self.resume()
        self.assertEqual(self.path.read_bytes(), b"ab")

    def test_audio_default_extension_follows_container(self):
        with patch.object(downloader, "download_with_resume", side_effect=lambda url, output, **kwargs: output):
            for container, extension in (("webm", "webm"), ("mp4", "m4a")):
                with self.subTest(container=container):
                    stream = StreamResult(url=self.url, title="Audio", container=container, mime_type=f"audio/{container}")
                    self.assertEqual(downloader.download(stream, quiet=True), f"Audio.{extension}")
                    self.assertEqual(downloader.download(stream, output="explicit", quiet=True), "explicit")
