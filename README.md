# StudyAgent｜B站 + 小红书复习资料调研系统

一套面向大学生期末复习、考证与校招面试的 **低成本、全本地化 AI 资料调研与题库整理工作流**（Windows 开箱即用）。

只需对 AI Agent 说一句 **`开始调研：[主题]`**，即可完成：
**自动粗筛去广 → 人工拍板筛选 → 字幕定向落盘 + 本地免费 OCR + 评论勘误采集 → 整理速成手册 / 离线互动刷题网页**。

---

## 为什么做这个方案？

| 常见痛点 | StudyAgent 的解法 |
| :--- | :--- |
| B站/小红书搜索结果广告、卖课引流太多 | **两阶段工作流**：先抓元数据按信噪比（藏赞比 / 收藏榜）排序并**强制暂停等人拍板**，绝不盲目全量抓取 |
| 万字视频字幕直接塞进对话窗口，疯狂烧 Token | `bilibili-subtitle-fetch` **命令行直接重定向落盘**为 `.md`，不往聊天框刷屏 |
| 小红书干货与题库大多藏在图片里，调云端视觉 API 费钱 | `uv` 隔离运行 **`RapidOCR` 本地免费 OCR**（自动补齐防盗链 `Referer` 并清理临时图片） |
| 网上题库错漏多、主号高频操作有风险 | 独立小号调试版 Chrome（9222 端口）隔离风险；同步抓取**置顶与高赞评论勘误** |
| 刷题没有即时反馈、手机不便看 | 配合 Agent 可进一步生成**单文件离线互动刷题 HTML**（答对给拓展、答错红绿指引、自带错题本） |

---

## 工作流架构

```mermaid
flowchart LR
    U["用户指令: 开始调研：[主题]"] --> S1["阶段一：只粗筛、不精读"]
    S1 --> B1["B站 (chrome-devtools MCP: 9222)"]
    S1 --> X1["小红书 (xiaohongshu MCP: 18060)"]
    B1 & X1 --> T["按信噪比排序 & 去广告输出候选表"]
    T --> H["强制人工暂停：用户拍板保留编号"]
    H --> S2["阶段二：定向精读与落盘"]
    S2 --> B2["bilibili-subtitle-fetch 重定向字幕 + 热评勘误"]
    S2 --> X2["正文 + 热评 + 本地 RapidOCR 配图识别"]
    B2 & X2 --> OUT["inbox/YYYYMMDD_主题/*.md"]
    OUT --> END["拖入 NotebookLM / 生成离线刷题网页"]
```

---

## 目录结构

```text
StudyAgent/
├── 启动调研环境.bat                    # 一键启动独立调试 Chrome (9222) 与小红书 MCP (18060)
├── .agents/
│   ├── mcp_config.json                 # MCP 服务配置示例（chrome-devtools & xiaohongshu）
│   └── skills/
│       └── study-research/
│           └── SKILL.md                # 核心两阶段调研技能规则
├── scripts/
│   └── ocr_images.py                   # 本地免费 RapidOCR 图片文字识别脚本（uv 隔离运行）
├── bin/                                # 存放 xiaohongshu-mcp 预编译 exe 与本地 cookies.json（已忽略上传）
└── inbox/                              # 每次调研落盘的 Markdown 资料与刷题成果（已忽略上传）
```

---

## 快速开始（Windows）

### 1. 准备基础环境
- 安装 [Node.js LTS](https://nodejs.org/)（含 `npx`）与 [Google Chrome](https://www.google.com/chrome/)
- 安装 [uv](https://docs.astral.sh/uv/)（PowerShell）：
  ```powershell
  irm https://astral.sh/uv/install.ps1 | iex
  ```
- 安装 B 站字幕工具：
  ```powershell
  uv tool install --python 3.13 bilibili-subtitle-fetch
  ```
- 预缓存本地 OCR 依赖（不污染系统 Python）：
  ```powershell
  uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py --help
  ```

### 2. 下载小红书 MCP Windows 预编译程序
前往 [`xpzouying/xiaohongshu-mcp` Releases](https://github.com/xpzouying/xiaohongshu-mcp/releases/latest)，下载以下两个文件放入 `bin\` 目录：
- `xiaohongshu-login-windows-amd64.exe`
- `xiaohongshu-mcp-windows-amd64.exe`

首次使用前，在 `bin\` 目录直接运行登录程序扫码登录（v2.8.0 不支持 `-bin` 参数，启动脚本已通过 `ROD_BROWSER_BIN` 环境变量指定 Chrome 路径）：
```powershell
cd bin
.\xiaohongshu-login-windows-amd64.exe
```

### 3. 配置 MCP 连接
将 `.agents/mcp_config.json` 中的 `mcpServers` 同步到你的 AI 客户端 MCP 配置文件中（例如 Antigravity 全局配置 `~/.gemini/config/mcp_config.json`）：
```json
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "npx.cmd",
      "args": [
        "-y",
        "chrome-devtools-mcp@latest",
        "--browser-url=http://127.0.0.1:9222"
      ]
    },
    "xiaohongshu": {
      "serverUrl": "http://127.0.0.1:18060/mcp"
    }
  }
}
```

### 4. 启动并开始调研
1. 双击根目录 **`启动调研环境.bat`**（会自动开启 `9222` 独立小号 Chrome 窗口与 `18060` 小红书 MCP 服务；建议在调试 Chrome 中登录一个 B 站小号）。
2. 重载/确认 MCP 连接后，在支持 `.agents/skills/` 的对话窗口发送：
   ```text
   开始调研：[你要复习的主题]
   ```
3. 查看《候选粗筛清单》并回复你要保留的编号，AI 就会自动完成精读落盘到 `inbox\<日期>_<主题>\`。

---

## 核心脚本单独用法

- **拉取 B 站纯文本字幕（不走 ASR、不写剪贴板）**：
  ```powershell
  bilibili-subtitle-fetch fetch "<视频链接或BV号>" --no-asr --output-format text --no-clipboard
  ```
- **批量识别图片 URL 或本地目录文字并导出 Markdown**：
  ```powershell
  uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py --urls "<url1>" "<url2>" -o output.md
  uv run --python 3.12 --with rapidocr-onnxruntime --with requests scripts/ocr_images.py --dir "<本地图片目录>" -o output.md
  ```

---

## 隐私与安全说明

- **切勿提交敏感文件**：`.gitignore` 已默认排除 `bin/cookies.json`、`bin/*.exe` 以及 `inbox/` 下的本地抓取文件。
- **账号隔离**：调试 Chrome 使用独立配置目录 `C:\Users\Public\StudyAgent_ChromeProfile`，与日常主浏览器完全隔离。
- **合规提醒**：本项目仅提供个人学习工作流与脚本框架，请合理控制采集频率，尊重平台规则与原创作者权益，切勿将抓取的第三方资料用于商业传播。

---

## 致谢与依赖

- [`xpzouying/xiaohongshu-mcp`](https://github.com/xpzouying/xiaohongshu-mcp)
- [`bilibili-subtitle-fetch`](https://pypi.org/project/bilibili-subtitle-fetch/)
- [`RapidOCR` (`rapidocr-onnxruntime`)](https://github.com/RapidAI/RapidOCR)
- [`uv`](https://github.com/astral-sh/uv)
