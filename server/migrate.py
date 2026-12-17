"""Single-purpose bootstrap and interactive account provisioning. Never run as API."""

import getpass
import re
import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from storage import MODE, PROJECT, hash_password


def secret(path):
    f = Path(path)
    if not f.exists():
        f.write_text(secrets.token_urlsafe(40))
        f.chmod(0o600)
    if len(f.read_text().strip()) < 32:
        raise RuntimeError("Invalid credential file")
    return f.read_text().strip()


def validate(c):
    expected = {
        "chunks": "id meta body digest embedding",
        "balances": "owner yr kind granted taken eligible",
        "tickets": "id owner action category summary status",
        "ticket_cancellations": "ticket_id action cancelled_at",
    }
    if c.execute(
        "select 1 from pg_tables where schemaname='public' and tablename in ('accounts','turns','equipment')"
    ).fetchone():
        raise RuntimeError("Unversioned workspace tables found")
    found = set()
    for table, fields in expected.items():
        cols = dict(
            c.execute(
                "select column_name,udt_name from information_schema.columns where table_schema='public' and table_name=%s",
                (table,),
            )
        )
        if cols:
            found.add(table)
            for name in fields.split():
                typ = {
                    "id": "int8" if table == "tickets" else "text",
                    "ticket_id": "int8",
                    "action": "uuid",
                    "meta": "jsonb",
                    "embedding": "vector",
                    "eligible": "bool",
                    "cancelled_at": "timestamptz",
                    "yr": "int4",
                    "granted": "int4",
                    "taken": "int4",
                }.get(name, "text")
                if cols.get(name) != typ:
                    raise RuntimeError("Incompatible " + table + "." + name)
            if not c.execute(
                "select 1 from pg_constraint where conrelid=%s::regclass and contype='p'",
                (table,),
            ).fetchone():
                raise RuntimeError("Missing primary key on " + table)
            if (
                "action" in cols
                and not c.execute(
                    "select 1 from pg_constraint where conrelid=%s::regclass and pg_get_constraintdef(oid)='UNIQUE (action)'",
                    (table,),
                ).fetchone()
            ):
                raise RuntimeError("Missing receipt uniqueness")
    if found and c.execute(
        "select format_type(atttypid,atttypmod) from pg_attribute where attrelid=to_regclass('chunks') and attname='embedding'"
    ).fetchone() != ("vector(384)",):
        raise RuntimeError("Unexpected vector dimensions")
    if found and (not {"tickets", "chunks", "balances"} <= found or MODE != "demo"):
        raise RuntimeError("Partial schema or unsafe mode for legacy records")
    return found


def run(c):
    c.execute("select pg_advisory_xact_lock(4033010)")
    c.execute(
        "create table if not exists installation(singleton boolean primary key default true check(singleton), project text, mode text, version int)"
    )
    current = c.execute("select project,mode,version from installation").fetchone()
    if current and current != (PROJECT, MODE, 4):
        raise RuntimeError("Refusing to change deployment identity, mode or schema")
    if not current:
        legacy = validate(c)
        if legacy:
            for old in ("policy", "employee"):
                if c.execute(
                    "select 1 from pg_roles where rolname=%s", (old,)
                ).fetchone():
                    c.execute(
                        sql.SQL("alter role {} nologin").format(sql.Identifier(old))
                    )
        for user in ("workspace", "records"):
            password = secret("/" + user + "/key")
            c.execute(
                sql.SQL("create role {} login password {}").format(
                    sql.Identifier(user), sql.Literal(password)
                )
            )
        c.execute(Path("init.sql").read_text())
        if MODE == "demo":
            c.execute(Path("demo.sql").read_text())
        c.execute(
            "insert into installation(project,mode,version) values(%s,%s,4)",
            (PROJECT, MODE),
        )
    c.execute("""
        ALTER TABLE accounts ADD COLUMN IF NOT EXISTS appearance text NOT NULL
            DEFAULT 'light' CHECK (appearance IN ('light','dark','system'));
        ALTER TABLE accounts ADD COLUMN IF NOT EXISTS read_typed boolean NOT NULL DEFAULT false;
        GRANT UPDATE(appearance,read_typed) ON accounts TO workspace
    """)
    secret("/auth/token")
    for path in ("/auth", "/workspace", "/records"):
        Path(path, "scope").write_text(PROJECT + "/" + MODE)
    print("Schema 4", PROJECT, MODE, flush=True)


def read_field(prompt, *, piped, hidden=False):
    if not piped:
        return getpass.getpass(prompt) if hidden else input(prompt)
    # Explicit Windows helper protocol. Preserve whitespace in both passwords.
    raw = sys.stdin.buffer.readline(4096)
    if not raw.endswith(b"\n"):
        raise ValueError("Incomplete or oversized input. Please start again.")
    try:
        return raw.removesuffix(b"\n").removesuffix(b"\r").decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("Expected UTF-8 input.") from None


def provision(c, *, piped=False):
    if MODE != "authenticated" or c.execute(
        "select project,mode from installation"
    ).fetchone() != (PROJECT, MODE):
        raise RuntimeError("Use a bootstrapped authenticated deployment")
    owner = read_field("Employee identifier: ", piped=piped).strip().upper()
    name = read_field("Display name: ", piped=piped).strip()
    email = read_field("Work email: ", piped=piped).strip().lower()
    if (
        not re.fullmatch(r"E[0-9]{3,6}", owner)
        or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        or not 1 <= len(name) <= 80
    ):
        raise ValueError("Check provisioning fields")
    password = read_field(
        "Password (14-256 characters, input hidden): ", piped=piped, hidden=True
    )
    if not password:
        raise ValueError("No password received. Please try again.")
    if not 14 <= len(password) <= 256:
        raise ValueError("Password must contain 14 to 256 characters.")
    if password != read_field("Confirm password: ", piped=piped, hidden=True):
        raise ValueError("Passwords did not match. Please try again.")
    if piped and sys.stdin.buffer.read(1):
        raise ValueError("Unexpected input. Please start again.")
    c.execute(
        "insert into accounts(owner,name,email,password_hash) values(%s,%s,%s,%s)",
        (owner, name, email, hash_password(password)),
    )


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["provision"], ["provision", "--stdin"]):
        raise SystemExit("Invalid command.")
    piped = args == ["provision", "--stdin"]
    if args and sys.stdin.isatty() == piped:
        raise SystemExit(
            "Use an interactive terminal or the Windows provisioning helper."
        )
    with psycopg.connect(
        host="db",
        dbname="postgres",
        user="postgres",
        password=Path("/bootstrap/root").read_text().strip(),
    ) as conn:
        if args:
            try:
                provision(conn, piped=piped)
            except (ValueError, RuntimeError) as error:
                raise SystemExit(str(error)) from None
            except psycopg.errors.UniqueViolation:
                raise SystemExit("Employee ID or email already registered.") from None
            except (EOFError, KeyboardInterrupt):
                raise SystemExit("Provisioning cancelled.") from None
        else:
            run(conn)
            from search import ingest

            ingest(conn)
    if args:
        print("Employee account created.")
