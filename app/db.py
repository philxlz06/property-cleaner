import os

from sqlalchemy import create_engine

url = os.getenv("DATABASE_URL", "sqlite:///local.db")

# Neon gives postgresql://, but SQLAlchemy needs the driver named.
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)

# pre_ping replaces connections that died while Neon was asleep.
engine = create_engine(url, pool_pre_ping=True)