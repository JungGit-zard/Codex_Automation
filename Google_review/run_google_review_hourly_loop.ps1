$ErrorActionPreference = "Continue"

$root = "F:\2.The_Weekend_Work\3.Automation\Google_review"
$runner = Join-Path $root "run_documented_08_combo_no_pause.bat"
$loopLog = Join-Path $root "google_review_hourly_loop.log"
$failureLog = Join-Path $root "google_review_hourly_failures.log"
$reportPath = Join-Path $root "google_review_hourly_combo_report.json"

while ($true) {
    $startedAt = Get-Date -Format o
    Add-Content -LiteralPath $loopLog -Value "[$startedAt] Starting combo-only hourly run."

    try {
        & $runner >> (Join-Path $root "google_review_hourly_task.log") 2>&1
        $exitCode = $LASTEXITCODE
        $finishedAt = Get-Date -Format o
        Add-Content -LiteralPath $loopLog -Value "[$finishedAt] Finished with exit code $exitCode."

        if ($exitCode -ne 0) {
            Add-Content -LiteralPath $failureLog -Value "[$finishedAt] Combo failed with exit code $exitCode."
        }
        elseif (Test-Path -LiteralPath $reportPath) {
            $raw = Get-Content -LiteralPath $reportPath -Raw
            $publishOk = $raw -match '"publish"\s*:\s*true'
            $afterPublishZero = $raw -match '"afterState"[\s\S]*?"publishCount"\s*:\s*0'
            $finished = $raw -match '"finishedAt"\s*:\s*"[^"]+"'

            if (!($publishOk -and $afterPublishZero -and $finished)) {
                Add-Content -LiteralPath $failureLog -Value "[$finishedAt] Combo report validation failed."
            }
        }
        else {
            Add-Content -LiteralPath $failureLog -Value "[$finishedAt] Combo report missing."
        }
    }
    catch {
        $failedAt = Get-Date -Format o
        Add-Content -LiteralPath $loopLog -Value "[$failedAt] Failed: $($_.Exception.Message)"
        Add-Content -LiteralPath $failureLog -Value "[$failedAt] Combo exception: $($_.Exception.Message)"
    }

    Start-Sleep -Seconds 3600
}
