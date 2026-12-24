# MCP PathLens

A read-only Windows desktop app that checks local MCP paths in a Codex TOML file. Save a working baseline, rescan after an update, and see which executable, working directory or entry script disappeared. The interface is in Simplified Chinese.

[中文使用说明](#中文使用说明) · [Build on Windows](#build-on-windows) · [Codex MCP documentation](https://developers.openai.com/codex/mcp/)

![MCP PathLens showing a simulated missing executable after an update](preview.png)

## Quick start

1. Run `MCP-PathLens.exe` or start from source with `python app.py`. Python 3.11+ with Tk is sufficient for the source version.
2. Select **查看示例** to explore simulated results, or **选择配置** to inspect another TOML file. The default is `%CODEX_HOME%\config.toml`, falling back to `%USERPROFILE%\.codex\config.toml`.
3. With the setup working, choose **保存为基准**. After an update, press **F5**. Select a row marked Δ to inspect what changed. A removed service contributes to the removal count.
4. Choose **预览脱敏报告** to review a Markdown report before saving it. Match service IDs to the local list by the S01, S02, … labels. IDs follow the order of the selected TOML file.

A successful path check confirms filesystem availability only. The app reads one file at a time. Codex may merge other settings, use a different PATH, or keep an older session. The app never starts configured commands or contacts MCP endpoints.

## 中文使用说明

双击 `MCP-PathLens.exe`，程序会自动读取 Codex 的用户配置。也可以用「选择配置」打开项目中的 `.codex/config.toml`。首次使用可点「查看示例」，体验更新后程序文件消失、环境变量待确认等情形。

| 界面状态 | 含义 |
| --- | --- |
| 路径可用 | 本次检查的文件和目录可访问。服务启动、权限和认证需另外验证。 |
| 发现异常 | 路径缺失、文件类型不匹配或关键字段格式错误。 |
| 待确认 | 路径含变量、依赖启动目录、命令未在当前 PATH 找到，或读取受阻等。 |
| 已跳过 | 远程服务或配置中已禁用的服务。 |

在已知可用的环境中点击「保存为基准」。下次更新后按 F5，对照带 Δ 的服务查看差异。每个配置文件路径保留一个基准，重新保存会替换该基准。变化数包含新增服务，移除数单列。

### 检查范围和数据

- 检查 `[mcp_servers.*]` 中的 `command` 和可选的 `cwd`，对常见解释器直接指定的脚本检查 `args[0]`。带启动选项、包装器或其他位置的参数需要另查。
- 程序只读所选配置。基准文件位于 `%LOCALAPPDATA%\MCP-PathLens`，包含时间、状态、服务名与路径的哈希指纹。删除对应 JSON 即可重置基准。基准用于对比，无法恢复旧配置。
- 界面会展示本地服务名称和路径。「预览脱敏报告」只输出固定提示、检查字段、编号、状态和变化。反馈问题时，请附上报告和重现步骤，省略原始配置与密钥。

## Build on Windows

Python 3.12 x64 and PyInstaller 6.22.3 were used for the Windows build. In PowerShell, run the following in this directory.

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install pyinstaller==6.22.3
./build.ps1
```

The script runs the tests and creates `dist/MCP-PathLens.exe`. To run only the tests, use `python -m unittest discover -v`.

## License

[MIT](LICENSE)
