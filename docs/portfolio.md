# Orvia portfolio deployment

This optional profile runs a single Docker web service in Singapore with one public FastAPI worker. The Next.js static export, logo, fonts and API share the same origin. One private process serves the existing MCP tools over authenticated streamable HTTP on loopback. The launcher generates a fresh internal token, separates the two runtime database credentials and stops both children if either exits. Only the API loads ONNX. The local Compose demo and authenticated installations still use their original database, migrations and Next.js server.

## Capacity and cost

Select [Render Free](https://render.com/docs/free) and [Neon Free](https://neon.com/pricing). Check current quotas before launch. Render lists [0.1 CPU and 512 MB](https://render.com/docs/compute-plans) and shares 750 free hours per workspace per month. Expect sleep after 15 minutes without requests and about a minute to wake. Without a payment method, exceeding allowances can suspend service or block builds. Neon lists 100 CU-hours per project and 5 GB monthly transfer on Free. Leave autosuspend enabled. Stop if asked for payment details, a paid plan or an upgrade. No keep-alive jobs, disks, background workers or extra managed services are needed.

Use fictional inputs only. A browser cookie identifies one temporary visitor. Tabs sharing the same cookie share the same session. On profile changes the session tag rotates and history and preferences stay scoped to the visitor and employee. Sessions and in-memory preferences end after one hour or on worker restart. PostgreSQL row policies isolate visitor tickets, receipts and screened conversations using a transaction-local value. A new session removes expired records older than one hour, including cancellation receipts by cascade. During inactivity old rows can remain until the next visit. The app never imports local history or credentials.

The service accepts at most 96 active sessions, two simultaneous costly operations, 12 question or voice requests per visitor per minute, 24 per IP and 40 globally. Process-local limits reset on restart. Keep the default Render hostname and proxy configuration. Check forwarded IP handling in staging before sharing publicly. A strict origin check, Secure HttpOnly SameSite cookies and session tags protect requests. Health checks test the HTTP worker without waking Neon or calling any provider.

## Test without cloud credentials

Run these in the repository root with Docker Desktop using Linux containers. The QA file uses a private internal network, no published ports, temporary PostgreSQL data in memory, disabled external access and a capped application container. Never use the QA Compose file on a public host.

```powershell
docker compose -f compose.portfolio-qa.yaml up -d --build app
docker compose -f compose.portfolio-qa.yaml run --rm --no-deps check python portfolio_migrate.py
docker compose -f compose.portfolio-qa.yaml run --rm --no-deps check python portfolio_migrate.py --check
docker compose -f compose.portfolio-qa.yaml run --rm --no-deps check
docker compose -f compose.portfolio-qa.yaml exec -T app cat /sys/fs/cgroup/memory.peak
docker compose -f compose.portfolio-qa.yaml stop
```

The checks use two HTTP clients, real MCP calls, policy embeddings and simulated transcription. Wait a minute before repeating rate-limit tests or restart the QA app. Stopping the QA database releases its temporary data. No local installation volumes are mounted.

## Prepare the existing Neon database

1. In the Neon console, confirm the intended project, production branch, Singapore region and database. Use a trusted database with no unrelated grants to PUBLIC. Keep credentials in a password manager. Never paste them into chat, source files, commands, build arguments or screenshots.
2. Build the operator image from this checkout.

```powershell
docker build -f Dockerfile.portfolio -t orvia-portfolio:local .
```

3. Review [the migration](../server/portfolio_migrate.py) and [schema](../server/portfolio.sql). Under **Connect**, turn pooling off and select the existing database owner. Use the full direct PostgreSQL URL at the masked prompt. Windows CMD and PowerShell both support these commands. Keep the URL out of the command itself.

```powershell
powershell.exe -NoProfile -File .\portfolio.ps1 -Action Test
```

This read-only preflight checks ownership, creation permissions, pgvector location and any previous installation. On an existing installation it checks both roles, grants and row policies. If it reports an unexpected schema, role collision or missing objects, stop and review the reported stage. Never drop or reset the database to recover.

4. After a successful preflight, run the installer with the same direct owner URL.

```powershell
powershell.exe -NoProfile -File .\portfolio.ps1 -Action Setup
```

Setup uses a transaction and an advisory lock. It enables [pgvector](https://neon.com/docs/extensions/pgvector), creates the versioned `orvia_portfolio` schema, seeds fictional profiles, balances and equipment, and embeds changed policies. The installer checks the identities of previously registered roles and preserves their passwords. Use `-Action Refresh` for later policy updates. Never run the local Compose migrator against Neon.

5. Follow [Neon's restricted role procedure](https://neon.com/docs/manage/roles). Newly created roles use `NOLOGIN` and independent random bootstrap passwords generated inside PostgreSQL. Neon rejects precomputed password hashes. In the Neon Console on the same branch, go to **Postgres database → Roles**. Choose **Reset password** only for the roles Setup lists as pending, typically `orvia_workspace` and `orvia_records`. Save each generated password separately. Keep the owner credentials unchanged. If a role has already been rotated successfully, keep its saved password. Setup retries leave it alone.

6. Only after rotating every pending password, run the following command. It asks for confirmation because the helper cannot independently verify console rotation. Enter `ENABLE` at the confirmation prompt, then the direct owner URL at the masked prompt. Skip activation when both roles already have LOGIN.

```powershell
powershell.exe -NoProfile -File .\portfolio.ps1 -Action Activate
```

7. Under **Connect**, enable [Neon pooling](https://neon.com/docs/connect/connection-pooling), select each runtime role and use its pooled URL in the following check.

```powershell
powershell.exe -NoProfile -File .\portfolio.ps1 -Action Check
```

The helper uses a private input pipe. On other systems use `docker run --rm -it orvia-portfolio:local python portfolio_migrate.py` with `--test` for preflight, no flags for setup, `--activate` only after rotation and `--check` for runtime verification. Pooled runtime connections use certificate verification, channel binding and transaction-local settings. Check verifies both roles, denied cross-role access, equipment and vector retrieval. Never put the owner URL on Render.

If a commit fails or its outcome is unclear, run Test before retrying. Share only the sanitized stage, SQLSTATE and fixed diagnostic. A SQLSTATE can be unavailable for local guards or network errors. If both roles are active and Check passes, no credential changes are needed.

## Render dashboard

Proceed only when publication is approved, the reviewed code is available on GitHub and both Neon checks passed. Adding a new service initiates a deployment. Use **New → Web Service** with these settings or review the equivalent [Blueprint](../render.yaml). Do not create both.

| Setting | Selection |
| --- | --- |
| Repository and branch | `immraviprakash/orvia-ai` · `main` |
| Name | `orvia-ai` or an available name |
| Region and instance | Singapore · Free · one instance |
| Language | Docker |
| Root directory | Leave blank |
| Dockerfile path | `./Dockerfile.portfolio` |
| Docker build context | `.` |
| Docker command | Leave blank to use the image command `python portfolio_start.py` |
| Health check | `/api/health` |
| Auto-deploy | Off |
| Disk, pre-deploy command and additional services | None |

Set two private environment variables in the Render dashboard. `ORVIA_WORKSPACE_URL` uses the pooled workspace role and `ORVIA_RECORDS_URL` uses the pooled records role. Render supplies `PORT` and `RENDER_EXTERNAL_HOSTNAME`. The image selects portfolio mode. Leave provider keys unset and both daily limits at zero for offline planning and browser speech playback.

To opt in to external services only after checking each provider's free allowance and billing status, configure `GEMINI_API_KEY` with `GEMINI_DAILY_LIMIT` and/or `GROQ_API_KEY` with `GROQ_DAILY_LIMIT`. Set positive integer limits only for providers you want. `GEMINI_MODEL` and `STT_MODEL` have image defaults. Counters are shared across visitors, reset by UTC date and reserve one attempt per outbound call, including failed attempts. A question may use multiple calls. These are request limits, not billing guarantees. Gemini can receive screened prompts and facts. Groq receives raw audio before text screening. With transcription disabled or exhausted, type a question instead.

## Before sharing

Check the Render health endpoint and open the home page after a cold start. In two independent browser profiles choose the same employee. Compare a leave answer and its sources, change one preference, confirm a ticket in one browser, verify it is absent in the other and cancel it in the first. Check microphone permission and transcript review only if Groq is enabled. Verify typed replies remain silent by default and manual playback works. Watch Render memory and Neon usage. If requests fail, use Reconnect or Retry. Check My tickets before resubmitting an uncertain confirmation. Suspend the service if usage becomes unexpected.
