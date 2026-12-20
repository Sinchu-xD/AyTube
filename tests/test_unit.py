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


class TestCrashAutoRecovery(unittest.TestCase):
    """Test keep-alive socket recovery and warm Node worker respawn (offline)."""

    def test_keepalive_stale_socket_recovers(self):
        import http.client
        from unittest.mock import MagicMock, patch
        from aytube.utils import _get_thread_pool, close_http_connections, http_request

        close_http_connections()
        stale_conn = MagicMock()
        stale_conn.sock = object()
        stale_conn.request.side_effect = http.client.RemoteDisconnected("closed")

        fresh_resp = MagicMock()
        fresh_resp.status = 200
        fresh_resp.getheaders.return_value = [("Content-Type", "application/json")]
        fresh_resp.read.return_value = b'{"ok":true}'
        fresh_resp.will_close = False

        fresh_conn = MagicMock()
        fresh_conn.sock = object()
        fresh_conn.getresponse.return_value = fresh_resp

        pool = _get_thread_pool()
        pool[("https", "example.com")] = stale_conn

        with patch("aytube.utils._IPv4HTTPSConnection", return_value=fresh_conn):
            status, _, body = http_request("https://example.com/test")

        self.assertEqual(status, 200)
        self.assertEqual(body, b'{"ok":true}')
        stale_conn.close.assert_called()
        close_http_connections()

    def test_warm_node_worker_crash_respawns(self):
        import os
        import shutil
        from aytube import cipher

        if not shutil.which("node"):
            self.skipTest("node binary not available")

        cipher.close_cipher_workers()
        solver = cipher._PlayerSolver.__new__(cipher._PlayerSolver)
        solver.js_hash = "unit_test_bundle"
        solver.aes_key = None
        solver._node = shutil.which("node")
        solver._py_sig_fn = None
        solver._tv_bundle_code = (
            "function __solveSig(s){ return s + '_sig'; }\n"
            "function __solveN(n){ return n + '_n'; }\n"
        )
        solver._tv_bundle_path = None

        res1 = solver.solve_batch([("abc", "xyz")])
        self.assertEqual(res1, [("abc_sig", "xyz_n")])

        # Simulate worker crash AND deleted cache file
        with cipher._WORKER_LOCK:
            if cipher._WARM_WORKER is not None:
                proc, bpath = cipher._WARM_WORKER
                proc.kill()
                proc.wait(timeout=2)
                if os.path.isfile(bpath):
                    os.unlink(bpath)

        res2 = solver.solve_batch([("def", "uvw")])
        self.assertEqual(res2, [("def_sig", "uvw_n")])
        cipher.close_cipher_workers()


class TestNTransformExtraction(unittest.TestCase):
    def test_find_n_transform_call_variants(self):
        from aytube.cipher import _find_n_transform_call

        tbl = ["x", "n", "set"]
        # Literal first arg + XOR second arg + var declaration (web_20261215 player style)
        k = 4195
        s_js = (
            f"var f=ca(5,e^{k ^ 1903},c);"
            f"d[ba[e^{k ^ 2}]](ba[e^{k ^ 1}],f);"
        )
        self.assertEqual(_find_n_transform_call(s_js, tbl, "ba"), ("ca", 5, 1903))

        # Both args XOR'd, no var declaration (older style)
        legacy_js = (
            f"f=cb(e^{k ^ 12},e^{k ^ 345},c);"
            f"d[ba[e^{k ^ 2}]](ba[e^{k ^ 1}],f);"
        )
        self.assertEqual(_find_n_transform_call(legacy_js, tbl, "ba"), ("cb", 12, 345))

        # Both args literal integers with let declaration
        lit_js = (
            f"let f=cc(7,888,c);"
            f"d[g.d[e^{k ^ 2}]](g.d[e^{k ^ 1}],f);"
        )
        self.assertEqual(_find_n_transform_call(lit_js, tbl, "g.d"), ("cc", 7, 888))


if __name__ == "__main__":
    unittest.main()
