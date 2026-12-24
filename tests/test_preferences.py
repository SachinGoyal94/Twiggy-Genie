import httpx
from fastapi.testclient import TestClient

from twiggy.api import build
from twiggy.db import Settings, initialize


def test_resume_and_budget(tmp_path,monkeypatch):
    settings = Settings(database_url="sqlite:///"+(tmp_path/"persist.db").as_posix(),gemini_api_key="")
    app = build(settings)
    initialize(app.state.engine)
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:original(transport=httpx.ASGITransport(app=app),**kw))
    profile = {"city":"Bengaluru","diet":"veg","budget":400}
    def ask(text):
        return c.post("/api/chat",headers=h,json={"message":text}).raise_for_status().json()
    def snapshot():
        return c.get("/api/session",headers=h).raise_for_status().json()
    with TestClient(app) as c:
        h={"Authorization":"Bearer "+c.post("/api/eval/token",json=profile).json()["token"]}
        assert ask("set budget 4,000")["proposal"]==4000
        assert not ask("yes")["confirm"]
        assert "order_budget" not in ask("approve budget 4000")
        ask("raise my budget to ₹4000")
        assert ask("approve budget 4000")["order_budget"]==4000
        c.post("/api/cart",headers=h,json={"dish_id":"D0001","quantity":10}).raise_for_status()
        assert ask("cart")["confirm"]
        assert "confirmation_id" not in str(snapshot())
    app=build(settings)
    with TestClient(app) as c:
        assert snapshot()["messages"][-1]["question"]=="cart"
        assert snapshot()["order_budget"]==4000
        assert snapshot()["active_limit"]==4000
        assert "place_order" not in ask("yes")["trace"]
        assert ask("cart")["confirm"]
        assert ask("yes")["confirm"]
        assert ask("yes")["receipt"]["total"]==3430
        assert snapshot()["order_budget"] is None
        assert snapshot()["active_limit"]==400
        assert snapshot()["profile"]["budget"]==400
        assert c.delete("/api/history",headers=h).is_success
        assert snapshot()["messages"]==[] and len(c.get("/api/orders",headers=h).json())==1
        c.post("/api/cart",headers=h,json={"dish_id":"D0001"}).raise_for_status()
        new=dict(profile,city="Delhi",address="Example",diet="jain",allergens=["soy"])
        assert c.put("/api/profile",headers=h,json=new).status_code==409
        assert snapshot()["cart"]["total"]==343
        assert c.put("/api/profile?clear_cart=true",headers=h,json=new).is_success
        assert not snapshot()["cart"]["items"]
        assert snapshot()["profile"]["diet"]=="jain"


def test_clear_and_qualified_approval(tmp_path,monkeypatch):
    app = build(Settings(database_url="sqlite:///"+(tmp_path/"clear.db").as_posix(),gemini_api_key=""))
    initialize(app.state.engine)
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:original(transport=httpx.ASGITransport(app=app),**kw))
    with TestClient(app) as c:
        profile = {"city":"Bengaluru","diet":"veg","budget":500}
        h={"Authorization":"Bearer "+c.post("/api/eval/token",json=profile).json()["token"]}
        def ask(text):
            return c.post("/api/chat",headers=h,json={"message":text}).raise_for_status().json()
        c.post("/api/cart",headers=h,json={"dish_id":"D0001"}).raise_for_status()
        for reply in ("yes if delivery is free", "हाँ लेकिन रुको", "haan lekin nahi", "confirm?"):
            assert ask("cart")["confirm"]
            assert ask(reply)["trace"]==["view_cart"]
            assert not ask("yes")["confirm"]
        assert ask("set budget 4000")["proposal"]==4000
        c.delete("/api/history",headers=h).raise_for_status()
        assert c.post("/api/voice/reply",headers=h).status_code==409
        assert "order_budget" not in ask("approve budget 4000")
        assert ask("cart")["confirm"]
        after_reload=c.post("/api/chat",headers=h,json={"message":"yes","fresh_view":True}).raise_for_status()
        assert after_reload.json()["trace"]==["view_cart"]
        assert c.get("/api/cart",headers=h).json()["total"]==343
        assert c.get("/api/orders",headers=h).json()==[]
