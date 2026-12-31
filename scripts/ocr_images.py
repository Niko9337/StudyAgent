"""
本地免费图片 OCR 脚本（基于 RapidOCR ONNX Runtime）。

固定运行方式（严禁污染系统默认 Python 环境）：
    uv run --python 3.12 --with-requirements requirements-ocr.txt scripts/ocr_images.py --urls <url1> <url2> ... -o <output.md>
    uv run --python 3.12 --with-requirements requirements-ocr.txt scripts/ocr_images.py --dir <image_dir> -o <output.md>
    uv run --python 3.12 --with-requirements requirements-ocr.txt scripts/ocr_images.py <url1> <url2> -o <output.md>
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import socket
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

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


def _load_urls_from_file(file_path: Path) -> list[str]:
    raw = file_path.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return []
    if raw.startswith("["):
        data = json.loads(raw)
        if not all(isinstance(item, str) for item in data):
            raise ValueError
        return [item.strip() for item in data if item.strip()]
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

    def key(path):
        parts = re.split(r"([0-9]+)", path.name.casefold())
        return [int(v) if i % 2 else v for i, v in enumerate(parts)], path.name

    return sorted(files, key=key)


def validate_public_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise ValueError("unsafe URL")
    host = parsed.hostname
    addresses = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    ips = [ipaddress.ip_address(a[4][0]) for a in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise ValueError("non-public address")


def download_image(session, url, dest_dir, index, explicit_referer=None, timeout=30):
    import requests

    suffix = Path(urlparse(url).path).suffix.lower()
    target = dest_dir / f"img_{index:03d}{suffix if suffix in IMAGE_EXTENSIONS else '.jpg'}"
    for attempt in range(3):
        current = url
        try:
            for _ in range(5):
                validate_public_url(current)
                headers = {"User-Agent": DEFAULT_USER_AGENT,
                           "Referer": infer_referer(current, explicit_referer)}
                with session.get(current, headers=headers, timeout=timeout,
                                 stream=True, allow_redirects=False) as resp:
                    if resp.is_redirect:
                        current = urljoin(current, resp.headers["Location"])
                        continue
                    resp.raise_for_status()
                    if resp.headers.get("Content-Type", "").startswith("text/"):
                        raise ValueError("unexpected text")
                    with target.open("wb") as out:
                        for chunk in resp.iter_content(chunk_size=65536):
                            if out.tell() + len(chunk) > 32 * 1024 * 1024:
                                raise ValueError("image too large")
                            out.write(chunk)
                    if not target.stat().st_size:
                        raise ValueError("empty response")
                    return target
            raise ValueError("too many redirects")
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code not in (500, 502, 503, 504) or attempt == 2:
                raise
        except (requests.Timeout, requests.ConnectionError,
                requests.exceptions.ChunkedEncodingError, socket.gaierror):
            if attempt == 2:
                raise
        time.sleep(1 << attempt)


def extract_lines(engine, path):
    result, _ = engine(str(path))
    lines = []
    for box, text, score in result or []:
        if text.strip():
            lines.append({"text": text.strip(), "confidence": float(score),
                          "box": [[float(x), float(y)] for x, y in box]})
    return lines


def process(args, sources, engine, session, tmp):
    results, downloads, recognized = [], {}, {}
    for idx, (kind, src) in enumerate(sources, 1):
        # URL 路径也可能带签名。使用输入序号和完整 URL 摘要回查本地清单。
        source = src
        if kind == "url":
            source = "url-sha256:" + hashlib.sha256(src.encode()).hexdigest()
        item = dict(index=idx, kind=kind, source=source, status="failed", lines=[],
                    sha256=None, duplicate_of=None, error=None)
        results.append(item)
        stage = "download" if kind == "url" else "read"
        try:
            if kind == "url":
                if src not in downloads:
                    downloads[src] = download_image(session, src, tmp, idx, args.referer, args.timeout)
                path = downloads[src]
            else:
                path = Path(src)
            stage = "read"
            with path.open("rb") as stream:
                fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
            item["sha256"] = fingerprint
            stage = "ocr"
            if fingerprint in recognized:
                item["duplicate_of"], lines = recognized[fingerprint]
            else:
                lines = extract_lines(engine, path)
                recognized[fingerprint] = (idx, lines)
            item.update(status="ok" if lines else "empty", lines=lines)
        except Exception as exc:
            code = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"HTTP {code}" if code else type(exc).__name__
            item["error"] = f"{stage}: {reason}"
    return results


def markdown(items):
    blocks = []
    for item in items:
        body = "\n".join(line["text"] for line in item["lines"])
        if item["error"]:
            body = "> 识别失败：" + item["error"]
        source = item["source"].replace(chr(96), "'").replace("\n", " ")
        blocks.append(f"### 图片 {item['index']}\n\n> 来源：{source}\n\n"
                      + (body or "_（未识别到文字）_"))
    return "\n\n".join(blocks) + "\n"


def write_output(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="下载网络图片（自动补齐 Referer）或读取本地图片目录，使用 RapidOCR 识别文字并输出为 Markdown。",
        epilog=(
            "固定运行方式：\n"
            "  uv run --python 3.12 --with-requirements requirements-ocr.txt "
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
    parser.add_argument("--json-output", type=Path, help="结构化 JSON 输出路径")
    return parser.parse_args(argv)


def collect(args):
    sources: list[tuple[str, str]] = []  # ("url" | "file", value)

    for item in args.inputs:
        if "://" in item:
            sources.append(("url", item))
        else:
            p = Path(item)
            if p.is_dir():
                for img in _collect_dir_images(p):
                    sources.append(("file", str(img)))
            else:
                sources.append(("file", item))

    for url in args.urls:
        sources.append(("url", url))

    if args.urls_file:
        for url in _load_urls_from_file(args.urls_file):
            sources.append(("url", url))

    if args.image_dir:
        for img in _collect_dir_images(args.image_dir):
            sources.append(("file", str(img)))

    return sources


def run(args):
    sources = collect(args)
    targets = [args.output] + ([args.json_output] if args.json_output else [])
    inputs = [Path(v) for kind, v in sources if kind == "file"]
    if args.urls_file:
        inputs.append(args.urls_file)
    paths = [p.resolve() for p in targets]
    if (not sources or args.timeout <= 0 or len(set(paths)) != len(paths)
            or any(p.resolve() in paths for p in inputs) or any(p.is_dir() for p in paths)):
        raise ValueError
    try:
        import requests
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
    except Exception as exc:
        print(f"OCR 初始化失败 ({type(exc).__name__})，请检查 Python 3.12 和 requirements-ocr.txt", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="studyagent_ocr_") as tmp, requests.Session() as session:
        session.trust_env = False
        items = process(args, sources, engine, session, Path(tmp))

    content = markdown(items)
    if args.append and args.output.exists():
        previous = args.output.read_text(encoding="utf-8")
        content = previous + ("\n\n" if previous else "") + content
    if args.json_output:
        data = {"schema_version": 1, "runs": []}
        if args.append and args.json_output.exists():
            data = json.loads(args.json_output.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("schema_version") != 1
                    or not isinstance(data.get("runs"), list)):
                raise ValueError
        data["runs"].append({"images": items})
        write_output(args.json_output, json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    write_output(args.output, content)
    ok = sum(i["status"] == "ok" for i in items)
    empty = sum(i["status"] == "empty" for i in items)
    print(f"OCR 完成：共 {len(items)}，成功 {ok}，空白 {empty}，失败 {len(items)-ok-empty}")
    return 0 if ok == len(items) else (3 if ok else 1)


def main(argv=None):
    args = parse_args(argv)
    try:
        return run(args)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"输入、清单或输出异常 ({type(exc).__name__})，请检查路径、格式与权限。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
