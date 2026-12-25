$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = './.venv/Scripts/python.exe'
    $version = & $python -c 'from pathlens import VERSION; print(VERSION)'
    if ($LASTEXITCODE -or !$version) { throw 'Cannot read version.' }
    $name = "MCP-PathLens-v$version-windows-x64"
    $wix = 'build/wix314'
    $archive = 'build/wix314.zip'
    $hash = '6AC824E1642D6F7277D0ED7EA09411A508F6116BA6FAE0AA5F2C7DAA2FF43D31'
    if (!(Test-Path $archive)) {
        Invoke-WebRequest 'https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314-binaries.zip' -OutFile $archive
    }
    if ((Get-FileHash $archive).Hash -ne $hash) { throw 'WiX archive checksum mismatch.' }
    Expand-Archive $archive -DestinationPath $wix -Force
    & "$wix/candle.exe" -nologo "-dVersion=$version" -out build/installer.wixobj installer.wxs
    if ($LASTEXITCODE) { throw 'Installer compilation failed.' }
    & "$wix/light.exe" -nologo -sice:ICE91 -spdb -out "dist/$name.msi" build/installer.wixobj
    if ($LASTEXITCODE) { throw 'Installer linking failed.' }
    $files = @('dist/MCP-PathLens.exe', 'LICENSE', 'README.md', 'preview.png', 'dashboard-preview.png',
               'benchmark-preview.png', 'usage-preview.png', 'report-preview.png', 'cost-preview.png')
    Compress-Archive -Path $files -DestinationPath "dist/$name.zip" -Force
    Compress-Archive -Path RELEASES -DestinationPath "dist/$name.zip" -Update
    Get-FileHash "dist/$name.zip", "dist/$name.msi" | ForEach-Object {
        $_.Hash.ToLowerInvariant() + '  ' + (Split-Path $_.Path -Leaf)
    } | Set-Content "dist/$name.sha256" -Encoding ascii
} finally {
    Pop-Location
}
