# Google Review Force Execution Rule

## Mandatory Rule

Do not reinterpret the review workflow during automation runs.

All review checking, reply generation, reply posting, edited-review detection, screenshot capture, report writing, and database updates are already designed inside the Python combo.

The hourly automation must only execute the documented combo entrypoint.

## Only Allowed Hourly Action

Run this wrapper every hour:

```bat
F:\2.The_Weekend_Work\3.Automation\Google_review\run_documented_08_combo_no_pause.bat
```

That wrapper enters:

```bat
F:\2.The_Weekend_Work\3.Automation\Google_review\SUCCESSFUL_REVIEW_REPLY_PYTHON_COMBO\08_*.bat
```

The `08` entrypoint calls the Python combo:

```bat
python 09_hourly_review_reply_combo.py --publish
```

## Reporting Rule

Do not report normal successful runs.

Report only when:

- the combo exits with a non-zero code
- the combo is interrupted or stops unexpectedly
- the hourly hook is not running
- Windows Task Scheduler no longer has the hourly task
- `google_review_hourly_combo_report.json` shows failure to complete
- `afterState.publishCount` is not `0`

## No Agent Reinterpretation

The automation agent must not:

- manually inspect reviews to invent a different workflow
- change reply logic during an hourly run
- replace the Python combo with ad hoc browser actions
- post success summaries every hour
- ask for instructions unless the combo is blocked or stopped

When running normally, the correct behavior is silence.
