param(
    [switch]$Detached,
    [switch]$Restart
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
New-Item -ItemType Directory -Force "$Root\logs" | Out-Null

Write-Host "=== FloraScan AI - Unified Localhost Startup ===" -ForegroundColor Cyan

# 1. Check required environment variables (never print secret values)
if (-not (Test-Path "$Root\.env")) {
    Write-Host "[ERROR] Missing .env file in $Root" -ForegroundColor Red
    exit 1
}
$envKeys = @{}
Get-Content "$Root\.env" | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $parts = $line.Split("=", 2)
        $envKeys[$parts[0].Trim()] = [bool]$parts[1].Trim()
    }
}
foreach ($reqKey in @("GEMINI_API_KEY", "DATABASE_URL", "AUTH_SECRET_KEY")) {
    $ok = $envKeys[$reqKey] -eq $true
    $tag = if ($ok) { "[OK]" } else { "[MISSING]" }
    $clr = if ($ok) { "Green" } else { "Yellow" }
    Write-Host "$tag Env key present: $reqKey" -ForegroundColor $clr
}

# 2. Clear existing listeners on ports 5000 and 5173 cleanly
foreach ($port in @(5000, 5173)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conns) {
        foreach ($c in $conns) {
            Write-Host "[*] Stopping existing listener PID $($c.OwningProcess) on port $port..." -ForegroundColor Yellow
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
        }
        Start-Sleep -Milliseconds 800
    }
}

# 3. Verify database connectivity
Write-Host "[*] Checking database connection..." -ForegroundColor Cyan
python "$Root\plant_disease_system\test_db.py"
if ($LASTEXITCODE -ne 0) {
    Write-Host "[WARN] Database check reported non-zero status; backend will report exact DB state." -ForegroundColor Yellow
}

# 4. Launch Flask Backend (port 5000) & Vite Frontend (port 5173) simultaneously
$env:PYTHONUNBUFFERED = "1"
$env:FLORASCAN_ENABLE_ALT_BACKBONE = "1"
$env:DISABLE_V2_MODEL = "1"
$env:FLORASCAN_PREWARM = "1"

$beOut = "$Root\logs\backend.log"
$beErr = "$Root\logs\backend.err.log"
$feOut = "$Root\logs\frontend.log"
$feErr = "$Root\logs\frontend.err.log"

if ($Detached) {
    $beProc = Start-Process -FilePath "python" -ArgumentList "`"$Root\plant_disease_system\app.py`"" -WorkingDirectory $Root -RedirectStandardOutput $beOut -RedirectStandardError $beErr -WindowStyle Hidden -PassThru
    $feProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" -WorkingDirectory $Root -RedirectStandardOutput $feOut -RedirectStandardError $feErr -WindowStyle Hidden -PassThru
} else {
    $beProc = Start-Process -FilePath "python" -ArgumentList "`"$Root\plant_disease_system\app.py`"" -WorkingDirectory $Root -RedirectStandardOutput $beOut -RedirectStandardError $beErr -NoNewWindow -PassThru
    $feProc = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" -WorkingDirectory $Root -RedirectStandardOutput $feOut -RedirectStandardError $feErr -NoNewWindow -PassThru
}

Write-Host "[*] Started Backend PID=$($beProc.Id) (port 5000) & Frontend PID=$($feProc.Id) (port 5173)" -ForegroundColor Green

# 5. Wait for HTTP endpoints & deep service health check
$beReady = $false
for ($i = 0; $i -lt 45; $i++) {
    try {
        $sys = Invoke-RestMethod -Uri "http://127.0.0.1:5000/api/system/health?warm=1" -TimeoutSec 5
        $beReady = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}

$feReady = $false
for ($i = 0; $i -lt 20; $i++) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:5173/" -UseBasicParsing -TimeoutSec 3
        if ($r.StatusCode -eq 200) { $feReady = $true; break }
    } catch {
        Start-Sleep -Seconds 1
    }
}

if (-not $beReady -or -not $feReady) {
    Write-Host "[ERROR] Startup check failed (Backend=$beReady, Frontend=$feReady). Inspect $beErr / $feErr" -ForegroundColor Red
    exit 1
}

# Wait briefly for background ML warmup then inspect deep health
Write-Host "[*] Waiting for ML model warmup on backend..." -ForegroundColor Cyan
$deep = $null
for ($i = 0; $i -lt 30; $i++) {
    $deep = Invoke-RestMethod -Uri "http://127.0.0.1:5000/api/system/health?deep=1" -TimeoutSec 10
    if ($deep.ml_engine.ready) { break }
    Start-Sleep -Seconds 2
}

Write-Host ""
Write-Host "=== All Localhost Services Verified ===" -ForegroundColor Green
Write-Host "  Frontend : http://localhost:5173/ (Online)"
Write-Host "  Backend  : http://127.0.0.1:5000/ (Online, uptime=$($deep.backend.uptime_sec)s)"
Write-Host "  Database : $($deep.database.provider) [$($deep.database.status)] ($($deep.database.latency_ms) ms)"
Write-Host "  Auth     : $($deep.auth.status)"
Write-Host "  ML Engine: $($deep.ml_engine.status) [$($deep.ml_engine.model_version)]"
Write-Host "  Gemini   : $($deep.gemini_ai.status) | Internet Connected=$($deep.internet.connected)"
Write-Host "  Logs     : logs\backend.log, logs\frontend.log"

if ($Detached) {
    Write-Host "[OK] Running detached in background." -ForegroundColor Green
    exit 0
}

Write-Host "`nPress Ctrl+C to stop both servers cleanly..." -ForegroundColor Cyan
try {
    while (-not $beProc.HasExited -and -not $feProc.HasExited) {
        Start-Sleep -Seconds 2
    }
} finally {
    if (-not $beProc.HasExited) { Stop-Process -Id $beProc.Id -Force -ErrorAction SilentlyContinue }
    if (-not $feProc.HasExited) { Stop-Process -Id $feProc.Id -Force -ErrorAction SilentlyContinue }
    Write-Host "Stopped FloraScan servers." -ForegroundColor Yellow
}
