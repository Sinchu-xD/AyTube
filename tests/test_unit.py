#!/usr/bin/env python3
"""Unit tests for AyTube (offline, no network required)."""

import unittest
from aytube import extract_video_id


class TestExtractVideoId(unittest.TestCase):
    """Test YouTube URL parsing and video ID extraction."""

    def test_standard_watch_url(self):
        self.assertEqual(
            extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_short_youtu_be_url(self):
        self.assertEqual(
            extract_video_id("https://youtu.be/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_shorts_url(self):
        self.assertEqual(
            extract_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_embed_url(self):
        self.assertEqual(
            extract_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_watch_with_timestamp(self):
        self.assertEqual(
            extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30"),
            "dQw4w9WgXcQ",
        )

    def test_watch_with_extra_query_params(self):
        self.assertEqual(
            extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLrAXtmRdnEQy4Q5Z"),
            "dQw4w9WgXcQ",
        )

    def test_http_protocol(self):
        self.assertEqual(
            extract_video_id("http://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_plain_id_passthrough(self):
        vid = extract_video_id("dQw4w9WgXcQ")
        self.assertEqual(vid, "dQw4w9WgXcQ")
        self.assertEqual(len(vid), 11)


class TestAuthAndCipherHelpers(unittest.TestCase):
    """Test SAPISIDHASH, cipher URL helpers, and lockup parsing (offline)."""

    def test_build_sapisidhash(self):
        from aytube.utils import build_sapisidhash
        self.assertEqual(build_sapisidhash(""), "")
        hdr = build_sapisidhash("test_sapisid_value")
        self.assertTrue(hdr.startswith("SAPISIDHASH "))
        ts, digest = hdr.split(" ", 1)[1].split("_", 1)
        self.assertTrue(ts.isdigit())
        self.assertEqual(len(digest), 40)

    def test_decode_and_resolve_signature_format(self):
        from aytube.cipher import decode_signature_cipher, resolve_signature_format
        sc = "s=ABC123&sp=sig&url=https%3A%2F%2Fexample.com%2Fvideoplayback%3Fitag%3D18"
        parts = decode_signature_cipher(sc)
        self.assertEqual(parts["s"], "ABC123")
        self.assertEqual(parts["sp"], "sig")
        resolved = resolve_signature_format({"signatureCipher": sc})
        self.assertIn("sig=ABC123", resolved)

    def test_parse_lockup_view_model(self):
        from aytube.innertube import _parse_lockup_view_model
        lockup = {
            "rendererContext": {
                "commandContext": {
                    "onTap": {"innertubeCommand": {"watchEndpoint": {"videoId": "dQw4w9WgXcQ"}}}
                }
            },
            "metadata": {
                "lockupMetadataViewModel": {
                    "title": {"content": "Sample Title"},
                    "metadata": {
                        "contentMetadataViewModel": {
                            "metadataRows": [
                                {"metadataParts": [{"text": {"content": "Sample Channel"}}]},
                                {"metadataParts": [{"text": {"content": "1M views"}}]},
                            ]
                        }
                    },
                }
            },
            "contentImage": {
                "thumbnailViewModel": {
                    "image": {"sources": [{"url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}]}
                }
            },
        }
        seen: set[str] = set()
        parsed = _parse_lockup_view_model(lockup, seen)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["video_id"], "dQw4w9WgXcQ")
        self.assertEqual(parsed["title"], "Sample Title")
        self.assertEqual(parsed["channel"], "Sample Channel")
        self.assertIn("dQw4w9WgXcQ", seen)
        self.assertIsNone(_parse_lockup_view_model(lockup, seen))


if __name__ == "__main__":
    unittest.main()
