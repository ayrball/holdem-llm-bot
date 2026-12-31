param(
    [ValidateSet('status','pause','resume')]
    [string]$Action = 'status'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$base = Join-Path $root 'data\validation\million_cuda01'
$folder = Join-Path $base 'local'
$stopFile = Join-Path $folder 'PAUSE'
$cpu = Join-Path $root 'data\validation\million01\local'
$statePath = Join-Path $folder 'status.json'
$state = if (Test-Path -LiteralPath $statePath) { Get-Content -Raw -LiteralPath $statePath | ConvertFrom-Json }
$running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match '-m eval\.cuda_series(\s|$)' }

if ($state) {
    $label = $state.status
    if ($label -eq 'Running' -and !$running) { $label = 'Stopped' }
    Write-Output "CUDA $label, $($state.hands) of $($state.target) hands. Last save $($state.updated)"
    if ($running) { Write-Output "$($state.hands_per_second) hands/s, estimated $($state.eta_hours) hours left." }
    if ($state.status -eq 'Complete') { return }
}
if ($Action -eq 'status') { return }
if ($Action -eq 'pause') {
    if (!$running) { return }
    if (!(Test-Path -LiteralPath $stopFile)) {
        New-Item -Path $stopFile -ItemType File | Out-Null
    }
    Write-Output 'Requested a pause after the current batch.'
    return
}
if ($running) { Write-Output 'A CUDA series process already exists.'; return }
if (!(Test-Path -LiteralPath (Join-Path $cpu 'PAUSE') -PathType Leaf) -or
    (Get-Content -Raw -LiteralPath (Join-Path $cpu 'status.json') | ConvertFrom-Json).status -ne 'Paused') {
    throw 'The original CPU series must be paused.'
}
if (!(Test-Path -LiteralPath $folder)) { New-Item -ItemType Directory -Path $folder | Out-Null }
if (Test-Path -LiteralPath $stopFile -PathType Leaf) {
    if ((Get-Item -LiteralPath $stopFile).Length -ne 0) { throw 'Unexpected pause file contents' }
    Remove-Item -LiteralPath $stopFile
}
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
Start-Process -FilePath $python -WorkingDirectory $root -WindowStyle Hidden -ArgumentList '-m','eval.cuda_series' -RedirectStandardError "$base\gpu-$stamp-errors.log" -RedirectStandardOutput "$base\gpu-$stamp.log"
Write-Output "Started the GPU runner. Check $base\Results.html for progress."
