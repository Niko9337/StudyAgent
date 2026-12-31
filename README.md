# StudyAgent

面向期末复习、考证和个人调研的 Windows Agent 工作流。B 站和小红书先返回候选列表，用户选定编号后才读取详情，字幕与图片 OCR 直接落成 Markdown。搜索与平台取材依赖网络，OCR、已有资料分析和历史 HTML 刷题可在本机离线运行。

**当前范围**　[调研技能](.agents/skills/study-research/SKILL.md) 由 Codex 与 Antigravity 共用。确认关卡靠 Agent 执行。已有案例验证过从选材到刷题的流程，仓库尚无统一采集器、自动恢复数据库或通用出题器。

## 从干净的 Windows 环境开始

以下命令在项目根目录运行。支持 Windows PowerShell 5.1 与 PowerShell 7。已有部署先跑诊断，跳过已满足的安装步骤。

1. 安装 [uv](https://docs.astral.sh/uv/)、[Node.js LTS](https://nodejs.org/)（含 npx）和 [Chrome](https://www.google.com/chrome/)。重开终端，确保 `uv` 和 `uv tool dir --bin` 指向的工具目录在 PATH。
2. 准备 Python 与工具。首次需要网络，依赖版本取自本机已跑通的 Windows x64 环境。OCR 1.4.4 排除 Python 3.13，字幕 0.3.4 的 3.13 是沿用已验证环境。

```powershell
uv python install 3.12 3.13
uv tool install --python 3.13 bilibili-subtitle-fetch==0.3.4
uv run --python 3.12 --with-requirements requirements-ocr.txt python -c "import requests, rapidocr_onnxruntime"
```

3. 从 [小红书 MCP v2.8.0 发布页](https://github.com/xpzouying/xiaohongshu-mcp/releases/tag/v2.8.0) 获取 Windows amd64 构建，核验下载来源后将 `xiaohongshu-login-windows-amd64.exe` 和 `xiaohongshu-mcp-windows-amd64.exe` 放入 `bin\`。服务另有浏览器缓存，首次准备可能联网。不要传 `-bin`。
4. 运行只读诊断，不会启动浏览器、安装依赖、读取凭据值或验证账号。

```powershell
.\启动调研环境.bat --check
# 若 uv 未就绪，也可用本机 Python 3.12+ 单独排查
python scripts/environment.py
```

`可用` 只针对显示的检查项。`缺失` 或 `异常` 使诊断返回 1，只有可用或未验证时返回 0。启动前端口未监听是正常的。文件存在不代表已登录。只使用离线 OCR 时无需启动平台服务。

## 各账号独立初始化

仅由账号持有人在可信终端操作。不要在录屏、共享终端、命令参数、仓库或对话里暴露登录信息。工具初始化可能覆盖已有设置。

- 调试 Chrome 使用原目录 `C:\Users\Public\StudyAgent_ChromeProfile`。启动后按需手动登录 B 站。此目录可能被本机其他用户访问，请核查 Windows 权限，脚本不迁移、不重置。
- 字幕工具不共享 Chrome 登录。首次在私人终端执行 `bilibili-subtitle-fetch init`，按提示录入本人授权的登录信息。输入可能可见，工具保存至 `%APPDATA%\bilibili-subtitle-fetch\config.toml`。自动刷新需要额外字段，失效时由本人检查或重新初始化。
- 小红书使用自己的登录程序。在项目目录执行下列命令，按需扫码。保留 `bin` 下的本地登录文件，不上传。服务的 HTTP 认证独立于平台登录。

```powershell
Push-Location .\bin
try { .\xiaohongshu-login-windows-amd64.exe } finally { Pop-Location }
```

## 服务与 MCP

双击 `启动调研环境.bat` 或在 PowerShell 运行 `.\启动调研环境.bat`。它检查端口进程、浏览器配置和服务响应，复用已就绪实例。Chrome 用 9222，小红书进程在 bin 中后台运行，显式绑定 `127.0.0.1:18060`。启动器向服务传递 `ROD_BROWSER_BIN`，不能保证服务使用系统 Chrome。找不到 Chrome 时设置进程环境变量 `STUDYAGENT_CHROME` 为其绝对路径。用完关闭独立浏览器，按进程路径核实后在任务管理器退出对应小红书服务。

- **Antigravity** 保留 [.agents/mcp_config.json](.agents/mcp_config.json)。若未自动加载，只合并所需的 mcpServers 项至客户端认可的配置，保留原项。旧模板仍用 `@latest`，复现实验建议在自己的配置中用下面 Codex 示例中的固定版本与关闭统计参数。
- **Codex** 可在受信任项目中按需将 [.agents/codex.example.toml](.agents/codex.example.toml) 的表合并至 `.codex/config.toml`。示例仅开放 Chrome 列页、开页、导航、快照，以及小红书登录检查、搜索、详情。重载客户端后分别检查工具列表。首次 npx 拉包需要网络。没有自动修改任何全局配置。
- 回环地址仍能被同机软件访问。小红书默认开放写工具，推荐服务端通过受保护的进程环境设置 `AUTH_TOKEN`，同时在支持 Bearer 的客户端启用示例注释项并单独注入相同值。不可将值写入 TOML 或命令行。旧 Antigravity 模板不附认证头，启用前先确认客户端支持。客户端白名单不会限制其他客户端。仅在可信机器上运行。

发送 **开始调研：[主题]**。查看候选表后回复明确编号。历史命名 `inbox/YYYYMMDD_主题/`，同日重名使用新后缀。评论只按已见样本报告。对外上传资料需另行授权。

## 独立命令

只对已确认的来源运行。将示例占位文字和输出改为新路径。字幕封装保留时间戳、禁用 ASR 与剪贴板，已有文件拒绝覆盖。第三方原命令仍支持 `fetch` 与 `--output-format text`，纯文本会丢失时间信息。

```powershell
uv run --offline --python 3.12 python scripts/fetch_subtitle.py "完整视频链接或BV号" -o "inbox\本次任务\bili_B1.md"
uv run --python 3.12 --with-requirements requirements-ocr.txt scripts/ocr_images.py --dir "本地图片目录" -o "inbox\本次任务\ocr.md" --json-output "inbox\本次任务\ocr.json"
```

字幕返回 0 表示取得文本，1 表示未取得或请求失败，2 表示调用或输出异常。分 P 使用含 `?p=2` 等参数的完整视频链接，先核对分 P 存在。不要把未取得字幕直接判为没有字幕。

OCR 继续支持位置参数、`--urls`、`--urls-file`（UTF-8，每行一个或 JSON 字符串数组）、`--dir`、`--referer`、`--timeout` 和 `--append`。旧的 `uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py ...` 仍可用，但会浮动解析版本。离线运行在 `uv run` 后加 `--offline`。默认覆盖指定输出，请始终使用新文件。

| OCR 退出码 | 含义 |
|---|---|
| 0 | 每项都识别出非空文字 |
| 3 | 部分有文字，另有失败或空白，保留可用内容 |
| 1 | 全部失败或空白，检查逐图记录 |
| 2 | 缺参数、输入清单异常、无输入、依赖初始化或写入失败 |

原版全部失败仍为 0。新 JSON 的 `runs[].images[]` 记录批次内序号、来源、状态、内容 SHA-256、重复指向、错误及行文字、置信度和四点框。签名 URL 按完整字符串做摘要，结合输入顺序和本地受保护清单回查。追加时每批从 1 重新编号。框坐标不等同阅读顺序，公式、上下标、表格和多栏需复核。

## 排障与维护

- 诊断报端口冲突时检查旧进程和配置目录。原服务若监听所有网卡，需本人核实并正常退出后再启动。脚本不会强杀。首次启动超时可在浏览器缓存准备完成后复查。更新 uv 或工具后若缺包，先复查固定清单和 Python 版本。
- MCP 拒绝连接时先检查端口，再查客户端是否加载配置、认证是否匹配。小红书服务健康、浏览器登录、字幕凭据各自独立。401/403 或平台验证应暂停对应访问。图片下载仅接受公开 HTTP(S)，不继承环境代理和自动凭据，单图上限 32 MiB。超时及部分 5xx 最多尝试三次。
- PowerShell 5.1 避免 `>` 重定向字幕，使用封装直接写 UTF-8。管道显示乱码时设置 `[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)`，读取文件显式指定 `-Encoding UTF8`。

[测试与毛概回归](docs/TESTING.md) · [独立审计](docs/AUDIT.md) · [架构](docs/ARCHITECTURE.md#5-第一阶段现状2026-12-31) · [已知问题](docs/KNOWN_ISSUES.md#6-第一轮复核更新2026-12-31) · [路线图](ROADMAP.md) · [变更](CHANGELOG.md)

第三方组件包括 [Chrome DevTools MCP](https://github.com/ChromeDevTools/chrome-devtools-mcp)、[字幕工具](https://pypi.org/project/bilibili-subtitle-fetch/)、[RapidOCR](https://github.com/RapidAI/RapidOCR) 与 [小红书 MCP](https://github.com/xpzouying/xiaohongshu-mcp)。尊重平台条款和原作者权益。
