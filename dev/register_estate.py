"""Registers the test estate's Oracle and Trino in Superset, read-only, when they're running (the
estate profile in docker-compose.yaml). Safe to run again; the URIs are set every time.

Oracle goes through the cx_oracle dialect, which dev/superset_config.py points at oracledb.
"""

import socket

from superset.app import create_app

DATABASES = {
    "Estate Oracle": (
        "estate-oracle",
        "oracle+cx_oracle://estate_reader:estate_reader_pw@estate-oracle:1521/?service_name=estate",
    ),
    "Estate Trino": ("estate-trino", "trino://superset@estate-trino:8080/estate"),
}


def running(host):
    try:
        socket.gethostbyname(host)
        return True
    except OSError:
        return False


app = create_app()
with app.app_context():
    from superset import db
    from superset.models.core import Database

    for name, (host, uri) in DATABASES.items():
        if not running(host):
            continue
        database = db.session.query(Database).filter_by(database_name=name).one_or_none()
        if database is None:
            database = Database(database_name=name, expose_in_sqllab=True, allow_dml=False)
            db.session.add(database)
        database.set_sqlalchemy_uri(uri)
        db.session.commit()
        print(f"Registered database {name}")
