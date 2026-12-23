# Deploy for free

Render (free web service, builds our Dockerfile) + Neon (free Postgres). Free limits
change; check them on sign-up. Either site may ask for a card to verify you: stop if you
would rather not, and use the fallback.

1. Put the repo on GitHub (public, no `.env`):
   ```
   git init
   git add .
   git status        # confirm no .env or sandbox_out
   git commit -m "Phase 1: skeleton"
   git branch -M main
   git remote add origin https://github.com/<you>/dellivery-ndr.git
   git push -u origin main
   ```
2. neon.com: create a free project; copy its connection string (keep it secret).
3. render.com: New, Web Service, pick the repo. Language: Docker. Instance type: **Free**.
4. Environment variables (table below). Health check path: `/health`. The container applies
   database migrations each time it starts.

| Variable | Value |
|---|---|
| DATABASE_URL | the Neon string |
| APP_SECRET | `python -c "import secrets;print(secrets.token_urlsafe(32))"` |
| ENCRYPTION_KEY | `python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"` |
| DEMO_TMS_API_KEY | key of a sandbox tenant (below) |

Do not change APP_SECRET or ENCRYPTION_KEY once data exists: stored rows become unreadable.
To create a sandbox tenant (PowerShell; copy the key from the reply, keep it private):
```
Invoke-RestMethod -Method Post -Uri https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants -ContentType application/json -Body '{"name":"demo"}'
```
5. After the build, open `https://<name>.onrender.com/health` ({"status":"ok"}) and
   `/ready` ({"database":"ok"}).
6. A free service sleeps after 15 minutes without visitors, which would stop polling and
   reminders. Add a free monitor (for example UptimeRobot or cron-job.org) that requests
   `/health` every 10 minutes. This is a workaround, and Render may restart the service anyway.
   Never point the monitor at `/ready`: it would keep the database awake.

Limits that matter: Render gives 750 free hours a month (one service all month fits). Neon
gives 100 compute-hours a month, about 400 hours of activity at its smallest size (checked
on neon.com, 23 Dec). With the default 15-minute poll the database is estimated to be awake
about half the time (about 360 hours a month), which is close to the limit. Set
`POLL_INTERVAL_SECONDS=1800` to roughly halve it, and check Neon's usage page after a day.

## Fallback: your own free server
An Oracle Cloud Always Free VM can run `docker compose up -d --build` with our own
Postgres. It needs more setup and card verification, may have no free capacity in your
region, and Oracle may reclaim idle instances. Change the database password in
docker-compose.yml and do not publish port 5432.

These steps have not been run by me; send me any error text.
