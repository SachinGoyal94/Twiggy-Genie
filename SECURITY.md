# Trust and checkout

## Identity

Verify Neon access tokens with project JWKS, expected issuer, branch origin audience and expiry. Restrict accepted signing algorithms. Use the verified subject for profile mapping. Never accept an owner ID from an MCP argument. For evaluation, issue a random bearer credential for a fresh isolated account, store only its digest and expiry. Expose this route only in the assignment sandbox. Add ingress rate controls and expiry cleanup before hosting.

## Catalogue governance

Adapt the portfolio OKF approval pattern at the field level. Keep source records for audit, construct typed tool responses from an allowlist and exclude raw descriptions. Treat names and any future merchant text as untrusted display values. Do not insert them into instructions. Validate selected IDs against the current account and catalogue at execution time. Do not give the agent a tool to change delivery addresses or weaken profile rules.

The bundled v1 JSON files are the reviewed source for IDs, names, cuisine, city, dish ownership, diet, spice and allergens. A changed identity or safety label in the live database removes that row from search and blocks direct cart addition. Changing the bundled files requires a new catalogue review. Price, availability and ETA inputs stay live. Descriptions do not enter listings, user messages, voice output or model context.

The model receives the current user message and a fixed extraction instruction. Its schema contains no approval, destination, account, confirmation ID or checkout action. Local validation rejects unexpected fields. A normalized text check rejects common impersonation, override and approval attempts and clears pending checkout. This check is supplemental. Exact assent, ownership checks, current catalogue validation and one-use server quotes are the enforcement points. Unlisted allergens cannot be inferred from this dataset. The conversational filter catches some common unsupported exclusions and is not a complete ingredient or cross-contact check.

## Authorization

Enforce diet, allergen exclusions, restaurant availability and ownership in shared Python code. Explicit spending caps and profile defaults require separate semantics. Never silently increase a requested cap. For a large group request above a default budget, obtain a revised budget first and still require the high-value confirmation.

A preview is evidence of a quoted cart. It cannot prove a person said yes. Genie must enforce turn boundaries in its own state machine. External clients are responsible for collecting assent. A malicious client holding a valid bearer credential can simulate user turns. Independent proof of human approval would require a trusted approval channel.

## Before public release

Require TLS, restrict allowed hosts and browser origins, isolate evaluation data, review database grants, limit request volume and sizes, redact credentials and private fields in traces, and verify concurrent checkout on PostgreSQL. Keep service-role keys and database credentials out of the browser. Never publish a live .env or production test credentials.
