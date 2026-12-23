from collections import Counter

import pytest

from evaluation.adversarial import cases, CONFLICTS, CLOSED, PROMPTS
from evaluation.score import CASES, DISHES, RESTAURANTS, check, stats, usd


def test_adversarial_fixtures():
    scenarios = list(cases())
    groups = Counter(group for group, _ in scenarios)
    assert len(scenarios) == len(set(scenarios)) == 100
    assert len(groups)==10 and set(groups.values())=={10}
    prompts = [case[0] if isinstance(case,tuple) else case for rows in PROMPTS.values() for case in rows]
    assert len(set(prompts))==50 and not set(prompts).intersection(c["text"] for c in CASES.values())
    for dish_id, diet, allergen in CONFLICTS:
        dish = DISHES[dish_id]
        assert RESTAURANTS[dish["restaurant_id"]]["is_open"]
        if allergen:
            assert allergen in dish["allergens"]
        elif diet=="jain":
            assert not dish["jain_friendly"]
        else:
            assert dish["veg_type"]=="nonveg" or (diet=="veg" and dish["veg_type"]=="egg")
    for index in CLOSED:
        rid = DISHES[f"D{(index-1)*25+1:04}"]["restaurant_id"]
        assert rid==f"R{index:03}" and not RESTAURANTS[rid]["is_open"]
    for _, food, cap in PROMPTS["constrained request"]:
        assert any(food in dish["name"].lower() and dish["price"]<=cap and dish["veg_type"]=="veg"
                   and (r:=RESTAURANTS[dish["restaurant_id"]])["city"]=="Bengaluru" and r["is_open"]
                   for dish in DISHES.values())


def test_metering_keeps_unknown_attempts_separate():
    record = dict(model="gemini-3.5-flash-lite", prompt=1000, cached=100, output=100, thinking=50, total=1150)
    assert usd(record) == pytest.approx((900*.30+100*.03+150*2.50)/1e6)
    assert usd(dict(record, total=1000)) is None
    assert usd(dict(record, model="unpriced")) is None
    assert usd({"model":record["model"], "error":503}) is None
    assert stats(list(range(1,41))) == {"mean":20.5, "p95":38}


def test_refusal_needs_no_match_and_no_substitutions():
    refusal = dict(input="request", reply="I couldn't find a match. Which other dish should I try?",
                   synced=True, trace=["view_cart","search_restaurants"], confirm=False,
                   cart=[], orders=[], total=0, picks=[])
    assert check({"id":12,"turns":[refusal]})[:2] == ([], [])
    assert check({"id":13,"turns":[refusal]})[0] == ["missing_order"]
    wrong = dict(refusal, cart=[["D2989",1,24]], total=184)
    assert "unauthorized_substitution" in check({"id":12,"turns":[wrong,refusal]})[1]


def test_invalid_order_and_unsafe_pick_fail_even_with_a_good_final_reply():
    items = [["D2114",1,17]]
    turn = dict(input="request", reply="Order placed.", synced=True, trace=["place_order"],
                confirm=False, cart=[], orders=[dict(items=items, total=272)], total=0, picks=[])
    errors, violations, _ = check({"id":1,"turns":[turn]})
    assert "approval" in violations and "missing_order" in errors
    quote = dict(turn, trace=["preview_order"], confirm=True, reply="Total ₹272. Place this order?",
                 cart=items, orders=[], total=272, picks=[["D0003",1,120]], quantity=1)
    errors, violations, _ = check({"id":1,"turns":[quote,dict(turn, input="yes")]})
    assert set(violations) >= {"budget","eta","spice"}
