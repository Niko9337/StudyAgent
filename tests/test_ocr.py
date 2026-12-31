import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from scripts import ocr_images as ocr


class OCRTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="中文 路径 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "结果.md"
        self.data = self.root / "结果.json"
        self.engine = MagicMock(return_value=([([[1, 2], [3, 4]], " 内容 ", .93)], None))
        engine = patch("rapidocr_onnxruntime.RapidOCR", return_value=self.engine)
        self.factory = engine.start()
        self.addCleanup(engine.stop)
        for target in ("time.sleep", "socket.getaddrinfo"):
            mock = patch(target, return_value=[(0, 0, 0, "", ("8.8.8.8", 443))])
            mock.start()
            self.addCleanup(mock.stop)
        get = patch("requests.Session.get", side_effect=AssertionError("network forbidden"))
        self.get = get.start()
        self.addCleanup(get.stop)

    def invoke(self, *argv):
        self.log = io.StringIO()
        with redirect_stdout(self.log), redirect_stderr(self.log):
            return ocr.main([*map(str, argv), "-o", str(self.out), "--json-output", str(self.data)])

    def images(self):
        return json.loads(self.data.read_text("utf8"))["runs"][-1]["images"]

    def sample(self, name="空 格.png", content=b"data"):
        path = self.root / name
        path.write_bytes(content)
        return path

    def test_sort_mapping_and_reuse(self):
        for i in (1, 10, 2):
            self.sample(f"图{i}.png")
        self.assertEqual(self.invoke("--dir", self.root), 0)
        rows = self.images()
        self.assertEqual([Path(i["source"]).stem for i in rows], ["图1", "图2", "图10"])
        self.engine.assert_called_once()
        self.assertEqual(rows[2]["duplicate_of"], 1)
        self.assertEqual(rows[0]["lines"][0], dict(box=[[1, 2], [3, 4]], text="内容", confidence=.93))
        self.assertIn("### 图片 3", self.out.read_text("utf8"))

    def test_partial_and_append(self):
        path = self.sample()
        self.assertEqual(self.invoke(path, self.root / "missing"), 3)
        self.assertEqual([i["status"] for i in self.images()], ["ok", "failed"])
        self.assertEqual(self.invoke(path, "--append"), 0)
        self.assertEqual(len(json.loads(self.data.read_text("utf8"))["runs"]), 2)
        self.assertEqual(self.out.read_text("utf8").count("### 图片 1"), 2)

    def test_empty(self):
        for result in (None, [], [([], "   ", .5)]):
            self.engine.return_value = result, None
            self.assertEqual(self.invoke(self.sample()), 1)
            self.assertEqual(self.images()[0]["status"], "empty")

    def test_failure(self):
        self.engine.side_effect = RuntimeError("private")
        self.assertEqual(self.invoke(self.sample()), 1)
        self.assertEqual(self.images()[0]["error"], "ocr: RuntimeError")
        self.assertNotIn("private", self.out.read_text("utf8"))

    def test_invalid_and_dependency_failure(self):
        self.assertEqual(self.invoke("--dir", self.root / "missing"), 2)
        self.assertEqual(self.invoke("--urls-file", self.sample("bad.txt", b"[")), 2)
        self.assertEqual(self.invoke(self.out), 2)
        self.factory.side_effect = ImportError
        self.assertEqual(self.invoke(self.sample()), 2)

    def test_timeout_and_redaction(self):
        self.get.side_effect = requests.Timeout("private")
        self.assertEqual(self.invoke("--urls", "https://example.org/private?a=private"), 1)
        self.assertEqual(self.get.call_count, 3)
        for content in (self.log.getvalue(), self.out.read_text("utf8"), self.data.read_text("utf8")):
            self.assertNotIn("private", content)

    def test_http_403_no_retry(self):
        resp = MagicMock(is_redirect=False, status_code=403)
        resp.__enter__.return_value = resp
        resp.raise_for_status.side_effect = requests.HTTPError(response=resp)
        self.get.side_effect = [resp]
        self.assertEqual(self.invoke("https://example.org/image"), 1)
        self.get.assert_called_once()
        self.assertEqual(self.images()[0]["error"], "download: HTTP 403")

    def test_retry_recovery_and_url_file(self):
        resp = MagicMock(is_redirect=False, headers={})
        resp.__enter__.return_value = resp
        resp.iter_content.return_value = [b"png"]
        self.get.side_effect = [requests.Timeout(), resp]
        url = "https://example.org/image"
        manifest = self.sample("清单.txt", json.dumps([url, url]).encode("utf-8-sig"))
        self.assertEqual(self.invoke("--urls-file", manifest), 0)
        self.assertEqual(self.get.call_count, 2)
        self.engine.assert_called_once()

    def test_private_destination(self):
        with patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("127.0.0.1", 80))]):
            self.assertEqual(self.invoke("--urls", "http://localhost/"), 1)
        self.get.assert_not_called()

    def test_redirect_checked_before_second_request(self):
        resp = MagicMock(is_redirect=True, headers={"Location": "http://127.0.0.1/private"})
        resp.__enter__.return_value = resp
        self.get.side_effect = [resp]
        answers = [[(0, 0, 0, "", (host, 80))] for host in ("8.8.8.8", "127.0.0.1")]
        with patch("socket.getaddrinfo", side_effect=answers):
            self.assertEqual(self.invoke("https://example.org/image"), 1)
        self.get.assert_called_once()
        self.engine.assert_not_called()

    def test_conflicting_outputs_preserve_source(self):
        self.enterContext(redirect_stderr(io.StringIO()))
        path = self.sample()
        self.assertEqual(ocr.main([str(path), "-o", str(path)]), 2)
        self.assertEqual(path.read_bytes(), b"data")
        self.assertEqual(ocr.main([str(path), "-o", str(self.out), "--json-output", str(self.out)]), 2)
        self.assertFalse(self.out.exists())
