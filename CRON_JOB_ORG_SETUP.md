# cron-job.org → GitHub Actions

cron-job.org should only trigger GitHub Actions.

Flow:

cron-job.org → GitHub REST API → workflow_dispatch → production-scan.yml → main.py

GitHub endpoint:

`https://api.github.com/repos/OWNER/REPOSITORY/actions/workflows/production-scan.yml/dispatches`

Method: `POST`

Headers:
- `Accept: application/vnd.github+json`
- `Authorization: Bearer YOUR_GITHUB_TOKEN`
- `X-GitHub-Api-Version: 2022-11-28`
- `Content-Type: application/json`

Body:

```json
{"ref":"main","inputs":{"mode":"production"}}
```

Use a least-privilege GitHub token and never commit it.

30-minute schedule: `*/30 * * * *`
Hourly schedule: `0 * * * *`

Before production, manually dispatch the workflow with `mode=telegram-test`.
This validates GitHub Secrets and Telegram transport without generating a trading signal.

Important: Phase 9B intentionally fails closed in production until the real MEXC
data adapter and analyzer are wired into `main.py`.
