# Installs Parachute for the current user. Safe to run again: it updates what is out of date.
# Private data goes in %LOCALAPPDATA%\Parachute, outside this folder, so a synced folder never carries it.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$data = if ($env:PARACHUTE_DATA) { $env:PARACHUTE_DATA } else { Join-Path $env:LOCALAPPDATA 'Parachute' }
$venv = Join-Path $data 'venv'
$py = Join-Path $venv 'Scripts\python.exe'

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)." } }

foreach ($c in @(@('claude', 'Claude Code: https://code.claude.com/docs'), @('git', 'Git: https://git-scm.com'))) {
  if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { throw "Install $($c[1]), then run this again." }
}
if (-not (Test-Path $py)) {
  if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Install Python 3.11 or newer from https://python.org, then run this again.' }
  & python -c 'import sys; sys.exit(sys.version_info < (3, 11))'
  Assert-Ok 'The check for Python 3.11 or newer'
  & python -m venv $venv
  Assert-Ok 'Creating the Python environment'
}
Write-Host 'Installing Python packages'
& $py -m pip install --quiet --disable-pip-version-check -r (Join-Path $root 'requirements.txt')
Assert-Ok 'Installing Python packages'
Write-Host 'Installing editor, terminal and Markdown libraries'
Push-Location $root
try { & $py -m server.bootstrap; Assert-Ok 'Installing the libraries' } finally { Pop-Location }

$lnk = Join-Path ([Environment]::GetFolderPath('Programs')) 'Parachute.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = Join-Path $venv 'Scripts\pythonw.exe'
$s.Arguments = '"' + (Join-Path $root 'desktop.py') + '"'
$s.WorkingDirectory = $root
$s.IconLocation = Join-Path $root 'web\icon.ico'
$s.Description = 'A desktop home for Claude Code'
$s.Save()
Write-Host 'Done. Open Parachute from the Start Menu.'
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Write-Host 'For pull requests and issues, also install the GitHub CLI: https://cli.github.com' }
