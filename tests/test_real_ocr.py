"""使用本机模型，不联网。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw, ImageFont


class RealOCRTests(unittest.TestCase):
    def test_real_images(self):
        with tempfile.TemporaryDirectory(prefix="本地 样本 ") as tmp:
            root = Path(tmp)
            images = root / "试 题"
            images.mkdir()
            canvas = Image.new("RGB", (540, 130), "white")
            canvas.save(images / "2.png")
            ImageDraw.Draw(canvas).text((22, 25), "Study 123", fill="black",
                                        font=ImageFont.load_default(size=60))
            canvas.save(images / "1.png")
            (images / "10.png").write_bytes(b"corrupt")
            script = Path(__file__).resolve().parents[1] / "scripts" / "ocr_images.py"
            result = subprocess.run([sys.executable, str(script), "--dir", str(images),
                                     "-o", str(root / "结果.md"), "--json-output", str(root / "data.json")],
                                    capture_output=True, timeout=120)
            self.assertEqual(result.returncode, 3, result.stderr.decode("utf8", "replace"))
            rows = json.loads((root / "data.json").read_text("utf8"))["runs"][0]["images"]
            self.assertEqual([r["status"] for r in rows], ["ok", "empty", "failed"])
            self.assertIn("123", "".join(line["text"] for line in rows[0]["lines"]))
            self.assertTrue(rows[0]["lines"][0]["box"])
            self.assertGreater(rows[0]["lines"][0]["confidence"], 0)
