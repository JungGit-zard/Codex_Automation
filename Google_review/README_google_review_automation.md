# Google Play Review CDP Automation

## Files

- `google_review_cdp_automation.py`: Chrome CDP automation script.
- `launch_chrome_cdp.bat`: Opens Chrome with CDP on port `9222`.
- `dry_run_google_reviews.bat`: Opens/reloads the reviews page, fills detected reply blocks, and saves DB without clicking publish.
- `publish_google_review_replies.bat`: Opens/reloads the reviews page, fills reply blocks, clicks publish, then clicks the confirmation button.
- `create_hourly_google_review_task.bat`: Creates a Windows Task Scheduler job that runs `publish_google_review_replies.bat` every hour.
- `google_review_reply_db.json`: Created after runs. Stores author, rating, review text, reply text, and timestamps.

## First One-Time Setup

1. Run `launch_chrome_cdp.bat`.
2. Log in to Google Play Console in the opened Chrome window.
3. Complete any 2FA or permission prompt.
4. Leave that Chrome window open.

## Normal Run

Run:

```bat
publish_google_review_replies.bat
```

The script only targets the first visible reviews page. It records prior review/reply matches and flags changed or edited reviews on future runs.

## Hourly Run

After the one-time Google login is complete in the CDP Chrome window, run:

```bat
create_hourly_google_review_task.bat
```

This registers a Windows scheduled task named `Google Review Reply Automation`.
