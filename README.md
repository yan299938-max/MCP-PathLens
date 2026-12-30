# MCP PathLens

[![tests](https://github.com/yan299938-max/MCP-PathLens/actions/workflows/tests.yml/badge.svg)](https://github.com/yan299938-max/MCP-PathLens/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/yan299938-max/MCP-PathLens?include_prereleases&sort=semver)](https://github.com/yan299938-max/MCP-PathLens/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows-blue.svg)](#build-on-windows)

Track AI coding usage on Windows across Codex, Claude Code, Gemini CLI and OpenCode. MCP PathLens charts local logs, estimates token costs, creates PNG reports, diagnoses Codex MCP paths and benchmarks streaming APIs. The dashboard works offline. Network access is used for requested benchmarks, model discovery and optional GitHub release checks.

[Download](#download) · [中文使用说明](#中文使用说明) · [Build on Windows](#build-on-windows) · [Codex MCP documentation](https://developers.openai.com/codex/mcp/)

![Seven-day usage, monthly model shares and a sample budget in the offline demo](dashboard-preview.png)

## Download

Choose a Windows x64 package from [GitHub Releases](https://github.com/yan299938-max/MCP-PathLens/releases/latest). The **MSI** installs for the current user and adds a Start menu shortcut. For a portable copy, extract the **ZIP** and run MCP-PathLens.exe. Quit the old version from the tray before upgrading. Windows Settings → Apps removes the installed program. User preferences and price cards stay in the local data directory.

[Version 1.2.0 · What changed since v1.1.0 · 中英文模块说明及更新日志](RELEASES/v1.2.0.md)

## Updates

Use **Updates → Check now** to check the latest published GitHub tag. Automatic checks are off by default. Enabling them sends a version check to GitHub once per local calendar day while the app runs. Checks send the app version and request metadata. Usage logs stay local. Open Releases to download an update.

## Quick start

1. Run `MCP-PathLens.exe` or install dependencies with `python -m pip install -r requirements.txt` and start `python app.py` using Python 3.11+ with Tk.
2. Choose **English** in the sidebar. Select **Offline demo** on the dashboard to explore usage. For path checks, open **MCP overview**, choose **Open config** for another file or select **MCP demo** for simulated checks.
3. When your setup works, select **Save baseline**. After an update press **F5**, choose a snapshot under **Compare with**, then click **Changed / removed**. Removed services are summarized by count because only fingerprints are retained. Each file keeps up to 20 manual snapshots, including an existing v0.1 baseline.
4. In **Overview**, click a ring segment or a service to open **Diagnostics**. In **Baselines**, click a row to compare the current scan against that snapshot. Added, modified and removed counts are separate on these two pages. In **Diagnostics**, the change filter includes additions. Click a status to filter services. Press **Ctrl+F** to search by name or ID and **Esc** to clear the search. **All services** resets the status filter.
5. Select **Redacted report** to preview a Markdown report for the entire file in the current language. Match service IDs to the local list by the S01, S02, … labels. IDs follow the order of the selected TOML file.

A successful path check confirms filesystem availability only. The app reads one file at a time. Codex may merge other settings, use a different PATH, or keep an older session. The app never starts configured commands or contacts MCP endpoints.

![Simulated missing executable after an update](preview.png)

## Dashboard

At startup PathLens reads local logs for all supported clients in the background. The seven-day lines use separate scales with each peak in the legend. Hover for exact values. Daily costs require full pricing for that day. The monthly budget tracks the priced subtotal across all clients and resets its usage each calendar month. Check the token coverage next to it. The demo uses a separate $200 budget.

Auto refresh is off by default. Enable it for five-minute scans, including while hidden in the Windows tray. Scans skip busy periods, modal dialogs and the demo. **Hide to tray** shows today's tokens on hover. Click the icon to reopen or use its menu to quit. Closing the window exits the app.

## Token usage

Open **Token usage** for detailed statistics. Pick Codex, Claude Code, Gemini CLI, OpenCode, Cline, Roo Code, or **All clients** to compare them. Choose today, 7, 30 or 365 days and a model. Hover for exact counts. Click a bar or heatmap cell to filter the summary and rankings to that day. Click it again to return to the period. **F5** rereads local files. **Offline demo** uses synthetic data and rates.

The usage page reads Codex rollouts, Claude Code assistant usage in ~/.claude/projects/**/*.jsonl, Gemini CLI token records in ~/.gemini/tmp/*/chats/session-*.json or .jsonl, OpenCode's ~/.local/share/opencode/opencode.db in read-only mode, and Cline and Roo Code request counters from task message files in their editor storage folders (plus Documents/Cline and ~/.cline for Cline). It respects CODEX_HOME, CLAUDE_CONFIG_DIR, GEMINI_CLI_HOME (parent of .gemini) and XDG_DATA_HOME. Availability depends on local log retention and schema. The same request logged by different clients may appear twice in the combined view. Configuration diagnostics still target Codex TOML.

### Trends

Open **Trends** beside the chart. The selected day (default today) ends each 1, 7 and 30 day period. Each compares with the immediately preceding equal period. A zero baseline shows a dash. The current-month forecast uses the same client, model and project, regardless of the chart date. It scales the month-to-date total by calendar days in the month divided by elapsed days including today. Missing dates count as zero. Partial days and short histories can skew results. Cost forecasts require full token coverage.

### Costs

If the local price database is unreadable, the app pauses cost estimates. Check file permissions and press **F5** to retry. When coverage is partial, the budget bar reflects only priced usage.

PathLens includes 37 offline reference cards. It matches known model IDs after stripping provider prefixes, normalizing case and checking selected aliases and date suffixes. Saved client-specific prices override the entire card. Claude cache writes assume five minutes. DeepSeek uses peak rates and Qwen uses International text rates. Check the provider for routed or tiered prices. [OpenAI](https://developers.openai.com/api/docs/pricing/) · [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) · [Google](https://ai.google.dev/gemini-api/docs/pricing) · [Additional sources](RELEASES/v1.1.0.md)

Select **Review prices** on the dashboard for the current month, or **Token usage → Costs** for the current filters. For an uncertain ID, choose a reference model and multiplier, then select **Fill rates**. Review the preview before saving. The four resulting USD prices are saved as a snapshot. Changes to the reference library do not recalculate saved snapshots.

**Settings** controls language, theme, refresh, currency, monthly budget and monthly plan fee. To display CNY, enter CNY per USD. All price inputs, budget and fee inputs and CSV amounts use USD. The dashboard ratio divides the priced month-to-date total for all clients by the plan fee. Partial coverage can understate the ratio.

The dashboard shows the share of selected tokens included in the subtotal. **Costs** also shows how many models are priced and how many tokens are excluded. A zero rate counts as priced. Incomplete usage or missing required rates exclude the entire model for the selection.

Open **Costs** and select a model. Enter USD per million ordinary input, cache read, cache write and output tokens. Leave unavailable prices blank and use 0 for explicitly free rates. Save to apply the rate card to all dates for that client and model, or save four blanks to remove it. Rates are stored locally in rates.sqlite3 under the PathLens data directory. Only models with sufficient usage and price data contribute to the subtotal. Coverage counts priced models. Net savings compares ordinary input pricing against actual input categories, including cache writes. CSV model rows include USD estimates and savings when available. This simple estimate excludes tiering, subscriptions and other charges.

![Cost preview using fictional demo rates](cost-preview.png)

Switch between **Models**, **Projects** and **Sessions**. Choose a project to see its sessions. A project is a working directory recorded in the turn or session metadata. Folder names appear locally, with short fingerprints for matching names. Session labels use the local start time (or first observed usage) and a short fingerprint. The rolling heatmap colors reflect quartiles of nonzero daily totals within the current scope. Empty days have no recorded usage.

![Simulated annual usage and project rankings](usage-preview.png)

The dashboard reads rollout JSONL files from sessions and archived_sessions under CODEX_HOME (default ~/.codex). Dates use the computer’s local timezone. It uses cumulative counter differences and per-call counters, ignoring repeated totals and duplicate event copies. Model attribution follows the latest turn context in each log. Partial logs, missing fields and copied sessions can affect coverage. Cached input is included in input, and reasoning tokens are included in output. The cache share is cached input divided by input. Missing cache information gives a dash. This is local usage, independent of plan limits or billing.

CSV export includes separate daily and model summaries for the selection. Use one group at a time to avoid counting totals twice. The export includes model IDs and counts. It omits prompts, responses, paths and session IDs.

## Usage report

Open **Token usage → Report** and choose a calendar year, the last 365 days or the current filters. The current year ends today. Calendar years and rolling reports include all projects and models. Only **Current filters** uses the dashboard's selected day, project and model. Review the top three models by token volume, toggle **Hide model names** if desired, then save a 1080 × 1440 PNG locally. The poster summarizes available logs and excludes folder paths, session IDs and chat text.

Switch the chart to **By hour** to see token totals in 24 local hours across your selection. Hover over a bar for the exact count. **Report → Activity by hour** shows the busiest hour, the longest streak of consecutive local dates with usage and the number of dates with usage from midnight up to 06:00. This layout omits model names and opens with **Current filters** from the hourly chart. Event times include background activity and cannot measure personal screen time. In a tie, the earliest hour is displayed.

![Activity report preview with simulated data](report-preview.png)

## API benchmark

Open **API benchmark → Offline demo** for simulated results. For live tests enter an HTTPS API base URL (or loopback HTTP), including the provider's version prefix. Fetch models or type up to eight comma-separated IDs. The optional key is sent to that endpoint in the Authorization header. You can switch pages during a benchmark. The key stays in memory until you change the URL or exit. Live requests may be billed.

Tests use streaming Chat Completions, asking for integers 1–40 with a limit of 128 tokens. Select 1, 3 or 5 rounds. Requests run sequentially, rotating through models. The default limit parameter is max_tokens. Switch to max_completion_tokens for endpoints that require it. Disable usage requests if stream_options is unsupported. Stop takes effect between reads and requests.

First text is time to the first nonblank content delta. Total time includes the stream through completion. Token/s divides reported completion tokens (which can include reasoning) by total seconds per request. The table shows medians over successful samples with available measurements. Select a row for its timestamp or errors. Save results locally or export CSV. History stores up to 100 summaries per base URL fingerprint, including model IDs, times, metrics and error codes. Keys and response bodies are excluded.

![Offline benchmark with simulated data](benchmark-preview.png)

## 中文使用说明

从 [GitHub 发布页](https://github.com/yan299938-max/MCP-PathLens/releases/latest) 选择 Windows x64 安装方式。MSI 安装到当前用户并添加开始菜单快捷方式。ZIP 解压后直接运行。更新前请退出托盘中的旧版本。通过 Windows 设置中的「应用」可卸载安装版，个人偏好和价格库会保留。

在「版本更新」中可立即查询 GitHub，或开启默认关闭的每日检查。检查请求包含应用版本和网络请求元数据。需要更新时点击「打开发布页」手动下载安装。

启动后「用量首页」在后台汇总全部客户端的本机日志。近 7 天折线分别以各自峰值为上限，悬停查看每日数值。仅在当天用量全部计价时绘制费用点。月度预算以本月已计价小计为准，请同时查看计价覆盖率。预算金额按月沿用，月初重新累计。离线示例使用独立的 200 美元模拟预算。

自动刷新默认关闭。开启后每 5 分钟尝试刷新，扫描中、模态窗口打开时和离线示例中暂停。「收起到托盘」后悬停可看今日用量，点击图标恢复，右键菜单可退出。关闭主窗口会退出程序。

双击 `MCP-PathLens.exe`，程序会自动读取 Codex 的用户配置。也可以用「选择配置」打开项目中的 `.codex/config.toml`。首次使用可点「MCP 示例」，体验更新后程序文件消失、环境变量待确认等情形。

| 界面状态 | 含义 |
| --- | --- |
| 路径可用 | 本次检查的文件和目录可访问。服务启动、权限和认证需另外验证。 |
| 发现异常 | 路径缺失、文件类型不匹配或关键字段格式错误。 |
| 待确认 | 路径含变量、依赖启动目录、命令未在当前 PATH 找到，或读取受阻等。 |
| 已跳过 | 远程服务或配置中已禁用的服务。 |

在环境正常时点击「保存为基准」。更新后按 F5，从左下角「对比基准」选择要对照的时间，再点「变化 / 移除」。Δ 标记新增或变化的服务，已移除的服务按数量汇总。每份配置保留最近 20 个手动基准，兼容 v0.1 的旧基准。

在「环境概览」点击环形图或服务行，即可跳到对应的诊断结果。「基准历史」逐行显示相对当前配置的差异，点击一行即可对比。概览和历史分别统计新增、变化和移除，诊断筛选将新增与变化合并。

在「路径诊断」点击顶部状态卡片筛选服务，点击「全部服务」取消状态筛选。Ctrl+F 按名称或编号搜索，Esc 清空搜索。侧边栏下方可切换语言和深浅主题，偏好保存在本机。报告按当前语言导出，包含整份配置的检查结果。

### Token 用量

在日期左边切换 Codex、Claude Code、Gemini CLI、OpenCode、Cline、Roo Code 或「全部客户端」。合并视图支持按客户端排名，点击一行可查看该工具的用量。打开用量页后，程序在后台读取本机现有日志，无需密钥。多客户端支持限于用量分析，路径诊断仍针对 Codex。

Claude Code 按回复 ID 对重复内容块去重。Gemini CLI 读取 JSON 和 JSONL 中带 tokens 的模型回复，仅有用户消息时无法统计。OpenCode 以只读方式查询本机 SQLite 消息表。Cline 和 Roo Code 读取编辑器任务目录里每次 API 请求的计数记录，缺少输出 Token 计数的请求不计入。不同客户端的日志独立汇总，若同一请求被多个客户端记录，合并后可能重复。工作目录缺失时归入未知项目。

### 趋势与预测

点击图表旁的「趋势与预测」，以所选日期（默认今天）为截止日，对比单日、近 7 天和近 30 天与各自上一个等长时段的用量。上期为零时环比显示 —。月末预测固定使用本月数据，沿用客户端、模型和项目筛选。本月累计值 ÷ 已过日历天数（含今天）× 当月天数，缺失日期按零计。今天尚未结束或日志不完整时结果可能偏低。费用预测要求本月全部 Token 已计价。

### 费用估算

本地价格库读取失败时，费用估算暂停。检查文件权限后按 F5 重试。计价覆盖不全时，预算进度仅统计已计价部分。

内置 37 组离线参考价，支持渠道前缀、大小写、部分别名和日期后缀。Claude 缓存写入按 5 分钟计算，DeepSeek 采用高峰价，通义千问采用国际区文本价。请按渠道实际收费调整。自定义价格按客户端和完整模型 ID 分别保存，优先于内置价格。清空四项后保存可恢复默认匹配。

首页「补充单价」定位本月缺价模型。「Token 用量 → 费用估算」使用当前筛选。选择参考模型，填写渠道倍率，点击「填入参考价」并核对后保存。倍率应用到每项已知单价，保存的是计算后的美元价格快照。未确认的候选模板不参与估算。

在「设置」中切换人民币并手动填写 1 美元兑换的人民币金额。预算、订阅费、单价及 CSV 保持美元口径。填入月订阅费后，首页会将所有客户端本月已计价的 API 等值小计与月费作比，计价不全时比值可能偏低。

用量页的覆盖率按已计价 Token 数占所选总用量的比例计算。费用窗口同时显示已计价模型数，覆盖不全时提示未计入的 Token 数。单价为 0 仍计入覆盖范围。切换客户端会保留所选日期和项目，退出离线示例会恢复本机筛选条件。

点击「费用估算」并选择模型，依次填写普通输入、缓存读取、缓存写入和输出的单价，单位为美元 / 百万 Token。空白表示未知，明确免费填 0。输入时预览，保存后按客户端与模型分别应用到所有日期。清空四项后保存可移除价格。离线示例只使用虚构价格。

普通输入量从全部输入中扣除缓存读取和写入。估算费用为四项用量乘各自单价后相加再除以一百万，推理输出只计一次。缓存净节省以全部输入按普通价计费为基准，扣除普通输入、缓存读写费用后得到，可能为负。覆盖数表示已计价模型数 / 所选模型数。缺少必要单价或用量明细时，该模型不参与小计。CSV 在模型行附费用和节省金额，缺失留空。单价以客户端和模型的指纹为索引，保存在本机 rates.sqlite3。固定单价估算不包含阶梯价、订阅费或其他收费。

侧边栏点击「Token 用量」查看详细统计。支持今天、近 7 天、近 30 天和最近 365 天，按本机自然日统计，包含今天。可按模型筛选，鼠标悬停查看每日明细。点击柱形或热力图日期可查看当天的统计卡片和排行，再点一次回到整个时段。按 F5 刷新。「离线示例」使用独立的模拟数据。

点「项目」按日志中的工作目录查看排名，再点项目行查看相关会话。以当前轮次的工作目录为准，缺失时使用会话提供的目录。界面显示文件夹名，重名时附短指纹。会话显示本地开始时间（缺失时取首次记录时间）及短指纹。热力图按当前范围内有用量的日期分四档着色，灰格表示当天没有记录到用量。CSV 仅导出当前筛选的日期与模型汇总。

数据来自 Codex 主目录下 sessions 和 archived_sessions 的 rollout 日志。优先核对会话累计差值与最近一次用量，跳过重复计数及同一事件的归档副本，按最近的 turn_context 归属模型。缺失或截断的日志可能影响覆盖范围。缓存输入已含在输入里，推理输出已含在输出里。缓存输入占比为缓存输入除以全部输入，信息不完整时显示 —。这些数据仅反映本机日志记录，无法据此换算订阅剩余额度或实际费用。

CSV 导出包含日期和模型两组汇总，分析时只选一组，避免重复加总。导出包含模型名与统计值，省略会话 ID、路径、提问和回复内容。

### 使用报告

点击「按小时」查看所选范围内的 24 小时用量分布，悬停查看具体数值。从这里打开「使用报告」默认选择「使用节奏」和「当前筛选」。也可以在预览中切换「用量总览」与「使用节奏」。

「使用节奏」按本机用量事件时间统计，隐藏模型名。最长连续天数只计算所选范围内连续有用量的自然日。凌晨记录按 00:00 至 06:00（不含 06:00）去重计日。峰值小时按各日期相同小时的用量相加比较，并列时显示较早的小时。后台任务也会产生记录，无法据此推算个人在线时长。

在「Token 用量 → 使用报告」选择自然年、最近 365 天或当前筛选。今年统计到今天。自然年和最近 365 天汇总全部项目及模型，「当前筛选」沿用用量页选中的日期、项目和模型。报告按 Token 总量展示前三个模型，工作目录按路径去重。统计仅覆盖本机现有日志，底部标注有用量记录的首末日期。

可切换深浅配色、隐藏模型名，预览后保存 1080 × 1440 PNG。海报省略目录路径、会话标识和对话内容。离线示例生成的海报带有模拟数据标识。

### API 测速

点击「API 测速 → 离线示例」查看模拟数据。实测时填写兼容 OpenAI Chat Completions 流式协议的 HTTPS 地址（本机回环地址也支持 HTTP），保留服务商要求的 /v1 等前缀。测速时可以切换到其他页面继续工作。密钥仅保存在本次会话的内存中，修改地址或退出应用时清除。点击「获取模型」向该地址请求模型列表，也可直接输入最多 8 个模型 ID。

每个模型测 1、3 或 5 次，按轮次串行请求，每次要求输出 1 至 40，限制 128 Token。默认使用 max_tokens，按需勾选 max_completion_tokens。不支持 stream_options 的接口可取消「请求 Token 用量」。实测可能计费，点击「停止」后需等待当前网络读取结束。

首字时间从请求开始计至第一段非空正文。总耗时包含等待和接收响应的时间。Token/s 按接口报告的输出 Token 数除以总耗时计算，可能包含推理用量。各指标取成功请求中有该数据的样本中位数。点击结果行查看时间或错误，缺失数据用 — 标记。

点击「保存结果」后，每个地址最多保留 100 条模型汇总。重新填入相同地址，点「测速历史」即可查看。历史库 benchmarks.sqlite3 位于下述本机数据目录，按地址指纹区分。历史与 CSV 包含模型名、时间、指标和错误码，省略密钥、实际地址和回复正文。

### 检查范围和数据

- 检查 `[mcp_servers.*]` 中的 `command` 和可选的 `cwd`，对常见解释器直接指定的脚本检查 `args[0]`。当配置明确指定了可访问的绝对工作目录时，也会在该目录下检查相对入口脚本。带启动选项、包装器或其他位置的参数需要另查。
- 程序只读所选配置。基准文件位于 `%LOCALAPPDATA%\MCP-PathLens`，包含时间、状态、服务名与路径的哈希指纹。偏好单独保存在 `preferences.json` 中。历史损坏时程序会暂停保存，以免覆盖原记录。基准用于对比，无法恢复旧配置。
- 界面会展示本地服务名称和路径。「预览脱敏报告」只输出固定提示、检查字段、编号、状态和变化。反馈问题时，请附上报告和重现步骤，省略原始配置与密钥。

## Build on Windows

Python 3.12 x64 and PyInstaller 6.22.3 were used for the Windows build. In PowerShell, run the following in this directory.

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install pyinstaller==6.22.3 -r requirements.txt
./build.ps1
./package.ps1
```

The build runs tests and creates dist/MCP-PathLens.exe. The packaging step downloads WiX 3.14.1, verifies its SHA-256 and produces an MSI, portable ZIP and checksum file. Run tests separately with python -m unittest discover -v.

## Current limitations

- Configuration diagnostics currently target Codex TOML only. Claude Code, Gemini CLI, OpenCode, Cline and Roo Code are supported for usage analytics.
- Gemini CLI and Cline-family request parsing pass fixture tests but still need more real-world log samples to cover every schema.
- Cost estimates use reference or custom rates and exclude actual subscription billing and tiered charges.
- Usage reflects what is present in local logs, which may be truncated or incomplete, and does not map to plan quotas or actual billing.
- The app is built and tested for Windows. Other platforms can run the source with Python and Tk but are untested.

## License

[MIT](LICENSE)
