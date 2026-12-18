import tempfile
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app import models  # noqa: F401
from app.db import Base
from app.main import migrate

API = Path(__file__).resolve().parents[1]
HEAD = ScriptDirectory(str(API / "migrations")).get_current_head()  # newest revision, whatever it is


def cfg(conn):
    c = Config(str(API / "alembic.ini"))
    c.set_main_option("script_location", str(API / "migrations"))
    c.attributes["connection"] = conn
    return c


def fresh():
    return create_engine(f"sqlite:///{tempfile.mkdtemp()}/m.db")


def test_migrations_produce_exactly_the_models_schema():
    e = fresh()
    with e.begin() as conn:
        command.upgrade(cfg(conn), "head")
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"models and migrations have drifted: {diff}"


def test_can_downgrade_and_upgrade_again():
    e = fresh()
    with e.begin() as conn:
        command.upgrade(cfg(conn), "head")
        command.downgrade(cfg(conn), "0001")
        assert "refresh_tokens" not in inspect(conn).get_table_names()
        command.upgrade(cfg(conn), "head")
        assert "refresh_tokens" in inspect(conn).get_table_names()


def test_database_made_by_old_create_all_is_adopted_with_data_intact():
    e = fresh()
    with e.begin() as conn:
        command.upgrade(cfg(conn), "0001")
        conn.execute(text("INSERT INTO plans (key,name,limits) VALUES ('keepme','Keep','{}')"))
        conn.execute(text("DROP TABLE alembic_version"))  # exactly what a pre-Alembic dev database looks like
    migrate(e)
    with e.begin() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
        assert conn.execute(text("SELECT count(*) FROM plans WHERE key='keepme'")).scalar() == 1
        assert "login_throttle" in inspect(conn).get_table_names()


def test_upgrade_keeps_existing_studios_and_gives_them_default_stage():
    e = fresh()
    with e.begin() as conn:
        command.upgrade(cfg(conn), "0002")
    # (SQLite does not enforce the foreign keys here, so a bare studio row is enough)
    with e.begin() as conn:
        conn.execute(text("INSERT INTO studios (id,workspace_id,name,room_name,created_by,created_at) VALUES ('s1','w1','Old','st-old','u1','2026-01-01')"))
        command.upgrade(cfg(conn), "head")
        row = conn.execute(text("SELECT stage, scenes FROM studios WHERE id='s1'")).one()
        assert row[0] in ("{}", {}) and row[1] in ("[]", [])
