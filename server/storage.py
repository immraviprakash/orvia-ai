import os
import secrets
import time
from contextvars import ContextVar
from pathlib import Path

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from psycopg.conninfo import conninfo_to_dict

MODE = os.environ["ORVIA_MODE"]
PROJECT = os.environ["ORVIA_PROJECT"]
PUBLIC = MODE == "portfolio"
QA = PUBLIC and PROJECT == "orvia-qa-portfolio" and not os.getenv("RENDER")
visitor = ContextVar("visitor", default="")
if MODE not in ("demo", "authenticated", "portfolio") or not PROJECT:
    raise RuntimeError("Invalid installation mode or namespace")


def parameters(role, url):
    if QA:
        return {
            "host": "db",
            "dbname": "postgres",
            "user": "postgres" if role == "admin" else "orvia_" + role,
            "connect_timeout": 3,
        }
    # Accept only a Neon endpoint. Never forward arbitrary connection options.
    try:
        fields = conninfo_to_dict(url)
        host = fields["host"]
        if not host.endswith(".neon.tech") or "," in host:
            raise ValueError()
        if host.split(".")[0].endswith("-pooler") != (role != "admin"):
            raise ValueError()
        if role != "admin" and fields["user"] != "orvia_" + role:
            raise ValueError()
        return {
            "host": host,
            "user": fields["user"],
            "password": fields["password"],
            "dbname": fields["dbname"],
            "sslmode": "verify-full",
            # The psycopg wheel's OpenSSL defaults point outside Debian's CA store.
            "sslrootcert": "/etc/ssl/certs/ca-certificates.crt",
            "channel_binding": "require",
            "connect_timeout": 8,
            "prepare_threshold": None,
        }
    except (psycopg.Error, KeyError, ValueError):
        raise RuntimeError("Invalid Neon endpoint or role") from None


def connect(role="workspace"):
    if PUBLIC:
        config = parameters(role, os.getenv("ORVIA_" + role.upper() + "_URL", ""))
        for attempt in range(2):
            try:
                conn = psycopg.connect(**config)
                break
            except psycopg.OperationalError:
                if attempt:
                    raise
                time.sleep(0.25)
        try:
            conn.execute("set local search_path = orvia_portfolio, public, pg_temp")
            conn.execute("set local statement_timeout = '5s'")
            conn.execute("select set_config('orvia.visitor',%s,true)", (visitor.get(),))
            return conn
        except Exception:
            conn.close()
            raise
    path = Path("/" + role)
    if (path / "scope").read_text() != PROJECT + "/" + MODE:
        raise RuntimeError("Deployment scope mismatch")
    return psycopg.connect(
        host="db",
        dbname="postgres",
        user=role,
        password=(path / "key").read_text().strip(),
        connect_timeout=3,
        options="-c statement_timeout=4000",
    )


def hash_password(value):
    return Argon2id(
        salt=secrets.token_bytes(16),
        length=32,
        iterations=3,
        lanes=2,
        memory_cost=65536,
    ).derive_phc_encoded(value.encode())


def verify(value, encoded):
    try:
        Argon2id.verify_phc_encoded(value.encode(), encoded)
        return True
    except (InvalidKey, ValueError):
        return False
