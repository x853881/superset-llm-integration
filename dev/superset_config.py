# Dev-only Superset config. Never use these values in production.
#
# Superset is wired up by deploy/superset_config_docker.py, the same file a real deployment uses,
# mounted on Superset's PYTHONPATH (see docker-compose.yaml). The plugin's settings come from
# deploy/recommended.env and dev/settings/, and docker-compose.yaml points it at the LLM stand-in
# instead of OpenRouter. This file only adds what development needs.
import sys

import oracledb

from superset_config_docker import *  # noqa: F403

SECRET_KEY = "dev-only-not-a-secret"

# The test estate's Oracle (the estate profile). Superset 6.1's SQLAlchemy (1.4) has no dialect for
# oracledb, the driver in the image, so oracledb stands in for cx_Oracle, the driver it replaced.
oracledb.version = "8.3.0"
sys.modules["cx_Oracle"] = oracledb

# Metadata DB: SQLite in the persisted volume (fine for local dev)
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"

ENABLE_EXTENSIONS = True  # older docs reference it as a top-level setting too

# This repo, loaded from disk instead of a .supx. Path *inside the container* (see the volume in
# docker-compose.yaml).
LOCAL_EXTENSIONS = [
    "/app/extensions/nltosqlandback",
]
EXTENSIONS_PATH = None

# Superset's own SQL validator for Postgres - the gutter markers in the editor, and one of the checks
# generated SQL has to pass (see backend/src/waxwing/nltosqlandback/sql_checks.py).
SQL_VALIDATORS_BY_ENGINE = {"postgresql": "PostgreSQLValidator"}

# Convenience for local dev
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
