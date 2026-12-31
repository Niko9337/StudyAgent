import io
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch

from scripts.fetch_subtitle import classify, fetch


class SubtitleTests(unittest.TestCase):
    def test_categories(self):
        for error, label in (("code: -101", "登录失效"), ("HTTP Status 403", "访问受限"),
                             ("network issue", "请求失败"), ("unknown", "执行失败")):
            self.assertTrue(classify(1, "", error).startswith(label))
        self.assertIn("为空", classify(0, "Info: Subtitle file is empty.", ""))

    @patch("subprocess.run")
    def test_gate_output(self, run):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()) as log:
            path = Path(tmp) / "章节 2.md"
            url = "https://www.bilibili.com/video/BV0000000000?p=2"
            run.return_value = CompletedProcess([], 0, "Info: No subtitles available", "private")
            self.assertEqual(fetch(url, path), 1)
            self.assertFalse(path.exists())
            self.assertIn("未取得轨道", log.getvalue())
            self.assertNotIn("private", log.getvalue())
            text = "[00:01] 课堂"
            run.return_value = CompletedProcess([], 0, text, "")
            self.assertEqual(fetch(url, path), 0)
            self.assertEqual(path.read_text(encoding="utf8"), text)
            self.assertEqual(fetch(url, path), 2)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][2:], [url, "--no-asr", "--output-format",
                                                        "timestamped", "--no-clipboard"])
