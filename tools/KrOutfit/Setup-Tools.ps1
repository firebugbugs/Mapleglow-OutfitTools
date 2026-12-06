# One-time setup: puts nifgen (the NIF reader/writer from the Blender NifTools add-on, BSD licence) into
# tools\KrOutfit\vendor\ and checks Python, numpy and ffmpeg.
#   tools\KrOutfit\Setup-Tools.ps1                       # downloads the add-on zip from GitHub
#   tools\KrOutfit\Setup-Tools.ps1 -Zip <downloaded.zip> # use a zip you downloaded yourself
#   tools\KrOutfit\Setup-Tools.ps1 -Python C:\Python313\python.exe
# ASCII on purpose (Windows PowerShell 5.1).
param(
    [string]$Zip = '',
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
$url = 'https://github.com/niftools/blender_niftools_addon/releases/download/v0.1.1/blender_niftools_addon-v0.1.1-2023-11-03-0305c8d5.zip'
$vendor = Join-Path $PSScriptRoot 'vendor'

if (Test-Path (Join-Path $vendor 'nifgen\formats\nif')) {
    Write-Host "nifgen: already in $vendor"
} else {
    $temp = Join-Path $env:TEMP ('maple-nifgen-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $temp | Out-Null
    try {
        if (-not $Zip) {
            $Zip = Join-Path $temp 'niftools.zip'
            Write-Host "Downloading $url"
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $Zip
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory((Resolve-Path $Zip).Path, (Join-Path $temp 'x'))
        $nifgen = Get-ChildItem (Join-Path $temp 'x') -Recurse -Directory -Filter nifgen |
            Where-Object { Test-Path (Join-Path $_.FullName 'formats\nif') } | Select-Object -First 1
        if (-not $nifgen) { throw 'No nifgen folder in the zip (expected the Blender NifTools add-on v0.1.1)' }
        New-Item -ItemType Directory -Force $vendor | Out-Null
        Copy-Item $nifgen.FullName (Join-Path $vendor 'nifgen') -Recurse
        $license = Get-ChildItem (Join-Path $temp 'x') -Recurse -File | Where-Object { $_.Name -match '^LICENSE' } | Select-Object -First 1
        if ($license) { Copy-Item $license.FullName (Join-Path $vendor 'Niftools-LICENSE.txt') }
        Write-Host "nifgen: copied to $vendor"
    } finally {
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

$ok = $true
try {
    $v = & $Python -c "import os, sys; sys.path[0:0] = [p for p in os.environ.get('MAPLE_PYLIBS', '').split(';') if p]; import numpy; print(sys.version.split()[0], numpy.__version__)" 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $v) { throw 'x' }
    Write-Host "python + numpy: $v"
} catch {
    $ok = $false
    Write-Warning "Python with numpy not found ($Python). Install Python 3.12+ from python.org, then: python -m pip install numpy"
}
if ($env:MAPLE_FFMPEG -and (Test-Path $env:MAPLE_FFMPEG)) { Write-Host "ffmpeg: $env:MAPLE_FFMPEG" }
elseif (Get-Command ffmpeg -ErrorAction SilentlyContinue) { Write-Host "ffmpeg: $((Get-Command ffmpeg).Source)" }
else { $ok = $false; Write-Warning 'ffmpeg not found: put ffmpeg.exe on PATH, or set $env:MAPLE_FFMPEG' }
if ($ok) {
    & $Python (Join-Path $PSScriptRoot 'suitlib.py')
    if ($LASTEXITCODE -eq 0) { Write-Host 'Ready.' } else { Write-Warning 'suitlib.py could not load its dependencies (see above)' }
}
