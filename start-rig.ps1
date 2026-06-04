# start-rig.ps1 — bring the Neural Rig up in one shot.
#   • starts the backend (uvicorn) in its own window (logs visible)
#   • opens the TUNER AGENT on this PC (it captures the guitar for the tuner)
#   • opens the board, and prints the tablet/config URLs
# After this: boot REAPER (load the rig project) and connect the Chocolate Plus.
# NOTE: run WITHOUT --reload on purpose — reload stalls on this app's MIDI threads.

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$py   = Join-Path $root '.venv\Scripts\python.exe'
$port = 8765

function Test-Port($p) {
  $null -ne (Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue)
}

Write-Host "Neural Rig - startup" -ForegroundColor Cyan

if (-not (Test-Path $py)) {
  Write-Host "venv python not found at $py" -ForegroundColor Red
  Write-Host "Create it first:"
  Write-Host "  python -m venv .venv ; .\.venv\Scripts\Activate.ps1 ; pip install -r requirements.txt"
  Read-Host "Press Enter to exit"; exit 1
}

if (Test-Port $port) {
  Write-Host "Backend already running on port $port - reusing it." -ForegroundColor Yellow
} else {
  Write-Host "Starting backend (uvicorn) in a new window..."
  Start-Process -FilePath $py `
    -ArgumentList '-u','-m','uvicorn','main:app','--host','0.0.0.0','--port',"$port" `
    -WorkingDirectory $root -WindowStyle Normal
}

Write-Host -NoNewline "Waiting for service"
$up = $false
for ($i = 0; $i -lt 40; $i++) {
  try {
    Invoke-WebRequest "http://localhost:${port}/api/state" -UseBasicParsing -TimeoutSec 2 | Out-Null
    $up = $true; break
  } catch { Start-Sleep -Milliseconds 500; Write-Host -NoNewline "." }
}
Write-Host ""
if (-not $up) {
  Write-Host "Service didn't answer - check the backend window for errors." -ForegroundColor Red
  Read-Host "Press Enter to exit"; exit 1
}
Write-Host "Service is up." -ForegroundColor Green

# This PC's LAN IP (for the tablet). Prefer the adapter that has a default gateway.
$ip = (Get-NetIPConfiguration | Where-Object {
         $_.IPv4DefaultGateway -ne $null -and $_.NetAdapter.Status -eq 'Up'
       } | Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) {
  $ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
           $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'
         } | Select-Object -First 1).IPAddress
}
if (-not $ip) { $ip = 'localhost' }

# Tuner agent MUST run on this PC (mic capture). Board opened here as a preview.
Start-Process "http://localhost:${port}/tuner-agent"
Start-Process "http://localhost:${port}/"

Write-Host ""
Write-Host "================ Neural Rig is UP ================" -ForegroundColor Green
Write-Host "  Board (tablet):  http://${ip}:${port}/"
Write-Host "  Config (PC):     http://${ip}:${port}/config"
Write-Host "  Tuner agent:     opened on this PC - leave the tab open, click Allow for mic"
Write-Host "=================================================="
Write-Host "Next: boot REAPER (load the rig project), then connect the Chocolate Plus"
Write-Host "      (BLE -> MIDIberry -> LoopBe). Put the tablet on the same Wi-Fi."
Write-Host ""
Read-Host "Press Enter to close this window (the backend keeps running)"
