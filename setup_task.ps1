# Register a Windows scheduled task: hourly price collection.
# Run once: right-click -> "Run with PowerShell",
# or: powershell -ExecutionPolicy Bypass -File setup_task.ps1
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = (Get-Command python).Source
$action = New-ScheduledTaskAction -Execute $py -Argument "`"$dir\main.py`" --db `"$dir\prices.db`" collect" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "df_trader_collect" -Action $action -Trigger $trigger -Settings $settings -Description "Delta Force price collector (hourly)" -Force
Write-Host "Scheduled task df_trader_collect registered (hourly)."
