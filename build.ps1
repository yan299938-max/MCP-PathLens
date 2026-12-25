$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
    & $python -m unittest discover
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    & $python -m PyInstaller --noconfirm --onefile --windowed --noupx --log-level WARN `
        --icon pathlens.ico --add-data 'pathlens.ico:.' --hidden-import pystray._win32 --name MCP-PathLens app.py
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
} finally {
    Pop-Location
}
