from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import math
import secrets
import time
from statistics import mean

from sqlalchemy import select

from .db import Account, Conversation, Dish, GroupLink, Order, Restaurant
from .catalogue import DISHES, RESTAURANTS, approved
from .models import Cart, Checkout, Edit, Filters, Item, Line, Listing, Menu, Pick, Preview, Profile, Receipt, Results


class Rejected(ValueError):
    """A safe, user-facing business rule rejection."""


def allowed(profile, dish):
    kind = dish["veg_type"]
    eligible = {
        "veg": kind == "veg",
        "jain": kind == "veg" and dish["jain_friendly"],
        "eggetarian": kind in ("veg", "egg"),
        "nonveg": True,
    }
    return eligible[profile.diet] and set(profile.allergens).isdisjoint(dish["allergens"])


def travel(lat, lng, restaurant):
    a, b, c, d = map(math.radians, (lat, lng, restaurant["lat"], restaurant["lng"]))
    h = math.sin((a-c)/2)**2 + math.cos(a)*math.cos(c)*math.sin((b-d)/2)**2
    km = 12742 * math.asin(math.sqrt(min(1, h)))
    return math.ceil(km * 60 / 25)


STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
STAGE_SECONDS = 30
DELIVERY_SECONDS = (len(STAGES) - 1) * STAGE_SECONDS
IST = timezone(timedelta(hours=5, minutes=30))


def meal_period(hour):
    if 5 <= hour < 11:
        return "Breakfast", ("dosa", "upma", "idli", "paratha", "medu vada", "sprouts")
    if 11 <= hour < 16:
        return "Lunch", ("rice", "thali", "biryani", "salad", "bowl", "khichdi")
    if 16 <= hour < 19:
        return "Evening snack", ("chaat", "puri", "pav", "dabeli", "roll", "brownie")
    if 19 <= hour < 23:
        return "Dinner", ("paneer", "masala", "thali", "biryani", "curry", "dal ", "noodles")
    return "Late night", ("roll", "dosa", "khichdi", "idli", "noodles", "rice")


def receipt(order):
    elapsed = max(0, int(time.time()) - order.placed)
    stage = STAGES[min(len(STAGES) - 1, elapsed // STAGE_SECONDS)]
    return Receipt(**order.snapshot, order_id=order.id, status="CANCELLED" if order.cancelled else stage)


class Commerce:
    def __init__(self, session, owner):
        self.session = session
        row = session.execute(select(Account, Conversation).outerjoin(
            Conversation, Conversation.owner == Account.id
        ).where(Account.id == owner).with_for_update(of=Account)).first()
        if not row:
            raise Rejected("Unknown account")
        self.user, self.context = row
        self.profile = Profile.model_validate(self.user.profile)
        if self.context and self.context.order_budget:
            self.profile.budget = self.context.order_budget
        self._local = None

    @property
    def local(self):
        if self._local is not None:
            return self._local
        rows = self.session.scalars(select(Restaurant).where(Restaurant.city == self.profile.city))
        self._local = {r.id: {**RESTAURANTS[r.id], **{k: r.data[k] for k in ("is_open","rating","lat","lng")}}
                      for r in rows if approved(r, RESTAURANTS) and r.data["city"] == r.city}
        if not self._local:
            raise Rejected("City unavailable. Check catalogue seed.")
        self.lat, self.lng = self.profile.lat, self.profile.lng
        if self.lat is None:
            self.lat = mean(r["lat"] for r in self._local.values())
            self.lng = mean(r["lng"] for r in self._local.values())
        return self._local

    def restaurant(self, rid):
        r = self.local.get(rid)
        if not r or not r["is_open"]:
            raise Rejected("Restaurant closed or outside delivery area")
        return r

    def item(self, dish):
        r = self.restaurant(dish["restaurant_id"])
        return Item(**DISHES[dish["id"]], price=dish["price"], rating=dish["rating"],
                    prep_minutes=dish["prep_minutes"],
                    eta_minutes=dish["prep_minutes"] + travel(self.lat, self.lng, r))

    def menu(self, restaurant_id, filters):
        self.restaurant(restaurant_id)
        query = select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
        return Menu(dishes=list(self.eligible(self.session.scalars(query), filters)))

    def eligible(self, rows, filters):
        words = filters.dish.casefold().split()
        for row in rows:
            if (row.id == filters.omit_id or not approved(row, DISHES)
                    or row.restaurant_id != row.data["restaurant_id"] or not allowed(self.profile, row.data)):
                continue
            item = self.item(row.data)
            if filters.veg and item.veg_type != "veg":
                continue
            if filters.jain and (not item.jain_friendly or item.veg_type != "veg"):
                continue
            if filters.max_price and item.price > filters.max_price:
                continue
            if filters.max_eta and item.eta_minutes > filters.max_eta:
                continue
            if not filters.min_spice <= item.spice_level <= filters.max_spice:
                continue
            if set(filters.exclude).intersection(item.allergens):
                continue
            if all(word in item.name.casefold() for word in words):
                yield item

    def recommendations(self, candidates):
        # Count a dish once per delivered order, irrespective of party size.
        history = select(Order.snapshot).where(
            Order.owner == self.user.id, Order.cancelled.is_(False),
            Order.placed <= int(time.time()) - DELIVERY_SECONDS
        ).order_by(Order.placed.desc(), Order.id).limit(30)
        counts, cuisines, spice = Counter(), Counter(), Counter()
        for snapshot in self.session.scalars(history):
            for line in snapshot["items"]:
                restaurant = self.local.get(line["restaurant_id"])
                if restaurant:
                    counts[line["id"]] += 1
                    cuisines[restaurant["cuisine"]] += 1
                    spice[line["spice_level"]] += 1
        preferred = cuisines.most_common(1)[0][0] if cuisines else None
        heat = spice.most_common(1)[0][0] if spice else None
        period, matches = meal_period(datetime.now(IST).hour)

        def timely(item):
            return any(term in item.name.casefold() for term in matches)

        def rank(item):
            restaurant = self.local[item.restaurant_id]
            score = (item.rating + 0.4 * restaurant["rating"] - item.eta_minutes / 40
                     - item.price / 1000 + 0.35 * (restaurant["cuisine"] == preferred)
                     + 0.2 * (item.spice_level == heat) + 0.55 * timely(item))
            return (-counts[item.id], -score, item.id)

        picks = []
        ranked = sorted((i for i in candidates if i.price <= self.profile.budget), key=rank)
        # Keep familiar dishes first, then offer different kitchens when possible.
        kitchens = set()
        while ranked and len(picks) < 3:
            item = next((i for i in ranked if counts[i.id] or i.restaurant_id not in kitchens), ranked[0])
            kitchens.add(item.restaurant_id)
            name = item.name.partition(" (")[0]
            ranked = [i for i in ranked if i.name.partition(" (")[0] != name]
            restaurant = self.local[item.restaurant_id]
            if counts[item.id]:
                reason = "Ordered before"
            elif timely(item):
                reason = period + " pick"
            elif restaurant["cuisine"] == preferred:
                reason = f"Your taste for {preferred}"
            elif item.eta_minutes <= 25:
                reason = "Quick delivery"
            else:
                reason = "Top pick"
            picks.append(Pick(**item.model_dump(), restaurant=restaurant["name"],
                              reason=reason, past_orders=counts[item.id]))
        return picks

    def search(self, filters, recommend=False):
        restaurants = {
            rid: r for rid, r in self.local.items()
            if r["is_open"] and r["rating"] >= filters.min_rating
            and filters.cuisine.casefold() in r["cuisine"].casefold()
            and (not filters.restaurant_id or rid == filters.restaurant_id)
            and (not filters.restaurant or r["name"].casefold() == filters.restaurant.casefold())
        }
        query = select(Dish).where(Dish.restaurant_id.in_(restaurants.keys()))
        matches = defaultdict(list)
        for item in self.eligible(self.session.scalars(query), filters):
            matches[item.restaurant_id].append(item)
        results = [Listing(**restaurants[rid], min_price=min(i.price for i in items),
                           eta_minutes=min(i.eta_minutes for i in items))
                   for rid, items in matches.items()]
        picks = self.recommendations(i for items in matches.values() for i in items) if recommend else []
        return Results(restaurants=sorted(results, key=lambda r: (-r.rating, r.id)), recommendations=picks)

    def cart(self, quantities=None):
        if quantities is None:
            quantities = self.user.cart
        lines = []
        dishes = {d.id:d for d in self.session.scalars(select(Dish).where(Dish.id.in_(quantities)))} if quantities else {}
        for dish_id, count in sorted(quantities.items()):
            row = dishes.get(dish_id)
            if (not row or not approved(row, DISHES) or row.restaurant_id != row.data["restaurant_id"]
                    or not allowed(self.profile, row.data)):
                raise Rejected("Dish unavailable or conflicts with your diet or allergens")
            lines.append(Line(**self.item(row.data).model_dump(), quantity=count))
        if len({line.restaurant_id for line in lines}) > 1:
            raise Rejected("Choose one restaurant per cart")
        return Cart(items=lines, total=sum(i.price*i.quantity for i in lines),
                    eta_minutes=max((i.eta_minutes for i in lines), default=0))

    def close_group(self):
        link = self.session.get(GroupLink, self.user.id)
        if link:
            self.session.delete(link)

    def reset_order(self):
        self.close_group()
        self.user.preview = None
        if self.context:
            self.context.rules = {}
            self.context.order_budget = None

    def edit(self, edit: Edit):
        quantities = dict(self.user.cart)
        key = edit.dish_id
        if edit.operation == "swap":
            if edit.replace_id not in quantities:
                raise Rejected("Select a cart item to replace")
            if edit.expected_quantity is not None and quantities != {edit.replace_id: edit.expected_quantity}:
                raise Rejected("Your cart changed. Review the new quantity first.")
            del quantities[edit.replace_id]
        if edit.operation == "remove" or (edit.operation == "set" and not edit.quantity):
            quantities.pop(key, None)
        else:
            previous = 0 if edit.operation == "set" else quantities.get(key, 0)
            if not edit.quantity or previous + edit.quantity > 100:
                raise Rejected("Quantity must be between 1 and 100")
            quantities[key] = previous + edit.quantity
        result = self.cart(quantities)
        if edit.expected_price is not None and not any(
            line.id == key and line.price == edit.expected_price for line in result.items
        ):
            raise Rejected("That price changed. Refresh your recommendations.")
        rules = self.context.rules if self.context else {}
        cap = min(self.profile.budget, rules.get("cap", self.profile.budget), edit.max_total or self.profile.budget)
        if result.total > cap:
            raise Rejected("Over budget. Revise the budget or choose a cheaper cart.")
        conditions = edit.conditions or Filters()
        veg = rules.get("veg", False) or conditions.veg
        jain = rules.get("jain", False) or conditions.jain
        exclude = set(rules.get("exclude", [])) | set(conditions.exclude)
        eta = min(rules.get("eta",1440), conditions.max_eta or 1440)
        if any((veg or jain) and line.veg_type != "veg" or jain and not line.jain_friendly
               or exclude.intersection(line.allergens) or line.eta_minutes > eta for line in result.items):
            raise Rejected("The cart conflicts with the current order requirements.")
        if quantities and (edit.conditions or edit.max_total):
            if self.context is None:
                self.context = Conversation(owner=self.user.id)
                self.session.add(self.context)
            self.context.rules = dict(veg=veg, jain=jain, exclude=sorted(exclude), cap=cap, eta=eta)
        if not quantities:
            self.reset_order()
        elif edit.operation == "swap":
            self.close_group()
        self.user.cart = quantities
        self.user.preview = None
        return result

    def preview(self, approved_id=None):
        cart = self.cart()
        rules = self.context.rules if self.context else {}
        if (not cart.items or cart.total > min(self.profile.budget,rules.get("cap",self.profile.budget))
                or cart.eta_minutes > rules.get("eta",1440)):
            raise Rejected("An eligible nonempty cart within budget is required")
        if approved_id is not None:
            first = self.user.preview
            if not first or not first["requires_second_confirmation"] or (
                first["confirmation_id"] != approved_id or time.time() >= first["expires_at"]
                or Cart.model_validate(first) != cart
            ):
                raise Rejected("A matching first approval is required")
        quote = Preview(**cart.model_dump(), confirmation_id=secrets.token_urlsafe(32),
                        expires_at=int(time.time()) + 300,
                        requires_second_confirmation=cart.total > 2000 and approved_id is None)
        self.user.preview = quote.model_dump()
        return quote

    def place(self, checkout: Checkout):
        quote = self.user.preview
        now = int(time.time())
        if not quote or quote["confirmation_id"] != checkout.confirmation_id or now >= quote["expires_at"]:
            raise Rejected("Invalid or expired confirmation. Preview the cart again.")
        cart = self.cart()
        if cart.model_dump() != Cart.model_validate(quote).model_dump() or cart.total > self.profile.budget:
            raise Rejected("Cart changed. Preview again.")
        if quote["requires_second_confirmation"]:
            raise Rejected("After first approval call preview_order with approved_id, then ask again")
        if cart.total > 2000 and not checkout.second_confirmation:
            raise Rejected("Ask again for explicit confirmation of the total above ₹2,000")
        order = Order(owner=self.user.id, placed=now,
                      snapshot={**cart.model_dump(), "address": self.profile.address})
        self.session.add(order)
        self.session.flush()
        self.reset_order()
        self.user.cart = {}
        self.user.preview = None
        return self.track(order.id)

    def track(self, order_id, cancel=False):
        order = self.session.scalar(select(Order).where(Order.id == order_id, Order.owner == self.user.id))
        if not order:
            raise Rejected("Order not found")
        if cancel and not order.cancelled:
            if receipt(order).status not in ("PLACED", "ACCEPTED"):
                raise Rejected("Preparation has already begun")
            order.cancelled = True
        return receipt(order)
