import time
import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from twiggy.api import build
from twiggy.commerce import meal_period
from twiggy.db import GroupLink, Settings, database, initialize, transaction


def production_settings(**changes):
    values = dict(database_url="postgresql://localhost/test",production=True,
                  neon_auth_base_url="https://auth.example.org",gemini_api_key="test",elevenlabs_api_key="test")
    return Settings(_env_file=None, **{**values, **changes})


def application(tmp_path, **changes):
    settings = Settings(_env_file=None, database_url=f"sqlite:///{tmp_path}/release.sqlite", **changes)
    if changes.get("production"):
        with patch("twiggy.api.database",return_value=database(settings.database_url)):
            app = build(production_settings(**changes))
    else:
        app = build(settings)
    initialize(app.state.engine)
    return app


@pytest.mark.parametrize("bad", [
    {"database_url":"sqlite://"}, {"gemini_api_key":""}, {"elevenlabs_api_key":""},
    {"neon_auth_base_url":"http://invalid"}, {"mcp_url":"https://wrong.example.org/mcp"},
    {"enable_eval":True,"eval_per_minute":0}
])
def test_production_misconfiguration(bad):
    with pytest.raises(ValueError):
        build(production_settings(public_api_origin="https://api.example.org",web_origin="https://app.example.org",**bad))


def test_probe_requires_seed(tmp_path):
    app = build(Settings(_env_file=None,database_url=f"sqlite:///{tmp_path}/probe.db"))
    with TestClient(app) as c:
        assert c.get("/health").status_code==200
        assert c.get("/ready").status_code==503
        initialize(app.state.engine)
        assert c.get("/ready").json()=={"status":"ready"}


def test_operational_events_do_not_log_user_data(tmp_path,monkeypatch):
    from twiggy.telemetry import logger, observer
    records = []
    monkeypatch.setattr(logger,"info",lambda raw:records.append(json.loads(raw)))
    with TestClient(application(tmp_path)) as c:
        h = user(c)
        response = c.get("/api/orders/private-order-id?secret=neverlog",headers=h)
        assert response.status_code==409
        record = records[-1]
        assert record["route"]=="/api/orders/{order_id}"
        assert record["request_id"]==response.headers["X-Request-ID"]
        assert record["status"]==409 and record["ms"]>=0
    observer(None)("model",dict(model="example",attempt=2,fallback=True,message="neverlog"),time.perf_counter())
    assert records[-1]["fallback"] is True
    assert not any(secret in str(records) for secret in ("tg_","Private street","private-order-id","neverlog"))


def user(c, **extra):
    data = dict(city="Bengaluru", diet="veg", budget=1200, address="Private street")
    data.update(extra)
    token = c.post("/api/eval/token", json=data).raise_for_status().json()["token"]
    return {"Authorization":"Bearer "+token}


def test_production_ingress(tmp_path):
    with pytest.raises(ValueError):
        application(tmp_path,production=True)
    app = application(tmp_path, production=True,public_api_origin="https://api.example.org",web_origin="https://app.example.org")
    with TestClient(app,base_url="https://api.example.org") as c:
        assert c.get("/docs").status_code != 200
        assert c.get("/api/cart",headers={"Host":"other.org"}).status_code == 400
        assert c.get("/api/cart",headers={"Origin":"https://other.org"}).status_code == 403
        response = c.post("/api/eval/token",json=dict(city="Delhi",diet="jain"))
        assert response.status_code == 404
        assert "no-store" in response.headers["cache-control"]
        assert "strict-transport-security" in response.headers
        assert c.post("/api/chat", content=b"a"*33000).status_code == 413
        assert c.post("/api/chat", content=iter([b"a"*17000,b"b"*17000])).status_code == 413


def test_limits_are_scoped_and_tokens_revocable(tmp_path):
    with TestClient(application(tmp_path,chat_per_minute=0,voice_per_minute=0,eval_per_minute=1)) as c:
        headers = user(c)
        assert c.post("/api/eval/token",json=dict(city="Delhi",diet="veg")).status_code == 429
        for route in ("chat","voice/reply","voice/transcribe"):
            r = c.post("/api/"+route,headers=headers,json={"message":"hello"})
            assert r.status_code == 429 and r.headers["retry-after"]
        assert c.get("/api/cart",headers=headers).is_success
        assert c.delete("/api/session",headers=headers).is_success
        assert c.get("/api/cart",headers=headers).status_code == 401
        assert c.post("/mcp",headers=headers).status_code == 401


def test_public_mcp_origin_and_host(tmp_path):
    app = application(tmp_path, production=True, enable_eval=True,
                      public_api_origin="https://api.example.org", web_origin="https://app.example.org")
    with TestClient(app,base_url="https://api.example.org") as client:
        headers = {**user(client), "Origin":"https://app.example.org",
                   "Accept":"application/json, text/event-stream"}
        request = {"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}
        assert client.post("/mcp",json=request,headers={**headers,"Origin":"https://wrong.example.org"}).status_code == 403
        tools = client.post("/mcp",json=request,headers=headers).raise_for_status().json()
        assert len(tools["result"]["tools"]) == 8
        assert client.post("/api/group/menu",json={"invite":"private"},headers=headers).status_code == 422
        assert "private" not in client.post("/api/group/menu",json={"invite":"private"},headers=headers).text


def test_group_order_isolation_expiry_and_approval(tmp_path):
    app = application(tmp_path)
    with TestClient(app) as c:
        host, visitor = user(c,allergens=["peanut"]), user(c,allergens=["gluten"])
        def share():
            return {"invite":c.post("/api/group",headers=host).raise_for_status().json()["invite"]}
        def menu(key):
            return c.post("/api/group/menu",headers=visitor,json=key)
        assert c.post("/api/group",headers=host).status_code == 409
        c.post("/api/cart",headers=host,json={"dish_id":"D0001"}).raise_for_status()
        old, key = share(), share()
        assert menu(old).status_code == 404
        assert c.post("/api/group/menu",json=key).status_code == 401
        assert c.post("/api/group/menu",headers=host,json=key).status_code == 409
        assert c.get("/api/cart",headers={"Authorization":"Bearer "+key["invite"]}).status_code == 401
        result = menu(key)
        assert all(k not in result.text for k in ("Private street","owner","profile","confirmation_id","tg_"))
        assert all(set(d["allergens"]).isdisjoint({"gluten","peanut"}) for d in result.json()["dishes"])
        quote = c.post("/api/orders/preview",headers=host).json()
        def add(**fields):
            return c.post("/api/group/add",headers=visitor,json={**key,"dish_id":"D0001",
                          "expected_price":343,"quantity":1,**fields})
        for fields in ({"dish_id":"D0003"},{"dish_id":"D2114"},{"expected_price":1},{"quantity":3}):
            assert add(**fields).status_code == 409
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _:add().status_code,range(2))) == [200,200]
        assert add().status_code == 409
        assert c.get("/api/cart",headers=visitor).json()["total"] == 0
        assert c.get("/api/group",headers=host).json()["cart"]["total"] == 1029
        assert c.post("/api/orders",headers=host,json={"confirmation_id":quote["confirmation_id"]}).status_code == 409
        assert c.delete("/api/group",headers=host).is_success
        assert menu(key).status_code == 404
        c.post("/api/cart",headers=host,json={"operation":"set","dish_id":"D0001","quantity":1}).raise_for_status()
        key = share()
        with transaction(app.state.engine) as db:
            link = db.scalar(select(GroupLink))
            assert key["invite"] != link.digest
            link.expires = int(time.time()) - 1
        assert menu(key).status_code == 404
        key = share()
        fresh = c.post("/api/orders/preview",headers=host).json()
        assert c.post("/api/orders",headers=host,json={"confirmation_id":fresh["confirmation_id"]}).is_success
        assert menu(key).status_code == 404


def test_time_suggestions(tmp_path,monkeypatch):
    from datetime import datetime
    from twiggy import commerce
    assert [meal_period(h)[0] for h in (4,5,11,16,19,23)] == [
        "Late night","Breakfast","Lunch","Evening snack","Dinner","Late night"]
    with TestClient(application(tmp_path)) as c:
        user(c,allergens=["peanut"])
        with transaction(c.app.state.engine) as db:
            from twiggy.db import Account
            from twiggy.models import Filters
            shop = commerce.Commerce(db, db.scalar(select(Account.id)))
            def ranked(hour):
                class LocalClock:
                    @staticmethod
                    def now(tz):
                        return datetime(2026,1,1,hour,tzinfo=tz)
                monkeypatch.setattr(commerce,"datetime",LocalClock)
                return shop.search(Filters(),recommend=True).recommendations
            morning, evening = ranked(8), ranked(17)
            assert any(d.reason=="Breakfast pick" for d in morning)
            assert any(d.reason=="Evening snack pick" for d in evening)
            assert [d.id for d in morning] != [d.id for d in evening]
            assert all(d.veg_type=="veg" and "peanut" not in d.allergens for d in morning+evening)
