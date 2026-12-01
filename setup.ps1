<#
  Setup for the calendar event generator. Run it by double-clicking setup.bat.
  Safe to run again: every step checks first and skips what is already done.

  -CheckOnly   Report what is installed and what setup would do. Changes nothing.
#>
param([switch]$CheckOnly)

# Native tools (winget, pip, ollama) write progress to stderr; check exit codes instead of stopping on it.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot

$ollamaUrl      = 'http://localhost:11434'
$pythonWingetId = 'Python.Python.3.12'
$ollamaWingetId = 'Ollama.Ollama'
$venvPython     = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$configPath     = Join-Path $PSScriptRoot 'config.json'

if (-not (Test-Path -LiteralPath $configPath)) {
    Write-Host "config.json is missing from $PSScriptRoot" -ForegroundColor Red
    exit 1
}
$model = (Get-Content -Raw -LiteralPath $configPath | ConvertFrom-Json).model
$script:problems = @()

# ---------- output helpers ----------

function Write-Step([int]$n, [string]$text) { Write-Host ''; Write-Host "[$n/6] $text" -ForegroundColor Cyan }
function Write-Ok([string]$text)   { Write-Host "  OK    $text" -ForegroundColor Green }
function Write-Todo([string]$text) { Write-Host "  TODO  $text" -ForegroundColor Yellow }
function Write-Problem([string]$text) {
    Write-Host "  PROBLEM  $text" -ForegroundColor Red
    $script:problems += $text
}
function Stop-Setup([string]$text) {
    Write-Host ''
    Write-Host "Setup stopped: $text" -ForegroundColor Red
    Write-Host 'Fix that, then double-click setup.bat again. It picks up where it left off.'
    exit 1
}

# ---------- finding and installing things ----------

function Test-Winget { return [bool](Get-Command winget -CommandType Application -ErrorAction SilentlyContinue) }

function Install-WithWinget([string]$id, [string[]]$extra) {
    $wingetArgs = @('install', '--id', $id, '--exact', '--silent',
                    '--accept-source-agreements', '--accept-package-agreements') + $extra
    & winget @wingetArgs
}

function Test-PythonOk([string]$exe) {
    # The Microsoft Store placeholder "python.exe" fails here (exit code 9009), so it is skipped.
    $out = & $exe --version 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { return $false }
    if ($out -match 'Python 3\.(\d+)') { return ([int]$Matches[1] -ge 10) }
    return $false
}

function Find-Python {
    foreach ($name in @('py', 'python')) {
        $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd -and (Test-PythonOk $cmd.Source)) { return $cmd.Source }
    }
    # A Python that winget just installed is not on PATH in this window yet.
    $installed = Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue
    foreach ($exe in $installed) {
        if (Test-PythonOk $exe.FullName) { return $exe.FullName }
    }
    return $null
}

function Find-Ollama {
    $cmd = Get-Command ollama -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    $default = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
    if (Test-Path -LiteralPath $default) { return $default }
    return $null
}

# ---------- talking to Ollama ----------

function Test-OllamaUp {
    try { $null = Invoke-RestMethod -Uri "$ollamaUrl/api/version" -TimeoutSec 3; return $true }
    catch { return $false }
}

function Invoke-Ollama([string]$path, [hashtable]$body, [int]$timeoutSec) {
    $json = $body | ConvertTo-Json -Depth 5
    return Invoke-RestMethod -Uri "$ollamaUrl$path" -Method Post -Body $json -ContentType 'application/json' -TimeoutSec $timeoutSec
}

function Test-ModelPresent {
    try {
        $tags = Invoke-RestMethod -Uri "$ollamaUrl/api/tags" -TimeoutSec 10
        return [bool]($tags.models | Where-Object { $_.name -eq $model })
    } catch { return $false }
}

function Test-Gpu {
    Write-Host '  Loading the model once to check the graphics card...'
    try {
        $null = Invoke-Ollama '/api/generate' @{
            model = $model; prompt = 'Reply with OK.'; stream = $false
            keep_alive = '2m'; options = @{ num_predict = 2 }
        } 300
        $loaded = (Invoke-RestMethod -Uri "$ollamaUrl/api/ps" -TimeoutSec 10).models |
            Where-Object { $_.name -eq $model } | Select-Object -First 1
        if ($loaded -and $loaded.size -gt 0) {
            $pct = [math]::Round(100 * $loaded.size_vram / $loaded.size)
            if ($pct -ge 100)   { Write-Ok 'Runs fully on the graphics card' }
            elseif ($pct -gt 0) { Write-Todo "Runs $pct% on the graphics card and the rest on the processor. Works, a bit slower." }
            else                { Write-Todo 'Runs on the processor, not the graphics card. Works, but slower. Updating the graphics driver usually fixes this.' }
        } else {
            Write-Todo 'Could not tell whether the graphics card is used.'
        }
    } catch {
        Write-Problem "The test run of the model failed: $($_.Exception.Message)"
    } finally {
        # Free the graphics memory straight away instead of waiting for Ollama's idle timeout.
        try {
            $null = Invoke-Ollama '/api/generate' @{ model = $model; keep_alive = 0 } 30
            Write-Ok 'Model unloaded; graphics memory is free again'
        } catch {
            Write-Todo 'Could not unload the model. Ollama unloads it by itself within a few minutes.'
        }
    }
}

# ---------- the steps ----------

if ($CheckOnly) { Write-Host 'Check only: nothing will be installed or changed.' -ForegroundColor Cyan }

Write-Step 1 'Python'
$python = Find-Python
if ($python) {
    Write-Ok "Found $python"
} elseif ($CheckOnly) {
    Write-Todo 'Not found. Setup would install Python 3.12 with winget.'
} else {
    if (-not (Test-Winget)) {
        Start-Process 'https://www.python.org/downloads/windows/'
        Stop-Setup 'winget is not available, so Python cannot be installed automatically. The Python download page has opened: install it, then run setup again.'
    }
    Write-Host '  Installing Python 3.12 (a minute or two)...'
    Install-WithWinget $pythonWingetId @('--scope', 'user')
    $python = Find-Python
    if (-not $python) { Stop-Setup 'Python did not install. Restart the PC and run setup again.' }
    Write-Ok "Installed $python"
}

Write-Step 2 'Python packages'
if (Test-Path -LiteralPath $venvPython) {
    Write-Ok 'Project environment (.venv) exists'
} elseif ($CheckOnly) {
    Write-Todo 'Setup would create the .venv folder and install requirements.txt into it.'
} else {
    & $python -m venv (Join-Path $PSScriptRoot '.venv')
    if (-not (Test-Path -LiteralPath $venvPython)) { Stop-Setup 'Could not create the .venv folder.' }
    Write-Ok 'Created .venv'
}
if (-not $CheckOnly) {
    Write-Host '  Installing packages from requirements.txt...'
    & $venvPython -m pip install --disable-pip-version-check --quiet -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'Installing Python packages failed. Check the internet connection and run setup again.' }
    Write-Ok 'Packages installed'
}

Write-Step 3 'Ollama (runs the AI model on this PC)'
$ollama = Find-Ollama
if ($ollama) {
    Write-Ok "Found $ollama"
} elseif ($CheckOnly) {
    Write-Todo 'Not found. Setup would install Ollama with winget.'
} else {
    if (-not (Test-Winget)) {
        Start-Process 'https://ollama.com/download'
        Stop-Setup 'winget is not available, so Ollama cannot be installed automatically. The Ollama download page has opened: install it, then run setup again.'
    }
    Write-Host '  Installing Ollama (a few minutes)...'
    Install-WithWinget $ollamaWingetId @()
    $ollama = Find-Ollama
    if (-not $ollama) { Stop-Setup 'Ollama did not install. Restart the PC and run setup again.' }
    Write-Ok "Installed $ollama"
}

Write-Step 4 'Ollama running'
$up = Test-OllamaUp
if ($up) {
    Write-Ok "Answering at $ollamaUrl"
} elseif ($CheckOnly) {
    Write-Todo 'Not running. Setup would start it in the background.'
} else {
    Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
    $deadline = (Get-Date).AddSeconds(30)
    while (-not (Test-OllamaUp) -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 1 }
    if (-not (Test-OllamaUp)) { Stop-Setup 'Ollama did not start. Restart the PC and run setup again.' }
    $up = $true
    Write-Ok 'Started'
}

Write-Step 5 "AI model ($model)"
if (-not $up) {
    Write-Todo 'Cannot check until Ollama is running (step 4).'
} else {
    if (Test-ModelPresent) {
        Write-Ok 'Downloaded'
    } elseif ($CheckOnly) {
        Write-Todo 'Not downloaded. Setup would download it (a few GB, once).'
    } else {
        Write-Host '  Downloading the model. It is a few GB, so this can take a while...'
        & $ollama pull $model
        if ($LASTEXITCODE -ne 0 -or -not (Test-ModelPresent)) {
            Stop-Setup 'The model download did not finish. Run setup again; it resumes where it stopped.'
        }
        Write-Ok 'Downloaded'
    }
    if (-not $CheckOnly) { Test-Gpu }
}

Write-Step 6 'Google Calendar sign-in'
$credentials = Join-Path $PSScriptRoot 'credentials.json'
$token       = Join-Path $PSScriptRoot 'token.json'
if (-not (Test-Path -LiteralPath $credentials)) {
    Write-Problem "credentials.json is missing. Get it from whoever set this up, put it in $PSScriptRoot, then run setup again."
} elseif (Test-Path -LiteralPath $token) {
    Write-Ok 'Already signed in (token.json exists)'
} elseif ($CheckOnly) {
    Write-Todo 'Not signed in yet. Setup would open the browser to sign in.'
} else {
    Write-Host '  Your browser will open. Sign in with the Google account whose calendar you want to use.'
    & $venvPython -c 'from calApi import googleAuth; googleAuth()'
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $token)) {
        Write-Problem 'Google sign-in did not finish. Run setup again to retry.'
    } else {
        Write-Ok 'Signed in'
    }
}

Write-Host ''
if ($script:problems.Count -gt 0) {
    Write-Host 'Finished, but these need fixing:' -ForegroundColor Red
    foreach ($p in $script:problems) { Write-Host "  - $p" }
    exit 1
} elseif ($CheckOnly) {
    Write-Host 'Check finished. Nothing was changed.' -ForegroundColor Cyan
} else {
    Write-Host 'All done. You are ready to go.' -ForegroundColor Green
}
