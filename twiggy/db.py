import hashlib
import json
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import JSON, ForeignKey, String, create_engine, delete, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///twiggy.sqlite"
    database_url_unpooled: str = ""
    neon_auth_base_url: str = ""
    neon_auth_jwks_url: str = ""
    supabase_url: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    mcp_url: str = "http://127.0.0.1:8000/mcp"
    production: bool = False
    enable_eval: bool | None = None
    public_api_origin: str = ""
    web_origin: str = ""
    chat_per_minute: int = 20
    voice_per_minute: int = 8
    eval_per_minute: int = 15
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "hpp4J3VqNfWAUOO0d1Us"


class Base(DeclarativeBase):
    pass


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    city: Mapped[str] = mapped_column(index=True)
    data: Mapped[dict] = mapped_column(JSON)


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    data: Mapped[dict] = mapped_column(JSON)


def identifier():
    return str(uuid4())


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    subject: Mapped[str | None] = mapped_column(unique=True)
    profile: Mapped[dict] = mapped_column(JSON)
    cart: Mapped[dict] = mapped_column(JSON, default=dict)
    preview: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class Conversation(Base):
    __tablename__ = "conversations"
    owner: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    messages: Mapped[list] = mapped_column(JSON, default=list)
    rules: Mapped[dict] = mapped_column(JSON, default=dict)
    order_budget: Mapped[int | None]


class Token(Base):
    __tablename__ = "tokens"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(ForeignKey("accounts.id"))
    expires: Mapped[int] = mapped_column(index=True)


class GroupLink(Base):
    __tablename__ = "group_links"
    owner: Mapped[str] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    restaurant: Mapped[str]
    expires: Mapped[int] = mapped_column(index=True)
    rules: Mapped[dict] = mapped_column(JSON)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner: Mapped[str] = mapped_column(ForeignKey("accounts.id"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    placed: Mapped[int]
    cancelled: Mapped[bool] = mapped_column(default=False)


def issue(session, account):
    session.flush()
    session.execute(delete(Token).where(Token.expires <= int(time.time())))
    session.execute(delete(GroupLink).where(GroupLink.expires <= int(time.time())))
    token = "tg_" + secrets.token_urlsafe(32)
    session.add(Token(digest=digest(token), owner=account.id, expires=int(time.time()) + 3600))
    return {"token": token}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def database(url):
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "postgresql":
        engine = engine.execution_options(schema_translate_map={None: "twiggy"})
    return engine


@contextmanager
def transaction(engine):
    with Session(engine) as session, session.begin():
        if engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        yield session


ROOT = Path(__file__).resolve().parents[1]


def migrate(engine):
    from alembic import command
    from alembic.config import Config
    config = Config(str(ROOT / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def initialize(engine):
    migrate(engine)
    source = ROOT / "dataset_twiggy_genie_v1"
    with transaction(engine) as session:
        for model, field in [(Restaurant, "city"), (Dish, "restaurant_id")]:
            existing = set(session.scalars(select(model.id)))
            rows = json.loads((source / f"{model.__tablename__}.json").read_text(encoding="utf8"))
            for row in rows:
                if row["id"] not in existing:
                    session.add(model(id=row["id"], data=row, **{field: row[field]}))
            session.flush()


if __name__ == "__main__":
    settings = Settings()
    url = settings.database_url_unpooled or settings.database_url
    if settings.production and not url.startswith(("postgresql://","postgresql+psycopg://")):
        raise ValueError("Production initialization requires PostgreSQL")
    initialize(database(url))
