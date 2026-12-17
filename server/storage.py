import os
import secrets
from pathlib import Path

import psycopg
from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

MODE = os.environ["ORVIA_MODE"]
PROJECT = os.environ["ORVIA_PROJECT"]
if MODE not in ("demo", "authenticated") or not PROJECT:
    raise RuntimeError("Invalid installation mode or namespace")


def connect(role="workspace"):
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
