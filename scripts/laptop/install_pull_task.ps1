# Registers the daily Windows task "olymp-pull-backups" that runs pull_backups.ps1 at 10:30 (the server backup
# is made at 09:30 Bishkek time). A day the laptop was off or away from the university network is caught up at
# the next start. Run once, as the user who has the SSH key:
#   powershell -ExecutionPolicy Bypass -File scripts\laptop\install_pull_task.ps1
$script = Join-Path $PSScriptRoot 'pull_backups.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At '10:30'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -RunOnlyIfNetworkAvailable
Register-ScheduledTask -TaskName 'olymp-pull-backups' -Action $action -Trigger $trigger -Settings $settings `
    -Description 'Copy of the olymp.oshsu.kg daily backup on this laptop' -Force | Out-Null
Write-Output 'Task olymp-pull-backups registered: daily at 10:30, log D:\olymp-backups\daily\pull.log'
