import pytest

from evaluation.score import check, stats, usd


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
