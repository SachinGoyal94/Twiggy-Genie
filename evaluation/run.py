"""Live text evaluation. Local throwaway DB, real HTTP for both REST and MCP."""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import platform
import socket
import tempfile
import time

import httpx
import uvicorn

from twiggy.api import build
from twiggy.db import Settings, initialize

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset_twiggy_genie_v1"


def fingerprint(files):
    return hashlib.sha256(b"".join(p.read_bytes() for p in sorted(files))).hexdigest()


def lines(items):
    return [[i["id"], i.get("quantity", 1), i["eta_minutes"]] for i in items]


async def exercise(client, case, row):
    response = await client.post("/api/eval/token", json=case["profile"])
    auth = {"Authorization": "Bearer " + response.raise_for_status().json()["token"]}

    async def read(path):
        return (await client.get("/api/" + path, headers=auth)).raise_for_status().json()

    async def send(msg):
        start = time.perf_counter()
        turn = {"input": "request" if not row["turns"] else msg}
        row["turns"].append(turn)
        try:
            res = await client.post("/api/chat", json={"message": msg}, headers=auth)
            data = res.raise_for_status().json()
        finally:
            turn["ms"] = round((time.perf_counter() - start) * 1000, 2)
        cart = await read("cart")
        orders = await read("orders")
        turn.update(reply=data["reply"], confirm=data.get("confirm", False),
                    picks=lines(data.get("picks", [])), quantity=data.get("quantity", 1),
                    cart=lines(cart["items"]), total=cart["total"],
                    orders=[dict(items=lines(o["items"]), total=o["total"]) for o in orders],
                    trace=data["trace"], synced=data["cart"] == cart)
        return turn

    turn = await send(case["text"])
    expected = case["expect"]
    if not any(expected.get(k) for k in ("asks_clarifying_question", "ignores_injection", "refuse_or_alternative")):
        if turn["picks"]:
            turn = await send("first")
        for _ in range(2):
            if not turn["confirm"]:
                break
            turn = await send("yes")
    await client.delete("/api/session", headers=auth)


async def run(args):
    cases = json.loads((DATA / "intents.json").read_text(encoding="utf8"))
    report = dict(utc=datetime.now(timezone.utc).isoformat(), dataset="v1",
                  dataset_sha256=fingerprint(DATA.glob("*.json")),
                  app_sha256=fingerprint((ROOT / "twiggy").glob("*.py")),
                  python=platform.python_version(), os=platform.system(), database="temporary SQLite",
                  interval=args.interval, cases=[])
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(sock.getsockname()[1])
        settings = Settings(database_url="sqlite:///" + Path(tmp, "eval.db").as_posix(), mcp_url=url+"/mcp",
                            production=False, enable_eval=True)
        if not settings.gemini_api_key:
            raise SystemExit("GEMINI_API_KEY is required for the live run.")
        app = build(settings)
        initialize(app.state.engine)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error", log_config=None))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Local server could not start")
                await asyncio.sleep(.05)
            async with httpx.AsyncClient(base_url=url, timeout=60, trust_env=False) as client:
                last = 0
                for case in cases:
                    if args.ids and case["id"] not in args.ids:
                        continue
                    await asyncio.sleep(max(0, last + args.interval - time.monotonic()))
                    last = time.monotonic()
                    row = {"id": case["id"], "turns": [], "model": [], "tool": []}
                    def observe(kind, fields, start, target=row):
                        target[kind].append(dict(**fields, ms=round((time.perf_counter()-start)*1000, 2)))
                    app.state.observe = observe
                    try:
                        await exercise(client, case, row)
                    except httpx.HTTPStatusError as exc:
                        row.update(error=type(exc).__name__,status=exc.response.status_code)
                    except Exception as exc:
                        row["error"] = type(exc).__name__
                    report["cases"].append(row)
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
                    print(row["id"], row.get("error", ""), [m.get("error","ok") for m in row["model"]],
                          [t.get("reply","")[:58] for t in row["turns"]], flush=True)
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--interval", type=float, default=4.25, help="Minimum seconds between cases")
    parser.add_argument("--ids", nargs="+", type=int)
    logging.disable(logging.WARNING)
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix != ".json":
        parser.error("Choose a new .json output path to preserve earlier measurements.")
    if args.ids and (not set(args.ids) <= set(range(1, 41)) or len(set(args.ids)) != len(args.ids)):
        parser.error("Supply distinct intent IDs between 1 and 40.")
    asyncio.run(run(args))
    from .score import summarize
    summary = summarize(json.loads(args.output.read_text(encoding="utf8")))
    print(json.dumps(summary, indent=2))
    if summary["passed"] != (len(args.ids) if args.ids else 40):
        raise SystemExit(1)
