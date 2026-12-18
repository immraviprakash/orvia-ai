"""Operator-only bootstrap. No migration credentials in the deployed service."""

import getpass
import os
import re
import sys
import warnings
from pathlib import Path

import psycopg
from psycopg import sql

from storage import MODE, QA, connect, parameters

PIPE = sys.argv[1:2] == ["--stdin"]


def hidden(prompt):
    if PIPE:
        if sys.stdin.isatty():
            raise ValueError("Private pipe required")
        value = sys.stdin.readline(4096)
        if not value.endswith("\n"):
            raise ValueError("Incomplete input")
        return value.strip()
    # Never fall back to echoed input from a pipe.
    warnings.simplefilter("error", getpass.GetPassWarning)
    return getpass.getpass(prompt).strip()


ROLES = ("orvia_workspace", "orvia_records")
PRIVATE = ("turns", "tickets", "ticket_cancellations")


class StopMigration(Exception):
    """Only fixed, operator-safe explanations. Never include a database message."""


def require(condition, explanation):
    if not condition:
        raise StopMigration(explanation)


def inspect_database(c):
    owner, create_db_objects, create_roles, vector_schema = c.execute("""
        select n.nspowner = r.oid, has_database_privilege(current_database(),'CREATE'),
               r.rolcreaterole, (select extnamespace::regnamespace::text
                                  from pg_extension where extname='vector')
        from pg_roles r left join pg_namespace n on n.nspname='orvia_portfolio'
        where r.rolname=current_user
    """).fetchone()
    existing = owner is not None
    print(
        "Preflight: schema="
        + ("owned" if owner else "foreign" if existing else "absent"),
        "database-create=" + str(create_db_objects),
        "createrole=" + str(create_roles),
        "pgvector="
        + (
            "public"
            if vector_schema == "public"
            else "other"
            if vector_schema
            else "absent"
        ),
    )
    require(owner is not False, "The portfolio schema belongs to another role.")
    require(
        vector_schema in (None, "public"),
        "pgvector already exists outside public. No extension was moved.",
    )
    marker = None
    if existing:
        require(
            c.execute("""
            select to_regclass('orvia_portfolio.installation') is not null
              and not exists(select from pg_class where relnamespace='orvia_portfolio'::regnamespace
                             and relowner<>current_user::regrole)
              and not exists(select from pg_proc where pronamespace='orvia_portfolio'::regnamespace
                             and proowner<>current_user::regrole)
        """).fetchone()[0],
            "Unmarked or mixed-owner schema. Review existing objects before proceeding.",
        )
        rows = c.execute(
            "select version,to_jsonb(i)->'role_ids' from orvia_portfolio.installation i"
        ).fetchall()
        require(
            len(rows) == 1 and rows[0][0] == 1,
            "Missing or unsupported installation marker.",
        )
        marker = rows[0][1]

    roles = {}
    for role in ROLES:
        row = c.execute(
            """
            select oid,rolcanlogin,not (rolsuper or rolinherit or rolcreatedb or rolcreaterole
                   or rolbypassrls or rolreplication or exists(select from pg_auth_members where member=r.oid))
            from pg_roles r where rolname=%s
        """,
            (role,),
        ).fetchone()
        print(role, "absent" if not row else "LOGIN" if row[1] else "NOLOGIN")
        if row:
            require(
                existing,
                "Role name collision without a portfolio installation. No role was adopted.",
            )
            require(
                row[2],
                "Unexpected role attributes or memberships. Review the restricted roles.",
            )
            roles[role] = row[0], row[1]
    require(
        not existing or len(roles) == 2,
        "Incomplete role set. Existing privileges and passwords were preserved.",
    )
    if marker is not None:
        require(
            marker == [roles[r][0] for r in ROLES],
            "Role identity changed. Review ownership before retrying.",
        )
    elif existing:
        # Prior version 1 installations lack the identity marker. Only accept the original grants.
        require(
            all(row[1] for row in roles.values())
            and c.execute("""
            select has_table_privilege('orvia_workspace','orvia_portfolio.turns','INSERT')
               and has_table_privilege('orvia_records','orvia_portfolio.tickets','INSERT')
        """).fetchone()[0],
            "Unrecognized legacy role assignments.",
        )
    if existing:
        count = c.execute("""
            select count(*) from pg_class where relnamespace='orvia_portfolio'::regnamespace
            and relname in ('turns','tickets','ticket_cancellations') and relrowsecurity
        """).fetchone()[0]
        print(f"RLS enabled on {count}/3 visitor tables.")
    return existing, roles, create_db_objects, create_roles


def check_security(c):
    predicate = (
        "(visitor = NULLIF(current_setting('orvia.visitor'::text, true), ''::text))"
    )
    for table in PRIVATE:
        enabled, policies, correct = c.execute(
            """
            select t.relrowsecurity,count(p.oid),
                   bool_and(p.polname='visitor_only' and p.polcmd='*' and p.polpermissive
                            and p.polroles=array[0::oid] and pg_get_expr(p.polqual,t.oid)=%s
                            and (p.polwithcheck is null or pg_get_expr(p.polwithcheck,t.oid)=%s))
            from pg_class t left join pg_policy p on p.polrelid=t.oid
            where t.relnamespace='orvia_portfolio'::regnamespace and t.relname=%s
            group by t.relrowsecurity
        """,
            (predicate, predicate, table),
        ).fetchone() or (False, 0, False)
        require(
            enabled and policies == 1 and correct,
            "Unexpected visitor policy configuration.",
        )
    require(
        c.execute("""
        select not has_table_privilege('orvia_workspace','orvia_portfolio.tickets','SELECT,INSERT,UPDATE,DELETE')
           and not has_table_privilege('orvia_workspace','orvia_portfolio.balances','SELECT,INSERT,UPDATE,DELETE')
           and not has_table_privilege('orvia_records','orvia_portfolio.turns','SELECT,INSERT,UPDATE,DELETE')
           and not has_table_privilege('orvia_records','orvia_portfolio.balances','INSERT,UPDATE,DELETE')
           and not has_column_privilege('orvia_records','orvia_portfolio.tickets','visitor','UPDATE')
           and not has_schema_privilege('orvia_records','orvia_portfolio','CREATE')
           and not has_schema_privilege('orvia_workspace','orvia_portfolio','CREATE')
           and has_type_privilege('orvia_workspace','public.vector','USAGE')
    """).fetchone()[0],
        "Unexpected effective grants. Inspect default grants and cross-role permissions.",
    )


def execute_migration(c, action):
    global stage
    stage = "Configuration and ownership"
    c.execute("set local search_path = pg_catalog, pg_temp")
    if action != "--test":
        c.execute("set local lock_timeout='10s'")
        c.execute("select pg_advisory_xact_lock(6181301)")
    existing, roles, create_objects, create_roles = inspect_database(c)
    pending = [role for role, (_, login) in roles.items() if not login]
    if action == "--test":
        if existing:
            stage = "Preflight role grants and RLS"
            check_security(c)
        else:
            require(
                create_objects and create_roles,
                "The owner needs database CREATE and CREATEROLE.",
            )
        return "Read-only preflight passed. No changes made."
    if action == "--activate":
        stage = "Activation checks"
        require(existing, "Run Setup before activation.")
        check_security(c)
        for role in pending:
            stage = "Enable " + role
            c.execute(sql.SQL("alter role {} login").format(sql.Identifier(role)))
        return "Runtime roles enabled. Run Check with the two pooled URLs."
    if action == "--refresh":
        require(existing, "Refresh requires an existing installation. Run Setup first.")
    if not existing:
        require(
            create_objects and create_roles,
            "The owner needs database CREATE and CREATEROLE.",
        )
        stage = "Create portfolio schema"
        c.execute("create schema orvia_portfolio")
        c.execute("set local password_encryption='scram-sha-256'")
        # Neon rejects client-generated verifiers at COMMIT. The random bootstrap
        # value exists only on the server. Real passwords are issued by Neon.
        for role in ROLES:
            stage = "Provision " + role
            c.execute(
                sql.SQL("""
                do $bootstrap$
                begin
                  execute format('create role {} nologin noinherit password %L',
                      gen_random_uuid()::text || upper(gen_random_uuid()::text));
                end $bootstrap$
            """).format(sql.Identifier(role))
            )
            pending.append(role)
    stage = "Enable pgvector"
    if not c.execute("select 1 from pg_extension where extname='vector'").fetchone():
        c.execute("create extension if not exists vector with schema public")
    require(
        c.execute("select to_regtype('public.vector') is not null").fetchone()[0],
        "The public vector type is unavailable.",
    )
    c.execute("set local search_path = orvia_portfolio, pg_temp")
    for block in Path("portfolio.sql").read_text().split("-- stage: ")[1:]:
        stage, statement = block.split("\n", 1)
        c.execute(statement)
    stage = "Verify restricted grants and row security"
    check_security(c)
    stage = "Seed fictional profiles"
    c.execute(Path("demo.sql").read_text())
    stage = "Ingest policy embeddings"
    c.execute("set local search_path = orvia_portfolio, public, pg_temp")
    from search import ingest

    ingest(c)
    if pending and QA:
        # The disposable test database has no Neon console or external access.
        for role in pending:
            c.execute(sql.SQL("alter role {} login").format(sql.Identifier(role)))
        pending = []
    if pending:
        return (
            "Setup complete. Reset the passwords in Neon for these NOLOGIN roles only: "
            + ", ".join(pending)
            + ". Save each password, then run Activate."
        )
    return "Portfolio migration complete. Existing credentials preserved."


def check_runtime():
    for role in ("workspace", "records"):
        if not QA:
            os.environ["ORVIA_" + role.upper() + "_URL"] = hidden(
                role + " pooled URL: "
            )
        with connect(role) as c:
            if not QA and not c.pgconn.ssl_in_use:
                raise ValueError("TLS required")
            if c.execute("select current_user").fetchone() != ("orvia_" + role,):
                raise ValueError("Invalid role")
            if role == "workspace":
                from search import retrieve

                if not retrieve(
                    "How much annual leave can I carry forward?", "HR01-4.2"
                ):
                    raise ValueError("Policy unavailable")
                forbidden = "balances"
            else:
                if not c.execute(
                    "select 1 from equipment where owner='E102'"
                ).fetchone():
                    raise ValueError("Fixture unavailable")
                forbidden = "turns"
            if c.execute(
                "select has_table_privilege(current_user,%s,'SELECT')", (forbidden,)
            ).fetchone()[0]:
                raise ValueError("Invalid grants")


def diagnostic(error, step):
    code = getattr(error, "sqlstate", None)
    state = (
        code
        if isinstance(code, str) and re.fullmatch("[0-9A-Z]{5}", code)
        else "unavailable"
    )
    # Never emit SQL, diagnostics from the server, exception text or host information.
    return f"{step} stopped (SQLSTATE {state}). {failure(error)}"


def failure(error):
    # Classify locally. libpq messages may contain hostnames, roles or input.
    if isinstance(error, StopMigration):
        return str(error)
    message = str(error).lower()
    if "only supports being given plaintext passwords" in message:
        return "Neon rejected a client-supplied password verifier. Check the operator image version."
    if "insecure password" in message:
        return "Neon rejected the bootstrap password policy at commit."
    if getattr(error, "sqlstate", None) == "XX000":
        if (
            "control plane" in message
            or getattr(error.diag, "source_function", None)
            == "SendDeltasToControlPlane"
        ):
            return "Neon rejected a control-plane change. Run Test to reconcile roles before retrying."
        return "PostgreSQL reported an internal error. Run Test before retrying."
    reason = {
        "42501": "Permission denied. Check ownership, schema CREATE and role administration.",
        "42710": "Object already exists. Review the existing installation and role names.",
        "42P01": "A required relation is missing. Review partial migration state.",
        "42704": "A required type, role or extension is missing.",
        "0A000": "This server does not support the requested feature or extension.",
        "55P03": "Migration lock unavailable. Wait for the other operation to finish.",
        "40001": "Concurrent update. Check installation state before retrying.",
    }.get(getattr(error, "sqlstate", None))
    if reason:
        return reason
    if "certificate verify failed" in message or "root certificate" in message:
        return "TLS certificate verification failed. Rebuild the portfolio image."
    if (
        "password authentication failed" in message
        or "authentication failed" in message
    ):
        return "Login failed. Copy the current URL for the selected role and database."
    if "translate host" in message or "resolve host" in message:
        return "DNS failed. Check the endpoint and Docker network."
    if "timeout" in message or "timed out" in message:
        return "Connection timed out. Check Neon status and retry after wake-up."
    if "channel binding" in message:
        return "The connection could not establish secure channel binding."
    if isinstance(error, psycopg.errors.InsufficientPrivilege):
        return "Insufficient privileges. Check the selected Neon role."
    if isinstance(error, psycopg.OperationalError):
        return "Database connection interrupted. Check the endpoint and network."
    return "Check the endpoint type, role, database and installation state."


if __name__ == "__main__":
    if MODE != "portfolio":
        sys.exit("Portfolio image required.")
    stage = "Runtime check"
    try:
        args = sys.argv[2:] if PIPE else sys.argv[1:]
        if args == ["--check"]:
            check_runtime()
            print("Runtime checks passed.")
            sys.exit(0)
        if args not in ([], ["--test"], ["--refresh"], ["--activate"]):
            sys.exit("Unknown migration command")
        stage = "Direct owner connection"
        config = parameters("admin", "" if QA else hidden("Neon direct owner URL: "))
        with psycopg.connect(**config) as connection:
            if args == ["--test"]:
                connection.read_only = True
            result = execute_migration(connection, args[0] if args else "setup")
            stage = "Transaction commit"
            connection.commit()
    except Exception as error:  # noqa: BLE001 - suppress connection details
        sys.exit(diagnostic(error, stage))
    print(result)
