"""Alembic environment for the embedded migrations."""

from rn_forge.sqlalchemy.migrate import run_env

from spendlens_api.db.models import Base

run_env(Base.metadata)
