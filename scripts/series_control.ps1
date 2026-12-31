param(
    [ValidateSet('status','pause','resume')]
    [string]$Action = 'status'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$base = Join-Path $root 'data\validation\million01'
$jobs = @('local')

function Test-SeriesProcess([int]$ProcessNumber, [string]$ModuleName) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessNumber"
    return ($null -ne $process -and $process.Name -eq 'python.exe' -and $process.CommandLine.Contains("-m $ModuleName"))
}

foreach ($job in $jobs) {
    $path = Join-Path $base $job
    $stopFile = Join-Path $path 'PAUSE'
    $state = Get-Content -Raw -LiteralPath (Join-Path $path 'status.json') | ConvertFrom-Json
    $alive = Test-SeriesProcess $state.pid "eval.series $job"
    $label = if ($alive -or $state.status -eq 'Complete') { $state.status } else { 'Stopped' }
    Write-Output "$job $label, $($state.hands) of $($state.target) hands. Last save $($state.updated)"
    if ($state.status -eq 'Complete') { continue }
    if ($Action -eq 'pause') {
        if (!(Test-Path -LiteralPath $stopFile)) {
            New-Item -Path $stopFile -ItemType File | Out-Null
        }
        Write-Output "The $job runner will pause after its current batch."
    }
    if ($Action -eq 'resume') {
        if ($alive) {
            Write-Output "The $job runner is active. Wait for a pending pause to finish before resuming."
            continue
        }
        if (Test-Path -LiteralPath $stopFile -PathType Leaf) {
            if ((Get-Item -LiteralPath $stopFile).Length -ne 0) { throw "Unexpected contents in $stopFile" }
            Remove-Item -LiteralPath $stopFile
        }
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        Start-Process -FilePath $python -WorkingDirectory $root -WindowStyle Hidden -ArgumentList '-m','eval.series',$job -RedirectStandardError "$base\$job-$stamp-errors.log" -RedirectStandardOutput "$base\$job-$stamp.log"
        Write-Output "Started $job from its last checkpoint."
    }
}
if ($Action -eq 'resume') {
    Start-Sleep -Seconds 3
    $watchers = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*-m eval.series_report --watch*' }
    if (!$watchers) {
        Start-Process -FilePath $python -WorkingDirectory $root -WindowStyle Hidden -ArgumentList '-m','eval.series_report','--watch' -RedirectStandardError "$base\report-errors.log"
    }
}
