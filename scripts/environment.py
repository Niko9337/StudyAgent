"""Windows 只读诊断与启动器。默认不拉起服务、不初始化账号。"""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"
XHS = BIN / "xiaohongshu-mcp-windows-amd64.exe"
LOGIN = BIN / "xiaohongshu-login-windows-amd64.exe"
PROFILE = Path(r"C:\Users\Public\StudyAgent_ChromeProfile")
HOST = "127.0.0.1"
OK, MISSING, ERROR, UNKNOWN = "可用", "缺失", "异常", "未验证"


def chrome_path():
    override = os.getenv("STUDYAGENT_CHROME")
    if override:
        path = Path(override)
        return path if path.is_absolute() and path.is_file() else None
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if base := os.getenv(key):
            path = Path(base) / "Google/Chrome/Application/chrome.exe"
            if path.is_file():
                return path
    return None


def capture(argv, **kwargs):
    return subprocess.run(argv, capture_output=True, check=True, timeout=12, **kwargs,
                          encoding="utf-8", errors="replace").stdout.strip()


def listeners():
    # Do not return process command lines, page URLs or account information.
    script = r"""
    $ErrorActionPreference = 'Stop'
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $rows = foreach ($c in Get-NetTCPConnection -State Listen) {
      if ($c.LocalPort -in 9222,18060) {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
        $pattern = '(?:^|\s)"?--user-data-dir="?' + [regex]::Escape($env:EXPECTED_PROFILE) + '"?(?:\s|$)'
        $profileMatch = $p.CommandLine -match $pattern
        [pscustomobject]@{port=$c.LocalPort; address=$c.LocalAddress; path=$p.ExecutablePath; match=$profileMatch}
      }
    }
    ConvertTo-Json -Compress -InputObject @($rows)
    """
    raw = capture(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                  env=os.environ | {"EXPECTED_PROFILE": str(PROFILE)})
    return json.loads(raw.lstrip("\ufeff"))


def probe(port, path):
    conn = http.client.HTTPConnection(HOST, port, timeout=2)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status, json.loads(response.read(65536)) if response.status == 200 else {}
    finally:
        conn.close()


def service(port, rows, exe):
    if rows is None:
        return ERROR, "无法核实监听进程"
    found = [row for row in rows if row["port"] == port]
    if not found:
        return MISSING, "未监听"
    for row in found:
        if row["address"] not in (HOST, "::1"):
            return ERROR, "存在非回环监听，请手动核实"
        if not exe or Path(row["path"] or "") != exe or (port == 9222 and not row["match"]):
            return ERROR, "端口冲突或不是原独立配置"
    try:
        if port == 9222:
            status, info = probe(port, "/json/version")
            if status == 200 and info.get("Browser", "").startswith("Chrome/") and info.get("webSocketDebuggerUrl"):
                return OK, "Chrome CDP 就绪"
        else:
            status, body = probe(port, "/health")
            data = body.get("data", {})
            if status == 200 and data.get("service") == "xiaohongshu-mcp" and data.get("status") == "healthy":
                code, _ = probe(port, "/mcp")
                if code == 405 and os.environ.get("AUTH_TOKEN"):
                    return ERROR, "当前进程要求认证，但现有服务未要求认证，请核实后重启"
                if code in (401, 405):
                    auth = "要求认证" if code == 401 else "未检测到认证，仅限可信本机"
                    version = str(data.get("version", ""))
                    return OK, (version if re.fullmatch(r"v[\d.]+", version) else "") + " " + auth
    except (OSError, ValueError, http.client.HTTPException, AttributeError, TypeError):
        pass
    return ERROR, "服务响应异常或尚未就绪"


def inspect_services(chrome):
    try:
        rows = listeners()
    except (OSError, ValueError, subprocess.SubprocessError):
        rows = None
    return {9222: service(9222, rows, chrome), 18060: service(18060, rows, XHS)}


def diagnose(chrome, states):
    checks = []

    def add(name, state, detail=""):
        checks.append(state)
        print(f"[{state}] {name} {detail}".rstrip())

    add("Python", OK if sys.version_info >= (3, 12) else ERROR, sys.version.split()[0])
    for name in ("uv", "node", "npx.cmd", "bilibili-subtitle-fetch"):
        exe = shutil.which(name)
        if not exe:
            add(name, MISSING, "检查 PATH 与 README 安装步骤")
            continue
        try:
            if name == "bilibili-subtitle-fetch":
                version = next((s for s in capture(["uv", "tool", "list", "--offline"]).splitlines()
                                if s.startswith(name + " ")), "")
                add(name, OK if version.endswith(" v0.3.4") else UNKNOWN,
                    version.removeprefix(name + " ") or "非 uv 安装")
            elif name == "npx.cmd":
                add(name, OK, "已找到启动器")
            else:
                version = capture([exe, "--version"]).splitlines()[0]
                add(name, OK, version.removeprefix(name + " "))
        except (OSError, IndexError, subprocess.SubprocessError):
            add(name, ERROR, "无法查询版本")
    for version in ("3.12", "3.13"):
        try:
            capture(["uv", "python", "find", "--offline", "--no-python-downloads", version])
            add("uv Python " + version, OK)
        except (OSError, subprocess.SubprocessError):
            add("uv Python " + version, MISSING, "检查 uv 和解释器")
    for name in ("bin", "inbox", "scripts", ".agents/skills/study-research"):
        add(name, OK if (ROOT / name).is_dir() else MISSING)
    for path in (LOGIN, XHS, ROOT / "requirements-ocr.txt", ROOT / ".agents/mcp_config.json"):
        add(path.name, OK if path.is_file() else MISSING, "文件检查")
    add("Chrome", OK if chrome else MISSING, "可用 STUDYAGENT_CHROME 指定完整路径")
    cache = Path(os.environ.get("LOCALAPPDATA", "")) / "xiaohongshu-mcp/browser"
    add("小红书浏览器缓存", OK if any(cache.rglob("chrome.exe")) else UNKNOWN,
        "首次启动可能需要联网准备")
    add("独立 Chrome 配置", OK if PROFILE.is_dir() else UNKNOWN, "沿用原路径，首次启动可新建")
    for name, path in (("小红书", BIN / "cookies.json"),
                       ("字幕", Path(os.environ.get("APPDATA", "")) / "bilibili-subtitle-fetch/config.toml")):
        add(name + "凭据", UNKNOWN if path.is_file() else MISSING,
            "仅检查文件存在性，未验证登录")
    for port, (state, detail) in states.items():
        add(str(port), state, detail)
    add("MCP 客户端握手 / 工具授权", UNKNOWN, "需在各客户端核对工具列表")
    add("OCR 模型加载", UNKNOWN, "按 docs/TESTING.md 运行实测")
    return int(any(s in (ERROR, MISSING) for s in checks))


def launch(chrome, states, timeout=30):
    for port, (state, detail) in states.items():
        print(f"[{state}] {port} {detail}")
    if not chrome or not XHS.is_file() or any(s[0] == ERROR for s in states.values()):
        print("启动已中止。检查 Chrome、bin 中的 MCP 程序与端口。")
        return 1
    commands = {
        9222: [str(chrome), "--remote-debugging-port=9222", f"--user-data-dir={PROFILE}"],
        18060: [str(XHS), "-port", HOST + ":18060"],
    }
    children = {}
    try:
        for port, argv in commands.items():
            if states[port][0] == MISSING:
                env = os.environ.copy()
                if port == 18060:
                    env["ROD_BROWSER_BIN"] = str(chrome)
                else:
                    env.pop("AUTH_TOKEN", None)
                children[port] = subprocess.Popen(
                    argv, cwd=BIN if port == 18060 else ROOT, env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        print(f"{port} 启动失败 ({type(exc).__name__})。保留已运行的程序。")
        return 1
    deadline = time.monotonic() + timeout
    if not children:
        return 0
    while time.monotonic() < deadline:
        time.sleep(0.6)
        states = inspect_services(chrome)
        if all(s[0] == OK for s in states.values()):
            break
        if any(p.poll() is not None and p.returncode != 0 for p in children.values()):
            break
    for port, (state, detail) in states.items():
        print(f"[{state}] {port} {detail}")
    if any(s[0] != OK for s in states.values()):
        print("服务退出或超时。检查配置目录占用、浏览器缓存与端口。未终止已有进程。")
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true")
    args = parser.parse_args()
    chrome = chrome_path()
    raise SystemExit((launch if args.start else diagnose)(chrome, inspect_services(chrome)))
