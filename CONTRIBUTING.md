# Contributing to MCP PathLens

Thanks for taking a look. MCP PathLens is a Windows desktop tool built with
Python and Tk. The project favors small, focused changes that keep local log
parsing read-only and predictable.

## Development setup

Requirements: Windows, Python 3.12 x64.

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

Run the tests:

```powershell
./.venv/Scripts/python.exe -m unittest discover -v
```

Run from source:

```powershell
./.venv/Scripts/python.exe app.py
```

Build the standalone executable (also runs the tests first):

```powershell
./.venv/Scripts/python.exe -m pip install pyinstaller==6.22.3
./build.ps1
```

The build uses PyInstaller 6.22.3 and produces `dist/MCP-PathLens.exe`.

## Reporting bugs

Open an issue with the bug report template. Include:

- Steps to reproduce.
- The client and log location involved (Codex, Claude Code, Gemini CLI,
  OpenCode, Cline or Roo Code).
- The redacted report from the app when the problem concerns MCP diagnostics.

Do not paste raw configuration files, API keys, tokens, chat transcripts or
personal log excerpts. The built-in redacted report omits raw paths and keys.

## Pull requests

- Keep changes scoped to the issue at hand.
- Add or update tests under `test_*.py` when behavior changes.
- Keep log parsing read-only. Do not write into client log directories.
- Describe user-visible changes and any new limitations in the pull request.

## Privacy

This project reads local usage and configuration data to display statistics.
Contributions must not upload, transmit or persist personal usage data. Any new
file the app writes must stay under the local PathLens data directory.
