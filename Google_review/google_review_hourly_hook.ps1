$ErrorActionPreference = "Continue"

$root = "F:\2.The_Weekend_Work\3.Automation\Google_review"
$runner = Join-Path $root "run_documented_08_combo_no_pause.bat"
$hookLog = Join-Path $root "google_review_hourly_hook.log"
$failureLog = Join-Path $root "google_review_hourly_failures.log"
$reportPath = Join-Path $root "google_review_hourly_combo_report.json"

function Write-HookLine($path, $message) {
    $now = Get-Date -Format o
    Add-Content -LiteralPath $path -Value "[$now] $message"
}

while ($true) {
    $startedAt = Get-Date
    Write-HookLine $hookLog "START combo-only hourly hook."

    try {
        & $runner >> (Join-Path $root "google_review_hourly_task.log") 2>&1
        $exitCode = $LASTEXITCODE

        if ($exitCode -ne 0) {
            Write-HookLine $failureLog "FAILED combo exit code $exitCode."
        }
        elseif (Test-Path -LiteralPath $reportPath) {
            $raw = Get-Content -LiteralPath $reportPath -Raw -ErrorAction Stop
            $publishOk = $raw -match '"publish"\s*:\s*true'
            $afterPublishZero = $raw -match '"afterState"[\s\S]*?"publishCount"\s*:\s*0'
            $finished = $raw -match '"finishedAt"\s*:\s*"[^"]+"'

            if (!($publishOk -and $afterPublishZero -and $finished)) {
                Write-HookLine $failureLog "FAILED report validation. publishOk=$publishOk afterPublishZero=$afterPublishZero finished=$finished"
            }
        }
        else {
            Write-HookLine $failureLog "FAILED missing report file: $reportPath"
        }
    }
    catch {
        Write-HookLine $failureLog "FAILED exception: $($_.Exception.Message)"
    }

    $finishedAt = Get-Date
    $elapsed = [int]($finishedAt - $startedAt).TotalSeconds
    Write-HookLine $hookLog "END combo-only hourly hook. elapsedSeconds=$elapsed"

    Start-Sleep -Seconds 3600
}
