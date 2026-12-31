import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import environment as env


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="程序 测试 ")
        self.addCleanup(tmp.cleanup)
        self.exe = Path(tmp.name) / "chrome.exe"
        self.exe.touch()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(env, "XHS", self.exe))
        self.spawn = self.enterContext(patch("subprocess.Popen"))
        self.ready = dict.fromkeys((9222, 18060), (env.OK, ""))
        self.down = dict.fromkeys(self.ready, (env.MISSING, ""))

    def test_path_with_spaces(self):
        with patch.dict(os.environ, STUDYAGENT_CHROME=str(self.exe)):
            self.assertEqual(env.chrome_path(), self.exe)

    def test_conflicts(self):
        row = dict(port=9222, path=str(self.exe), address=env.HOST, match=True)
        for changes in (dict(address="0.0.0.0"), dict(match=False), dict(path="unknown")):
            self.assertEqual(env.service(9222, [row | changes], self.exe)[0], env.ERROR)
        self.assertEqual(env.launch(None, self.down), 1)
        self.assertEqual(env.launch(self.exe, self.down | {9222: (env.ERROR, "")}), 1)
        self.spawn.assert_not_called()

    def test_already_running(self):
        self.assertEqual(env.launch(self.exe, self.ready), 0)
        self.spawn.assert_not_called()

    def test_no_launch_in_diagnostic(self):
        with patch.object(env, "capture", return_value="test"):
            self.assertEqual(env.diagnose(self.exe, self.down), 1)
        self.spawn.assert_not_called()

    def test_start(self):
        with patch.object(env, "inspect_services", return_value=self.ready), patch("time.sleep"):
            self.assertEqual(env.launch(self.exe, self.down), 0)
        chrome, xhs = self.spawn.call_args_list
        self.assertIn(str(self.exe), chrome.args[0])
        self.assertIn("127.0.0.1:18060", xhs.args[0])
        self.assertEqual(xhs.kwargs["cwd"], env.BIN)

    def test_errors(self):
        self.assertEqual(env.launch(self.exe, self.down, timeout=0), 1)
        self.spawn.side_effect = PermissionError
        self.assertEqual(env.launch(self.exe, self.down), 1)

    def test_health(self):
        row = dict(port=18060, path=str(self.exe), address=env.HOST)
        health = {"data": {"status": "healthy", "service": "xiaohongshu-mcp"}}
        with patch.object(env, "probe", side_effect=[(200, health), (401, {}), TimeoutError()]):
            self.assertEqual(env.service(18060, [row], self.exe)[0], env.OK)
            self.assertEqual(env.service(18060, [row], self.exe)[0], env.ERROR)

    def test_reject_auth_mismatch(self):
        row = dict(port=18060, path=str(self.exe), address=env.HOST)
        health = {"data": {"status": "healthy", "service": "xiaohongshu-mcp"}}
        with patch.dict(os.environ, AUTH_TOKEN="test-only"), patch.object(
                env, "probe", side_effect=[(200, health), (405, {})]):
            self.assertEqual(env.service(18060, [row], self.exe)[0], env.ERROR)
