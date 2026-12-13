param([switch]$Register)
$ErrorActionPreference='Stop'
$researchRoot=Split-Path -Parent $PSScriptRoot
$researchName='JJTrade-EstudioApertura-Rango'
$researchPython=Join-Path $researchRoot 'venv\Scripts\python.exe'
$researchScript=Join-Path $researchRoot 'scripts\observe_opening_range.py'
$researchPrivate=Join-Path $researchRoot 'exports\private_runtime\opening_range_observer'
if(-not $Register){
 [pscustomobject]@{Task=$researchName;Identity='SYSTEM';Mode='OBSERVATION_ONLY';OrdersEnabled=$false;ProductionTasksChanged=$false}|ConvertTo-Json
 exit 0
}
if(-not (Test-Path -LiteralPath (Join-Path $researchPrivate 'config.json')) -or
   -not (Test-Path -LiteralPath (Join-Path $researchPrivate 'telegram.dpapi'))){throw 'Research configuration not prepared'}
$researchResolved=(Resolve-Path -LiteralPath $researchPrivate).Path
if(-not $researchResolved.StartsWith($researchRoot+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Private destination outside project'}
# This new directory contains only research metadata and a dedicated encrypted
# Telegram key. SYSTEM/Administrators only; no production ACL is changed.
& icacls.exe $researchResolved '/inheritance:r' '/grant:r' '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if($LASTEXITCODE -ne 0){throw 'Research private ACL not applied'}
$researchScheduler=New-Object -ComObject 'Schedule.Service'
$researchScheduler.Connect()
$researchFolder=$researchScheduler.GetFolder('\')
$researchExisting=$null
try{$researchExisting=$researchFolder.GetTask($researchName)}catch{}
if($researchExisting){throw 'Existing research task preserved; inspect rather than overwrite'}
$researchDefinition=$researchScheduler.NewTask(0)
$researchDefinition.RegistrationInfo.Description='Opening-range research and labelled Telegram notices. Read-only local market/option archives; no broker APIs, orders, callbacks or production state writes.'
$researchDefinition.Principal.UserId='S-1-5-18'
$researchDefinition.Principal.LogonType=5
$researchDefinition.Principal.RunLevel=0
$researchDefinition.Settings.Enabled=$true
$researchDefinition.Settings.MultipleInstances=2
$researchDefinition.Settings.ExecutionTimeLimit='PT0S'
$researchDefinition.Settings.Priority=7
$researchDefinition.Settings.StartWhenAvailable=$true
$researchDefinition.Settings.DisallowStartIfOnBatteries=$false
$researchDefinition.Settings.StopIfGoingOnBatteries=$false
$researchDefinition.Settings.RestartCount=3
$researchDefinition.Settings.RestartInterval='PT1M'
$researchBoot=$researchDefinition.Triggers.Create(8)
$researchBoot.Delay='PT1M'
$researchBoot.Enabled=$true
$researchTimer=$researchDefinition.Triggers.Create(1)
$researchTimer.StartBoundary=(Get-Date).AddMinutes(1).ToString('yyyy-MM-ddTHH:mm:ss')
$researchTimer.Repetition.Interval='PT1M'
$researchTimer.Repetition.StopAtDurationEnd=$false
$researchTimer.Enabled=$true
$researchAction=$researchDefinition.Actions.Create(0)
$researchAction.Path=$researchPython
$researchAction.Arguments='"'+$researchScript+'"'
$researchAction.WorkingDirectory=$researchRoot
$researchTask=$researchFolder.RegisterTaskDefinition($researchName,$researchDefinition,2,'S-1-5-18',$null,5,$null)
$null=$researchTask.Run($null)
[pscustomobject]@{Task=$researchName;State=$researchTask.State;OrdersEnabled=$false;ProductionTasksChanged=$false}|ConvertTo-Json
