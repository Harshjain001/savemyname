# app/database.py
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, scoped_session
import os

# Database file path (persistent in Docker volume)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/users.db")

# Create engine (thread-safe for FastAPI)
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},  # Needed for SQLite
    echo=False,  # Set True for debug SQL logs
    future=True
)

# Session factory
SessionLocal = scoped_session(sessionmaker(autocommit=False, autoflush=False, bind=engine))

# Base for models
Base = declarative_base()

def get_db():
    """
    Dependency: Yield DB session (use in routers with Depends(get_db)).
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """
    Create all tables on startup.
    Call from main.py startup event.
    """
    Base.metadata.create_all(bind=engine)