"""
本地免费图片 OCR 脚本（基于 RapidOCR ONNX Runtime）。

固定运行方式（严禁污染系统默认 Python 环境）：
    uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py --urls <url1> <url2> ... -o <output.md>
    uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py --dir <image_dir> -o <output.md>
    uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py <url1> <url2> -o <output.md>
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import tempfile
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def infer_referer(url: str, explicit_referer: str | None = None) -> str:
    """根据图片 URL 域名自动补齐防盗链 Referer 请求头。"""
    if explicit_referer:
        return explicit_referer
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "xhscdn" in host or "xiaohongshu" in host:
        return "https://www.xiaohongshu.com/"
    if "hdslb" in host or "bilibili" in host or "biliimg" in host:
        return "https://www.bilibili.com/"
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}/"
    return ""


def _guess_extension(url: str, content_type: str | None) -> str:
    path_ext = Path(urlparse(url).path).suffix.lower()
    if path_ext in IMAGE_EXTENSIONS:
        return path_ext
    if content_type:
        mime = content_type.split(";")[0].strip().lower()
        ext = mimetypes.guess_extension(mime)
        if ext == ".jpe":
            return ".jpg"
        if ext:
            return ext
    return ".jpg"


def _load_urls_from_file(file_path: Path) -> list[str]:
    raw = file_path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if raw.startswith("["):
        data = json.loads(raw)
        return [str(item).strip() for item in data if str(item).strip()]
    return [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _collect_dir_images(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise FileNotFoundError(f"图片目录不存在: {directory}")
    files = [
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.name.lower())


def download_image(
    session,
    url: str,
    dest_dir: Path,
    index: int,
    explicit_referer: str | None = None,
    timeout: int = 30,
) -> Path:
    """下载单张图片到临时目录，自动附带 Referer 与 User-Agent。"""
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    referer = infer_referer(url, explicit_referer)
    if referer:
        headers["Referer"] = referer

    resp = session.get(url, headers=headers, timeout=timeout, stream=True)
    resp.raise_for_status()

    ext = _guess_extension(url, resp.headers.get("Content-Type"))
    target = dest_dir / f"img_{index:03d}{ext}"
    with target.open("wb") as f:
        for chunk in resp.iter_content(chunk_size=65536):
            if chunk:
                f.write(chunk)
    return target


def extract_text_lines(ocr_engine, image_path: Path) -> list[str]:
    """调用 RapidOCR 识别单张图片，返回按行排列的识别文本列表。"""
    result, _ = ocr_engine(str(image_path))
    if not result:
        return []
    lines: list[str] = []
    for item in result:
        if len(item) >= 2 and isinstance(item[1], str):
            text = item[1].strip()
            if text:
                lines.append(text)
    return lines


def build_markdown_sections(items: Iterable[tuple[int, str, list[str] | None, str | None]]) -> str:
    """将按顺序识别的结果整理为干净的 Markdown 文本。"""
    blocks: list[str] = []
    for idx, source, lines, error in items:
        header = f"### 图片 {idx}"
        if error:
            blocks.append(f"{header}\n\n> 识别失败：{error}\n> 来源：`{source}`")
        elif not lines:
            blocks.append(f"{header}\n\n_（未识别到文字）_")
        else:
            body = "\n".join(lines)
            blocks.append(f"{header}\n\n{body}")
    return "\n\n".join(blocks).strip() + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="下载网络图片（自动补齐 Referer）或读取本地图片目录，使用 RapidOCR 识别文字并输出为 Markdown。",
        epilog=(
            "固定运行方式：\n"
            "  uv run --python 3.12 --with rapidocr-onnxruntime --with requests "
            "scripts/ocr_images.py --urls <url1> <url2> -o output.md"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="可选位置参数：图片 URL、本地图片路径或本地图片目录。",
    )
    parser.add_argument(
        "--urls",
        nargs="+",
        default=[],
        help="图片 URL 列表（按传入顺序识别）。",
    )
    parser.add_argument(
        "--urls-file",
        type=Path,
        help="包含图片 URL 的文本文件（每行一个 URL）或 JSON 数组文件。",
    )
    parser.add_argument(
        "--dir",
        dest="image_dir",
        type=Path,
        help="本地图片目录路径（按文件名排序识别）。",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        required=True,
        help="输出 Markdown 文件路径。",
    )
    parser.add_argument(
        "--referer",
        default=None,
        help="手动指定 HTTP Referer（不指定时按图片域名自动补齐防盗链头）。",
    )
    parser.add_argument(
        "--append",
        action="store_true",
        help="以追加模式写入目标 Markdown 文件（默认覆盖写入）。",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="单张图片下载超时时间（秒），默认 30。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args(argv)

    sources: list[tuple[str, str]] = []  # ("url" | "file", value)

    for item in args.inputs:
        if item.startswith(("http://", "https://")):
            sources.append(("url", item))
        else:
            p = Path(item)
            if p.is_dir():
                for img in _collect_dir_images(p):
                    sources.append(("file", str(img)))
            elif p.is_file():
                sources.append(("file", str(p)))
            else:
                print(f"[警告] 跳过无效输入路径: {item}", file=sys.stderr)

    for url in args.urls:
        sources.append(("url", url))

    if args.urls_file:
        for url in _load_urls_from_file(args.urls_file):
            sources.append(("url", url))

    if args.image_dir:
        for img in _collect_dir_images(args.image_dir):
            sources.append(("file", str(img)))

    if not sources:
        print("[错误] 未提供任何图片 URL 或本地图片目录。", file=sys.stderr)
        return 2

    import requests
    from rapidocr_onnxruntime import RapidOCR

    ocr_engine = RapidOCR()
    results: list[tuple[int, str, list[str] | None, str | None]] = []

    with tempfile.TemporaryDirectory(prefix="studyagent_ocr_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        with requests.Session() as session:
            for idx, (kind, src) in enumerate(sources, start=1):
                try:
                    if kind == "url":
                        img_path = download_image(
                            session=session,
                            url=src,
                            dest_dir=tmp_dir,
                            index=idx,
                            explicit_referer=args.referer,
                            timeout=args.timeout,
                        )
                    else:
                        img_path = Path(src)

                    lines = extract_text_lines(ocr_engine, img_path)
                    results.append((idx, src, lines, None))
                except Exception as exc:
                    results.append((idx, src, None, str(exc)))

    markdown = build_markdown_sections(results)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.append and args.output.exists():
        existing = args.output.read_text(encoding="utf-8")
        sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
        args.output.write_text(existing + sep + markdown, encoding="utf-8")
    else:
        args.output.write_text(markdown, encoding="utf-8")

    ok_count = sum(1 for _, _, _, err in results if err is None)
    print(f"OCR 完成：共 {len(results)} 张图片（成功 {ok_count} 张），已写入 {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
