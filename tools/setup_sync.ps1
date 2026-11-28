param(
    [ValidateSet('Setup','Run','Publish','Schedule','Approve','AuthGit','RemoveSchedule')]
    [string]$Mode = 'Setup',
    [switch]$PublishAutomatically
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$HomeDir = Join-Path $env:LOCALAPPDATA 'ReadingRoomSync'
$Venv = Join-Path $HomeDir 'venv'
$Python = Join-Path $Venv 'Scripts\python.exe'
$Agent = Join-Path $PSScriptRoot 'sync_channel.py'
$TaskName = 'ReadingRoomSync-Christie'
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Program" }
}
if ($Mode -eq 'RemoveSchedule') {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    return
}
if ($Mode -eq 'Setup') {
    New-Item -ItemType Directory -Force -Path $HomeDir | Out-Null
    if (!(Test-Path -LiteralPath $Python)) {
        Invoke-Checked -Program 'python' -Arguments @('-m','venv',$Venv)
    }
    Invoke-Checked -Program $Python -Arguments @('-m','pip','install','telethon==1.45.0')
    Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'self-test')
    Start-Process 'https://my.telegram.org/apps'
    Write-Host 'Enter credentials only in this local console. Never send them to chat.'
    Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'setup')
    Write-Host 'Setup complete. Run mode downloads privately; Approve + AuthGit + Publish enable publication.'
    return
}
if (!(Test-Path -LiteralPath $Python)) { throw 'Run Setup first.' }
switch ($Mode) {
    'Run' { Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'run') }
    'Approve' { Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'approve') }
    'AuthGit' { Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'auth-git') }
    'Publish' { Invoke-Checked -Program $Python -Arguments @('-B',$Agent,'run','--publish') }
    'Schedule' {
        $ArgLine = '-B "' + $Agent + '" run'
        if ($PublishAutomatically) {
            $answer = Read-Host 'Automatically publish explicitly approved editions? Type PUBLIC'
            if ($answer -cne 'PUBLIC') { return }
            $ArgLine += ' --publish'
        }
        $Action = New-ScheduledTaskAction -Execute $Python -Argument $ArgLine -WorkingDirectory $Root
        $Trigger = New-ScheduledTaskTrigger -Daily -At '09:00'
        $Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)
        $Principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Force | Out-Null
        Write-Host 'Daily sync at 09:00 registered (computer on, user logged in).'
    }
}
