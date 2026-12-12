from collections.abc import Generator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def build_engine(database_url: str | None = None) -> Engine | None:
    """Create a SQLAlchemy engine with PostgreSQL connection pooling."""
    url = (database_url if database_url is not None else settings.DATABASE_URL).strip()
    if not url:
        return None

    if url.startswith("sqlite"):
        return create_engine(
            url,
            echo=settings.DB_ECHO,
            connect_args={"check_same_thread": False},
        )

    return create_engine(
        url,
        echo=settings.DB_ECHO,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
    )


engine: Engine | None = build_engine()
SessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
    if engine is not None
    else None
)


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional database session per request."""
    if SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured. Check your .env configuration.")

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_health(active_engine: Engine | None = None) -> bool:
    """Verify live database connectivity using a lightweight SELECT 1 probe."""
    target_engine = active_engine if active_engine is not None else engine
    if target_engine is None:
        return False

    try:
        with target_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


def dispose_engine() -> None:
    """Dispose pooled database connections gracefully during shutdown."""
    if engine is not None:
        engine.dispose()
