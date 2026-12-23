# Genie agent design

Target workflow for text and ElevenLabs voice. Both use the same LangGraph conversation keyed by authenticated account and thread.

1. Load the current cart via MCP and the account's profile. Keep structured references to the last selection, active constraints and pending user question.
2. Have Gemini extract a typed intent, quantity, cuisine, exclusions, spice, budget, ETA and language. Validate fields in Python. Preserve numbers, negation and allergies across turns. A request can narrow profile eligibility.
3. Ask one question if a missing detail changes the action. “Make it two” with no selection needs a dish. With one cart line it sets quantity to two. Multiple plausible lines require clarification.
4. Search and retrieve menus through MCP. Apply all filters to the same dish. Rank feasible candidates by relevance, ETA, price and stable ID. Explain an empty result and ask which soft preference to relax. Never relax allergies or diet.
5. Change the cart through MCP. Render the server preview, total and ETA. Suspend the graph. Resume only on an affirmative user message for that preview. An edit discards the pending approval. For totals above ₹2,000 present a separate second question.
6. Render order receipts from tool responses. On uncertain checkout outcome reconcile before retrying. Stream status events independently of Gemini.

## Language and memory

Use the user's language for responses. For “do kar do” after a ₹249 item with a ₹300 limit, explain that ₹498 exceeds the limit before changing the cart. Ask for clarification on uncertain speech, especially quantities or assent. Only finalized transcripts may trigger actions. Do not store audio by default.

Derive usual orders from completed purchases, scoped to the account. Recheck menu, price, availability and current restrictions before offering a repeat. Memories cannot authorize purchases.

## Model operations

Share one Gemini client per API lifespan. Allow ten seconds per interpretation attempt, then try the fallback on transient failures. A final attempt on the primary model caps the sequence at three. Never retry tool execution with the model. The evaluation records provider usage and elapsed time for each attempt. The model mix reflects failover, so it does not establish a head-to-head speed comparison. Emit tool names and redacted results to the UI, never credentials or hidden reasoning.
