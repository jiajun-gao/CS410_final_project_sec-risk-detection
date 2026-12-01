param([switch]$Stop)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $projectRoot 'outputs/public-demo.json'
$tunnelUrl = 'http://127.0.0.1:8000'

function Get-DemoProcess($state) {
    $demoPid = [int]$state.pid
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $demoPid" -ErrorAction SilentlyContinue
    if ($process -and $process.CommandLine -like '*cloudflared*' -and
        $process.CommandLine.Contains($tunnelUrl)) { return $process }
    return $null
}

if (Test-Path -LiteralPath $stateFile) {
    $state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
    $running = Get-DemoProcess $state
    if ($Stop) {
        if ($running) { Stop-Process -Id ([int]$state.pid) }
        Remove-Item -LiteralPath $stateFile
        Write-Output 'The public demo tunnel is stopped. The local API remains available.'
        return
    }
    if ($running) {
        Write-Output "The demo tunnel is already running: $($state.url)"
        return
    }
} elseif ($Stop) {
    Write-Output 'No managed demo tunnel is running.'
    return
}

$cloudflaredPath = Join-Path $projectRoot 'outputs/tools/cloudflared.exe'
if (!(Test-Path -LiteralPath $cloudflaredPath)) {
    $installed = Get-Command cloudflared -ErrorAction SilentlyContinue
    if (!$installed) { throw 'Install cloudflared or place its Windows binary in outputs/tools/cloudflared.exe.' }
    $cloudflaredPath = $installed.Source
}
if (!(Test-Path -LiteralPath (Join-Path $projectRoot 'frontend/dist/index.html'))) {
    throw 'Build the frontend first with npm ci and npm run build in frontend.'
}
$health = Invoke-RestMethod -Uri "$tunnelUrl/api/health" -TimeoutSec 5
if ($health.status -ne 'ok') { throw 'Start the FastAPI server on port 8000 first.' }
$null = Invoke-WebRequest -Uri "$tunnelUrl/" -TimeoutSec 5

$stdout = Join-Path $projectRoot 'outputs/public-demo.stdout.log'
$stderr = Join-Path $projectRoot 'outputs/public-demo.stderr.log'
$process = Start-Process -FilePath $cloudflaredPath -ArgumentList @(
    'tunnel', '--no-autoupdate', '--protocol', 'http2', '--url', $tunnelUrl
) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr

try {
    for ($attempt = 0; $attempt -lt 45; $attempt++) {
        if ($process.HasExited) { throw 'The tunnel exited. Check outputs/public-demo.stderr.log.' }
        $log = Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue
        if ($log -match 'https://[a-z0-9-]+\.trycloudflare\.com') {
            $publicUrl = $Matches[0]
            @{ pid = $process.Id; url = $publicUrl; started = [DateTime]::UtcNow.ToString('o') } |
                ConvertTo-Json | Set-Content -LiteralPath $stateFile -Encoding utf8
            Write-Output "Public demo URL: $publicUrl"
            Write-Output 'Keep this computer and FastAPI running. DNS may take a moment to become ready.'
            Write-Output 'Stop sharing with: .\scripts\share_demo.ps1 -Stop'
            return
        }
        Start-Sleep -Seconds 1
    }
    throw 'No public URL was returned. Check outputs/public-demo.stderr.log.'
} catch {
    if (!$process.HasExited) { Stop-Process -Id $process.Id }
    throw
}
