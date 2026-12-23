"""Run with the project venv from the repository root."""
import threading
import uvicorn
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import logging

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twiggy.db import Settings, initialize
from twiggy.api import build


def run(tmp):
    logging.disable(logging.WARNING)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    url = "sqlite:///" + (tmp/"test.sqlite").as_posix()
    app = build(Settings(database_url=url, production=False, enable_eval=True,
                         mcp_url=base+"/mcp", gemini_api_key="", elevenlabs_api_key=""))
    initialize(app.state.engine)
    server = uvicorn.Server(uvicorn.Config(app,port=port,log_level="error"))
    worker = threading.Thread(target=server.run,daemon=True)
    worker.start()
    try:
        with httpx.Client(base_url=base, trust_env=False) as client:
            for _ in range(120):
                if server.started:
                    assert client.get("/mcp").status_code == 401
                    break
                time.sleep(.15)
            else:
                raise RuntimeError("Local test server failed to start")
            token = client.post("/api/eval/token", json=dict(diet="veg", city="Bengaluru", budget=500,
                                                            allergens=["peanut"])).raise_for_status().json()["token"]
            config = tmp / "config.json"
            config.write_text(json.dumps({"mcpServers":{"twiggy":{"type":"streamable-http", "url":base+"/mcp",
                          "headers":{"Authorization":"Bearer "+token}}}}), encoding="utf8")
            def invoke(name=None, **args):
                cmd = [shutil.which("npx.cmd" if os.name=="nt" else "npx"), "--offline", "--yes",
                       "--package=node@24.22.1","--package=@modelcontextprotocol/inspector@2.20.0",
                       "inspector","--cli","--config",str(config),"--server","twiggy",
                       "--method","tools/call" if name else "tools/list"]
                if name:
                    cmd += ["--tool-name",name]
                for key,value in args.items():
                    cmd += ["--tool-arg",f"{key}={value}"]
                res = subprocess.run(cmd, capture_output=True, encoding="utf8", timeout=45, cwd=tmp)
                try:
                    result = json.loads(res.stdout)
                except ValueError:
                    print((res.stderr + res.stdout).replace(token,"[redacted]")[:400])
                    raise RuntimeError("Inspector did not return JSON") from None
                print(name or "tools/list", "rejected" if result.get("isError") else "ok",flush=True)
                if name:
                    if result.get("isError"):
                        return None
                    return result.get("structuredContent") or json.loads(result["content"][0]["text"])
                return result["tools"]
            listed = invoke()
            assert {t["name"] for t in listed} == {"search_restaurants","get_menu","view_cart","add_to_cart",
                                                   "preview_order","place_order","track_order","cancel_order"}
            assert all(t.get("inputSchema") and t.get("outputSchema") for t in listed)
            found = invoke("search_restaurants")
            assert "description" not in str(found) and any(r["id"]=="R007" for r in found["restaurants"])
            assert any(d["id"]=="D0001" for d in invoke("get_menu", restaurant_id="R001")["dishes"])
            assert invoke("add_to_cart",dish_id="D0001")["total"] == 343
            assert invoke("view_cart")["total"] == 343
            assert invoke("place_order",confirmation_id="invalid") is None
            quote = invoke("preview_order")
            assert quote["total"] == 343
            # Scripted approval in a disposable simulated account.
            receipt = invoke("place_order", confirmation_id=quote["confirmation_id"])
            assert invoke("place_order", confirmation_id=quote["confirmation_id"]) is None
            assert invoke("track_order",order_id=receipt["order_id"])["status"] in ("PLACED","ACCEPTED")
            assert invoke("cancel_order",order_id=receipt["order_id"])["status"] == "CANCELLED"
            print("PASS: all eight tools, bearer, schemas, invalid ID and replay")
    finally:
        server.should_exit = True
        worker.join(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
