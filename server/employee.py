import hmac
import os
from pathlib import Path
from typing import Literal
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from privacy import clean, unsafe
from storage import PUBLIC, connect, visitor

key = os.environ["ORVIA_INTERNAL"] if PUBLIC else Path("/auth/token").read_text()
if len(key.strip()) < 32:
    raise RuntimeError("Missing service credential")
service = FastMCP(
    "Orvia records",
    host="127.0.0.1" if PUBLIC else "0.0.0.0",
    log_level="CRITICAL" if PUBLIC else "INFO",
    port=8001,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:8001" if PUBLIC else "mcp:8001"],
    ),
)


def principal():
    request = service.get_context().request_context.request
    if not hmac.compare_digest(
        request.headers.get("authorization", ""), "Bearer " + key
    ):
        raise ValueError("Denied")
    if PUBLIC:
        scope = request.headers.get("x-visitor")
        if not scope:
            raise ValueError("Denied")
        visitor.set(scope)
    owner = request.headers.get("x-owner")
    with db() as c:
        if not c.execute(
            "select owner from accounts where owner=%s", (owner,)
        ).fetchone():
            raise ValueError("Denied")
    return owner


def db():
    return connect("records")


@service.tool()
def get_leave_balance(employee_id: str) -> dict:
    owner = principal()
    if employee_id != owner:
        raise ValueError("Denied")
    with db() as c:
        row = c.execute(
            "select yr,granted,taken,eligible from balances where owner=%s and yr=2026 and kind='annual'",
            (owner,),
        ).fetchone()
        if not row:
            raise ValueError("Unavailable")
        return dict(zip(["year", "granted", "taken", "eligible"], row))


@service.tool()
def create_ticket(action: UUID, category: Literal["IT", "HR"], summary: str) -> dict:
    owner = principal()
    if unsafe(summary) or len(summary) > 1024:
        raise ValueError("Invalid")
    with db() as c:
        c.execute(
            "insert into tickets(owner,action,category,summary) values (%s,%s,%s,%s) on conflict(action) do nothing",
            (owner, action, category, clean(summary)),
        )
        ref, status = c.execute(
            "select id,status from tickets where owner=%s and action=%s",
            (owner, action),
        ).fetchone()
        return {"reference": ref, "status": status}


@service.tool()
def get_ticket_status(reference: int) -> dict:
    owner = principal()
    with db() as c:
        row = c.execute(
            "select status from tickets where owner=%s and id=%s",
            (owner, reference),
        ).fetchone()
        return {"status": row[0] if row else "Unavailable"}


@service.tool()
def cancel_ticket(reference: int, action: UUID) -> dict:
    """The API supplies the approved action once the employee confirms."""
    owner = principal()
    with db() as c:
        row = c.execute(
            "select status from tickets where owner=%s and id=%s for update",
            (owner, reference),
        ).fetchone()
        if not row:
            return {"status": "Unavailable"}
        if row[0] != "Open":
            replay = c.execute(
                "select 1 from ticket_cancellations where ticket_id=%s and action=%s",
                (reference, action),
            ).fetchone()
            return {"status": row[0], "applied": bool(replay)}
        c.execute(
            "insert into ticket_cancellations(ticket_id,action) values (%s,%s)",
            (reference, action),
        )
        c.execute(
            "update tickets set status='Cancelled' where id=%s and owner=%s and status='Open'",
            (reference, owner),
        )
        return {"status": "Cancelled", "applied": True}


@service.tool()
def list_equipment() -> dict:
    owner = principal()
    with db() as c:
        rows = c.execute(
            "select asset,model,kind,warranty::text from equipment where owner=%s order by asset limit 100",
            (owner,),
        )
        return {
            "devices": [
                dict(
                    zip(
                        ("asset", "model", "kind", "warranty"),
                        [clean(v) if v else None for v in row],
                    )
                )
                for row in rows
            ]
        }


def ticket_row(row):
    ref, category, text, status, created, cancelled = row
    summary = clean(text) if not unsafe(text) else "Details withheld"
    return {
        "reference": ref,
        "category": clean(category),
        "subject": summary.removeprefix("Subject — ").split(" Department — ")[0][:100],
        "summary": summary,
        "status": status
        if status
        in ("Submitted", "Open", "In progress", "Resolved", "Closed", "Cancelled")
        else "Unavailable",
        "created": created,
        "cancelled": cancelled,
    }


SELECT_TICKET = """select t.id,t.category,t.summary,t.status,t.created_at::text,r.cancelled_at::text
from tickets t left join ticket_cancellations r on r.ticket_id=t.id where owner=%s"""


@service.tool()
def list_tickets(before: int = 0, query: str = "", status: str = "") -> dict:
    owner = principal()
    with db() as c:
        count = c.execute(
            "select count(*) from tickets where owner=%s and status in ('Submitted','Open','In progress')",
            (owner,),
        ).fetchone()[0]
        rows = c.execute(
            SELECT_TICKET
            + """ and (%s=0 or t.id<%s) and (%s='' or status=%s)
          and position(lower(%s) in lower(concat('#',t.id,' ',category,' ',summary)))>0 order by t.id desc limit 51""",
            (owner, before, before, status, status, query[:100]),
        ).fetchall()
        return {
            "active": count,
            "items": [ticket_row(row) for row in rows[:50]],
            "more": len(rows) > 50,
        }


@service.tool()
def ticket_detail(reference: int) -> dict:
    owner = principal()
    with db() as c:
        row = c.execute(SELECT_TICKET + " and t.id=%s", (owner, reference)).fetchone()
        return {"ticket": ticket_row(row) if row else None}


if __name__ == "__main__":
    service.run(transport="streamable-http")
