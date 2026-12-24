# Trust and checkout

## Identity

Verify Neon access tokens with project JWKS, expected issuer, branch origin audience and expiry. Restrict accepted signing algorithms. Use the verified subject for profile mapping. Never accept an owner ID from an MCP argument. For evaluation, issue a random bearer credential for a fresh isolated account, store only its digest and expiry. Expose this route only in the assignment sandbox. Ingress limits apply to token creation. Issuing a token also cleans up expired credentials and invitations.

## Catalogue governance

Adapt the portfolio OKF approval pattern at the field level. Keep source records for audit, construct typed tool responses from an allowlist and exclude raw descriptions. Treat names and any future merchant text as untrusted display values. Do not insert them into instructions. Validate selected IDs against the current account and catalogue at execution time. Do not give the agent a tool to change delivery addresses or weaken profile rules.

The bundled v1 JSON files are the reviewed source for IDs, names, cuisine, city, dish ownership, diet, spice and allergens. A changed identity or safety label in the live database removes that row from search and blocks direct cart addition. Changing the bundled files requires a new catalogue review. Price, availability and ETA inputs stay live. Descriptions do not enter listings, user messages, voice output or model context.

The model receives the current user message and a fixed extraction instruction. Its schema contains no approval, destination, account, confirmation ID or checkout action. Local validation rejects unexpected fields. A normalized text check rejects common impersonation, override and approval attempts and clears pending checkout. This check is supplemental. Exact assent, ownership checks, current catalogue validation and one-use server quotes are the enforcement points. Unlisted allergens cannot be inferred from this dataset. The conversational filter catches some common unsupported exclusions and is not a complete ingredient or cross-contact check.

## Authorization

Enforce diet, allergen exclusions, restaurant availability and ownership in shared Python code. Explicit spending caps and profile defaults require separate semantics. Never silently increase a requested cap. For a large group request above a default budget, obtain a revised budget first and still require the high-value confirmation.

A preview is evidence of a quoted cart. It cannot prove a person said yes. Genie must enforce turn boundaries in its own state machine. External clients are responsible for collecting assent. A malicious client holding a valid bearer credential can simulate user turns. Independent proof of human approval would require a trusted approval channel.

## Deployment controls

Set `PRODUCTION=true` with exact HTTPS origins in `PUBLIC_API_ORIGIN` and `WEB_ORIGIN`. Use a TLS reverse proxy that preserves Host and accepts forwarding headers only from trusted infrastructure. Keep the API process private behind that proxy. Set MCP_URL to the loopback endpoint on a single host or an HTTPS endpoint. Production disables OpenAPI and the test account endpoint by default. Only enable `ENABLE_EVAL=true` on an isolated assignment instance and keep NEXT_PUBLIC_TWIGGY_DEMO disabled for real accounts.

Each worker allows 20 chat and 8 combined voice requests per account per minute by default, with a process ceiling of ten times each limit. Evaluation token issuance defaults to 15 per peer per minute, profile exchange to 30, and production traffic to 600. Responses include Retry-After on throttling. A proxy can make clients share a peer. Set limits at the public gateway too, especially before scaling to multiple workers. JSON and MCP requests are capped at 32 KiB and recordings at 3 MiB. Expired session and invitation records are collected on token issuance.

Group links use random secrets in a URL fragment. Only a digest is persisted by the API. A separate authenticated account submits the secret in a POST body. The server locks both accounts in order, rechecks invitation validity and applies both profiles, the host's captured chat constraints, remaining budget and current price. Guests see the filtered kitchen menu, city and expiry. Host delivery details, cart, other participants and checkout credentials stay private. A new invitation replaces its predecessor. A swap, empty cart, profile change or checkout closes the invitation. Links are transferable for 30 minutes, so close invitations when the group is ready.

The account stores up to 30 recent chat turns, including submitted voice transcripts and tool names. The initial automatic picks request is omitted. Chat can contain private information. DELETE /api/history clears the account transcript and quote, and drops cached choices, speech replies and proposals in this worker. Cart limits, profile and previous orders remain available. Treat stored chat as private application data and set a retention policy for inactive accounts and backups before a public launch.

Use one worker while pending decisions and quota counters are in memory. Review database grants, run public HTTPS checks and configure durable shared limits before scaling. Never log authorization headers, invitation bodies or raw audio.

## Operational events

The API assigns a random request ID and returns it in X-Request-ID. Its JSON events report the matched route template, status and duration. Model and MCP events include the request ID, attempt or tool name, elapsed time and error category where available. The event serializer omits request bodies, tool arguments, reply text, query strings and exception messages. The Docker command disables Uvicorn access logs. Configure independent proxy, database and provider logs separately.
