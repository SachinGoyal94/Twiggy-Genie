# Delivery plan

Milestones are ordered by dependencies. The assignment's mandatory gates come before optional features.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| 1. Local commerce and MCP | Working locally | Repeatable seed, REST, fresh evaluation users, eight typed tools, preview and checkout, isolation tests |
| 2. Hosted PostgreSQL and identity | Started | Add versioned Alembic migrations, test grants and concurrent ordering on PostgreSQL, verify web sign-up, login, profile updates, logout and token revocation |
| 3. Genie agent | Working locally | LangGraph runs the MCP client with Gemini, preserves constraints across edits, asks one question when needed and pauses for each approval |
| 4. Web experience | Working locally | Next.js, streaming responses, redacted tool trace, live cart, profile and SSE tracking |
| 5. Evaluation | Measured locally | See EVALUATION.md for all 40 IDs, regressions, latency, calls and cost. Repeat on the deployment before release |
| 6. Bonus | Implemented locally | Voice, Hinglish, shared group links, meal times, preference memory and tracked delivery |
| 7. Release | Validated locally | MCP Inspector verified all eight tools. Repeat on public HTTPS, verify hosted security settings and rehearse the demo |

## Next engineering tasks

1. Neon PostgreSQL is seeded and the signing keys are reachable. Verify JWT exchange with a real signed-in user.
2. Replace initial create_all bootstrap with versioned migrations and test the generated schema on a disposable Postgres instance. Verify proxy limits and grants in the deployment.
3. Before release, rerun the 40 supplied IDs and 100 independent adversarial scenarios. Retain the checks for persistent limits and a separate budget change followed by two approvals for high-value orders.
4. Repeat local clock, profile and concurrent order checks on the hosted service. Monitor model fallback rates and database latency separately.
5. The local Gemini, LangGraph, MCP and ElevenLabs flow works with simulated orders. Test microphone capture on physical devices and include repeat orders, stale swaps and tracking across reloads in release checks.
