param(
    [string]$Hora = "09:30",
    [switch]$Remover,
    [switch]$SyncSheet
)

$TaskName = "BotLinkedInDiario"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$ScriptPath = Join-Path $ProjectDir "bot_linkedin.py"

if ($Remover) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Tarefa '$TaskName' removida com sucesso."
    } else {
        Write-Host "Tarefa '$TaskName' não encontrada."
    }
    exit 0
}

if (-not (Test-Path $PythonExe)) {
    Write-Error "Ambiente virtual não encontrado em '$PythonExe'."
    exit 1
}

$Arguments = "`"$ScriptPath`""
if ($SyncSheet) {
    $Arguments = "$Arguments --sync-sheet"
}

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument $Arguments -WorkingDirectory $ProjectDir
$Trigger = New-ScheduledTaskTrigger -Daily -At $Hora
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Envia convites diários no LinkedIn respeitando o limite configurado no .env" `
    -Force | Out-Null

Write-Host "Tarefa '$TaskName' registrada para rodar diariamente às $Hora."
Write-Host "Para remover depois: .\agendar_tarefa.ps1 -Remover"
