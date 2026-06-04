# reset-midi.ps1 — restart the Windows MIDI service to revive "dead" loopMIDI ports.
# Use when loopMIDI shows a port with 0 Total data / 0 throughput (a port created
# AFTER the MIDI service started won't pass data — Windows midisrv bug #835).
# Self-elevates (needs admin).

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
if (-not $isAdmin) {
  Start-Process powershell -Verb RunAs `
    -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"`"$PSCommandPath`""
  exit
}

Write-Host "=== Reset Windows MIDI service (midisrv) ===" -ForegroundColor Cyan
Write-Host "FIRST: unplug the Chocolate Plus USB (use BLE/MIDIberry only)." -ForegroundColor Yellow
Write-Host "       A connected USB can hijack the MIDI stack after the restart." -ForegroundColor Yellow
Read-Host "Press Enter once USB is unplugged to proceed"

Write-Host "Restarting midisrv..."
Restart-Service midisrv -Force
Get-Service midisrv | Format-Table Name, Status -AutoSize

Write-Host "midisrv restarted." -ForegroundColor Green
Write-Host "NOW restart the rig backend - its MIDI port handles went stale:" -ForegroundColor Green
Write-Host "  close the backend window and run start-rig again."
Write-Host "Then check loopMIDI: the dead port's Total data should start climbing"
Write-Host "when you switch to a patch that uses it."
Read-Host "Press Enter to close"
