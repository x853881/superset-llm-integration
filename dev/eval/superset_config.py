# The eval Superset's config (docker-compose.eval.yaml). Never use these values in production.
#
# The plugin's settings are deploy/recommended.env's, with dev/settings/eval.env's few changes (see
# docker-compose.eval.yaml), so the evals measure what we recommend. This file only adds what the eval
# stack itself needs.
from superset_config_docker import *  # noqa: F403

SECRET_KEY = "eval-only-not-a-secret"

# Gunicorn runs several workers, which SQLite's locking can't keep up with.
SQLALCHEMY_DATABASE_URI = "postgresql+psycopg2://superset:superset@postgres:5432/superset"
