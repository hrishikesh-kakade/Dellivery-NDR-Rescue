# Upload, check, submit (PowerShell)

## 1. Put the files in your repo
Unzip into the folder that has your `.git` (replace files). Then:
```
git status                      # .env must NOT be listed
git add backend/app backend/migrations
git commit -m "Conversation agent, eval hooks, reminders, console API"
git add frontend
git commit -m "Web chat and ops console"
git add backend/tests backend/evals backend/ruff.toml Makefile .github
git commit -m "Agent tests and evaluation runner"
git add scripts docs README.md PROGRESS.md .env.example docker-compose.yml
git commit -m "Docs and live smoke test"
git add .
git commit -m "Remaining files"    # "nothing to commit" is fine
```
Optional but recommended: copy `sample_conversations.jsonl` from the challenge pack into
`data\pilot\`, then commit it. CI then scores all 300.
```
git push
```

## 2. Render, Environment tab (add these)
| Variable | Value |
|---|---|
| ENABLE_EVAL_HOOKS | true |
| CONSOLE_PASSWORD | a long password you choose |
| OUTREACH_LIMIT | 20 |

Keep DATABASE_URL, APP_SECRET, ENCRYPTION_KEY, DEMO_TMS_API_KEY unchanged. Save and redeploy.

## 3. Check
1. GitHub Actions is green.
2. `https://<app>.onrender.com/ready` shows database ok.
3. Wait 3 minutes after the deploy (the first poll uses the TMS limit). Smoke test: `$env:DEMO_TMS_API_KEY="<key>"; python scripts\live_smoke.py https://<app>.onrender.com`
   Expect `ALL PASS`. `--with-stop` also tests STOP, which then silences that test phone number.
4. Open the site, log in as `ops`. Pick an AWAITING_CUSTOMER case, "Create customer chat link",
   open it, reply "parso shaam ko bhej do" then "haan". The case should become RESOLVED.
5. Try "Take over", send a message, and the kill switch (turn it off again).
6. UptimeRobot (free): monitor `/health` every 10 minutes. Needed until 31 Jan.

## 4. Submit: repo link, live link, and 3 lines
> An NDR rescue agent that talks to customers in English, Hinglish, Hindi and Tamil and writes
> the fix to the TMS only after a "yes", verified by reading it back.
> Exactly-once writes survive retries, crashes and lost responses; ops can watch, take over or pause.
> Rules and templates, not an LLM, decide and speak: zero cost, no customer data sent out.

Give the console password to judges only through the submission form, if it asks.
