$ErrorActionPreference = 'Stop'

$VenvDir = if ($env:ZSSFALCON_VENV_DIR) { $env:ZSSFALCON_VENV_DIR } else { Join-Path $env:USERPROFILE '.zssfalcon-venv' }
$PkgUrl = if ($env:ZSSFALCON_PACKAGE_URL) { $env:ZSSFALCON_PACKAGE_URL } else { 'https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip' }

Write-Host 'Installing ZSSFALCON...'

$PyExe = $null
$PyArgs = @()

if (Get-Command python -ErrorAction SilentlyContinue) {
    & python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $PyExe = 'python'
    }
}
if (-not $PyExe -and (Get-Command py -ErrorAction SilentlyContinue)) {
    & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $PyExe = 'py'
        $PyArgs = @('-3')
    }
}

if (-not $PyExe) {
    throw 'Python 3.9 or newer is required. Install Python from https://www.python.org/downloads/ and check "Add Python to PATH".'
}

$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment at $VenvDir..."
    & $PyExe @PyArgs -m venv $VenvDir
}

Write-Host 'Installing ZSSFALCON package...'
& $VenvPython -m pip install --upgrade pip | Out-Null
& $VenvPython -m pip install --upgrade $PkgUrl

$ScriptsDir = Join-Path $VenvDir 'Scripts'
$UserPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($null -eq $UserPath) { $UserPath = '' }
if ($UserPath -notlike "*$ScriptsDir*") {
    $NewPath = ($UserPath.TrimEnd(';') + ';' + $ScriptsDir).TrimStart(';')
    [Environment]::SetEnvironmentVariable('Path', $NewPath, 'User')
}
if ($env:Path -notlike "*$ScriptsDir*") {
    $env:Path = ($env:Path.TrimEnd(';') + ';' + $ScriptsDir).TrimStart(';')
}

Write-Host ''
Write-Host 'ZSSFALCON installed successfully!'
Write-Host 'Run:'
Write-Host '  zssfalcon setup'
Write-Host '  zssfalcon'
