# Twiggy Genie architecture

The first milestone connects the commerce service to external clients. The diagram includes planned services. See [implementation status](IMPLEMENTATION_PLAN.md) for the current boundary.

```mermaid
flowchart TD
  W[Next.js chat, cart and voice] --> S[Neon Better Auth]
  W -->|session| F[FastAPI chat and profile]
  F --> L[LangGraph]
  L --> G[Gemini intent and phrasing]
  F --> V[ElevenLabs speech]
  L -->|per-user bearer| M[Streamable HTTP /mcp]
  X[External client] --> M
  E[Evaluation runner] -->|fresh user| T[POST /api/eval/token]
  E --> M
  M --> C[Commerce service]
  R[REST endpoints] --> C
  C --> P[(Neon PostgreSQL)]
  F -->|order status reads| P
  F -. SSE .-> W
```

## Ownership and data model

One Python deployment keeps REST and MCP rules consistent. Genie must call the remote MCP interface even when both run in the same process. No model has database access.

| Entity | Identity and relationships | Purpose |
| --- | --- | --- |
| Restaurant | Supplied R id | City, coordinates, catalogue fields, open flag and raw description |
| Dish | Supplied D id, restaurant FK | Price in whole rupees, diet, allergens, spice and preparation time |
| Account | Internal UUID, optional unique Neon identity | Profile, current cart and pending preview |
| Access token | Digest, account FK | Expiring MCP access |
| Order | UUID, account FK | Checkout snapshot, placement time and cancellation state |

Keep application tables in a private PostgreSQL schema outside the Data API. Neon Better Auth owns credentials. Only verified subjects can link web accounts. Evaluator accounts have no Neon identity. SQLite is a disposable offline test option. Test PostgreSQL migrations and locking separately before release.

A single cart per account keeps quantity changes and preview invalidation in one locked transaction. A JSON cart is convenient at this scale. Group ordering would need separate membership and cart-line tables. Catalogue scans are bounded by 20 restaurants per city in this seed. Move filtering and pagination into indexed SQL before expanding the catalogue.

## Ordering decisions

- Use the supplied is_open flag so a demo at midnight remains reproducible. Do not infer availability from a description.
- Default to one restaurant per cart. Total is the sum of unit prices times quantity. No invented fees.
- Use the slowest dish plus estimated travel. Fall back to the centroid of the city's dataset when coordinates are absent. Label estimates in the UI.
- Persist a preview for five minutes. Validate current cart, account, total, eligibility and expiry under lock. Consume approval atomically with order creation. See [security](SECURITY.md).
- Derive order status from elapsed time for deterministic tests and restart recovery. Authenticated SSE streams publish status changes after short database reads. Each read checks ownership and token expiry. No background worker is needed for simulated delivery.

## Deployment target

Next.js on Vercel, FastAPI on a long-running HTTPS service, Neon Better Auth and Postgres. Keep the backend URL configurable. Ensure proxies support streaming and forward Authorization. Run migrations as a separate deployment step. Smoke-test /mcp without a trailing slash from MCP Inspector.
