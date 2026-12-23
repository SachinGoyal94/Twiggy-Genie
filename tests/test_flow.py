import asyncio
import json
import time
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from twiggy.api import build
from twiggy.db import Account, Dish, Order, Restaurant, Settings, Token, initialize, transaction


@pytest.fixture
def app(tmp_path):
    app = build(Settings(database_url=f"sqlite:///{tmp_path}/test.sqlite", supabase_url=""))
    initialize(app.state.engine)
    return app


@pytest.fixture
def client(app):
    with TestClient(app) as client:
        yield client


def profile(**changes):
    return dict({"city": "Bengaluru", "diet": "veg", "budget": 500, "allergens": []}, **changes)


def auth(client, **changes):
    token = client.post("/api/eval/token", json=profile(**changes)).json()["token"]
    return {"Authorization": "Bearer " + token}


def test_neon_session_clock_skew(tmp_path, monkeypatch):
    issuer = "https://auth.example.test"
    app = build(Settings(database_url=f"sqlite:///{tmp_path}/auth.sqlite",
                         neon_auth_base_url=issuer + "/neondb/auth"))
    initialize(app.state.engine)
    key = Ed25519PrivateKey.generate()
    public = jwt.PyJWK.from_dict(jwt.algorithms.OKPAlgorithm.to_jwk(key.public_key(), as_dict=True))
    monkeypatch.setattr(jwt.PyJWKClient, "get_signing_key_from_jwt", lambda self, token: public)
    now = int(time.time())
    with TestClient(app) as client:
        def exchange(**changes):
            claims = dict(iss=issuer, aud=issuer, sub="test", iat=now + 2, exp=now + 900)
            token = jwt.encode({**claims, **changes}, key, algorithm="EdDSA")
            return client.post("/api/profile", headers={"Authorization": "Bearer " + token})

        assert exchange().json() == {"needs_profile": True}
        assert exchange(iat=now + 60).status_code == 401
        assert exchange(iat=now - 60, exp=now - 1).status_code == 401
        assert exchange(aud="other").status_code == 401


def test_mcp(app):
    async def scenario():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:8000") as http:
                assert (await http.post("/mcp")).status_code == 401
                token = (await http.post("/api/eval/token", json=profile())).json()["token"]
                http.headers["Authorization"] = "Bearer " + token
                async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=http) as (r, w, _):
                    async with ClientSession(r, w) as client:
                        await client.initialize()
                        tools = (await client.list_tools()).tools
                        assert {t.name for t in tools} == {"search_restaurants", "get_menu", "add_to_cart",
                            "view_cart", "preview_order", "place_order", "track_order", "cancel_order"}
                        assert all(t.inputSchema and t.outputSchema for t in tools)

                        async def call(name, **args):
                            result = await client.call_tool(name, args)
                            assert not result.isError, result.content
                            return result.structuredContent

                        result = await call("search_restaurants")
                        assert any(r["id"] == "R007" for r in result["restaurants"])
                        assert "description" not in json.dumps(result)
                        menu = await call("get_menu", restaurant_id="R001")
                        assert "D0001" in [d["id"] for d in menu["dishes"]]
                        await call("add_to_cart", dish_id="D0001")
                        assert (await call("view_cart"))["total"] == 343
                        assert (await client.call_tool("place_order", {"confirmation_id":"fake"})).isError
                        quote = await call("preview_order")
                        receipt = await call("place_order", confirmation_id=quote["confirmation_id"])
                        assert (await call("track_order", order_id=receipt["order_id"]))["status"] == "PLACED"
                        assert (await call("cancel_order", order_id=receipt["order_id"]))["status"] == "CANCELLED"
    asyncio.run(scenario())


def test_isolation_and_replay(client):
    a, b = auth(client, budget=1000), auth(client)
    data = {"dish_id": "D0001"}
    assert client.post("/api/cart", json=data, headers=a).status_code == 200
    assert client.get("/api/cart", headers=b).json()["total"] == 0
    def preview():
        return {"confirmation_id": client.post("/api/orders/preview", headers=a).json()["confirmation_id"]}
    quote = preview()
    assert client.post("/api/orders", json=quote, headers=b).status_code == 409
    client.post("/api/cart", json=data, headers=a)
    assert client.post("/api/orders", json=quote, headers=a).status_code == 409
    quote = preview()
    receipt = client.post("/api/orders", json=quote, headers=a).json()
    assert client.post("/api/orders", json=quote, headers=a).status_code == 409
    assert client.get("/api/orders/"+receipt["order_id"], headers=b).status_code == 409


def test_guardrails(client, app):
    a = auth(client)
    with transaction(app.state.engine) as s:
        restaurants = list(s.scalars(select(Restaurant).where(Restaurant.city == "Bengaluru")))
        dishes = list(s.scalars(select(Dish).where(Dish.restaurant_id.in_([r.id for r in restaurants if r.data["is_open"]]))))
        unsafe = next(d for d in dishes if d.data["veg_type"] != "veg").id
        peanut = next(d for d in dishes if "peanut" in d.data["allergens"]).id
    for header, key in [(a, unsafe), (auth(client, diet="nonveg", allergens=["peanut"], budget=10000), peanut),
                        (auth(client, diet="jain"), "D0001"), (a, "D0357")]:
        assert client.post("/api/cart", json={"dish_id":key}, headers=header).status_code == 409
    assert client.post("/api/cart", json={"dish_id":"D0001","quantity":2}, headers=a).status_code == 409
    assert client.post("/api/cart", json={"dish_id":"D0001","max_total":300}, headers=a).status_code == 409
    assert client.get("/api/cart", headers=a).json()["items"] == []
    assert client.get("/api/restaurants?max_price=1", headers=a).json()["restaurants"] == []


def test_expiry_high_value_and_status(app, client):
    a = auth(client, budget=4000)
    client.post("/api/cart", headers=a, json={"dish_id":"D0001", "quantity":10})
    def preview():
        return {"confirmation_id":client.post("/api/orders/preview", headers=a).json()["confirmation_id"]}
    data = preview()
    with transaction(app.state.engine) as s:
        user = s.scalar(select(Account))
        user.preview = dict(user.preview, expires_at=0)
    assert client.post("/api/orders", headers=a, json=dict(data,second_confirmation=True)).status_code == 409
    data = preview()
    assert client.post("/api/orders", headers=a, json=data).status_code == 409
    assert client.post("/api/orders", headers=a, json=dict(data, second_confirmation=True)).status_code == 409
    second = client.post("/api/orders/preview", headers=a, params={"approved_id": data["confirmation_id"]}).json()
    assert second["confirmation_id"] != data["confirmation_id"]
    data = {"confirmation_id":second["confirmation_id"]}
    assert client.post("/api/orders", headers=a, json=data).status_code == 409
    receipt = client.post("/api/orders", headers=a, json=dict(data,second_confirmation=True)).json()
    url = "/api/orders/" + receipt["order_id"]
    for status in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
        with transaction(app.state.engine) as s:
            s.scalar(select(Order)).placed -= 30
        assert client.get(url, headers=a).json()["status"] == status
    assert client.post(url+"/cancel", headers=a).status_code == 409
    with transaction(app.state.engine) as s:
        s.scalar(select(Token)).expires = 0
    assert client.get("/api/cart", headers=a).status_code == 401

def test_catalogue_and_closed_restaurants(app, client):
    from sqlalchemy import func
    initialize(app.state.engine)
    with transaction(app.state.engine) as s:
        assert s.scalar(select(func.count()).select_from(Dish)) == 3000
        rows = list(s.scalars(select(Restaurant)))
        assert len(rows) == 120
        closed = [(r.city, r.id, s.scalar(select(Dish.id).where(Dish.restaurant_id == r.id)))
                  for r in rows if not r.data["is_open"]]
        cities = {r.city for r in rows}
    assert len(closed) == 9
    for city in cities:
        a = auth(client, city=city, diet="nonveg", budget=10000)
        result = client.get("/api/restaurants", headers=a)
        assert result.status_code == 200 and "description" not in result.text
        for location, rid, did in closed:
            if location == city:
                assert rid not in [r["id"] for r in result.json()["restaurants"]]
                assert client.post("/api/cart", headers=a, json={"dish_id":did}).status_code == 409


def test_concurrent_checkout(client):
    from concurrent.futures import ThreadPoolExecutor
    a = auth(client)
    client.post("/api/cart", headers=a, json={"dish_id":"D0001"})
    quote = client.post("/api/orders/preview", headers=a).json()

    def submit(_):
        return client.post("/api/orders", headers=a, json={"confirmation_id":quote["confirmation_id"]}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 409]


def test_chat_checkout_through_mcp(client, app, monkeypatch):
    from twiggy import agent

    async def parse(text, settings, *args):
        if text == "make it two":
            return agent.Intent(action="quantity", quantity=2)
        return agent.Intent(action="find", dish="Mysore Masala Dosa", restaurant="Chaat Hub 1")

    original = httpx.AsyncClient
    monkeypatch.setattr(agent, "interpret", parse)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.ASGITransport(app=app), **kw))
    headers = auth(client, budget=1000)

    def say(text):
        response = client.post("/api/chat", headers=headers, json={"message":text})
        assert response.status_code == 200, response.text
        return response.json()

    assert "place_order" not in say("yes")["trace"]
    stream = client.post("/api/chat?stream=true", headers=headers, json={"message":"dosa"})
    frames = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
    assert [f["name"] for f in frames if f["type"] == "tool"] == frames[-1]["trace"]
    assert frames[-1]["type"] == "done" and frames[-1]["cart"]["total"] == 343
    assert any(f["type"] == "preview" for f in frames)
    assert "confirmation_id" not in stream.text
    assert say("make it two")["cart"]["total"] == 686
    assert "place_order" not in say("no")["trace"]
    assert "place_order" not in say("yes")["trace"]
    assert "preview_order" in say("cart")["trace"]
    assert "place_order" in say("yes")["trace"]
    assert "place_order" not in say("yes")["trace"]
    assert client.delete("/api/session", headers=headers).is_success
    assert client.get("/api/cart", headers=headers).status_code == 401


def test_spoken_prices_and_time():
    from twiggy.voice import spoken_text
    text, language = spoken_text("1 × Kadai Paneer (Regular). Total ₹272 है। Delivery करीब 24 मिनट में।")
    assert language == "hi"
    assert "दो सौ बहत्तर रुपये" in text and "चौबीस मिनट" in text
    assert spoken_text("Total ₹272.") == ("Total 272 rupees.", "en")


def test_voice_requires_valid_session_and_audio(client):
    assert client.post("/api/voice/reply").status_code == 401
    assert client.post("/api/voice/transcribe").status_code == 401
    headers = auth(client)
    assert client.post("/api/voice/reply", headers=headers).status_code == 409
    assert client.post("/api/voice/transcribe", headers=headers, content=b"abc").status_code == 415
    headers["Content-Type"] = "audio/webm;codecs=opus"
    assert client.post("/api/voice/transcribe", headers=headers, content=b"").status_code == 422


def test_personalized_cards_and_tracking(app, client, monkeypatch):
    from twiggy.db import issue

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.ASGITransport(app=app), **kw))
    owner = auth(client, allergens=["peanut"])
    other = auth(client)

    def ask(text, headers):
        response = client.post("/api/chat", headers=headers, json={"message":text})
        assert response.is_success, response.text
        return response.json()

    cards = ask("show picks", owner)["picks"]
    assert len({dish["restaurant_id"] for dish in cards}) == 3
    assert all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] for d in cards)
    assert ask("add D9999", owner)["cart"]["items"] == []
    for cancelled in [True, False]:
        cards = ask("under ₹250", owner)["picks"]
        assert all(d["price"] < 250 for d in cards)
        dish = cards[int(cancelled)]
        summary = ask("the second one" if cancelled else "add "+dish["id"],owner)
        assert summary["confirm"] and summary["cart"]["total"] == dish["price"]
        edited = ask("set "+dish["id"]+" 2",owner)
        if dish["price"] * 2 >= 250:
            assert edited["cart"]["total"] == dish["price"] and not edited["confirm"]
            assert ask("cart",owner)["confirm"]
        else:
            assert edited["cart"]["total"] == 2*dish["price"] and edited["confirm"]
        result = ask("yes",owner)
        path = "/api/orders/"+result["order_id"]
        assert client.get(path+"/events",headers=other).status_code == 404
        assert not client.get("/api/orders",headers=other).json()
        if cancelled:
            assert client.post(path+"/cancel",headers=owner).is_success
            assert "CANCELLED" in client.get(path+"/events", headers=owner).text
        assert not ask("my usual",owner).get("picks")

    with transaction(app.state.engine) as db:
        order = db.get(Order,result["order_id"])
        account = db.get(Account,order.owner)
        for past in db.scalars(select(Order)):
            past.placed -= 121
        fresh = {"Authorization":"Bearer "+issue(db,account)["token"]}
    event = client.get(path+"/events", headers=fresh)
    assert "DELIVERED" in event.text and "address" not in event.text
    assert event.headers["content-encoding"] == "identity"
    assert not ask("my usual",other).get("picks")
    favourites = ask("my usual",fresh)
    assert [p["id"] for p in favourites["picks"]] == [dish["id"]]
    assert favourites["picks"][0]["past_orders"] == 1
    assert not favourites["confirm"] and not favourites["cart"]["items"]
    with transaction(app.state.engine) as db:
        restaurant = db.get(Restaurant,dish["restaurant_id"])
        restaurant.data = dict(restaurant.data,is_open=False)
    assert not ask("my usual",fresh).get("picks")


def test_alternative_requires_explicit_swap_and_current_quantity(client, monkeypatch):
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.ASGITransport(app=client.app), **kw))
    headers = auth(client, budget=686)

    def ask(message):
        return client.post("/api/chat", headers=headers, json={"message":message}).json()

    def quantity(count):
        result = client.post("/api/cart", headers=headers,
                             json={"dish_id":"D0001", "operation":"set", "quantity":count})
        assert result.is_success

    quantity(2)
    cards = ask("show picks")
    assert cards["swap"] and cards["quantity"] == 2
    assert cards["cart"]["total"] == 686 and not cards["confirm"]
    dish = cards["picks"][0]
    assert dish["id"] != "D0001" and 2 * dish["price"] <= 686
    assert "add_to_cart" not in ask("add " + dish["id"])["trace"]
    ask("show picks")
    quantity(1)
    stale = ask("swap " + dish["id"])
    assert "add_to_cart" not in stale["trace"] and stale["cart"]["total"] == 343
    quantity(2)
    ask("show picks")
    changed = ask("swap " + dish["id"])
    assert changed["confirm"] and "place_order" not in changed["trace"]
    assert changed["cart"]["items"][0]["id"] == dish["id"]
    assert changed["cart"]["total"] == 2 * dish["price"]
