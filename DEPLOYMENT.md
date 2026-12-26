# Twiggy Genie release checklist

The grading environment uses [Next.js on Vercel](https://twiggygenie-ai.vercel.app/), [one FastAPI worker on Render](https://twiggy-genie-api-lv6i.onrender.com/ready) in Singapore and Neon PostgreSQL. All orders are simulated. Vercel follows GitHub main. Render auto-deploy is off. Explicitly deploy changes to the Python app or its container, then verify the serving revision. The [free service](https://render.com/docs/free) sleeps after inactivity.

For the hosted browser tests, set `$env:TWIGGY_HOSTED_CHECK='1'` in a disposable PowerShell session and run `npm.cmd run test:e2e`. This targets the grading site, registers a synthetic account with a random password and exercises real auth. It assumes email codes are optional. Close the shell after testing so later test runs default to local fixtures.

## Configure the services

Use separate secret stores. Keep database credentials, GEMINI_API_KEY and ELEVENLABS_API_KEY on the API. Build Next.js with the final API origin because the proxy destination is captured at build time. Values in .env.example are placeholders.

On Vercel set both `NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET` to the write-only Secret type for Production. Redeploy after a change. For the live grading service, set Render's `WEB_ORIGIN` to `https://twiggygenie-ai.vercel.app` and `PUBLIC_API_ORIGIN` to `https://twiggy-genie-api-lv6i.onrender.com`. Register the same web origin in Neon Auth. Sign in again after switching domains because cookies and demo sessions are origin-specific.

| Scope | Variables |
| --- | --- |
| Both | PRODUCTION=true and NEON_AUTH_BASE_URL for the same Neon Auth branch |
| Frontend | TWIGGY_API_URL=https://api.example.com, NEON_AUTH_COOKIE_SECRET with at least 32 random characters, NEXT_PUBLIC_TWIGGY_DEMO=true only for the isolated demo |
| API | DATABASE_URL for pooled PostgreSQL, NEON_AUTH_JWKS_URL if overriding discovery, GEMINI_API_KEY, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID |
| API origins | PUBLIC_API_ORIGIN=https://api.example.com and WEB_ORIGIN=https://app.example.com with no trailing slashes |
| API evaluation | ENABLE_EVAL=true on the grading deployment, false elsewhere. EVAL_PER_MINUTE defaults to 15 per peer. Reserve capacity for the evaluator when multiple requests share one proxy. |
| Migration job | DATABASE_URL_UNPOOLED pointing to the same database using a role allowed to manage the private twiggy schema |

Set the frontend origin as a trusted origin for the matching Neon Auth branch. Keep the API behind a trusted proxy that preserves Host, Authorization and SSE streaming. The single worker holds pending decisions and rate counters. Use the Docker default loopback MCP_URL or the exact PUBLIC_API_ORIGIN followed by /mcp. A custom process must match its listening port to MCP_URL. Do not use a frontend /commerce URL as an MCP endpoint.

## Migrate and start

Back up existing data and run the migration job once before switching traffic. From a working copy with the API environment loaded, use the project venv.

```powershell
.venv\Scripts\python.exe -m twiggy.db
.venv\Scripts\python.exe -m alembic current
```

The first command upgrades to the Alembic head and inserts missing catalogue IDs. Revision 0001 adopts compatible pre-migration tables after checking columns and primary keys. Revision 0002 indexes token and group-link expiry. For later changes create a revision with Alembic, review it, test on a disposable database and use the provided schema argument for every operation. Never stamp a mismatched database. Revision 0001 intentionally has no destructive downgrade.

The container contains a Python 3.13 virtual environment and runs as UID 10001. Supply a backend-only environment file outside the repository. The example assumes the API listens on port 8000.

```powershell
docker build -t twiggy-api .
docker run --rm --env-file $env:TWIGGY_MIGRATION_ENV twiggy-api python -m twiggy.db
docker run --rm --env-file $env:TWIGGY_API_ENV -p 127.0.0.1:8000:8000 twiggy-api
```

Use Node 24, npm ci, npm run build and npm start for the frontend. Keep the deploy job separate from CI. The workflow runs tests on pushes and pull requests without deploying or using real AI keys.

## Verify before submitting

1. GET /health should return 200. GET /ready should return 200 only when the application tables can be queried and the v1 catalogue contains 120 restaurants and 3,000 dishes. The probes do not spend provider credits.
2. Try registration, profile setup, reload, sign-out and re-entry over HTTPS. Check the email code flow if required by the Neon branch. FastAPI verifies the signed identity token. Email verification is a separate provider setting. Test the microphone on a physical device. Verify the SSE order and chat responses arrive incrementally through the actual proxy.
3. Run the external client against the grading API. Prime the npm cache once as shown in README.md. The command creates a new test account, places and cancels a simulated order and revokes its token.

```powershell
.venv\Scripts\python.exe tests/inspector_check.py --base-url https://api.example.com
```

4. Exercise the actual web proxy and the API together. Use the final HTTPS origins, without paths. This creates two evaluation accounts, tests authentication, chat events, guest contributions, invalidated quotes and tracking, then cancels a simulated order. It clears chat and revokes tokens on exit. The order record remains in the grading database. Add `--audio path/to/request.mp3` for a third account and a short, non-sensitive voice request. That option sends audio to ElevenLabs and can consume Gemini and ElevenLabs credits. Reported seconds are individual observations, not benchmark percentiles.

```powershell
.venv\Scripts\python.exe tests/release_smoke.py --base-url https://api.example.com --web-url https://app.example.com
```

   Also check two confirmations for totals above ₹2,000. Confirm that logs include request IDs, durations and fallback outcomes without bearer tokens or customer text.
5. Compare the public commit with the tested commit, verify the README and repository in a signed-out browser, and include the actual web and MCP URLs. Repository publication and hosting are separate release actions.

If probes or checkout fail, stop routing new traffic to that release. Revert to a compatible application image. Restore the database from the reviewed backup if the preceding image requires an incompatible schema.
