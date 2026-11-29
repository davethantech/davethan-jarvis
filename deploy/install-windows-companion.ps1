param(
    [Parameter(Mandatory)][string]$Origin,
    [Parameter(Mandatory)][string]$ApprovedHost,
    [Parameter(Mandatory)][string]$Python,
    [switch]$ValidateOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$uri = [Uri]$Origin
if (!$uri.IsAbsoluteUri -or $uri.Scheme -ne 'https' -or $uri.Host -ne $ApprovedHost -or
    !$uri.IsDefaultPort -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or
    $uri.AbsolutePath -ne '/' -or $ApprovedHost -notmatch '^[a-zA-Z0-9.-]+$') {
    throw 'Enter an approved HTTPS staging origin and matching hostname.'
}
if (![IO.Path]::IsPathRooted($Python)) { throw 'Select an absolute Python executable path.' }
$runtime = Get-Item -LiteralPath $Python
if ($runtime.PSIsContainer -or $runtime.Name -ne 'python.exe') { throw 'Select python.exe.' }
if ($ValidateOnly) { return }
& $runtime.FullName -I -c 'import httpx'
if ($LASTEXITCODE) { throw 'Install the reviewed JARVIS dependencies into the selected Python environment first.' }
$root = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'DavethanJarvis'
New-Item -ItemType Directory -Path $root -Force | Out-Null
$rootItem = Get-Item -LiteralPath $root
if ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Installation directory must be local.' }
$release = Join-Path $root ('companion-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $release | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'windows-companion-tray.ps1') -Destination $release
Copy-Item -LiteralPath (Join-Path $PSScriptRoot '..\windows_companion.py') -Destination $release
@{ origin = $uri.GetLeftPart([UriPartial]::Authority); host = $ApprovedHost; python = $runtime.FullName } |
    ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $release 'settings.json')
Write-Output "Installed for this account. Start the tray from $release\windows-companion-tray.ps1 using Windows PowerShell."
