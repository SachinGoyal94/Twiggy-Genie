# Genie agent design

Text and finalized ElevenLabs transcripts use the same LangGraph workflow. Each bearer has its own pending decisions. The account owns the cart and the saved chat.

1. Load the current cart via MCP and the account's profile. Keep structured references to the last selection, active constraints and pending user question.
2. Resolve explicit confirmations, short commands, simple diet-and-exclusion requests and complete single-dish price requests in Python. A qualified acknowledgment ends the pending decision. For other requests Gemini extracts a typed intent, quantity, cuisine, exclusions, spice, budget, ETA and language. Validate fields in Python. A request can narrow profile eligibility.
3. Ask one question if a missing detail changes the action. “Make it two” with no selection needs a dish. With one cart line it sets quantity to two. An explicit dish must match a unique cart line. Missing or ambiguous matches require clarification even when the cart has only one item. Swapping one line preserves its quantity, the remaining items and their kitchen.
4. Search and retrieve menus through MCP. Apply all filters to the same dish. Rank feasible candidates by relevance, ETA, price and stable ID. Explain an empty result and ask which soft preference to relax. Never relax allergies or diet.
5. Change the cart through MCP. Render the server preview, total and ETA. Suspend the graph. Resume only on an affirmative user message for that preview. An edit discards the pending approval. For totals above ₹2,000 present a separate second question.
6. Render order receipts from tool responses. On uncertain checkout outcome reconcile before retrying. Stream status events independently of Gemini.

## Language and memory

Use the user's language for responses. For “do kar do” after a ₹249 item with a ₹300 limit, explain that ₹498 exceeds the limit before changing the cart. Ask for clarification on uncertain speech, especially quantities or assent. Only finalized transcripts may trigger actions. Do not store audio by default.

Derive usual orders from completed purchases, scoped to the account. Recheck menu, price, availability and current restrictions before offering a repeat. Memories cannot authorize purchases.

The web client marks the first chat request after a reload or stream error with `fresh_view`. The server discards pending approvals and stale picks before processing it. Saved history is for display only. The model receives the current normalized request, without a replay of earlier messages.

A requested budget is a proposal for the current order. The user has 120 seconds to approve that exact amount on the next turn with the same cart, profile and prior cap. Approval closes group invitations and invalidates the previous quote. Emptying the cart, checking out or changing the profile resets the override.

## Model operations

Share one Gemini client per API lifespan. Allow six seconds each for the primary and fallback on transient failures, then eight seconds for a final primary attempt. Never retry tool execution with the model. The evaluation records provider usage and elapsed time for each attempt. The model mix reflects failover, so it does not establish a head-to-head speed comparison. Emit tool names and redacted results to the UI, never credentials or hidden reasoning.
