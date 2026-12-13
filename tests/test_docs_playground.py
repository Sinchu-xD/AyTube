"""Cover the docs runner's command validation and local HTTP entry point."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aytube import __version__
from aytube.__main__ import build_parser
from examples.docs_playground import MAX_STDOUT_BYTES, PlaygroundHandler, build_args, read_output, run_command


class PlaygroundCommands(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.scratch = Path(directory.name)

    def test_supported_commands_use_the_real_parser(self):
        for command in (
            "get", "list", "download", "resume", "batch", "info", "subs", "search",
            "thumb", "chapters", "related", "setup", "show",
        ):
            with self.subTest(command=command):
                args = build_args({"command": command}, self.scratch)
                self.assertEqual(build_parser().parse_args(args).command, command)

    def test_batch_uses_only_video_ids_and_a_temporary_output(self):
        args = build_args({
            "command": "batch",
            "target": "https://youtu.be/dQw4w9WgXcQ, jNQXAC9IVRw",
            "output": "/private/file",
            "cookies": "/private/cookies",
            "proxy": "https://example.invalid/",
        }, self.scratch)
        parsed = build_parser().parse_args(args)
        self.assertEqual((parsed.url, parsed.output, parsed.format), ("urls.txt", "downloads/", 18))
        self.assertIsNone(parsed.cookies)
        self.assertIsNone(parsed.proxy)
        self.assertEqual((self.scratch / "urls.txt").read_text().splitlines(), ["dQw4w9WgXcQ", "jNQXAC9IVRw"])

    def test_no_unrecognized_commands_or_provider_urls(self):
        for request in (
            {"command": "bash"},
            {"command": ["get"]},
            {"command": "info", "target": "https://youtube.com.example.invalid/watch?v=dQw4w9WgXcQ"},
            {"command": "download", "itag": "18; sh"},
            {"command": "search", "limit": 0},
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                build_args(request, self.scratch)

    def test_search_keeps_dash_prefixed_input_positional(self):
        args = build_args({"command": "search", "target": "--not-a-flag", "limit": 2}, self.scratch)
        self.assertEqual(build_parser().parse_args(args).url, "--not-a-flag")

    def test_runner_returns_actual_version_and_setup_output(self):
        for command, expected in (("version", "aytube " + __version__), ("setup", "Configuration saved")):
            with self.subTest(command=command):
                result = run_command({"command": command})
                self.assertEqual(result["source"], "local-cli")
                self.assertEqual(result["exitCode"], 0)
                self.assertIn(expected, result["stdout"])
                self.assertGreater(result["elapsedMs"], 0)
                self.assertEqual(result["files"], [])

    def test_runner_cookie_path_is_local_and_absent_from_results(self):
        cookie_path = self.scratch / "test-cookies.txt"
        cookie_path.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        result = run_command({"command": "version"}, cookies_file=cookie_path)
        self.assertEqual(result["exitCode"], 0)
        self.assertNotIn(str(cookie_path), json.dumps(result))
        cookie_path.unlink()
        result = run_command({"command": "version"}, cookies_file=cookie_path)
        self.assertEqual(result["exitCode"], 1)
        self.assertNotIn(str(cookie_path), result["stderr"])

    def test_large_format_json_retains_its_full_output(self):
        output = self.scratch / "stdout.txt"
        formats = [{"itag": itag, "url": "https://example.invalid/" + "x" * 2048} for itag in range(50)]
        output.write_text(json.dumps(formats), encoding="utf-8")
        self.assertGreater(output.stat().st_size, 64 * 1024)
        self.assertEqual(json.loads(read_output(output, MAX_STDOUT_BYTES)), formats)


class MemoryRequest:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = io.BytesIO()

    def makefile(self, *args, **kwargs):
        return self.input

    def sendall(self, data):
        self.output.write(data)


class PlaygroundHttp(unittest.TestCase):
    def request(self, raw):
        wire = MemoryRequest(raw.encode())
        server = SimpleNamespace(server_port=8765)
        with patch.object(PlaygroundHandler, "log_message"):
            PlaygroundHandler(wire, ("127.0.0.1", 40000), server)
        header, body = wire.output.getvalue().split(b"\r\n\r\n", 1)
        return int(header.split()[1]), json.loads(body)

    def test_browser_status_and_live_version(self):
        code, status = self.request("GET /api/playground/status HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n\r\n")
        self.assertEqual((code, status["version"]), (200, __version__))
        code, result = self.request(
            'POST /api/playground/run HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n'
            'Origin: http://127.0.0.1:8765\r\nContent-Type: application/json\r\nContent-Length: 21\r\n'
            '\r\n{"command":"version"}'
        )
        self.assertEqual((code, result["exitCode"]), (200, 0))
        self.assertEqual(result["stdout"].strip(), "aytube " + __version__)

    def test_cross_origin_request_is_rejected(self):
        with patch("examples.docs_playground.run_command") as run:
            code, response = self.request(
                "POST /api/playground/run HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n"
                "Origin: https://example.invalid\r\nContent-Type: application/json\r\n\r\n"
            )
        self.assertEqual(code, 403)
        self.assertIn("error", response)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
