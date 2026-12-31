"""只在用户已确认视频和分 P 后调用。第三方错误正文可能包含敏感数据。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys


def classify(code, body, error):
    if code:
        message = error.casefold()
        if "code: -101" in message or "账号未登录" in message or "登录已失效" in message:
            return "登录失效或未登录"
        if "http status 403" in message or "code: -403" in message:
            return "访问受限"
        if "network issue" in message or "timeout" in message:
            return "请求失败"
        return "执行失败，原因未确认"
    text = body.strip()
    if text.startswith("Info: No subtitles"):
        return "未取得轨道，需核实登录与分 P"
    if not text or text.startswith("Info: Subtitle file is empty"):
        return "字幕为空"
    if text.startswith("Info:"):
        return "工具返回状态信息，待检查"
    return "已取得文本，待检查歌词或错配"


def fetch(video, output):
    if output.exists():
        print("输出已存在，请使用新路径")
        return 2
    try:
        result = subprocess.run(
            ["bilibili-subtitle-fetch", "fetch", video, "--no-asr", "--output-format",
             "timestamped", "--no-clipboard"],
            encoding="utf-8", capture_output=True, timeout=120,
            env=os.environ | {"PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        print("请求超时")
        return 1
    except (OSError, UnicodeError):
        print("无法执行字幕工具或解码失败，检查安装与版本")
        return 2
    status = classify(result.returncode, result.stdout, result.stderr)
    if result.returncode or not result.stdout.strip() or result.stdout.lstrip().startswith("Info:"):
        print(status)
        return 1
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as dest:
            dest.write(result.stdout)
    except OSError:
        print("输出失败，检查路径与权限")
        return 2
    print(status)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("-o", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(fetch(args.video, args.o))
