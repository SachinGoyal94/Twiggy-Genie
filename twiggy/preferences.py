"""Profile and single-order spending changes are explicit user actions."""
import re
import time

from fastapi import HTTPException

from .commerce import Commerce, Rejected
from .db import Conversation, transaction
from .models import Profile


def update_profile(store, profile: Profile, clear: bool):
    if not profile.address.strip():
        raise HTTPException(422, "Please enter your delivery address.")
    if store.user.profile == profile.model_dump():
        return {"ok":True}
    if store.user.cart and not clear:
        raise Rejected("Saving changes clears your cart and closes group invitations.")
    store.reset_order()
    store.user.cart = {}
    store.user.profile = profile.model_dump()
    return {"ok":True}


COMMAND = re.compile(
    r"(?:(?:set|change|raise|increase|lower|update)(?: my| the)?(?: order)? (?:budget|limit)(?: to)?|budget|approve budget)"
    r"\s+₹?\s*([0-9]{1,7}|[0-9]{1,2}(?:,[0-9]{2})?,[0-9]{3})(?: rupees?| rs| inr)?(?: for this order)?[.!]?",
    re.I,
)


def negotiate(engine, owner, amount, approval, proposal, memory):
    memory.pop("pending", None)
    memory.pop("options", None)
    with transaction(engine) as session:
        store = Commerce(session, owner)
        cart = store.cart()
        state = store.context
        rules = state.rules if state else {}
        old = min(store.profile.budget, rules.get("cap", store.profile.budget))
        signature = (amount, old, cart.model_dump(), store.user.profile)
        result = {"trace":[], "confirm":False, "cart":cart.model_dump()}
        if not 1 <= amount <= 1_000_000 or amount < cart.total:
            result["reply"] = f"Choose a limit between ₹{max(1,cart.total)} and ₹10,00,000."
        elif not approval:
            memory["proposal"] = (signature, time.monotonic()+120)
            result["proposal"] = amount
            result["reply"] = (f"Change this order’s limit from ₹{old} to ₹{amount}? Your default stays "
                               f"₹{store.user.profile['budget']}. Reply “approve budget {amount}” or “no”.")
        elif not proposal or time.monotonic() >= proposal[1] or proposal[0] != signature:
            result["reply"] = "Please request a fresh budget change first."
        else:
            if not state:
                state = Conversation(owner=owner)
                session.add(state)
            state.order_budget = amount
            state.rules = dict(rules, cap=amount)
            store.user.preview = None
            store.close_group()
            memory["constraints"] = state.rules
            result["order_budget"] = amount
            result["reply"] = (f"This order’s limit is ₹{amount}. Review the cart or tell me what to add. "
                               "Orders over ₹2,000 still need two confirmations.")
        return result
