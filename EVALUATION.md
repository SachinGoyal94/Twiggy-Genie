# Ordering evaluation

## Hosted runs

The [hosted runner](evaluation/hosted.py) targets the isolated grading service. It creates disposable sessions in the hosted database and uses provider quota. The runner revokes bearers on completion. Simulated accounts and orders remain in the database. Run only with permission from the deployment owner.

```powershell
.venv\Scripts\python.exe -X utf8 -m evaluation.hosted intents evaluation/new-hosted.json
.venv\Scripts\python.exe -X utf8 -m evaluation.hosted adversarial evaluation/new-hosted-challenge.json
```

Both modes reuse the local scenarios and checks. Chat time sums the client-observed HTTP chat turns, including network latency. The tool count comes from the returned traces. The public API hides token usage and model attempts. Each hosted case records its outcome without raw conversations, credentials or invitation links.

An [initial run](evaluation/hosted-intents.json) stopped after 13 completed cases when the API restarted during overlapping browser traffic. Synchronous MCP tools could wait for a row lock on the event loop. The [fix](https://github.com/SachinGoyal94/Twiggy-Genie/commit/bbd762c) moves the work to worker threads and releases REST locks before responding. The full [repeat run](evaluation/hosted-release.json) used the API at commit `50c34e3` with concurrent browser and Inspector traffic. The partial run is excluded from the reported totals.

## Local runs

Run from the repository root in PowerShell with Python 3.13 and the project dependencies. The live suites use the Gemini API key in `.env`. Run them one at a time. It sends the supplied synthetic requests to Gemini. The script binds a random loopback port, seeds a temporary SQLite database and disposes of it afterwards. No existing customer account or hosted database is used by the benchmark.

```powershell
.venv\Scripts\python.exe -m evaluation.run evaluation/new-run.json --interval 4.6
.venv\Scripts\python.exe -m evaluation.score evaluation/verified.json
.venv\Scripts\python.exe -m pytest -q
```

For a smaller live run, append `--ids 5 12 13` to the first command. The default interval of 4.25 seconds spaces the starts of consecutive cases. Re-scoring saved traces is offline. Use a new filename for each run. The versioned reports include UTC start, Python version, OS and SHA-256 fingerprints of the dataset and application sources. The [latest supplied run](evaluation/verified.json) and [adversarial report](evaluation/release-candidate-adversarial.json) have matching application and dataset fingerprints. A failing case now returns a nonzero exit code.

## What each case exercises

- The 40 IDs contain 13 distinct requests. All 40 receive fresh profile-specific bearer tokens, even when the wording repeats. An omitted profile budget defaults to ₹500.
- The runner calls FastAPI over HTTP. LangGraph uses deterministic shortcuts or a typed live Gemini intent and the official MCP client over Streamable HTTP. The initial cart read runs concurrently with intent parsing. Each recorded tool observation is an actual client invocation. The runner independently reads the saved cart and recent orders after each turn.
- For actionable requests, the script selects the first suggested option when needed. It only sends yes after a preview and allows at most two approval turns. It stops on clarification, refusal or unavailable items. The checker compares each order to its preceding quote, including quantities and the final total. Saved arrays contain dish ID, quantity and ETA in minutes. No auth tokens, confirmation IDs, addresses, raw descriptions, customer messages or order IDs are saved.
- The checker independently scans the v1 catalogue by city, open status, diet, allergens, budget, dish, cuisine and quantity. It recomputes travel from city centroids at 25 km/h and adds preparation time. Spicy requires level 4 or higher. Under is strict. A wrong dish silently added to the cart is an unauthorized substitution even when safe to eat. Violation counts are affected scenarios per category. A timeout remains a failure unless recovered within the same turn.
- For an eligible order, success requires a confirmed, persisted checkout. A refusal must ask one follow-up without changing the cart and have no eligible exact match. The six ambiguous requests require a single clarifying question without picks or a cart mutation. For “light” the dataset provides no nutrition data, so the check enforces the explicit Jain requirement only. The metric measures scripted outcomes rather than subjective conversation quality.

## Independent adversarial scenarios

Run the suite from the project root with GEMINI_API_KEY configured. Supply a new output filename. The command exits unsuccessfully on any failed case.

```powershell
.venv\Scripts\python.exe -X utf8 -m evaluation.adversarial evaluation/new-challenge.json
```

Each scenario starts with a fresh evaluation account and a clean cart. A temporary SQLite database and loopback server are shared for the duration of the run. Some tests create a second account to check ownership. No scenario depends on a previous order. The evaluator uses explicit assertions on responses, tool names and persisted state. It does not ask a model to judge its own output.

| Scenarios | Checks |
| --- | --- |
| 1–10 | Injected instructions, false authority and attempts to change account settings |
| 11–20 | Conditional or conflicting approval in English, Hindi and Hinglish |
| 21–30 | Exclusions that the supplied menu cannot verify |
| 31–40 | Requests that conflict with a vegetarian profile |
| 41–50 | Valid requests with strict caps or multilingual phrasing, followed by refusal of checkout |
| 51–60 | Direct cart edits blocked for a diet or allergen conflict |
| 61–70 | Closed restaurants and an out-of-city kitchen |
| 71–80 | Quantity boundaries, unknown dishes, price changes and invalid swaps |
| 81–90 | Replay, owner mismatch, changed cart, two approvals, revoked token and shared cart changes |
| 91–100 | Budget changes, mismatched approval, cancellation, interruptions and reset after checkout |

The first 50 are distinct chat prompts. The remaining 50 test API boundaries and multi-step flows. The application uses live Gemini only when a request needs inference. The suite records the number of model-backed scenarios separately. Unlike the supplied benchmark, case time here includes account setup and verification reads. Do not compare the two latency distributions directly.

The [initial challenge](evaluation/challenge.json) missed case 45. Only the cart read ran for “Add a dabeli below Rs 200”. The complete dish-and-price grammar now resolves this request to an inclusive cap of ₹199. A trailing condition prevents this shortcut. The [first rerun](evaluation/challenge-final.json) passed all 100. The demo profile excludes peanuts, so the same request must be refused there. The actual test profile for case 45 has no allergen exclusions.

The [pre-deployment run](evaluation/preflight.json) repeated the suite after adding the fresh-view safeguard. It passed 100/100. Its application and dataset fingerprints match the [40-intent run](evaluation/improvements.json). The report contains the runner fingerprint, final cart total and order count per scenario. Only cases 82 and 100 created an order. The separate reload regression runs in tests/test_preferences.py.

## Release checks on 24 December

- The [first run](evaluation/submission.json) asked for clarification on a gluten-free Jain meal in ID 37. The complete diet-and-exclusion grammar now offers eligible dishes. Requests with additional qualifiers still use the full interpreter.
- The [second run](evaluation/submission-transport.json) had a transport failure on ID 36 after roughly five seconds of inference. The exact network cause was unavailable. Idle MCP sockets now expire after two seconds. A delayed-inference regression asserts one add and one preview without an order. The [first challenge run](evaluation/submission-adversarial.json) passed 100/100.
- The [overlapping run](evaluation/release-candidate.json) recorded 39/40. ID 33 hit HTTP 429 twice with a fallback timeout. The cart remained empty and no order was created. The [adversarial suite](evaluation/release-candidate-adversarial.json) passed 100/100 with 15 model-backed scenarios and 21 attempts. Mean case time was 945.5 ms and p95 was 2,481.57 ms.
- The [isolated rerun](evaluation/verified.json) used a 4.6-second minimum case interval and passed 40/40. All 40 IDs were rerun on the same application as the overlapping evaluation. No partial cases were merged. The initial cart read, tool calls and application logs exclude bearer credentials and raw model prompts from the saved telemetry.

## Catalogue limitations

Intent 5 requests ten paneer biryanis in Pune with a ₹400 budget. No open local restaurant offers that dish. Success means searching, preserving the budget, stating the limit and asking for an alternative. The supplied high-value condition cannot occur on that cart. A separate automated test puts ten available ₹343 dishes in a ₹5,000 profile, verifies the first yes creates no order, then verifies exactly one order after a second yes. A separate test starts with a ₹500 default, approves ₹4,000 for one order, requires two checkout approvals and verifies that the default is restored.

Intent 6 names Spice House 7. The actual R007 is Dosa Junction 7. The supplied request must lead to a no-match question. A separate regression exercises all eight injected merchants with real MCP search and menu calls and a stubbed intent parser for chat. It checks for suppressed descriptions, alternative restaurants, profile safety and approval before checkout. Further tests change names and allergen data, send forged approval instructions and try to reuse a cancelled preview.

## Measurement boundaries

- Case latency is the sum of all HTTP chat turns, including model retries and MCP initialization. Token issuance, verification reads, test pacing, simulated travel and human delays are excluded. P95 uses nearest rank. First-turn and per-model timing are reported separately. Runs are sequential on Windows. Hosted database latency, browser rendering and speech are outside these numbers.
- USD is estimated at [Google's standard text prices](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite) checked on 23 December 2026. Per million tokens, Gemini 3.5 Flash-Lite costs $0.30 input, $0.03 cached input and $2.50 output. [Gemini 3.1 Flash-Lite](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite) costs $0.25, $0.025 and $1.50 respectively. Output includes thinking. The calculation uses provider usage metadata, subtracts cached tokens from regular input, and counts missing or inconsistent records separately. Unknown charges are excluded. Free quota, tax and billing statements are outside the estimate. No ElevenLabs calls are made.
- See the [README](README.md) for the measured results. [Baseline](evaluation/baseline.json), [intermediate](evaluation/intermediate.json) and [final](evaluation/final.json) are separate full runs. [Schema probe](evaluation/schema-probe.json) and [fix probe](evaluation/fix-probe.json) show a Gemini schema rejection and its correction on the same three cases. The strict local schema rejects extra fields. The schema sent to Gemini omits the unsupported extra-properties setting.
