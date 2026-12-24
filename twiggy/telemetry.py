"""Allowlisted operational events. Never serialize requests, replies, URLs or exceptions."""
from contextvars import ContextVar
import json
import logging
import time
from uuid import uuid4

from starlette.datastructures import MutableHeaders

request_id = ContextVar("request_id", default=None)
logger = logging.getLogger("twiggy.events")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())


def event(kind, start, **fields):
    data = {"event":kind, "request_id":request_id.get(),
            "ms":round((time.perf_counter()-start)*1000,2)}
    data.update({k:v for k,v in fields.items() if k in
                 ("method","route","status","error","model","attempt","fallback","name")})
    logger.info(json.dumps(data, separators=(",",":")))


def observer(callback):
    def observe(kind, fields, start):
        event(kind, start, **fields)
        if callback:
            callback(kind, fields, start)
    return observe


class RequestEvents:
    def __init__(self,app):
        self.app = app

    async def __call__(self,scope,receive,send):
        if scope["type"] != "http":
            return await self.app(scope,receive,send)
        ident = uuid4().hex
        marker = request_id.set(ident)
        start = time.perf_counter()
        status, error = 500, None

        async def respond(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = ident
            await send(message)

        try:
            await self.app(scope,receive,respond)
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            route = getattr(scope.get("route"), "path", None)
            route = route or ("/mcp" if scope["path"]=="/mcp" else "unmatched")
            event("http",start,method=scope["method"],route=route,status=status,error=error)
            request_id.reset(marker)
