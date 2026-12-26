# Twiggy Genie walkthrough

## Project summary

Twiggy Genie lets people order simulated meals across six cities by chat or Hinglish voice.

The web assistant and external MCP clients share eight tools that enforce diet, allergen, budget and checkout rules.

Friends can add dishes to a shared cart, the host approves the final total and everyone orders from the same kitchen.

## Short demo

1. Choose **Try a demo order** on a grading build. The fresh account is vegetarian, excludes peanuts and has a ₹500 default budget in Bengaluru. For a persistent account, register with email and password and complete the profile.
2. Send **Add a masala dosa below Rs 400**. Point out the tool trace, the current limit, the price and the estimated time. A cart preview has no order number.
3. Reload and type **yes**. The cart survives, but the pending approval is gone. Choose **Review cart**, check the price and confirm. Watch the live status, then cancel before the order enters preparation. With no cancellation, simulated delivery takes two minutes. After delivery, try **My usual**.
4. For a group demo start a fresh cart, add the dosa, then send **set budget 1500** and approve the one-order limit. Select **Create group link**. Open the invitation in a private window, start another demo session and add one dish. Return to the host, check the updated total, close invitations and review again.
5. With a fresh session on HTTPS, try saying **Mujhe veg dosa chahiye, chaar sau rupaye ke andar**. Check the transcript before sending. Play the response and compare the cart with the text flow. A [recorded sample](docs/hinglish-demo.mp3) is available for listening.

## Decisions to explain

- **Who can place an order?** The bearer identifies an account. [Commerce.preview and Commerce.place](twiggy/commerce.py) check a five-minute quote under an account lock. A guest edit invalidates the quote. An order above ₹2,000 needs a fresh second quote and approval. [Sequence diagram](ARCHITECTURE.md#checkout-across-turns).
- **When should Genie ask?** With no selected dish, “make it two” needs clarification. With one cart line, the agent can set its quantity and preview the result. An ambiguous named edit requires another question. [Agent design](AGENT_DESIGN.md).
- **What failed?** In [baseline case 12](evaluation/baseline.json), removing “egg” from the requested dish led to an unintended substitution. Keeping the requested dish name intact lets the agent ask for another choice when no eligible match exists. [Latest results](evaluation/verified.json).
- **Where is AI useful?** Gemini extracts structured intent and ElevenLabs handles speech. Catalogue eligibility, ownership and checkout run in Python. Restaurant descriptions never enter the model prompt. The [AI usage log](README.md#ai-usage-log) records coding assistance.
- **What do the numbers cover?** The [40 supplied IDs](evaluation/hosted-release.json) include repeated phrasings with different profiles. The [100 additional cases](evaluation/hosted-adversarial.json) exercise separate safety scenarios. These suites ran on the public API. The separate local cost estimates exclude unreported usage and voice.

## External verification

Use the [fresh token example](README.md#test-a-fresh-user) with the grading API origin. Connect the external client directly to the API's `/mcp` route. Follow the [release checks](DEPLOYMENT.md#verify-before-submitting) to verify the deployed web and API paths separately. Keep tokens, invitation links and personal addresses out of recordings.
