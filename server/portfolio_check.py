"""Offline integration checks, restricted to the internal Compose test network."""

import time
from uuid import uuid4

import httpx
import psycopg

from evaluate import questions
from storage import QA, connect, parameters

if not QA:
    raise SystemExit("Use the isolated portfolio QA project.")
base = "http://app:10000"
headers = {"origin": base, "x-orvia": "1"}


def open_session(c, owner="E102"):
    s = c.post("/api/session", json={"owner": owner}).raise_for_status().json()
    assert s["portfolio"] and s["owner"] == owner
    c.headers["x-session-tag"] = s["tag"]
    return s


def ask(client, q="", **extra):
    result = client.post("/api/ask", json={"thread": "one", "q": q, **extra})
    return result.raise_for_status().json()


def verify(a, b):
    started = time.monotonic()
    while time.monotonic() - started < 120:
        try:
            if a.get("/api/health").status_code == 200:
                break
        except httpx.TransportError:
            pass
        time.sleep(1)
    else:
        raise AssertionError("Service unavailable")
    assert a.get("/").status_code == a.get("/Orvia-Logo.png").status_code == 200
    assert a.get("/mcp").status_code == 404
    assert (
        a.post("/api/login", json={"username": "", "password": ""}).status_code == 403
    )
    assert (
        a.post(
            "/api/session", headers={"origin": "https://invalid.example"}, json={}
        ).status_code
        == 403
    )
    assert a.post("/api/session", content=b"x" * 10001).status_code == 413
    open_session(a)
    open_session(b)
    assert len(a.get("/api/equipment").json()["devices"]) == 2
    assert a.get("/api/workspace").json()["docs"]
    a.post(
        "/api/preferences", json={"appearance": "dark", "muted": True}
    ).raise_for_status()
    assert not b.get("/api/me").json()["muted"]
    reply = ask(a, questions[3])
    assert reply["chart"]["expire"] == 7
    assert {r["id"] for r in reply["sources"]} == {"HR01-4.2", "balance"}
    assert ask(b, questions[5])["route"] == "blocked"
    assert ask(b, questions[4])["route"] == "denied"
    print("Static assets, origin, size, MCP, policy retrieval and guardrails passed")
    draft = ask(a, questions[-1])
    assert "@" not in str(draft)
    assert not a.get("/api/tickets").json()["items"]
    action = {"action": "confirm", "token": draft["token"], "request_id": str(uuid4())}
    created = ask(a, **action)
    assert ask(a, **action) == created
    items = a.get("/api/tickets").json()["items"]
    assert len(items) == 1 and "@" not in str(items)
    ref = items[0]["reference"]
    path = f"/api/tickets/{ref}"
    assert b.get(path).status_code == 404
    assert not b.get("/api/tickets").json()["items"]
    assert not ask(b, "Cancel this ticket", cancel_ref=ref).get("token")
    assert a.get(path).json()["status"] == "Open"
    assert questions[3] not in str(b.get("/api/workspace").json()["chats"])
    assert open_session(a, "E101")["appearance"] == "light"
    assert a.get(path).status_code == 404
    assert open_session(a)["appearance"] == "dark"
    assert questions[3] in str(a.get("/api/workspace").json()["chats"])
    preview = ask(a, "Cancel this ticket", cancel_ref=ref)
    ask(a, action="confirm", token=preview["token"])
    assert a.get(path).json()["status"] == "Cancelled"
    print(
        "Visitor and profile isolation, history, redaction and ticket confirmations passed"
    )
    for _ in range(14):
        if b.post("/api/ask", json={}).status_code == 429:
            break
    else:
        raise AssertionError("No session rate limit")
    for _ in range(14):
        if b.post("/api/session", json={}).status_code == 429:
            break
    else:
        raise AssertionError("No IP rate limit")
    print("Session and IP limits passed")


def check_voice():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    import main
    import providers

    clip = b"\x1aE\xdf\xa3" + bytes(48)
    path = "/api/voice?thread=qa&review=true"
    media = {"content-type": "audio/webm"}

    async def transcript(*args, **kwargs):
        return {"text": questions[1], "duration": 3}

    async def exhausted(*args, **kwargs):
        raise providers.BudgetExceeded()

    with (
        TestClient(main.app, headers=headers) as client,
        patch.object(main, "KEY", True),
    ):
        open_session(client)
        with patch.object(main, "provider", transcript):
            assert (
                client.post(path, content=bytes(48), headers=media).status_code == 415
            )
            result = client.post(path, content=clip, headers=media).raise_for_status()
            assert result.json()["transcript"] == questions[1]
        with patch.object(main, "provider", exhausted):
            assert client.post(path, content=clip, headers=media).status_code == 429
    print("Simulated voice review, audio validation and unavailable budget passed")


def check_storage():
    with connect() as c:
        assert not c.execute("select * from turns").fetchall()
        assert not c.execute(
            "select has_table_privilege(current_user,'tickets','SELECT')"
        ).fetchone()[0]
    with connect("records") as c:
        assert not c.execute("select * from tickets").fetchall()
        assert not c.execute(
            "select has_table_privilege(current_user,'balances','UPDATE')"
        ).fetchone()[0]
    with psycopg.connect(**parameters("admin", "")) as c:
        c.execute("set local search_path=orvia_portfolio,public")
        assert c.execute(
            "select extversion from pg_extension where extname='vector'"
        ).fetchone()
        c.execute("update turns set recorded=now()-interval '2 hours'")
        c.execute("update tickets set created_at=now()-interval '2 hours'")
        c.execute("select expire_visits()")
        for table in ("tickets", "ticket_cancellations", "turns"):
            assert not c.execute("select 1 from " + table).fetchone()
        assert c.execute("select reserve_call('gemini',1)").fetchone()[0]
        assert not c.execute("select reserve_call('gemini',1)").fetchone()[0]
        c.rollback()
    print("RLS, permissions, expiry, pgvector and quota counter passed")


with (
    httpx.Client(base_url=base, headers=headers, timeout=45) as first,
    httpx.Client(base_url=base, headers=headers, timeout=45) as second,
):
    verify(first, second)
check_storage()
check_voice()
