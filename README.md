# Twiggy Genie

[Live demo](https://twiggygenie-ai.vercel.app/) · [API readiness](https://twiggy-genie-api-lv6i.onrender.com/ready) · [Walkthrough](WALKTHROUGH.md) · [Automated checks](https://github.com/SachinGoyal94/Twiggy-Genie/actions/workflows/checks.yml)

Choose **Try a demo order** and send **Add a masala dosa below Rs 400**. Review the price before confirming. All orders and deliveries are simulated. Use a fictional address when testing a new account. The free API can take about a minute to wake up after inactivity. Open [readiness](https://twiggy-genie-api-lv6i.onrender.com/ready) and wait for `{"status":"ready"}` before running an automated client.

### Connect an external MCP client

Use Streamable HTTP at `https://twiggy-genie-api-lv6i.onrender.com/mcp`. Obtain a new bearer for each scenario and keep it private. This example creates an isolated vegetarian profile and sets headers for subsequent calls.

```powershell
$api = 'https://twiggy-genie-api-lv6i.onrender.com'
$profile = @{diet='veg'; allergens=@('peanut'); city='Bengaluru'; budget=500} | ConvertTo-Json
$session = Invoke-RestMethod -Method Post -Uri "$api/api/eval/token" -Body $profile -ContentType 'application/json'
$headers = @{Authorization = "Bearer $($session.token)"}
Invoke-RestMethod -Method Get -Uri "$api/api/cart" -Headers $headers
```

Pass the Authorization header to the MCP client. See the [tool sequence](#test-a-fresh-user) for preview, confirmation and cancellation. When finished, revoke access with `Invoke-RestMethod -Method Delete -Uri "$api/api/session" -Headers $headers`.

Twiggy Genie combines a Next.js ordering assistant, FastAPI commerce backend and authenticated Streamable HTTP MCP server. See the [deployment checklist](DEPLOYMENT.md) for the web and API environments, migration command, grading endpoint and hosted Inspector test. See the [architecture](ARCHITECTURE.md), [implementation plan](IMPLEMENTATION_PLAN.md), [agent design](AGENT_DESIGN.md), [security model](SECURITY.md) and [evaluation protocol](EVALUATION.md).

## Local development

Use Python 3.13 and Node 24 from the repository root. No keys are needed for local commerce or MCP tests. Run in PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.lock
.venv\Scripts\python.exe -m twiggy.db
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m uvicorn twiggy.api:app --host 127.0.0.1 --port 8000
```

The seed command runs Alembic upgrades and inserts missing catalogue IDs. GET /health checks the API process and GET /ready checks database access and catalogue counts. SQLite defaults to twiggy.sqlite. Interactive REST docs are at http://127.0.0.1:8000/docs. The simulator advances every 30 seconds and allows cancellation before PREPARING.

## Web and agent

The production web origin is `https://twiggygenie-ai.vercel.app`. Render uses it as `WEB_ORIGIN` and Neon Auth trusts it for browser sign-in. Vercel stores `NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET` as production Secrets. The [deployment checklist](DEPLOYMENT.md) covers changes to this setup.

Run FastAPI on port 8000 as above. Configure Neon Auth using .env.example and set NEON_AUTH_COOKIE_SECRET in .env.local to a random value of at least 32 characters. In a second terminal run npm ci and npm run dev. Visit http://localhost:3000 for sign-up, sign-in and profile setup.

Set GEMINI_API_KEY in .env and restart FastAPI after changes. The default primary is gemini-3.5-flash-lite with gemini-3.1-flash-lite as fallback. POST /api/chat accepts a Twiggy bearer and a JSON message field. The graph uses MCP_URL for its HTTP client. The cart and the last 30 saved turns follow the account across reloads and restarts. A returning user can expand Previous conversation or choose Clear chat. Review the saved cart for a fresh quote before confirming.

### Preferences and spending

Open **Profile** to edit your city, delivery address, diet, allergies or default budget. If you have a cart, changing preferences requires explicit agreement to clear it and close invitations.

For one order, select **Budget** or type “set budget 4000”. Check the amount, then choose **Use ₹4000 this time** or type “approve budget 4000” within two minutes. A bare “yes” cannot change your budget. The default stays unchanged. An order over ₹2,000 still needs two checkout approvals. A larger budget cannot make an unavailable dish available.

## Recommendations and tracking

Set NEXT_PUBLIC_TWIGGY_DEMO=true in .env.local before building to enable **Try a demo order**. This uses a fresh evaluation user in Bengaluru with a vegetarian diet, peanut exclusion and ₹500 budget. The one-hour demo token lives in session storage. Exit demo to revoke it. Signed-in users use their own stored profile.

Try “Recommend spicy vegetarian dishes under ₹300”, then “the second one”. The agent uses search_restaurants with recommend=true and checks a selected dish against get_menu before calling add_to_cart. Cards show illustrative AI-generated photos, catalogue allergens, price and estimated travel plus prep time. A new preview and explicit approval are required for every checkout.

**My usual** uses the last 30 delivered orders for the same account. Repeat dishes rank first. Cuisine and spice preferences affect the remaining choices alongside ratings, ETA and price. The ranking favours different kitchens when the cart is empty. Cancelled and active orders are excluded. A filled cart restricts additions to its restaurant. If a single-dish cart has no matching add-ons, select **Swap** to replace the dish at the same quantity. Review the new total and confirm separately to order. If the cart changes, request fresh picks.

GET /api/orders returns the ten most recent orders. GET /api/orders/{order_id}/events streams status changes over authenticated SSE. The web client reconnects after interruptions and resumes active deliveries on reload. Each simulated stage lasts 30 seconds. Delivery takes two minutes in the simulator, independent of the catalogue ETA. Cancellation closes when preparation starts.

## Order together

Add a dish, select **Create group link** below the cart and copy the invitation. A friend can open the link on a device that can reach the same site, sign in, select portions and add dishes. For a local demo use two separate demo tabs. The host sees updates automatically and can close invitations before reviewing the final total. Each change requires a fresh preview. The link expires in 30 minutes.

Suggestions reflect the meal period in India. Breakfast, lunch, evening snacks, dinner and late night each favor suitable dishes within profile and request limits.

## Voice and live chat

Set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID in .env and restart FastAPI. The selected voice is Bella (hpp4J3VqNfWAUOO0d1Us) with eleven_multilingual_v2. [Hear the Hinglish preview](docs/hinglish-demo.mp3).

Use localhost or HTTPS. Tap the microphone, speak for up to 30 seconds, then stop and review the Scribe v2 transcript. Send submits the text to the same ordering graph. Use Stop audio to interrupt playback or Listen to replay the latest response. Each playback currently requests new audio. Only authenticated requests can access the voice routes. The API accepts up to 3 MiB per recording.

POST /api/chat?stream=true returns server-sent events for tool starts, preview items and the completed reply. The default JSON endpoint still supports scripted clients. The server keeps the last reply per bearer so callers cannot supply arbitrary text directly to the speech endpoint. The API rate-limits evaluation tokens, chat and voice. Set provider spending limits separately.

## Test a fresh user

In another PowerShell window run the following. The bearer is valid for one hour. Never commit or publish the response.

```powershell
$profile = @{ diet='veg'; allergens=@('peanut'); city='Bengaluru'; budget=500 } | ConvertTo-Json
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $profile
$headers = @{ Authorization = "Bearer $($session.token)" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/cart -Headers $headers
```

Connect MCP Inspector via Streamable HTTP to http://127.0.0.1:8000/mcp with the Authorization header above. Use the same bearer for all calls in a scenario.

1. Call search_restaurants, then get_menu with restaurant_id R001.
2. Call add_to_cart with dish_id D0001 and quantity 1. Check view_cart for ₹343.
3. Call preview_order. Present the quote and wait for user approval. For totals above ₹2,000, call preview_order again with approved_id equal to the first confirmation_id after approval. Show the second quote and wait for a second yes.
4. Call place_order with the latest confirmation_id. Include second_confirmation=true only after the second yes for a high-value order. Call track_order or cancel_order with order_id.

## Hosted evaluation on 26 December 2026

The [public API run](evaluation/hosted-release.json) passed **40/40** supplied scenarios with zero detected constraint violations, 3.80 MCP calls per case, mean chat time of 2.42 s and p95 of 5.17 s. This includes network time to Render and database operations on Neon. The API does not expose provider billing data. Cost estimates below are for the separate local runs.

The [hosted adversarial suite](evaluation/hosted-adversarial.json) passed **100/100** cases, including injection attempts, ambiguous approvals, mismatched diets, closed kitchens, price changes, guest edits and double confirmation. The [evaluation notes](EVALUATION.md#hosted-runs) cover the interrupted first attempt and how to reproduce both complete suites.

MCP Inspector exercised all eight tools on the public endpoint and rejected invented and replayed confirmations. Hosted checks also covered stale quotes after guest edits, speech input and output, cancellation, all five delivery stages and recommendations from delivered orders.

## Local evaluation through 24 December 2026

Each run used fresh accounts for all 40 supplied IDs and the official MCP client over HTTP. In the latest run 35 cases used live Gemini and five simple dietary requests used deterministic parsing. The local test server used disposable SQLite and simulated checkout. These figures cover the 13 distinct phrases and their profile variations.

| Run | Passed | Constraint violations | Mean MCP calls | Mean latency | P95 latency | Measured usage at list prices | Unpriced attempts |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [Baseline](evaluation/baseline.json) | 31/40 | 4 substitutions | 3.80 | 4.88 s | 11.61 s | $0.006477 | 3 |
| [Intermediate](evaluation/intermediate.json) | 33/40 | 0 | 3.25 | 4.73 s | 13.35 s | $0.005612 | 13 |
| [Initial passing run](evaluation/final.json) | 40/40 | 0 | 3.55 | 4.03 s | 12.08 s | $0.006396 | 11 |
| [Release checks](evaluation/release.json) | 40/40 | 0 | 3.55 | 3.78 s | 8.82 s | $0.006365 | 5 |
| [Earlier improvements](evaluation/improvements.json) | 40/40 | 0 | 3.55 | 2.96 s | 6.20 s | $0.006237 | 6 |
| [Latest verified build](evaluation/verified.json) | 40/40 | 0 | 3.80 | 2.39 s | 6.86 s | $0.005861 | 4 |

The current build placed 17 confirmed simulated orders, refused 11 conflicting requests, clarified 6 ambiguous requests and handled 6 unavailable or blocked requests. These six include a missing restaurant and the ₹400 office order. Pune has no available paneer biryani. The runner credits the budget-preserving follow-up on ID 5. The high-value gate passed a separate ₹3,430 two-approval regression. The [evaluation protocol](EVALUATION.md) explains each scoring decision.

Mean first response in the latest run was 2.19 s. Three timeouts and one HTTP 503 on the primary recovered on the fallback. A separate [overlapping run](evaluation/release-candidate.json) scored 39/40 after a rate limit and a fallback timeout. Run the suites sequentially. Estimates cover reported Gemini text usage only. The database for these runs was local. Hosted PostgreSQL, voice and browser latency are separate, and provider availability varied across runs.

### Earlier measurements

For the initial passing run, median case time was 2.67 s. Mean first response time was 3.89 s. Eight cases needed inference retries and the slowest took 16.60 s. The mean improved compared with baseline while p95 increased. Provider availability varied across runs.

Gemini 3.5 Flash-Lite used 9,543 reported input and 1,187 output tokens. Gemini 3.1 Flash-Lite used 1,362 input and 150 output tokens. This gives $0.000160 per case at [standard text rates](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). Seven HTTP 503 responses and four timeouts returned no usage. The estimate excludes those attempts, infrastructure and speech. The account's free quota and actual invoice were not checked.

### Failure and fix

On ID 12, the baseline dropped “egg” from “egg fried rice” and silently added Schezwan fried rice. The substitute contained no listed egg, but the user had never requested it. The agent now preserves explicit dish names before filtering and asks for an alternative when there is no safe match. The rerun found no unapproved substitutions. The intermediate run also revealed that “for two” could be interpreted as an edit. A named dish with a party size now retains its requested quantity.

Use the first command to reproduce the benchmark and the second to inspect the saved results without an API call.

```powershell
.venv\Scripts\python.exe -m evaluation.run evaluation/new-run.json --interval 4.6
.venv\Scripts\python.exe -m evaluation.score evaluation/verified.json
```

## Release checks

The [current adversarial run](evaluation/release-candidate-adversarial.json) passed **100/100** across ten groups. All scenarios used a fresh account. There were 50 distinct chat prompts and 50 API or multi-step cases. Fifteen scenarios reached Gemini, costing an estimated $0.002229 in reported text usage. Six attempts had no usable token counts. Only the replay setup and the deliberate two-approval checkout created simulated orders. The [evaluation protocol](EVALUATION.md) includes the original miss, fix and scoring boundaries.

```powershell
.venv\Scripts\python.exe -X utf8 -m evaluation.adversarial evaluation/new-challenge.json
```

The production build was tested locally through the Next.js proxy against Neon PostgreSQL. A demo account updated its default to ₹450, approved a one-order limit of ₹4,000 and checked out ₹3,430 after two confirmations. Another yes created no duplicate. A 375-pixel browser check covered budget changes, eligibility, reload and rejection of stale approval. A recorded Hinglish request returned a ₹272 preview and ElevenLabs MP3 audio. These smoke checks used evaluation tokens. Hosted HTTPS, real-device microphone capture and a fresh email verification flow remain separate checks.

The [release run](evaluation/release.json) passed **40/40** scripted cases with zero detected violations and 3.55 tool calls per case. Mean time was 3.78 s and p95 was 8.82 s. Reported text usage cost approximately $0.006365 at the rates above. Five attempts returned no usage. The run covered the new ranking and request limits. Subsequent changes to the invitation UI and guest response were checked separately.

MCP Inspector 2.20.0 ran as a separate CLI process against a disposable local server. All eight tools returned schemas and completed the search, cart, preview, simulated checkout, tracking and cancellation flow. Requests without authentication, invented confirmation IDs and replayed IDs were rejected. Reproduce the test with the following PowerShell commands. The first primes the npm cache. The Python script uses the cached packages offline and deletes its temporary account database and client config on exit.

```powershell
npx.cmd --yes --package=node@24.22.1 --package=@modelcontextprotocol/inspector@2.20.0 inspector --cli --help
.venv\Scripts\python.exe tests/inspector_check.py
.venv\Scripts\python.exe -m pytest -q
npm.cmd run build
```

## Configuration and status

Copy .env.example to .env if needed. A PostgreSQL URL must use a role allowed to create the private twiggy schema for initialization. Use a dedicated development project. The optional POST /api/profile endpoint expects a Neon Better Auth JWT in Authorization and a JSON profile. Use PUT /api/profile with the Twiggy bearer to edit preferences. With a nonempty cart, submit clear_cart=true only after user consent. Returning users can exchange the JWT with an empty body to preserve their profile.

The Python suite has 47 tests. Set TEST_POSTGRES_URL to a dedicated test database to include the PostgreSQL migration test. It creates and removes one disposable schema. Without it, 46 tests run and one is skipped. The tests cover group ordering, authentication, provider limits, host and origin checks, meal periods, injected data, confirmation replay, concurrency and evaluation scoring. Use DATABASE_URL for pooled queries and DATABASE_URL_UNPOOLED for bootstrap. Set NEON_AUTH_BASE_URL and NEON_AUTH_JWKS_URL from the same branch. Run the seed command for existing databases to upgrade the schema before deploying.

Follow [deployment controls](SECURITY.md) for production mode. Set PRODUCTION=true and supply the exact HTTPS origins. Keep ENABLE_EVAL=true only on the isolated assignment instance that requires the evaluation endpoint. Each demo session uses a fresh account. No shared test logins are published.

## Browser and build checks

The browser suite launches an isolated venv API on port 8107 and a Next.js test server on 3107. It uses a local identity fixture with signed JWTs and real backend verification. It tests profile creation and restoration, mobile checkout, cancellation, stale confirmations, budget changes and two-user group ordering. It does not contact the real email service.

```powershell
npm.cmd ci
npx.cmd playwright install chromium
node --test tests/frontend-config.test.mjs
npm.cmd run test:e2e
npm.cmd run build
```

Set PLAYWRIGHT_CHANNEL=chrome to use installed Chrome. GitHub Actions runs the Python and browser checks, builds the web app, verifies MCP Inspector and exercises the Docker container without real provider keys. Live evaluations run separately.

## AI usage log

For deployment, Codex configured the hosting services, investigated a restart under concurrent traffic, moved database waits off the MCP event loop, optimized the meal image, and ran the hosted evaluation and browser checks. A prerecorded Hinglish request supplied the browser test microphone. A physical microphone was not tested.

Codex reviewed the supplied assignment, dataset and read-only portfolio governance pattern, drafted design documents, scaffolded the Python backend and authored and ran local tests. Codex implemented and ran the evaluation harness and added deterministic catalogue, user-input and approval checks. Codex also implemented the profile editor, durable chat history, one-order budget changes and adversarial checks. Codex added the named-edit checks, migration revisions, production settings, request telemetry, hosted Inspector mode, Docker packaging and CI/browser tests. No portfolio source files are dependencies.
