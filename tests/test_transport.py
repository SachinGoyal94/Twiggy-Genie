"""Exercise the real loopback transport when inference outlasts an idle MCP connection."""
import asyncio
import socket
import threading

import httpx
import uvicorn

from twiggy import agent
from twiggy.api import build
from twiggy.db import Settings, initialize


def test_slow_inference_after_cart_read(tmp_path,monkeypatch):
    seen = asyncio.Event()

    async def slow_parse(*args):
        await asyncio.wait_for(seen.wait(),5)
        await asyncio.sleep(2.5)
        return agent.Intent(action="find",dish="chicken biryani",quantity=2)

    monkeypatch.setattr(agent,"interpret",slow_parse)

    async def run(sock):
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        settings = Settings(_env_file=None, database_url="sqlite:///"+(tmp_path/"slow.db").as_posix(),
                            mcp_url=base+"/mcp",gemini_api_key="")
        app = build(settings)
        initialize(app.state.engine)
        tools = []

        def observe(kind, fields, start):
            if kind=="tool":
                tools.append(fields["name"])
                if fields["name"]=="view_cart":
                    seen.set()

        app.state.observe = observe
        server = uvicorn.Server(uvicorn.Config(app,log_config=None,access_log=False,timeout_keep_alive=2))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError("Test API failed to start")
                await asyncio.sleep(.05)
            async with httpx.AsyncClient(base_url=base,trust_env=False,timeout=20) as client:
                profile = dict(diet="nonveg",city="Chennai",allergens=[])
                session = await client.post("/api/eval/token",json=profile)
                client.headers["Authorization"]="Bearer "+session.raise_for_status().json()["token"]
                r = await client.post("/api/chat",json={"message":"chicken biryani for two"})
                assert r.raise_for_status().json()["confirm"]
                assert tools==["view_cart","search_restaurants","add_to_cart","preview_order"]
                assert (await client.get("/api/cart")).json()["items"][0]["quantity"]==2
                assert (await client.get("/api/orders")).json()==[]
        finally:
            server.should_exit=True
            await task

    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        asyncio.run(run(sock))


def test_waiting_mcp_transaction_does_not_freeze_health_probe(tmp_path, monkeypatch):
    from twiggy.commerce import Commerce

    started = threading.Event()
    released = threading.Event()
    original = Commerce.cart

    def waiting(store):
        started.set()
        if not released.wait(timeout=4):
            raise RuntimeError("The event loop could not release the simulated row lock")
        return original(store)

    monkeypatch.setattr(Commerce, "cart", waiting)
    app = build(Settings(_env_file=None, database_url="sqlite:///"+(tmp_path/"busy.db").as_posix()))
    initialize(app.state.engine)

    async def scenario():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:8000") as client:
                profile = dict(city="Bengaluru", diet="veg", allergens=[], budget=500)
                token = (await client.post("/api/eval/token", json=profile)).json()["token"]
                headers = {"Authorization": "Bearer "+token, "Accept": "application/json, text/event-stream"}
                body = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name="view_cart", arguments={}))
                task = asyncio.create_task(client.post("/mcp", headers=headers, json=body))
                try:
                    assert await asyncio.to_thread(started.wait, 3)
                    probe = await asyncio.wait_for(client.get("/health"), timeout=2)
                    assert probe.status_code == 200
                finally:
                    released.set()
                result = (await task).raise_for_status().json()["result"]
                assert not result.get("isError")
                assert result["structuredContent"]["total"] == 0

    asyncio.run(scenario())
