"""Check a Twiggy grading deployment using fresh simulated accounts."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from time import perf_counter

import httpx

from inspector_check import origin


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(api, web, audio):
    profile = dict(city="Bengaluru", diet="veg", budget=1500, allergens=["peanut"])
    proxy = web + "/commerce"
    with httpx.Client(timeout=45, trust_env=False) as client, ExitStack() as cleanup:
        def request(label, method, url, headers=None, expected=200, **kwargs):
            start = perf_counter()
            res = client.request(method, url, headers=headers, **kwargs)
            print(f"{label}: HTTP {res.status_code} in {perf_counter()-start:.2f}s", flush=True)
            check(res.status_code == expected, f"{label} expected HTTP {expected}")
            return res

        def account(base):
            data = request("New evaluator", "POST", base+"/eval/token", json=profile).json()
            headers = {"Authorization": "Bearer " + data["token"]}
            cleanup.callback(request, "Revoke token", "DELETE", api+"/api/session", headers)
            cleanup.callback(request, "Clear history", "DELETE", api+"/api/history", headers)
            return headers

        request("Liveness", "GET", api+"/health")
        request("Readiness", "GET", api+"/ready")
        request("Web home", "GET", web+"/")
        request("MCP authentication", "GET", api+"/mcp", expected=401)
        request("Proxy authentication", "GET", proxy+"/cart", expected=401)
        host = account(api+"/api")
        guest = account(proxy)

        def chat(message):
            return request("Host chat", "POST", proxy+"/chat", host, json={"message": message}).json()

        res = request("Streaming chat", "POST", proxy+"/chat?stream=true", host,
                      json={"message": "Add a masala dosa below Rs 1500"})
        check("text/event-stream" in res.headers.get("content-type", ""), "Expected chat SSE")
        events = [json.loads(line[5:]) for line in res.iter_lines() if line.startswith("data:")]
        check(any(e["type"] == "tool" for e in events), "Tool trace missing")
        check(events[-1]["type"] == "done" and events[-1]["confirm"], "No cart preview")
        invite = request("Open group", "POST", proxy+"/group", host).json()["invite"]
        menu = request("Guest menu", "POST", proxy+"/group/menu", guest, json={"invite": invite})
        check(all(k not in menu.text for k in ('"profile"', '"owner"', '"confirmation_id"')), "Private group data")
        dish = menu.json()["dishes"][0]
        old = request("Host quote", "POST", proxy+"/orders/preview", host).json()
        request("Guest contribution", "POST", proxy+"/group/add", guest,
                json=dict(invite=invite, dish_id=dish["id"], expected_price=dish["price"], quantity=1))
        request("Reject stale quote", "POST", proxy+"/orders", host, expected=409,
                json={"confirmation_id": old["confirmation_id"]})
        request("Close group", "DELETE", proxy+"/group", host)
        request("Reject closed invitation", "POST", proxy+"/group/menu", guest,
                expected=404, json={"invite": invite})
        check(request("Guest cart", "GET", proxy+"/cart", guest).json()["total"] == 0, "Cart isolation")
        preview = chat("cart")
        check(preview.get("confirm") and preview["cart"]["total"] == old["total"]+dish["price"],
              "Incorrect host preview")
        receipt = chat("yes")["receipt"]
        order = proxy+"/orders/"+receipt["order_id"]
        try:
            check(receipt["total"] == preview["cart"]["total"], "Checkout total changed")
            start = perf_counter()
            with client.stream("GET", order+"/events", headers=host, timeout=15) as stream:
                check(stream.status_code == 200 and "text/event-stream" in stream.headers["content-type"],
                      "Missing order stream")
                status = next(json.loads(s[5:]) for s in stream.iter_lines() if s.startswith("data:"))
                check(status["order_id"] == receipt["order_id"] and status["status"] in ("PLACED", "ACCEPTED"),
                      "Incorrect order event")
                print(f"First tracking event in {perf_counter()-start:.2f}s")
        finally:
            cancelled = request("Cancel simulated order", "POST", order+"/cancel", host)
            check(cancelled.json()["status"] == "CANCELLED", "Cancellation failed")

        if audio:
            voice = account(proxy)
            transcript = request("Transcribe", "POST", proxy+"/voice/transcribe",
                                 {**voice, "Content-Type": "audio/mpeg"}, content=audio.read_bytes())
            message = transcript.json()["text"].strip()
            check(bool(message), "No transcript")
            reply = request("Voice chat", "POST", proxy+"/chat", voice, json={"message": message}).json()
            check(bool(reply["reply"]) and "order_id" not in reply, "Unexpected voice response")
            sound = request("Speech", "POST", proxy+"/voice/reply", voice)
            check(sound.headers["content-type"].startswith("audio/mpeg") and len(sound.content)>512,
                  "Missing speech audio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", type=origin, required=True, help="API origin")
    parser.add_argument("--web-url", type=origin, required=True, help="Next.js origin")
    parser.add_argument("--audio", type=Path, help="Optional non-sensitive MP3 request, uses provider credits")
    args = parser.parse_args()
    run(args.base_url, args.web_url, args.audio)
    print("PASS including voice" if args.audio else "PASS (voice skipped)")
