@echo off
chcp 65001 >nul
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$connections = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue; " ^
  "$pids = @($connections | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -and $_ -ne 0 }); " ^
  "Write-Host ''; Write-Host 'AutoMarketIntel local server stop helper'; Write-Host ''; " ^
  "if (-not $pids.Count) { Write-Host 'No production server is listening on http://172.21.24.25:8000.'; Write-Host 'Nothing to stop.'; exit 0 }; " ^
  "Write-Host 'Found local process(es) using port 8000:'; foreach ($processId in $pids) { Get-Process -Id $processId -ErrorAction SilentlyContinue | Select-Object Id, ProcessName, Path | Format-List }; " ^
  "$confirm = Read-Host 'Stop this local server now? Type Y to continue'; if ($confirm -notin @('Y','y')) { Write-Host 'Cancelled. Server was not stopped.'; exit 0 }; " ^
  "foreach ($processId in $pids) { Stop-Process -Id $processId -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2; " ^
  "$remaining = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -and $_ -ne 0 }); " ^
  "if ($remaining.Count) { Write-Host ''; Write-Host 'The server is still listening on port 8000.'; $forceConfirm = Read-Host 'Force stop it now? Type Y to continue'; if ($forceConfirm -notin @('Y','y')) { Write-Host 'Cancelled. Server was not force stopped.'; exit 1 }; foreach ($processId in $remaining) { Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 1 }; " ^
  "$stillListening = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue); if ($stillListening.Count) { Write-Host ''; Write-Host 'Port 8000 is still listening. Please close the start.bat window or restart Windows.'; exit 1 }; " ^
  "Write-Host ''; Write-Host 'Server stopped. SQLite data is written during normal operations; no separate save step is required.'"
pause
