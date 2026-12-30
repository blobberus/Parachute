# Installs Parachute for the current user. Safe to run again: it updates what is out of date.
# Private data goes in %LOCALAPPDATA%\Parachute, outside this folder, so a synced folder never carries it.
param([switch]$NoLaunch)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$data = if ($env:PARACHUTE_DATA) { $env:PARACHUTE_DATA } else { Join-Path $env:LOCALAPPDATA 'Parachute' }
$venv = Join-Path $data 'venv'
$py = Join-Path $venv 'Scripts\python.exe'

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)." } }
function Test-Tool($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Find-Python {
  # The packages have ready-made builds for these versions. A bare "python" may be only a link to the Store.
  $ErrorActionPreference = 'Continue'
  $tries = @()
  if (Test-Tool py) { foreach ($v in '3.12', '3.13', '3.11', '3.14') { $tries += , @('py', "-$v") } }
  $tries += , @('python')
  foreach ($v in '312', '313', '311', '314') { $tries += , @("$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe") }
  foreach ($t in $tries) {
    if (-not (Test-Tool $t[0])) { continue }
    $more = @($t | Select-Object -Skip 1)
    $out = try { & $t[0] @more -c 'import sys; print(sys.executable if (3, 11) <= sys.version_info[:2] <= (3, 14) else str())' 2>$null } catch { $null }
    if ($out) { return "$out".Trim() }
  }
}

function Install-Missing($name, $id, $url) {
  if (-not (Test-Tool winget)) { throw "Install $name from $url, then run this again." }
  if ((Read-Host "$name is needed and was not found. Install it now? (Y/n)") -match '^\s*n') { throw "Install $name from $url, then run this again." }
  & winget install --exact --id $id --source winget --accept-package-agreements --accept-source-agreements | Out-Host
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
}

try {
  if (-not (Test-Tool claude)) { Install-Missing 'Claude Code' 'Anthropic.ClaudeCode' 'https://code.claude.com/docs'; if (-not (Test-Tool claude)) { throw 'Claude Code was installed but is not found yet. Restart the computer, then run this again.' } }
  if (-not (Test-Tool git)) { Install-Missing 'Git' 'Git.Git' 'https://git-scm.com'; if (-not (Test-Tool git)) { throw 'Git was installed but is not found yet. Restart the computer, then run this again.' } }
  if (-not (Test-Path $py)) {
    $base = Find-Python
    if (-not $base) { Install-Missing 'Python' 'Python.Python.3.12' 'https://python.org'; $base = Find-Python }
    if (-not $base) { throw 'Python was installed but is not found yet. Restart the computer, then run this again.' }
    Write-Host 'Preparing Python'
    & $base -m venv $venv
    Assert-Ok 'Creating the Python environment'
  }

  # A downloaded copy moves to a permanent place. A Git clone runs from where it is.
  $clone = Test-Path (Join-Path $root '.git')
  if (-not $clone) {
    $app = if ($env:PARACHUTE_HOME) { $env:PARACHUTE_HOME } else { Join-Path $env:LOCALAPPDATA 'Programs\Parachute' }
    if ($app.TrimEnd('\') -ne $root.TrimEnd('\')) {
      Write-Host "Copying the app to $app"
      New-Item -ItemType Directory -Force $app | Out-Null
      Copy-Item (Join-Path $root '*') $app -Recurse -Force
      $root = $app
    }
  }

  Write-Host 'Installing Python packages. The first time takes a few minutes.'
  & $py -m pip install --quiet --disable-pip-version-check -r (Join-Path $root 'requirements.txt')
  Assert-Ok 'Installing Python packages'
  Write-Host 'Installing editor, terminal and Markdown libraries'
  Push-Location $root
  try { & $py -m server.bootstrap; Assert-Ok 'Installing the libraries'; & $py -m server.shortcut; Assert-Ok 'Making the Start Menu shortcut' } finally { Pop-Location }
  Write-Host 'Done. Parachute is in the Start Menu.' -ForegroundColor Green
  if (-not (Test-Tool gh)) { Write-Host 'For pull requests and issues, also install the GitHub CLI: https://cli.github.com' }
  if (-not $clone -and -not $NoLaunch) { Start-Process (Join-Path $venv 'Scripts\pythonw.exe') -ArgumentList "`"$(Join-Path $root 'desktop.py')`"" -WorkingDirectory $root }
} catch {
  Write-Host "`nParachute was not installed. $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
