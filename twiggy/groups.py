"""Invitees can only append eligible portions to the host's selected kitchen."""
import secrets
import time

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from .commerce import Commerce, Rejected, allowed
from .db import Account, GroupLink, digest
from .models import Edit, Filters, Profile, Strict


class Join(Strict):
    invite: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Contribution(Join):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(ge=1, le=10)
    expected_price: int = Field(gt=0)


def share(store, constraints):
    cart = store.cart()
    if not cart.items:
        raise Rejected("Add a dish before inviting friends.")
    remaining = min(store.profile.budget, constraints.get("cap",store.profile.budget)) - cart.total
    if remaining < 1 or not store.menu(cart.items[0].restaurant_id, Filters(
            max_price=remaining, veg=constraints.get("veg",False), jain=constraints.get("jain",False),
            exclude=constraints.get("exclude",[]), max_eta=constraints.get("eta"))).dishes:
        raise Rejected("No more dishes fit your budget at this kitchen. Try a lower priced dish first.")
    key = secrets.token_urlsafe(32)
    expires = int(time.time()) + 1800
    store.session.merge(GroupLink(owner=store.user.id, digest=digest(key), expires=expires,
                                  restaurant=cart.items[0].restaurant_id, rules=constraints))
    store.user.preview = None
    return {"invite":key, "expires":expires}


def guest(session, visitor, request):
    code = digest(request.invite)
    host = session.scalar(select(GroupLink.owner).where(GroupLink.digest == code))
    if not host:
        raise HTTPException(404, "This invitation has closed. Ask the host for a new link.")
    if host == visitor:
        raise HTTPException(409, "You are the host. Return to your cart to review the order.")
    # Lock both accounts in the same order, then re-read the invitation after any pending edit.
    accounts = session.scalars(select(Account).where(Account.id.in_([visitor, host]))
                               .order_by(Account.id).with_for_update()).all()
    profile = Profile.model_validate(next(a.profile for a in accounts if a.id == visitor))
    link = session.get(GroupLink, host)
    if not link or link.expires <= time.time() or not secrets.compare_digest(code, link.digest):
        raise HTTPException(404, "This invitation is closed.")
    store = Commerce(session, host)
    cart = store.cart()
    if not cart.items or cart.items[0].restaurant_id != link.restaurant:
        raise Rejected("This group order has ended.")
    rules = link.rules
    cap = min(store.profile.budget, rules.get("cap", store.profile.budget))
    left = cap - cart.total
    filters = Filters(veg=rules.get("veg", False), jain=rules.get("jain", False),
                      exclude=rules.get("exclude", []), max_eta=rules.get("eta"))
    menu = [d for d in store.menu(link.restaurant, filters).dishes
            if allowed(profile, d.model_dump()) and d.price <= min(left, profile.budget)]
    if isinstance(request, Contribution):
        selected = next((d for d in menu if d.id == request.dish_id), None)
        if not selected or selected.price * request.quantity > min(profile.budget, left):
            raise Rejected("This dish or quantity is unavailable. Refresh the menu.")
        store.edit(Edit(dish_id=request.dish_id, quantity=request.quantity, max_total=cap,
                        expected_price=request.expected_price))
        return {"added":request.quantity, "name":selected.name}
    dishes = []
    for dish in menu:
        count = min(10, min(left, profile.budget)//dish.price, 100-store.user.cart.get(dish.id, 0))
        if count > 0:
            fields = dish.model_dump(include={"id","name","price","allergens","veg_type"})
            dishes.append(dict(fields, max_quantity=count))
    return {"restaurant":store.restaurant(link.restaurant)["name"], "city":store.profile.city,
            "expires":link.expires, "dishes":dishes}
