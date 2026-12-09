$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot "venv\Scripts\python.exe"
$logDirectory = Join-Path $projectRoot "exports"
$stdoutLog = Join-Path $logDirectory "streamlit.stdout.log"
$stderrLog = Join-Path $logDirectory "streamlit.stderr.log"

if (-not (Test-Path -LiteralPath $python)) {
    throw "No existe el Python del entorno virtual: $python"
}

# The REAL host has its own singleton, encrypted state and explicit daily queue.
# Running it does not arm entries. It inherits this existing Password-logon task
# identity so closing the browser/RDP does not own its lifetime.
try {
    Start-Process -FilePath $python -ArgumentList @('-m', 'real_execution_host') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden
} catch {
    Write-Warning 'No se pudo iniciar el ejecutor real; la interfaz seguirá disponible.'
}

# Independent preventive notices inherit this existing scheduled-task identity.
# The worker has its own singleton and never arms or changes the REAL queue.
try {
    Start-Process -FilePath $python -ArgumentList @('scripts/watch_schwab_connections.py') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden
} catch {
    Write-Warning 'No se pudo iniciar la comprobacion preventiva de conexiones.'
}

$client = New-Object System.Net.Sockets.TcpClient
try {
    $connection = $client.ConnectAsync("127.0.0.1", 8501)
    if ($connection.Wait(2000) -and $client.Connected) {
        exit 0
    }
}
catch {
    # Connection refused means the application needs to start.
}
finally {
    $client.Dispose()
}

New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$uiProcess = Start-Process `
    -FilePath $python `
    -ArgumentList @("-m", "ui_server", "run", "app.py", "--server.address", "127.0.0.1", "--server.port", "8501") `
    -WorkingDirectory $projectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog `
    -PassThru

# Scheduled tasks can assign BelowNormal to the launcher. Keep the HTTP UI
# responsive alongside the independent market/execution workers.
try {
    $uiProcess.PriorityClass = 'Normal'
    Get-CimInstance Win32_Process -Filter ('ParentProcessId=' + $uiProcess.Id) |
        Where-Object {$_.CommandLine -match '-m\s+ui_server\s+run\s+app.py'} |
        ForEach-Object {(Get-Process -Id $_.ProcessId).PriorityClass = 'Normal'}
} catch {
    Write-Warning 'La interfaz inicio; no se pudo confirmar su prioridad normal.'
}
