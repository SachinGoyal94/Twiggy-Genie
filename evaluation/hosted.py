"""Run the supplied suites against the isolated Twiggy grading API."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time

import httpx

from . import adversarial
from .run import DATA, exercise, fingerprint
from .score import check, stats

API = "https://twiggy-genie-api-lv6i.onrender.com"


class Accounts:
    """Revoke each disposable bearer, including extra guests and interrupted cases."""
    def __init__(self, client):
        self.client = client
        self.tokens = set()
        self.last = 0

    async def post(self, path, **kwargs):
        if path == "/api/eval/token":
            await asyncio.sleep(max(0, self.last + 2.6 - time.monotonic()))
            self.last = time.monotonic()
        response = await self.client.post(path, **kwargs)
        if path == "/api/eval/token" and response.is_success:
            self.tokens.add("Bearer " + response.json()["token"])
        return response

    async def get(self, path, **kwargs):
        return await self.client.get(path, **kwargs)

    async def delete(self, path, headers):
        result = await self.client.delete(path, headers=headers)
        if path == "/api/session" and result.is_success:
            self.tokens.discard(headers["Authorization"])
        return result

    async def revoke(self):
        for key in tuple(self.tokens):
            response = await self.delete("/api/session", headers={"Authorization": key})
            response.raise_for_status()


async def run(suite, path):
    # The approval challenge passes an ID as a query parameter.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    intents = suite == "intents"
    cases = (json.loads((DATA / "intents.json").read_text(encoding="utf8"))
             if intents else list(adversarial.cases()))
    if len(cases) != (40 if intents else 100):
        raise ValueError("Unexpected fixture size")
    rows = []
    report = dict(api=API, suite=suite, started=datetime.now(timezone.utc).isoformat(),
                  dataset_sha256=fingerprint(DATA.glob("*.json")), cases=rows)
    async with httpx.AsyncClient(base_url=API, timeout=60, trust_env=False) as client:
        (await client.get("/ready")).raise_for_status()
        accounts = Accounts(client)
        last_model = 0
        for i, case in enumerate(cases, 1):
            group = "intent" if intents else case[0]
            if intents or i <= 50:
                await asyncio.sleep(max(0, last_model + 4.3 - time.monotonic()))
                last_model = time.monotonic()
            row = dict(id=case["id"] if intents else i, group=group, tools=[])
            start = time.perf_counter()
            try:
                if intents:
                    turns = dict(id=row["id"], turns=[])
                    await exercise(accounts, case, turns)
                    errors, violations, outcome = check(turns)
                    row.update(outcome=outcome, errors=errors, violations=violations,
                               tools=[tool for t in turns["turns"] for tool in t["trace"]],
                               chat_ms=round(sum(t["ms"] for t in turns["turns"]), 2))
                    if errors or violations:
                        row["failure"] = "score"
                else:
                    await adversarial.execute(accounts, *case, row)
            except httpx.HTTPStatusError as exc:
                row["failure"] = f"HTTP {exc.response.status_code}"
            except Exception as exc:
                row["failure"] = type(exc).__name__
            finally:
                row["elapsed_ms"] = round((time.perf_counter()-start)*1000, 2)
                try:
                    await accounts.revoke()
                except httpx.HTTPError:
                    row["cleanup_failed"] = True
                    row.setdefault("failure", "revocation")
            rows.append(row)
            if "failure" in row or i % 5 == 0:
                print(i, row.get("failure", "ok"), flush=True)
            path.write_text(json.dumps(report, indent=2), encoding="utf8")
            if row.get("cleanup_failed"):
                raise SystemExit("Session cleanup failed. Stopping before creating further accounts.")
    report["passed"] = sum("failure" not in r for r in rows)
    if intents:
        report["chat_ms"] = stats([r["chat_ms"] for r in rows if "chat_ms" in r])
        report["tools"] = stats([len(r["tools"]) for r in rows])
    path.write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report["passed"], "/", len(rows), report.get("chat_ms", {}))
    return report["passed"] == len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["intents", "adversarial"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix != ".json":
        parser.error("Choose a new JSON file")
    raise SystemExit(0 if asyncio.run(run(args.suite, args.output)) else 1)
