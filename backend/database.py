import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker, DeclarativeBase


# PostgreSQL connection configuration
DATABASE_URL = os.getenv("ROOTSCOPE_DATABASE_URL") or URL.create(
    drivername="postgresql+psycopg",
    username="rootscope",
    password=os.environ["ROOTSCOPE_DB_PASSWORD"],
    host=os.getenv("ROOTSCOPE_DB_HOST", "localhost"),
    port=int(os.getenv("ROOTSCOPE_DB_PORT", "5433")),
    database="rootscope"
)


# Manage database connections
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)


# Factory for creating database sessions
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False
)


# Parent class for all database models
class Base(DeclarativeBase):
    pass


# FastAPI dependency
def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()