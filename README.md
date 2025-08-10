# Gardena Deals Bot (South Africa)

Daily email summary of Gardena promos from Takealot, Amazon.co.za, Gardening.co.za, and ClickLeaf.

## Quick start (GitHub Actions)

1. Create a new repo and upload these files.
2. Add **GitHub Secrets** in Settings → Secrets and variables → Actions:
   - `SENDER_EMAIL`, `SENDER_NAME`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `RECIPIENTS`, `MIN_ROWS_TO_EMAIL`
3. Open **Actions** → run the workflow once (`workflow_dispatch`).
4. It will then run daily at 05:30 UTC (07:30 SAST).

## Local run
```
pip install -r requirements.txt
cp .env.example .env  # fill values
python gardena_deals_sa.py
```

## Notes
- Use a Gmail **App Password** (2FA required) if you choose Gmail SMTP.
- Keep scraping polite. The script throttles and limits product-page fetches.
