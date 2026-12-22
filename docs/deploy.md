# Deploy the hello-world for free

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
4. Environment variable: `DATABASE_URL` = the Neon string. Health check path: `/health`.
5. After the build, open `https://<name>.onrender.com/health` ({"status":"ok"}) and
   `/ready` ({"database":"ok"}).
6. A free service sleeps after 15 minutes without visitors, which would stop polling and
   reminders. Add a free monitor (for example UptimeRobot or cron-job.org) that requests
   `/health` every 10 minutes. This is a workaround, and Render may restart the service anyway.
   Never point the monitor at `/ready`: it would keep the database awake.

Limits that matter: Render gives 750 free hours a month (one service all month fits). Neon
gives 100 compute-hours a month, about 400 hours of activity at its smallest size.

## Fallback: your own free server
An Oracle Cloud Always Free VM can run `docker compose up -d --build` with our own
Postgres. It needs more setup and card verification, may have no free capacity in your
region, and Oracle may reclaim idle instances. Change the database password in
docker-compose.yml and do not publish port 5432.

These steps have not been run by me; send me any error text.
