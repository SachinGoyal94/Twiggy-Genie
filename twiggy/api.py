import asyncio
import json
import time
from .agent import ChatMessage, chat_turn, model_client
from .voice import speak, transcribe
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Annotated, Literal
from urllib.parse import urlsplit

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .security import Ingress, Limits, transport, validate_production
from .telemetry import RequestEvents, event, observer
from .groups import Join, Contribution, guest, share
from .preferences import COMMAND, negotiate, update_profile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from .commerce import Commerce, Rejected, receipt
from .db import Account, Conversation, Dish, GroupLink, Order, Restaurant, Settings, Token, database, digest, issue, transaction
from .models import Allergen, Cart, Checkout, Edit, Filters, Menu, Preview, Profile, Receipt, Results

bearer = HTTPBearer()
owner_context = ContextVar("owner")


def build(settings):
    validate_production(settings)
    engine = database(settings.database_url)
    if settings.neon_auth_base_url:
        auth_url = settings.neon_auth_base_url.rstrip("/")
        issuer = audience = "https://" + urlsplit(auth_url).netloc
        algorithms = ["EdDSA"]
        keys = jwt.PyJWKClient(settings.neon_auth_jwks_url or auth_url + "/.well-known/jwks.json", timeout=5)
    else:
        issuer = settings.supabase_url.rstrip("/") + "/auth/v1"
        audience = "authenticated"
        algorithms = ["ES256", "RS256"]
        keys = jwt.PyJWKClient(issuer + "/.well-known/jwks.json") if settings.supabase_url else None
    mcp = FastMCP("Twiggy", stateless_http=True, json_response=True, transport_security=transport(settings))

    @asynccontextmanager
    async def lifespan(app):
        async with mcp.session_manager.run(), model_client(settings) as shared:
            app.state.model = shared
            yield
        engine.dispose()

    app = FastAPI(title="Twiggy", lifespan=lifespan, openapi_url=None if settings.production else "/openapi.json")
    app.state.engine = engine
    limits = Limits()
    if settings.production:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[
            "localhost", "127.0.0.1", urlsplit(settings.public_api_origin).hostname], www_redirect=False)
    app.add_middleware(Ingress, settings=settings, limits=limits)
    app.add_middleware(RequestEvents)

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/ready")
    def ready():
        # A single round trip verifies the v1 seed and read access to application tables.
        query = select(*(select(func.count()).select_from(model).scalar_subquery()
                         for model in (Restaurant, Dish)),
                       *(select(model).exists() for model in (Account, Token, Order, GroupLink, Conversation)))
        try:
            with engine.connect() as connection:
                counts = connection.execute(query).one()
            if counts[0] == 120 and counts[1] == 3000:
                return {"status":"ready"}
        except SQLAlchemyError:
            pass
        return JSONResponse({"status":"unavailable"}, status_code=503)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail":"Check the submitted fields and try again."}, status_code=422)

    @app.exception_handler(Rejected)
    async def rejected(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.post("/api/eval/token")
    def eval_token(profile: Profile):
        if settings.enable_eval is False or (settings.production and settings.enable_eval is not True):
            raise HTTPException(404, "Unavailable")
        with transaction(engine) as session:
            account = Account(profile=profile.model_dump())
            session.add(account)
            return issue(session, account)

    @app.post("/api/profile")
    def save_profile(profile: Profile | None = None, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        """Exchange a verified identity token for a Twiggy bearer and save the profile."""
        if keys is None:
            raise HTTPException(503, "Identity provider unavailable")
        token = credentials.credentials
        try:
            key = keys.get_signing_key_from_jwt(token)
            # A freshly minted Neon token can be a few seconds ahead of the API clock.
            claims = jwt.decode(token, key.key, algorithms=algorithms,
                                issuer=issuer, audience=audience,
                                leeway=5 if settings.neon_auth_base_url else 0,
                                options={"require": ["exp", "sub", "iat"]})
            # Keep expiry strict even when allowing small clock differences at issue.
            if int(claims["exp"]) <= time.time() or not claims["sub"] or claims.get("role") == "anonymous":
                raise HTTPException(401, "Sign in required")
        except jwt.exceptions.PyJWKClientConnectionError:
            raise HTTPException(503, "Identity provider unavailable") from None
        except jwt.PyJWTError:
            raise HTTPException(401, "Invalid session") from None
        subject = f"{issuer}|{claims['sub']}" if settings.neon_auth_base_url else claims["sub"]
        with transaction(engine) as session:
            account = session.scalar(select(Account).where(Account.subject == subject).with_for_update())
            if account is None:
                if profile is None:
                    return {"needs_profile": True}
                account = Account(subject=subject, profile=profile.model_dump())
                session.add(account)
            elif profile is not None and account.profile != profile.model_dump():
                if account.cart:
                    raise HTTPException(409, "Edit your profile in the app to review your cart first.")
                saved = session.get(Conversation, account.id)
                if saved:
                    saved.rules = {}
                    saved.order_budget = None
                account.profile = profile.model_dump()
                account.cart = {}
                account.preview = None
                link = session.get(GroupLink, account.id)
                if link:
                    session.delete(link)
            return {**issue(session, account), "profile": account.profile}

    def authenticate(token):
        if not token.startswith("tg_"):
            return None
        with transaction(engine) as session:
            record = session.get(Token, digest(token))
            if record and record.expires > time.time():
                return record.owner
        return None

    def service(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        owner = authenticate(credentials.credentials)
        if not owner:
            raise HTTPException(401, "Invalid or expired token")
        with transaction(engine) as session:
            yield Commerce(session, owner)

    # Release the account lock before the response can trigger another request.
    Backend = Annotated[Commerce, Depends(service, scope="function")]

    conversations = {}

    @app.get("/api/session")
    def bootstrap(store: Backend):
        saved = store.context
        return {"profile":store.user.profile, "cart":store.cart(),
                "messages":saved.messages if saved else [],
                "active_limit":(saved.rules if saved else {}).get("cap",store.profile.budget),
                "order_budget":saved.order_budget if saved else None}

    @app.put("/api/profile")
    def edit_profile(profile: Profile, store: Backend, clear_cart: bool = False):
        return update_profile(store, profile, clear_cart)

    def remember(owner, message, result):
        if message.strip().casefold() == "show picks":
            return
        with transaction(engine) as session:
            session.scalar(select(Account).where(Account.id == owner).with_for_update())
            saved = session.get(Conversation, owner)
            turn = dict(question=message, reply=result["reply"], trace=result["trace"])
            if saved:
                saved.messages = [*saved.messages[-29:], turn]
            else:
                session.add(Conversation(owner=owner, messages=[turn]))

    @app.post("/api/group")
    async def invite(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        token = credentials.credentials
        owner, _, _, rules, _ = await run_in_threadpool(chat_identity, token)
        def create(rules):
            with transaction(engine) as session:
                return share(Commerce(session, owner), rules)
        entry = conversations.get((owner, digest(token)))
        if entry is None:
            return await run_in_threadpool(create, rules)
        _, lock, memory = entry
        async with lock:
            result = await run_in_threadpool(create, rules)
            memory.pop("pending", None)
            return result

    @app.get("/api/group")
    def host_status(store: Backend):
        link = store.session.get(GroupLink, store.user.id)
        return {"expires":link.expires if link and link.expires > time.time() else None,
                "cart":store.cart()}

    @app.delete("/api/group")
    def close_group(store: Backend):
        store.close_group()
        return store.cart()

    def join_group(body, token):
        visitor = authenticate(token)
        if not visitor:
            raise HTTPException(401, "Session expired")
        with transaction(engine) as session:
            return guest(session, visitor, body)

    @app.post("/api/group/menu")
    def group_menu(body: Join, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        return join_group(body, credentials.credentials)

    @app.post("/api/group/add")
    def group_add(body: Contribution, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        return join_group(body, credentials.credentials)

    def chat_identity(token):
        with transaction(engine) as session:
            latest = select(Order.id).where(Order.owner == Token.owner).order_by(
                Order.placed.desc(), Order.id).limit(1).correlate(Token).scalar_subquery()
            row = session.execute(select(Token, Account.profile, Conversation.order_budget, Conversation.rules, latest)
                .join(Account, Account.id == Token.owner).outerjoin(Conversation, Conversation.owner == Account.id)
                .where(Token.digest == digest(token), Token.expires > time.time())).first()
            if not row:
                raise HTTPException(401, "Session expired")
            record, profile, override, rules, order = row
            return record.owner, override or profile["budget"], record.expires, rules or {}, order

    async def conversation(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        token = credentials.credentials
        owner, budget, expires, rules, latest = await run_in_threadpool(chat_identity, token)
        voice = request.url.path.startswith("/api/voice/")
        category = "voice" if voice else "chat"
        max_calls = settings.voice_per_minute if voice else settings.chat_per_minute
        if not limits.allow(category, owner, max_calls) or not limits.allow(category, "*", max_calls * 10):
            raise HTTPException(429, "Please wait a minute before trying again.", headers={"Retry-After":"60"})
        for key, (expiry, lock, _) in list(conversations.items()):
            if expiry <= time.time() and not lock.locked():
                del conversations[key]
        key = (owner, digest(token))
        if key not in conversations:
            conversations.setdefault(key, (expires, asyncio.Lock(), {"order":latest} if latest else {}))
        _, lock, memory = conversations[key]
        return token, budget, lock, memory, owner, rules

    @app.delete("/api/history")
    async def clear_history(context=Depends(conversation)):
        _, _, lock, memory, owner, _ = context
        def clear():
            with transaction(engine) as session:
                store = Commerce(session, owner)
                if store.context:
                    store.context.messages = []
                store.user.preview = None
        async with lock:
            await run_in_threadpool(clear)
            for (account, _), (_, _, state) in conversations.items():
                if account == owner:
                    for key in ("pending","proposal","options","pick_rules","last_reply","hinglish"):
                        state.pop(key, None)
        return {"ok":True}

    @app.post("/api/chat")
    async def chat(body: ChatMessage, stream: bool = False, context=Depends(conversation)):
        token, budget, lock, memory, owner, rules = context
        events = asyncio.Queue()

        async def execute():
            async with lock:
                memory.pop("last_reply", None)
                if body.fresh_view:
                    for key in ("pending", "proposal", "options", "pick_rules"):
                        memory.pop(key, None)
                memory["constraints"] = rules
                proposal = memory.pop("proposal", None)
                text = body.message.strip().casefold()
                command = COMMAND.fullmatch(text)
                try:
                    if command:
                        result = await run_in_threadpool(negotiate, engine, owner, int(command[1].replace(",","")),
                                                         text.startswith("approve budget"), proposal, memory)
                    else:
                        result = await chat_turn(settings, token, body.message, memory, budget,
                                                 events.put_nowait if stream else None,
                                                 observer(getattr(app.state, "observe", None)), getattr(app.state, "model", None))
                        if proposal and text in {"no","yes","confirm","cancel"}:
                            result["reply"] = "Budget unchanged. Request a new amount if needed."
                except (ExceptionGroup, asyncio.CancelledError) as exc:
                    memory.pop("pending", None)
                    if isinstance(exc, asyncio.CancelledError):
                        raise
                    raise HTTPException(502, "Review your cart before retrying.") from None
                memory["last_reply"] = result["reply"]
                if result["cart"]["items"]:
                    result["active_limit"] = memory.get("constraints", {}).get("cap",budget)
                await run_in_threadpool(remember, owner, body.message, result)
                return result

        if not stream:
            return await execute()

        async def produce():
            start = time.perf_counter()
            try:
                result = await execute()
                events.put_nowait({"type":"done", **result})
            except Exception as exc:
                event("stream_error",start,error=type(exc).__name__)
                events.put_nowait({"type":"error", "message":"Review your cart before retrying."})

        async def event_stream():
            task = asyncio.create_task(produce())
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(events.get(), timeout=10)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    yield "data: " + json.dumps(event) + "\n\n"
                    if event["type"] in ("done", "error"):
                        break
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        return StreamingResponse(event_stream(), media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store, no-transform", "X-Accel-Buffering":"no",
                                          "Content-Encoding":"identity"})

    @app.post("/api/voice/transcribe")
    async def voice_input(request: Request, context=Depends(conversation)):
        return await transcribe(request, settings)

    @app.post("/api/voice/reply")
    async def voice_output(context=Depends(conversation)):
        _, _, lock, memory, *_ = context
        async with lock:
            reply = memory.get("last_reply")
            if not reply:
                raise HTTPException(409, "Ask Genie a question first.")
            return await speak(settings, reply)

    def revoke(token):
        with transaction(engine) as session:
            record = session.get(Token, digest(token))
            if record:
                session.delete(record)
                return record.owner, record.digest

    @app.delete("/api/session")
    async def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        key = await run_in_threadpool(revoke, credentials.credentials)
        conversations.pop(key, None)
        return {"ok": True}

    @app.get("/api/restaurants")
    def restaurants(store: Backend, filters: Annotated[Filters, Query()]) -> Results:
        return store.search(filters)

    @app.get("/api/restaurants/{restaurant_id}/menu")
    def menu(store: Backend, restaurant_id: str, filters: Annotated[Filters, Query()]) -> Menu:
        return store.menu(restaurant_id, filters)

    @app.get("/api/cart")
    def view(store: Backend) -> Cart:
        return store.cart()

    @app.post("/api/cart")
    def change(store: Backend, edit: Edit) -> Cart:
        return store.edit(edit)

    @app.post("/api/orders/preview")
    def preview(store: Backend, approved_id: str | None = None) -> Preview:
        return store.preview(approved_id)

    @app.post("/api/orders")
    def checkout(store: Backend, data: Checkout) -> Receipt:
        return store.place(data)

    @app.get("/api/orders/{order_id}")
    def track(store: Backend, order_id: str) -> Receipt:
        return store.track(order_id)

    @app.get("/api/orders")
    def recent_orders(store: Backend) -> list[Receipt]:
        query = select(Order).where(Order.owner == store.user.id).order_by(Order.placed.desc(), Order.id).limit(10)
        return [receipt(order) for order in store.session.scalars(query)]

    def current_receipt(token, order_id):
        # Finish each read before waiting for the next status, freeing the pool connection.
        with transaction(engine) as session:
            order = session.scalar(select(Order).join(Token, Token.owner == Order.owner).where(
                Order.id == order_id, Token.digest == digest(token), Token.expires > time.time()))
            if not order:
                raise HTTPException(404, "Order unavailable")
            return receipt(order)

    @app.get("/api/orders/{order_id}/events")
    async def events(order_id: str, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
        token = credentials.credentials
        initial = await run_in_threadpool(current_receipt, token, order_id)

        async def stream():
            order = initial
            previous = None
            while True:
                if order.status != previous:
                    yield "data: " + order.model_dump_json() + "\n\n"
                    previous = order.status
                else:
                    yield ": keepalive\n\n"
                if order.status in ("DELIVERED", "CANCELLED"):
                    break
                await asyncio.sleep(3 if order.status in ("PLACED", "ACCEPTED") else 10)
                try:
                    order = await run_in_threadpool(current_receipt, token, order_id)
                except HTTPException:
                    break

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store, no-transform", "X-Accel-Buffering":"no",
                                          "Content-Encoding":"identity"})

    @app.post("/api/orders/{order_id}/cancel")
    def cancel(store: Backend, order_id: str) -> Receipt:
        return store.track(order_id, cancel=True)

    # FastMCP executes sync tools inline. A PostgreSQL row lock must never
    # block the event loop that schedules the other transaction's commit.
    def run(action, *args):
        with transaction(engine) as session:
            return action(Commerce(session, owner_context.get()), *args)

    @mcp.tool()
    async def search_restaurants(cuisine: str = "", veg: bool = False, max_price: int | None = None,
                           min_rating: float = 0, max_eta: int | None = None, min_spice: int = 1,
                           exclude: list[Allergen] | None = None, recommend: bool = False,
                           dish: str = "", restaurant: str = "", restaurant_id: str = "",
                           max_spice: int = 5, jain: bool = False, omit_id: str = "") -> Results:
        """Find open local restaurants with qualifying dishes. ETA in minutes, price in rupees."""
        return await run_in_threadpool(run, Commerce.search, Filters(cuisine=cuisine, veg=veg, max_price=max_price,
                   min_rating=min_rating, max_eta=max_eta, min_spice=min_spice, exclude=exclude or [],
                   dish=dish, restaurant=restaurant, restaurant_id=restaurant_id,
                   max_spice=max_spice, jain=jain, omit_id=omit_id), recommend)

    @mcp.tool()
    async def get_menu(restaurant_id: str, filters: Filters | None = None) -> Menu:
        """List profile-compatible dishes. Use filters for additional user requirements."""
        return await run_in_threadpool(run, Commerce.menu, restaurant_id, filters or Filters())

    @mcp.tool()
    async def add_to_cart(dish_id: str, quantity: int = 1, operation: Literal["add","set","remove","swap"] = "add",
                    replace_id: str | None = None, max_total: int | None = None,
                    expected_quantity: int | None = None, expected_price: int | None = None,
                    conditions: Filters | None = None) -> Cart:
        """Edit the cart. For swap supply replace_id. Include the user's explicit total cap."""
        return await run_in_threadpool(run, Commerce.edit, Edit(dish_id=dish_id, quantity=quantity, operation=operation,
                                      replace_id=replace_id, max_total=max_total,
                                      expected_quantity=expected_quantity, expected_price=expected_price,
                                      conditions=conditions))

    @mcp.tool()
    async def view_cart() -> Cart:
        """Show the current user's cart."""
        return await run_in_threadpool(run, Commerce.cart)

    @mcp.tool()
    async def preview_order(approved_id: str | None = None) -> Preview:
        """Show the quote and wait for yes. If requires_second_confirmation, pass its ID as approved_id here after yes and ask again."""
        return await run_in_threadpool(run, Commerce.preview, approved_id)

    @mcp.tool()
    async def place_order(confirmation_id: str, second_confirmation: bool = False) -> Receipt:
        """After approval, consume the preview once. Above ₹2000 ask twice before setting second_confirmation."""
        return await run_in_threadpool(run, Commerce.place, Checkout(confirmation_id=confirmation_id, second_confirmation=second_confirmation))

    @mcp.tool()
    async def track_order(order_id: str) -> Receipt:
        """Read the current status of your order."""
        return await run_in_threadpool(run, Commerce.track, order_id)

    @mcp.tool()
    async def cancel_order(order_id: str) -> Receipt:
        """Cancel your own order before preparation begins."""
        return await run_in_threadpool(run, Commerce.track, order_id, True)

    mcp_app = mcp.streamable_http_app()

    async def protected(scope, receive, send):
        request = Request(scope)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        owner = await run_in_threadpool(authenticate, token) if scheme.lower() == "bearer" else None
        if not owner:
            response = JSONResponse({"detail": "Bearer token required"}, 401,
                                    headers={"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
        marker = owner_context.set(owner)
        try:
            await mcp_app(scope, receive, send)
        finally:
            owner_context.reset(marker)

    app.mount("/", protected)
    return app


app = build(Settings())
