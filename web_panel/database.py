import os

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import StaticPool

SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./web_panel.db")
url = make_url(SQLALCHEMY_DATABASE_URL)
options = {}
if url.get_backend_name() == "sqlite":
    options["connect_args"] = {"check_same_thread": False}
    if url.database in (None, "", ":memory:"):
        options["poolclass"] = StaticPool

engine = create_engine(url, **options)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def set_timeout(connection, _record):
        connection.execute("PRAGMA busy_timeout=10000")


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
