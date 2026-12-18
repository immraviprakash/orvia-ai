"""Exercise provisioning in a fresh, private QA cluster. Roll back all test DDL."""

from unittest.mock import patch

import psycopg

import portfolio_migrate as migration
from storage import QA, parameters


def check(c):
    assert not c.execute("select to_regnamespace('orvia_portfolio')").fetchone()[0]
    assert not c.execute(
        "select from pg_roles where rolname in ('orvia_workspace','orvia_records','qa_owner')"
    ).fetchall()
    c.execute("create extension if not exists vector")
    c.execute("create role qa_owner createrole")
    c.execute("grant create on database postgres to qa_owner")
    for conflict in (
        "create schema orvia_portfolio",
        "create role orvia_workspace",
        "create schema orvia_portfolio authorization qa_owner",
    ):
        with c.transaction(force_rollback=True):
            c.execute(conflict)
            c.execute("set local role qa_owner")
            try:
                migration.execute_migration(c, "setup")
            except migration.StopMigration:
                pass
            else:
                raise AssertionError("Unexpected object adopted")
    c.execute("set local role qa_owner")
    run = migration.execute_migration
    assert "NOLOGIN" in run(c, "setup")
    assert "NOLOGIN" in run(c, "setup")
    assert not c.execute(
        "select from pg_roles where rolname in ('orvia_workspace','orvia_records') and rolcanlogin"
    ).fetchall()
    # Simulate the console's independently generated password changes.
    c.execute("""do $$ begin
        execute format('alter role orvia_workspace password %L',gen_random_uuid()::text);
        execute format('alter role orvia_records password %L',gen_random_uuid()::text);
        end $$""")
    run(c, "--activate")
    run(c, "--activate")
    c.execute("set local role postgres")
    c.execute("""create temp table qa_before as
        select oid,rolpassword from pg_authid where rolname in ('orvia_workspace','orvia_records')""")
    c.execute("set local role qa_owner")
    c.execute(
        "insert into orvia_portfolio.tickets(visitor,owner,action,category,summary) values('qa','E102',gen_random_uuid(),'IT','fixture')"
    )
    run(c, "--refresh")
    run(c, "--test")
    assert c.execute("select count(*) from orvia_portfolio.tickets").fetchone() == (1,)
    assert c.execute("select count(*) from orvia_portfolio.accounts").fetchone() == (2,)
    with c.transaction(force_rollback=True):
        c.execute("alter table orvia_portfolio.turns disable row level security")
        try:
            run(c, "--test")
        except migration.StopMigration:
            pass
        else:
            raise AssertionError("Disabled RLS missed")
    c.execute("set local role postgres")
    assert c.execute("""select count(*) from pg_authid a join pg_temp.qa_before b on a.oid=b.oid
        where a.rolcanlogin and a.rolpassword=b.rolpassword""").fetchone() == (2,)
    try:
        with c.transaction():
            c.execute("""do $$ begin raise exception using errcode='XX000',
               message='Neon only supports being given plaintext passwords',detail='SENSITIVE_FIXTURE'; end $$""")
    except psycopg.Error as error:
        report = migration.diagnostic(error, "Transaction commit")
        assert (
            "XX000" in report
            and "Transaction commit" in report
            and "verifier" in report
        )
        assert "SENSITIVE_FIXTURE" not in report and "plaintext" not in report
    else:
        raise AssertionError("Expected PostgreSQL error")


if __name__ == "__main__":
    if not QA:
        raise SystemExit("Requires an isolated, fresh QA cluster.")
    with (
        psycopg.connect(**parameters("admin", "")) as conn,
        conn.transaction(force_rollback=True),
        patch.object(migration, "QA", False),
    ):
        check(conn)
    print("Provisioning, retries, permissions, collision and diagnostic checks passed.")
