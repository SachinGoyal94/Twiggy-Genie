# Delivery plan

Milestones are ordered by dependencies. The assignment's mandatory gates come before optional features.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| 1. Local commerce and MCP | Working locally | Repeatable seed, REST, fresh evaluation users, eight typed tools, preview and checkout, isolation tests |
| 2. Hosted PostgreSQL and identity | Verified in part | Alembic and simulated checkout tested on Neon. Signed test identities cover the browser login and revocation flow. Verify real email delivery and grants on the hosted deployment. |
| 3. Genie agent | Working locally | LangGraph runs the MCP client with Gemini, preserves constraints across edits, asks one question when needed and pauses for each approval |
| 4. Web experience | Working locally | Next.js, streaming responses, redacted tool trace, live cart, profile and SSE tracking |
| 5. Evaluation | Measured locally | See EVALUATION.md for all 40 IDs, regressions, latency, calls and cost. Repeat on the deployment before release |
| 6. Bonus | Implemented locally | Voice, Hinglish, shared group links, meal times, preference memory and tracked delivery |
| 7. Release | Validated locally | MCP Inspector verified all eight tools. Repeat on public HTTPS, verify hosted security settings and rehearse the demo |

## Before submission

1. Review [deployment configuration](DEPLOYMENT.md). Build and probe the image in CI, then migrate the target database and start the API with a single worker.
2. Enable evaluation tokens on the isolated assignment API, confirm the web origin, check the health endpoints, and run Inspector with the hosted API origin. Check proxy streaming, quotas and tenant isolation.
3. Verify a fresh email login, voice capture on a physical device, group invites and live tracking over HTTPS.
4. After any backend change, rerun both evaluation suites sequentially. Compare their dataset and application fingerprints before publishing results.
5. Publish the tested revision when ready, confirm the repository is visible without signing in and link the web app and MCP endpoint for reviewers.
