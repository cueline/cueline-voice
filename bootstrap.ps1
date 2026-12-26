<#
.SYNOPSIS
Installs Cueline Voice: gets its own Python 3.12, checks this computer, then asks before the large download.
.DESCRIPTION
powershell -NoProfile -ExecutionPolicy Bypass -File bootstrap.ps1
The system Python and PATH stay unchanged. Run it again to resume or update; add --yes to skip the question.
The data folder is %LOCALAPPDATA%\CuelineVoice, or the CUELINE_VOICE_DATA environment variable.
Exit code: 0 = installed, 1 = failed, 4 = unsupported computer or you answered no.
#>
$ErrorActionPreference = 'Stop'
# Windows PowerShell started from PowerShell 7 would look for modules in the folders of version 7.
$env:PSModulePath = "$PSHOME\Modules"
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

Write-Host @'
This script first downloads about 90 MB, unless it is already there. These sites see your IP address:
  github.com            uv, the installer of Python packages (Apache-2.0 or MIT)
  releases.astral.sh    Python 3.12 (PSF License); from github.com if that site does not answer
Then it checks this computer and asks before the large download.
'@

$version = '0.14.0'
$sha256 = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'
$url = "https://github.com/astral-sh/uv/releases/download/$version/uv-x86_64-pc-windows-msvc.zip"

$data = if ($env:CUELINE_VOICE_DATA) { $env:CUELINE_VOICE_DATA } else { Join-Path $env:LOCALAPPDATA 'CuelineVoice' }
$data = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($data)
$runtime = Join-Path $data 'runtime'
$folder = Join-Path $runtime 'uv'
$zip = Join-Path $folder 'uv.zip'
$uv = Join-Path $folder 'uv.exe'
[IO.Directory]::CreateDirectory($folder) | Out-Null

# Whoever can write to these folders can change the program: S-1-1-0 everyone, S-1-5-4 and S-1-5-11 signed-in users, S-1-5-32-545 users.
foreach ($path in $PSScriptRoot, $data) {
    $rules = (Get-Acl -LiteralPath $path).GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])
    if ($rules | Where-Object { $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -in 'S-1-1-0', 'S-1-5-4', 'S-1-5-11', 'S-1-5-32-545' -and
            $_.FileSystemRights -band [Security.AccessControl.FileSystemRights]'WriteData, AppendData' }) {
        Write-Warning "Other accounts on this computer can change files in $path. A folder in your user profile is safer."
    }
}

# .NET calls, because Invoke-WebRequest and Expand-Archive read [ ] in a path as a pattern.
if (-not (Test-Path -LiteralPath $zip) -or (Get-FileHash -LiteralPath $zip).Hash -ne $sha256) {
    Write-Host "Downloading uv $version..."
    (New-Object Net.WebClient).DownloadFile($url, $zip)
    if ((Get-FileHash -LiteralPath $zip).Hash -ne $sha256) {
        Remove-Item -LiteralPath $zip
        throw 'The downloaded uv does not match its SHA-256 checksum.'
    }
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($zip)
[IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('uv.exe'), $uv, $true)
$archive.Dispose()

# Python and uv settings of the system must not change what gets installed.
Get-ChildItem env: | Where-Object Name -match '^(UV_|PYTHON|PIP_|VIRTUAL_ENV|CONDA)' | ForEach-Object { Remove-Item "env:$($_.Name)" }
$env:CUELINE_VOICE_DATA = $data
$env:UV_CACHE_DIR = Join-Path $runtime 'cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $runtime 'python'
$env:UV_PROJECT_ENVIRONMENT = Join-Path $runtime 'venv'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PYTHON_INSTALL_BIN = '0'
$env:UV_PYTHON_INSTALL_REGISTRY = '0'
$env:UV_LINK_MODE = 'copy'
$env:UV_NO_CONFIG = '1'

& $uv python install 3.12.16
if ($LASTEXITCODE -ne 0) { throw "Installing Python failed (uv exit code $LASTEXITCODE)." }
$python = Join-Path $runtime 'python\cpython-3.12-windows-x86_64-none\python.exe'
& $python -I -B -X utf8 (Join-Path $PSScriptRoot 'cueline_voice\__main__.py') setup @args
exit $LASTEXITCODE
