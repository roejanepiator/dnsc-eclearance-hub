<#
  Registers the nightly import as a Windows scheduled task (R1: the script runs by itself).

  Run once from an elevated or normal PowerShell, inside hub\ :
      powershell -ExecutionPolicy Bypass -File scripts\schedule_nightly_import.ps1
      powershell -ExecutionPolicy Bypass -File scripts\schedule_nightly_import.ps1 -At 22:30 -Python "C:\Python313\python.exe"

  Check it:   Get-ScheduledTask -TaskName "DNSC e-Clearance nightly import"
  Run now:    Start-ScheduledTask -TaskName "DNSC e-Clearance nightly import"
  Remove it:  Unregister-ScheduledTask -TaskName "DNSC e-Clearance nightly import" -Confirm:$false
  Results:    hub\logs\import_<time>.log and the "Last Run Result" column in Task Scheduler (0 = success).
#>
param(
    [string]$At = "22:30",
    [string]$Python = (Get-Command python -ErrorAction Stop).Source,
    [string]$TaskName = "DNSC e-Clearance nightly import",
    [ValidateSet("starter", "signing")][string]$Key = "starter"
)

$hub = Split-Path -Parent $PSScriptRoot
$script = Join-Path $hub "scripts\run_imports.py"
$action = New-ScheduledTaskAction -Execute $Python -Argument "`"$script`" --key $Key" -WorkingDirectory $hub
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Description "Imports the signed Library and Accounting files into the DNSC e-Clearance Hub" -Force | Out-Null
Write-Host "Scheduled '$TaskName' daily at $At using $Python"
Write-Host "The Mock Registrar API must be running at that time (or add --skip-registrar-sync)."
