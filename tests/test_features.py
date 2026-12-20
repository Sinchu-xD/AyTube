"""Regression checks for the public API and CLI behaviors."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from aytube import __main__ as cli
from aytube import downloader, extractor, metadata, utils
from aytube.stream import StreamResult, find_best_stream


VIDEO_ID = "dQw4w9WgXcQ"
MUXED = {
    "itag": 18, "height": 360, "url": "https://cdn.example/muxed",
    "mimeType": 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
}
AAC = {
    "itag": 140, "url": "https://cdn.example/aac", "bitrate": 130000,
    "mimeType": 'audio/mp4; codecs="mp4a.40.2"',
}
OPUS = {
    "itag": 251, "url": "https://cdn.example/opus", "bitrate": 150000,
    "mimeType": 'audio/webm; codecs="opus"',
}
PORTRAIT_FORMATS = [
    {**MUXED, "itag": 135, "width": 480, "height": 854, "qualityLabel": "480p"},
    {**MUXED, "itag": 136, "width": 716, "height": 1280, "qualityLabel": "720p60"},
    {**MUXED, "itag": 137, "width": 1080, "height": 1920},
]


class TestFormats(unittest.TestCase):
    def test_selects_exact_audio_itag_with_or_without_audio_filter(self):
        for audio_only in (True, False):
            with self.subTest(audio_only=audio_only):
                result = find_best_stream([MUXED, AAC, OPUS], quality="140", audio_only=audio_only)
                self.assertEqual((result.itag, result.quality, result.audio_codec), (140, "medium", "mp4a.40.2"))

    def test_unavailable_itag_raises_and_bare_resolution_still_works(self):
        with self.assertRaisesRegex(ValueError, "itag 140"):
            find_best_stream([OPUS], quality="140", audio_only=True)
        self.assertEqual(find_best_stream([MUXED, OPUS], quality="360").itag, 18)

    def test_integer_itag_never_falls_back_to_a_resolution(self):
        self.assertEqual(find_best_stream([MUXED, OPUS], quality=18).itag, 18)
        with self.assertRaisesRegex(ValueError, "itag 360"):
            find_best_stream([MUXED, OPUS], quality=360)

    def test_list_formats_reports_a_muxed_stream_correctly(self):
        player = {"streamingData": {"formats": [MUXED], "adaptiveFormats": [AAC, OPUS]}}
        with patch.object(extractor, "find_cookies_path", return_value=None), \
             patch.object(extractor, "_iter_player_responses", return_value=[(player, None)]):
            muxed, _, _ = extractor.list_formats(VIDEO_ID)
        self.assertFalse(muxed["is_video_only"])
        self.assertEqual(muxed["audio_codec"], "mp4a.40.2")

    def test_short_quality_uses_the_same_resolution_for_selection_and_listing(self):
        for quality, itag, label in (("720p", 136, "720p"), ("1080p", 137, "1080p"), ("best", 137, "1080p")):
            with self.subTest(quality=quality):
                stream = find_best_stream(PORTRAIT_FORMATS, quality=quality)
                self.assertEqual((stream.itag, stream.quality), (itag, label))

        player = {"streamingData": {"formats": PORTRAIT_FORMATS}}
        with patch.object(extractor, "find_cookies_path", return_value=None), \
             patch.object(extractor, "_iter_player_responses", return_value=[(player, None)]):
            self.assertEqual([item["quality"] for item in extractor.list_formats(VIDEO_ID)], ["480p", "720p", "1080p"])


class TestFeatureDownloads(unittest.TestCase):
    def test_existing_directory_receives_default_name(self):
        result = StreamResult(url=AAC["url"], title="Audio", container="mp4", mime_type="audio/mp4")
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(downloader, "download_with_resume", side_effect=lambda url, output, **kwargs: output):
            self.assertEqual(Path(downloader.download(result, output=folder)), Path(folder) / "Audio.m4a")

    def test_batch_uses_separate_paths_for_different_videos_with_the_same_title(self):
        def extract(video_id, **kwargs):
            return StreamResult(video_id=video_id, title="Same", container="mp4")

        def save(result, output, **kwargs):
            Path(output).write_text(result.video_id, encoding="utf-8")
            return output

        with tempfile.TemporaryDirectory() as folder, \
             patch.object(extractor, "get_stream_url", side_effect=extract), \
             patch.object(downloader, "download", side_effect=save):
            results = downloader.batch_download(["first", "second", "first"], output_dir=folder, concurrent=3, quiet=True)
            self.assertEqual(len(results), 3)
            self.assertEqual(len({output for _, _, output in results}), 2)
            for video_id, ok, output in results:
                self.assertTrue(ok)
                self.assertEqual(Path(output).read_text(encoding="utf-8"), video_id)


class TestMetadataFeatures(unittest.TestCase):
    def test_channel_subscribers_come_from_the_requested_header(self):
        channel_header = {
            "pageHeaderRenderer": {"content": {"pageHeaderViewModel": {"metadata": {
                "contentMetadataViewModel": {"metadataRows": [{"metadataParts": [
                    {"accessibilityLabel": "4.56 million subscribers, 445 videos"},
                ]}]},
            }}}},
        }
        payload = {"contents": {"label": "Other channel, 105 subscribers"}, "header": channel_header}
        html = f"<script>var ytInitialData = {json.dumps(payload)};</script>"
        self.assertEqual(metadata._channel_subscriber_count(html), "4.56 million subscribers")

    def test_thumbnail_falls_back_when_max_resolution_is_unavailable(self):
        unavailable = HTTPError("https://i.ytimg.com", 404, "Not found", {}, io.BytesIO())
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(metadata, "http_request", side_effect=[unavailable, (200, {}, b"image")]) as request:
            result = metadata.download_thumbnail(VIDEO_ID, output=folder)
            self.assertEqual(Path(result).read_bytes(), b"image")
            urls = [call.args[0] for call in request.call_args_list]
            self.assertTrue(urls[0].endswith("maxresdefault.jpg"))
            self.assertTrue(urls[1].endswith("hq720.jpg"))

    def test_invalid_config_shape_uses_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            config_path = Path(folder) / "config.json"
            config_path.write_text("[]", encoding="utf-8")
            with patch.object(utils, "CONFIG_FILE", str(config_path)):
                self.assertEqual(utils.load_config(), utils.DEFAULT_CONFIG)


class TestSubtitleExport(unittest.TestCase):
    tracks = {
        "en-US": [
            {"url": "https://www.youtube.com/api/timedtext?kind=asr", "lang": "en-US", "is_auto": True, "is_translated": False},
            {"url": "https://www.youtube.com/api/timedtext?lang=en-US&sig=x%2fy&fmt=json3", "lang": "en-US", "is_auto": False, "is_translated": False},
        ],
    }
    webvtt = b"""WEBVTT\nKind: captions\n\nNOTE provider metadata\n\ncue-1\n00:01.250 --> 00:03.500 align:start\n<v Speaker>Hello &amp; welcome</v>\nnext line\n\n01:02:03.000 --> 01:02:04.000\n<c>Second cue</c>\n"""

    def test_srt_export_selects_manual_track_and_preserves_signed_query(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(metadata, "list_subtitles", return_value=self.tracks), \
             patch.object(metadata, "load_cookie_data", return_value=("cookie=fixture", "", None)), \
             patch.object(metadata, "http_request", return_value=(200, {}, self.webvtt)) as request:
            output = metadata.download_subtitles(VIDEO_ID, output=folder, language="EN", subtitle_format="srt")
            self.assertEqual(Path(output).name, f"{VIDEO_ID}.en-US.srt")
            self.assertEqual(Path(output).read_text(), (
                "1\n00:00:01,250 --> 00:00:03,500\nHello & welcome\nnext line\n\n"
                "2\n01:02:03,000 --> 01:02:04,000\nSecond cue\n"
            ))
        self.assertEqual(request.call_args.args[0], "https://www.youtube.com/api/timedtext?lang=en-US&sig=x%2fy&fmt=vtt")
        self.assertEqual(request.call_args.kwargs["headers"]["Cookie"], "cookie=fixture")

    def test_vtt_passthrough_and_invalid_response_leaves_existing_file_intact(self):
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(metadata, "list_subtitles", return_value=self.tracks), \
             patch.object(metadata, "load_cookie_data", return_value=("", "", None)), \
             patch.object(metadata, "http_request", side_effect=[(200, {}, self.webvtt), (200, {}, b"WEBVTT\n\n")]):
            path = Path(folder) / "captions.vtt"
            self.assertEqual(metadata.download_subtitles(VIDEO_ID, output=str(path)), str(path))
            self.assertEqual(path.read_bytes(), self.webvtt)
            with self.assertRaisesRegex(RuntimeError, "empty caption track"):
                metadata.download_subtitles(VIDEO_ID, output=str(path))
            self.assertEqual(path.read_bytes(), self.webvtt)

    def test_missing_language_reports_available_languages(self):
        with patch.object(metadata, "list_subtitles", return_value=self.tracks):
            with self.assertRaisesRegex(ValueError, "Available languages: en-US"):
                metadata.download_subtitles(VIDEO_ID, language="fr")


class TestCliFeatures(unittest.TestCase):
    def test_get_uses_saved_settings_and_explicit_flags_override_them(self):
        config = dict(utils.DEFAULT_CONFIG, default_quality="720p", proxy="http://proxy.example:8080", default_timeout=7)
        for options, quality in (([], "720p"), (["-q", "480p"], "480p"), (["-f", "360"], 360)):
            with self.subTest(options=options), \
                 patch("sys.argv", ["aytube", "get", VIDEO_ID, *options]), \
                 patch.object(cli, "load_config", return_value=config), \
                 patch.object(cli, "get_stream_url", return_value=StreamResult(url=AAC["url"])) as stream, \
                 redirect_stdout(io.StringIO()):
                cli.main()
                self.assertEqual(stream.call_args.kwargs["quality"], quality)
                self.assertEqual(stream.call_args.kwargs["proxy"], config["proxy"])
                self.assertEqual(stream.call_args.kwargs["timeout"], 7)

    def test_empty_subtitle_results_are_valid_json(self):
        with patch("sys.argv", ["aytube", "subs", VIDEO_ID, "--json"]), \
             patch.object(cli, "load_config", return_value=utils.DEFAULT_CONFIG), \
             patch.object(cli, "list_subtitles", return_value={}), \
             redirect_stdout(io.StringIO()) as output:
            cli.main()
            self.assertEqual(json.loads(output.getvalue()), {})

    def test_subtitle_export_reports_saved_path_as_json(self):
        with patch("sys.argv", ["aytube", "subs", VIDEO_ID, "--lang", "en", "--subtitle-format", "srt", "--json"]), \
             patch.object(cli, "load_config", return_value=utils.DEFAULT_CONFIG), \
             patch.object(cli, "download_subtitles", return_value="caption.srt") as export, \
             redirect_stdout(io.StringIO()) as output:
            cli.main()
            self.assertEqual(json.loads(output.getvalue()), {"path": "caption.srt"})
        self.assertEqual(export.call_args.kwargs["language"], "en")
        self.assertEqual(export.call_args.kwargs["subtitle_format"], "srt")

    def test_failed_batch_emits_json_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "batch.txt"
            path.write_text(VIDEO_ID, encoding="utf-8")
            with patch("sys.argv", ["aytube", "batch", str(path), "--json"]), \
                 patch.object(cli, "load_config", return_value=utils.DEFAULT_CONFIG), \
                 patch.object(cli, "batch_download", return_value=[(VIDEO_ID, False, "unavailable")]), \
                 redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as exit_status:
                cli.main()
            self.assertEqual(exit_status.exception.code, 1)
            self.assertEqual(json.loads(output.getvalue()), [
                {"url": VIDEO_ID, "success": False, "error": "unavailable"},
            ])
