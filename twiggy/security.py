"""HTTP protections for the single-worker API and the mounted MCP transport."""
import time
from collections import Counter
from urllib.parse import urlsplit

from mcp.server.transport_security import RequestBodyLimitMiddleware, TransportSecuritySettings
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from .voice import MAX_BYTES


def transport(settings):
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
    if settings.production:
        for origin in (settings.public_api_origin, settings.web_origin):
            parsed = urlsplit(origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or "*" in origin
                    or origin != "https://" + parsed.netloc):
                raise ValueError("Set exact HTTPS origins for PUBLIC_API_ORIGIN and WEB_ORIGIN")
        target = urlsplit(settings.mcp_url)
        if target.scheme != "https" and not (target.scheme == "http" and target.hostname in ("127.0.0.1","localhost","::1")):
            raise ValueError("Use HTTPS or loopback for MCP_URL")
        origins = [settings.web_origin, settings.public_api_origin]
        hosts.append(urlsplit(settings.public_api_origin).netloc)
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                     allowed_hosts=hosts, allowed_origins=origins)


class Limits:
    """Fixed minute windows. Called synchronously on the ASGI loop."""
    def __init__(self):
        self.minute = -1
        self.counts = Counter()

    def allow(self, category, key, maximum):
        now = int(time.monotonic() // 60)
        if now != self.minute:
            self.minute = now
            self.counts.clear()
        bucket = (category, key)
        if self.counts[bucket] >= maximum or (bucket not in self.counts and len(self.counts) >= 20000):
            return False
        self.counts[bucket] += 1
        return True


class Ingress:
    def __init__(self, app, settings, limits):
        self.app, self.settings, self.limits = app, settings, limits
        self.small = RequestBodyLimitMiddleware(app, max_body_size=32768)
        self.audio = RequestBodyLimitMiddleware(app, max_body_size=MAX_BYTES)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"].rstrip("/")
        headers = Headers(scope=scope)
        peer = (scope.get("client") or ("unknown",))[0]

        async def respond(event):
            if event["type"] == "http.response.start":
                out = MutableHeaders(scope=event)
                out["Cache-Control"] = "private, no-store, no-transform"
                out["X-Content-Type-Options"] = "nosniff"
                out["Referrer-Policy"] = "no-referrer"
                out["X-Frame-Options"] = "DENY"
                if self.settings.production:
                    out["Strict-Transport-Security"] = "max-age=31536000"
            await send(event)

        async def deny(status, detail):
            extra = {"Retry-After":"60"} if status == 429 else {}
            await JSONResponse({"detail":detail}, status, headers=extra)(scope, receive, respond)

        if self.settings.production:
            origin = headers.get("origin")
            if origin and origin not in (self.settings.web_origin, self.settings.public_api_origin):
                return await deny(403, "Origin unavailable")
            if not self.limits.allow("http", peer, 600):
                return await deny(429, "Too many requests. Try again in a minute.")
        if path in ("/api/eval/token", "/api/profile"):
            limit = self.settings.eval_per_minute if path.endswith("token") else 30
            if not self.limits.allow(path, peer, limit):
                return await deny(429, "Too many sessions. Try again in a minute.")
        handler = self.audio if path == "/api/voice/transcribe" else self.small
        await handler(scope, receive, respond)
