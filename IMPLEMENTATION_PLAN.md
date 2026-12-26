# Delivery plan

Milestones are ordered by dependencies. The assignment's mandatory gates come before optional features.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| 1. Commerce and MCP | Hosted | Repeatable seed, REST, fresh evaluation users, eight typed tools, preview and checkout, isolation tests |
| 2. Hosted PostgreSQL and identity | Verified | Neon migration 0002, profile setup, reload, sign-out and password sign-in. The grading branch does not require email codes. |
| 3. Genie agent | Hosted | LangGraph runs the MCP client with Gemini, preserves constraints across edits, asks one question when needed and pauses for each approval |
| 4. Web experience | Hosted | Next.js, streaming responses, redacted tool trace, live cart, profile and SSE tracking |
| 5. Evaluation | Measured | [Hosted results](README.md#hosted-evaluation-on-26-december-2026) cover 40 intents and 100 adversarial cases. Local tests report model usage. |
| 6. Bonus | Hosted | Voice, Hinglish, shared group links, meal times, preference memory and tracked delivery |
| 7. Release | Live | MCP Inspector verified all eight tools on public HTTPS. Review the [walkthrough](WALKTHROUGH.md) before submission. |

## Repeatable release checklist

1. Review [deployment configuration](DEPLOYMENT.md). Build and probe the image in CI, then migrate the target database and start the API with a single worker.
2. Enable evaluation tokens on the isolated assignment API, confirm the web origin, check the health endpoints, and run Inspector with the hosted API origin. Check proxy streaming, quotas and tenant isolation.
3. Verify a fresh email login, voice capture on a physical device, group invites and live tracking over HTTPS.
4. After any backend change, rerun both evaluation suites. Compare dataset fingerprints and the serving revision before publishing results.
5. Publish the tested revision when ready, confirm the repository is visible without signing in and link the web app and MCP endpoint for reviewers.
