# Packs a full-body suit into a workshop model package (.mgsuit) for the launcher's workshop page.
#   tools\KrOutfit\Pack-Suit.ps1 -Name 'My suit' -Male m.nif -Female f.nif -Textures ws_1a2b3c4d_body.dds -Icon icon.png -Out my.mgsuit
# -Jobs 70,80: job codes that may wear it (default: every job).
# -AttachMale/-AttachFemale: optional attachment NIF pair (e.g. swinging hair), hung on -AttachTarget.
# Package = zip of suit.json + male/female NIF + DDS textures (ws_<8 hex>_<name>.dds) + PNG icon, nothing else.
# ASCII on purpose (Windows PowerShell 5.1).
param(
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][string]$Male,
    [Parameter(Mandatory)][string]$Female,
    [Parameter(Mandatory)][string[]]$Textures,
    [Parameter(Mandatory)][string]$Icon,
    [Parameter(Mandatory)][string]$Out,
    [string[]]$Cutting = @('HR', 'FA', 'FA_Skin', 'FA_EA', 'EA', 'GL', 'SH'),
    [int[]]$Jobs = @(),
    [string]$AttachMale = '', [string]$AttachFemale = '', [string]$AttachTarget = 'Bip01 Head'
)
$ErrorActionPreference = 'Stop'
foreach ($file in @($Male, $Female, $Icon) + $Textures) { if (-not $file -or -not (Test-Path -LiteralPath $file)) { throw "Missing file: $file" } }
if ($Name.Length -gt 20) { throw '-Name: at most 20 characters' }
foreach ($t in $Textures) { if ((Split-Path $t -Leaf) -cnotmatch '^ws_[0-9a-f]{8}_[a-z0-9_]{1,40}\.dds$') { throw "Texture name must be ws_<8 hex>_<name>.dds: $t" } }

$work = Join-Path $env:TEMP ("maple-pack-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $work | Out-Null
try {
    Copy-Item -LiteralPath $Male "$work\m.nif"; Copy-Item -LiteralPath $Female "$work\f.nif"; Copy-Item -LiteralPath $Icon "$work\icon.png"
    foreach ($t in $Textures) { Copy-Item -LiteralPath $t (Join-Path $work (Split-Path $t -Leaf)) }
    $manifest = [ordered]@{ format = 1; name = $Name; cutting = @($Cutting); male = 'm.nif'; female = 'f.nif'; textures = @($Textures | ForEach-Object { Split-Path $_ -Leaf }); icon = 'icon.png' }
    if ($Jobs.Count -gt 0) { $manifest.jobs = @($Jobs | Sort-Object -Unique) }
    if ($AttachMale -or $AttachFemale) {
        foreach ($file in @($AttachMale, $AttachFemale)) { if (-not $file -or -not (Test-Path -LiteralPath $file)) { throw "Missing attachment: $file" } }
        Copy-Item -LiteralPath $AttachMale "$work\a0_m.nif"; Copy-Item -LiteralPath $AttachFemale "$work\a0_f.nif"
        $manifest.attachments = @([ordered]@{ male = 'a0_m.nif'; female = 'a0_f.nif'; target = $AttachTarget })
    }
    [IO.File]::WriteAllText("$work\suit.json", ($manifest | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
    $Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
    $outDir = Split-Path $Out
    if ($outDir) { New-Item -ItemType Directory -Force $outDir | Out-Null }
    if (Test-Path -LiteralPath $Out) { Remove-Item -LiteralPath $Out }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($work, $Out)
    $size = (Get-Item -LiteralPath $Out).Length
    Write-Host "Packed $Out ($size bytes)"
    if ($size -gt 32MB) { Write-Warning 'Package is larger than 32 MB: the workshop will reject it (lower the texture size).' }
} finally {
    Remove-Item $work -Recurse -Force
}
