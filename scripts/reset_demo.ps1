param([switch]$PrepareOnly)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$stateFile = Join-Path $projectRoot 'outputs/public-demo.json'
$mutex = New-Object System.Threading.Mutex($false, 'Local\RiskdiffDemoReset')
$locked = $false

function Invoke-DemoCommand([string]$Action) {
    & $python -m riskdiff.demo $Action
    if ($LASTEXITCODE -ne 0) { throw "Demo $Action failed. Check the message above." }
}

try {
    $locked = $mutex.WaitOne(0)
    if (!$locked) { throw 'Another demo reset is already running.' }
    if (!(Test-Path -LiteralPath $python)) { throw 'Install the project Python environment first.' }
    if (!(Test-Path -LiteralPath (Join-Path $projectRoot 'frontend/dist/index.html'))) {
        throw 'Build the frontend with npm ci and npm run build before starting the demo.'
    }
    Push-Location -LiteralPath $projectRoot
    try {
        # Verify the baseline before interrupting the API. This never changes .env.
        Invoke-DemoCommand 'prepare'
        if ($PrepareOnly) { return }
        $tunnel = $null
        if (Test-Path -LiteralPath $stateFile) {
            $tunnelState = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
            $tunnel = Get-CimInstance Win32_Process -Filter "ProcessId=$($tunnelState.pid)" -ErrorAction SilentlyContinue
            if ($tunnel -and $tunnel.CommandLine -notlike '*cloudflared*--url http://127.0.0.1:8000*') {
                throw 'The tunnel state does not match its process. Nothing was stopped.'
            }
        }
        $listeners = @(Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
        $serverIds = @($listeners | Select-Object -ExpandProperty OwningProcess -Unique)
        if ($serverIds.Count -gt 1) { throw 'More than one process owns port 8000. Nothing was stopped.' }
        if ($serverIds.Count -eq 1) {
            $server = Get-CimInstance Win32_Process -Filter "ProcessId=$($serverIds[0])"
            $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($server.ParentProcessId)" -ErrorAction SilentlyContinue
            $owned = ($server.ExecutablePath -eq $python -or $parent.ExecutablePath -eq $python)
            $expected = $server.CommandLine -match '-m (uvicorn riskdiff\.api:app --host 127\.0\.0\.1 --port 8000|riskdiff\.demo serve(?: --port 8000)?)\s*$'
            if (!$owned -or !$expected) { throw 'Port 8000 belongs to an unrecognized process. Nothing was stopped.' }
            Stop-Process -Id $server.ProcessId
            Wait-Process -Id $server.ProcessId -Timeout 15 -ErrorAction SilentlyContinue
        }
        Invoke-DemoCommand 'reset'
        $null = New-Item -ItemType Directory -Path (Join-Path $projectRoot 'outputs') -Force
        $started = Start-Process -FilePath $python -ArgumentList @('-m', 'riskdiff.demo', 'serve', '--port', '8000') `
            -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $projectRoot 'outputs/demo-api.stdout.log') `
            -RedirectStandardError (Join-Path $projectRoot 'outputs/demo-api.stderr.log')
        $ready = $false
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            if ($started.HasExited) { break }
            try {
                $status = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/data/status' -TimeoutSec 2
                if ($status.database -eq 'sqlite' -and $status.counts.companies -eq 10 -and $status.counts.filings -eq 20) {
                    $ready = $true
                    break
                }
            } catch {}
            Start-Sleep -Milliseconds 500
        }
        if (!$ready) { throw 'The demo API did not become ready. Check outputs/demo-api.stderr.log; all backups remain.' }
        $agent = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/agent/status' -TimeoutSec 5
        Write-Output "Demo ready: 10 companies, 20 filings. Model: $($agent.model)."
        Write-Output 'The original database and .env are unchanged. Previous demo data is archived under data/cache/demo/backups.'
        if ($tunnel) {
            $sameTunnel = Get-CimInstance Win32_Process -Filter "ProcessId=$($tunnel.ProcessId)" -ErrorAction SilentlyContinue
            if (!$sameTunnel -or $sameTunnel.CreationDate -ne $tunnel.CreationDate) {
                throw 'The API is ready, but the original tunnel is no longer running. The reset did not restart it.'
            }
            Write-Output "Public URL unchanged: $($tunnelState.url)"
        } else {
            Write-Output 'No active managed tunnel was detected. Open http://127.0.0.1:8000 or run scripts/share_demo.ps1.'
        }
        Write-Output 'Use a fresh private browser session to reset browser-local chats and watchlists.'
    } finally { Pop-Location }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
