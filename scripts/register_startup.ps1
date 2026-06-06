# Run this once as Administrator to register the server as a startup task.
# It will start automatically every time you log into Windows.

$projectDir = Split-Path -Parent $PSScriptRoot
$batFile    = Join-Path $projectDir "scripts\start_server.bat"

$action  = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$batFile`""
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
  -TaskName   "HistoryRAG-Server" `
  -Action     $action `
  -Trigger    $trigger `
  -Settings   $settings `
  -RunLevel   Limited `
  -Force

Write-Host "Registered. The server will start automatically on next login."
Write-Host "To start it now without rebooting, run:"
Write-Host "  Start-ScheduledTask -TaskName 'HistoryRAG-Server'"
