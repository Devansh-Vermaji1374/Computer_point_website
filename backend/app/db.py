from collections.abc import Generator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from .config import get_settings

class Base(DeclarativeBase):
    pass

def make_engine(url: str | None = None):
    settings = get_settings()
    target = url or settings.resolved_database_url
    kwargs = {'check_same_thread': False} if target.startswith('sqlite') else {}
    engine = create_engine(target, connect_args=kwargs, pool_pre_ping=True)
    if target.startswith('sqlite'):
        @event.listens_for(engine, 'connect')
        def set_sqlite_pragmas(connection, _record):
            cursor = connection.cursor()
            cursor.execute('PRAGMA foreign_keys=ON')
            cursor.close()
    return engine

engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
