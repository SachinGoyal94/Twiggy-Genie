# Twiggy Genie architecture

The local application uses the same commerce service for web, voice and external clients. See [implementation status](IMPLEMENTATION_PLAN.md) for release checks.

```mermaid
flowchart TD
  W[Next.js chat, cart and voice] --> S[Neon Better Auth]
  W -->|session| F[FastAPI chat and profile]
  F --> L[LangGraph]
  L --> G[Gemini intent extraction]
  F --> V[ElevenLabs speech]
  L -->|per-user bearer| M[Streamable HTTP /mcp]
  X[External client] --> M
  E[Evaluation runner] -->|fresh user| T[POST /api/eval/token]
  E --> M
  M --> C[Commerce service]
  R[REST endpoints] --> C
  C --> P[(Neon PostgreSQL)]
  F -->|profile, conversation and status| P
  F -. SSE .-> W
```

## Ownership and data model

One Python deployment keeps REST and MCP rules consistent. Genie must call the remote MCP interface even when both run in the same process. No model has database access.

| Entity | Identity and relationships | Purpose |
| --- | --- | --- |
| Restaurant | Supplied R id | City, coordinates, catalogue fields, open flag and raw description |
| Dish | Supplied D id, restaurant FK | Price in whole rupees, diet, allergens, spice and preparation time |
| Account | Internal UUID, optional unique Neon identity | Profile, current cart and pending preview |
| Conversation | Account PK and FK | Last 30 saved turns, active cart rules and optional one-order spending limit |
| Access token | Digest, account FK | Expiring MCP access |
| Group link | Host account PK, unique invitation digest | Kitchen, expiry and constraints for a shared cart |
| Order | UUID, account FK | Checkout snapshot, placement time and cancellation state |

Keep application tables in a private PostgreSQL schema outside the Data API. Neon Better Auth owns credentials. Only verified subjects can link web accounts. Evaluator accounts have no Neon identity. SQLite is a disposable offline test option. Alembic owns the schema history. CI exercises PostgreSQL in a disposable schema, and local tests use the same upgrade path. See [deployment](DEPLOYMENT.md) for the release sequence.

A single cart per account keeps quantity changes and preview invalidation in one locked transaction. Group contributions share the host cart. There is no per-person billing. Catalogue scans are bounded by 20 restaurants per city in this seed. Move filtering and pagination into indexed SQL before expanding the catalogue.

The API reads the latest order, profile and current limits with the token. The graph can interpret the request while its authenticated MCP cart read is in flight. It waits for both before editing. The MCP HTTP client discards idle sockets after two seconds to reduce reuse after slow inference. It never automatically retries cart writes. The commerce service loads cart dishes in one query and loads local restaurants only when needed. Each edit rechecks the stored rules under the account lock.

## Ordering decisions

The host shares an existing cart through a 30-minute link. A guest signs into a separate account and contributes through a limited REST endpoint that calls the same Commerce.edit transaction as MCP. Account locks serialize additions and checkout. A successful addition invalidates the quote. The host refreshes the cart every five seconds while the link is active. Closing a link preserves the collected items.

The ranking step uses Indian Standard Time across the six cities. Breakfast starts at 05:00, lunch at 11:00, snacks at 16:00, dinner at 19:00 and late night at 23:00. Matching dishes receive a 0.55 score bonus after eligibility checks. Previous orders still take priority.

- Use the supplied is_open flag so a demo at midnight remains reproducible. Do not infer availability from a description.
- Default to one restaurant per cart. Total is the sum of unit prices times quantity. No invented fees.
- Use the slowest dish plus estimated travel. Fall back to the centroid of the city's dataset when coordinates are absent. Label estimates in the UI.
- Persist a preview for five minutes. Validate current cart, account, total, eligibility and expiry under lock. Consume approval atomically with order creation. See [security](SECURITY.md).
- Derive order status from elapsed time for deterministic tests and restart recovery. Authenticated SSE streams publish status changes after short database reads. Each read checks ownership and token expiry. No background worker is needed for simulated delivery.

## Checkout across turns

The host sees an itemized preview. The agent keeps the confirmation ID on the server. A direct MCP client receives the ID and must ask the user before passing it back. The commerce service checks the same rules for both clients.

```mermaid
sequenceDiagram
    actor Host
    participant Genie as LangGraph
    participant Commerce as Commerce via MCP
    participant DB as PostgreSQL
    Genie->>Commerce: preview_order()
    Commerce->>DB: Store cart snapshot and ID A for five minutes
    Commerce-->>Genie: Items, total, ETA, ID A
    Genie-->>Host: Review and confirm
    Host->>Genie: Yes
    alt Total above ₹2,000
        Genie->>Commerce: preview_order(approved_id=A)
        Commerce->>DB: Validate A and replace it with ID B
        Commerce-->>Genie: Second preview and ID B
        Genie-->>Host: Confirm the total again
        Host->>Genie: Yes
        Genie->>Commerce: place_order(B, second_confirmation=true)
    else Total at most ₹2,000
        Genie->>Commerce: place_order(A)
    end
    Commerce->>DB: Lock account and validate current preview
    alt Cart unchanged and approval valid
        Commerce->>DB: Save order, clear cart and consume ID atomically
        Commerce-->>Genie: Receipt
    else Guest edited cart, ID expired or already used
        Commerce-->>Genie: Reject checkout
        Genie-->>Host: Request a fresh review
    end
```

## Deployment target

Next.js on Vercel, FastAPI on a long-running HTTPS service, Neon Better Auth and Postgres. Keep the backend URL configurable. Ensure proxies support streaming and forward Authorization. Run migrations as a separate deployment step. Smoke-test /mcp without a trailing slash from MCP Inspector.
