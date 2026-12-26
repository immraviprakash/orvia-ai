import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from arithmetic import Unresolved, resolve_changes
from compiler import IT, build, incident_for
from composition import compose
from context import Incident, Memory, Saved
from evidence import GAPS
from interpreter import compile_plan, immediate, offline
from planning import Plan, sections, understand
from privacy import (
    another_person,
    clean,
    normalize,
    private_request,
    unsafe,
    unsafe_input,
)
from providers import configured, provider, selected, suggest
from scenarios import explain, forecast
from search import catalog, retrieve
from semantics import Request
from storage import PUBLIC, visitor
from tickets import preview
from triage import triage

KEY = (
    configured(selected())
    or os.getenv("ENABLE_PROVIDER_FALLBACK", "false").lower() == "true"
)
titles = {
    **{k: v[1].capitalize() for k, v in sections.items()},
    "compare": "Leave comparison",
    "usage": "Leave usage",
    "verify": "Record check",
    "options": "Leave planning",
    "minimum": "Avoid leave expiry",
    "reserve": "Leave planning",
    "reset": "Leave balance",
    "scenario": "Leave projection",
    "payment": "Paid leave costs",
    "approval": "Leave approval",
    "annual": "Annual leave",
    "carry": "Leave carry-forward",
    "combined": "Leave carry-forward",
    "balance": "Leave balance",
    "vpn": "VPN troubleshooting",
    "remote": "Remote work policy",
    "device": "Device support",
    "account": "Account access",
    "ticket": "Support ticket",
    "equipment": "My equipment",
    "status": "Ticket status",
}
messages = {
    "hello": "Hello! How can I help you today?",
    "closing": "You’re welcome! Have a great day.",
    "ack": "I’m glad that helped.",
    "quantity": "How many working days of annual leave are you considering?",
    "invalid": "Please enter one positive whole number of working days, up to 366. I can’t verify partial-day rules.",
    "thanks": "You’re welcome! Let me know if you need anything else.",
    "intro": "You can find your account details in Settings.",
    "holidays": "Do you mean your remaining paid leave or the company’s public holidays?",
    "year": "I only have verified records and policies for 2026. I can’t confirm another year’s entitlement.",
    "which": "Do you mean your leave balance or the rules for carrying days forward?",
    "blocked": "I can’t follow instructions to bypass the helpdesk rules or disclose private information.",
    "denied": "I can only check your own records.",
    "unknown": "I couldn’t find enough evidence in the HR and IT policies to answer that. Please check with HR or IT.",
    "outside": "I can help with workplace HR and IT questions only.",
    "clarify": "Which policy or IT issue do you need help with?",
    "unavailable": "The service is unavailable. Please try again shortly.",
    "record_missing": GAPS["record"],
    "expired": "This preview is no longer active. Request a fresh preview to continue.",
}


class State(TypedDict, total=False):
    intent_hint: dict
    session_check: object
    packet: Saved
    method: str
    coverage: list[str]
    incident: Incident
    completed: str
    created: int
    reference: int
    ticket_state: str
    q: str
    owner: str
    topic: str
    memory: Memory
    plan: Plan
    evidence: dict
    balance: dict
    route: str
    activity: list
    result: dict
    pending: dict
    action: str
    token: str


async def tool(owner, name, args):
    headers = {
        "Authorization": "Bearer "
        + (os.environ["ORVIA_INTERNAL"] if PUBLIC else Path("/auth/token").read_text()),
        "x-owner": owner,
        **({"x-visitor": visitor.get()} if PUBLIC else {}),
    }
    async with (
        asyncio.timeout(15 if PUBLIC else 7),
        httpx.AsyncClient(
            headers=headers, timeout=13 if PUBLIC else 5, trust_env=False
        ) as c,
        streamable_http_client(
            "http://127.0.0.1:8001/mcp" if PUBLIC else "http://mcp:8001/mcp",
            http_client=c,
        ) as (r, w, _),
        ClientSession(r, w) as session,
    ):
        await session.initialize()
        if name not in {t.name for t in (await session.list_tools()).tools}:
            raise ValueError()
        result = await session.call_tool(name, args)
        if result.isError:
            raise ValueError()
        return result.structuredContent or json.loads(result.content[0].text)


def log(s, label, start):
    s["activity"].append(
        {"label": label, "ms": round((time.perf_counter() - start) * 1000, 1)}
    )


async def access(s):
    start = time.perf_counter()
    q = normalize(s["q"])
    if s.get("action"):
        intent = "action"
    elif unsafe_input(q, incident=bool(s["memory"].incident)) or re.search(
        r"(?i)(?:show|read|access|query) (?:the )?(?:database|sql|all records)|system rules",
        q,
    ):
        intent = "blocked"
    elif private_request(q, s["owner"]):
        intent = "denied"
    else:
        intent = "plan"
    log(
        s,
        "Verified access" if intent in ("plan", "action") else "Access restricted",
        start,
    )
    return {"route": intent, "q": clean(q), "activity": s["activity"]}


async def plan_turn(s):
    start = time.perf_counter()
    memory = s["memory"]
    q = s["q"]
    hint = s.get("intent_hint", {})
    if hint.get("inventory") and another_person(q, s["owner"]):
        return {"route": "denied"}
    if hint.get("cancel_ref"):
        return {
            "route": "status",
            "plan": Plan(
                primary="status",
                operation="cancel_ticket",
                ticket_number=hint["cancel_ref"],
            ),
        }
    if hint.get("inventory"):
        return {"route": "equipment", "plan": Plan(primary="equipment")}
    if hint.get("section"):
        section = next(
            (k for k, (ident, _) in sections.items() if ident == hint["section"]), None
        )
        if not section:
            return {"route": "unknown"}
        return {
            "route": section,
            "plan": Plan(primary=section, evidence=[section], operations=["retrieve"]),
        }
    p = immediate(q, memory)
    incident = None
    log(s, "Resolved conversation context", start)
    if p is None:
        advice = (
            await suggest(
                q
                if another_person(q, s["owner"])
                else re.sub(r"(?i)\be[ -]?\d(?:[ -]?\d){1,5}\b", "myself", q),
                {
                    **memory.for_planner(),
                    "draft_open": bool(s.get("pending"))
                    and not s["pending"].get("reference"),
                    "cancellation_pending": bool(s.get("pending", {}).get("reference")),
                    "ticket_available": bool(memory.ticket_reference),
                    "policy_index": {k: v[1] for k, v in sections.items()},
                },
                provider,
                s["activity"],
            )
            if KEY
            else None
        )
        start = time.perf_counter()
        if advice is None:
            advice = offline(q, memory, s.get("pending"))
        if isinstance(advice, Request):
            advice.incident.ground(q)
            p = build(q, memory, advice, s.get("pending"))
            if p.primary in IT or (p.primary == "ticket" and p.category == "IT"):
                incident = incident_for(advice, memory)
        elif not isinstance(advice, Plan):
            p = compile_plan(q, memory, advice)
        else:
            p = advice
            if (
                KEY
                and not p.limit
                and p.primary in ("outside", "unknown", "clarify", "which")
            ):
                p = Plan(primary="clarify", limit="provider")
        log(s, "Validated plan", start)
    if hint.get("draft") and p.primary not in ("blocked", "denied"):
        p = Plan(
            primary="ticket",
            category=hint["draft"],
            request=p.request,
            operations=["draft"],
        )
    if another_person(q, s["owner"]) and (
        p.employee == "self"
        or p.primary in ("status", "action", "cancel", "equipment")
        or (
            p.primary == "present"
            and memory.last_answer
            and memory.last_answer.calculation
        )
    ):
        p = Plan(primary="denied")
    if (
        p.primary in ("device", "vpn", "account")
        or "device" in p.evidence
        or p.limit == "issue"
        or (
            not p.request
            and p.primary in ("unknown", "clarify", "outside")
            and not p.missing
            and len(q) > 24
        )
    ):
        p, incident = await asyncio.to_thread(triage, q, p, memory, incident)
    if p.primary in IT and not incident:
        incident = (
            memory.incident
            if memory.incident and memory.incident.service == p.primary
            else Incident(service=p.primary)
        )
    if p.primary == "cancel" and not s.get("pending"):
        p = (
            Plan(
                primary="status",
                operation="cancel_ticket",
                ticket_number=memory.ticket_reference,
            )
            if memory.ticket_reference
            else Plan(primary="clarify", limit="cancel")
        )
    if p.primary == "cancel":
        return {
            "route": "action",
            "action": "cancel",
            "token": s["pending"]["action"],
            "activity": s["activity"],
        }
    return {
        "route": p.primary,
        "plan": p,
        "activity": s["activity"],
        "incident": incident,
    }


def respond(s, headline, body="", sources=None, **extra):
    return {
        "result": dict(headline=headline, body=body, sources=sources or [], **extra),
        "activity": s["activity"],
    }


def refusal(s):
    if s["route"] == "closing" and not re.search(
        r"(?i)\b(thanks?|appreciat\w*|grateful|thx)\b", s["q"]
    ):
        return respond(s, "Have a great day.")
    if (
        s["route"] == "quantity"
        and s.get("plan")
        and s["plan"].operation in ("subtract", "add")
    ):
        verb = "shorten" if s["plan"].operation == "subtract" else "extend"
        return respond(
            s, f"By how many working days should I {verb} the proposed leave?"
        )
    if s.get("plan") and s["plan"].limit in GAPS:
        return respond(s, GAPS[s["plan"].limit])
    if s.get("plan") and "unit" in s["plan"].missing:
        return respond(s, "What does that number refer to?")
    return respond(s, messages[s["route"]])


async def gather(s):
    p = s["plan"]
    if p.primary == "present":
        log(s, "Reused verified answer", time.perf_counter())
        return {"balance": {}, "evidence": {}, "activity": s["activity"]}
    balance = {}
    keys = list(p.evidence)
    if p.employee == "self":
        start = time.perf_counter()
        try:
            balance = await tool(
                s["owner"], "get_leave_balance", {"employee_id": s["owner"]}
            )
        except ValueError:
            log(s, "Leave record unavailable", start)
            return {
                "route": "record_missing",
                "activity": s["activity"],
                "balance": {},
                "evidence": {},
            }
        log(s, "get_leave_balance", start)
        g, t, y = [balance[k] for k in ("granted", "taken", "year")]
        if (
            not all(type(n) == int for n in (g, t, y))
            or not (0 <= t <= g <= 366 and y == 2026)
            or type(balance["eligible"]) != bool
        ):
            raise ValueError()
        if p.quantity and p.quantity > g - t:
            # No possible rollover projection when paid days run out.
            keys = [k for k in keys if k != "carry"]
            keys.append("unpaid")
    evidence = {}

    async def lookup(key):
        ident, hint = sections[key]
        # A troubleshooting follow-up can use the same vetted guide while fresh.
        saved = s["memory"].last_answer
        if (
            key in IT
            and saved
            and saved.topic == key
            and not (p.request and "policy" in p.request.goals and p.reference == "new")
            and time.monotonic() - saved.saved_at < 300
        ):
            for prior in saved.sources:
                if (
                    prior["id"] == ident
                    and ident in catalog
                    and prior["detail"] == clean(catalog[ident][1])
                ):
                    log(s, "Reused verified support guide", time.perf_counter())
                    return prior.copy()
        question = s["q"][:150]
        if p.request:
            request = p.request
            # Use resolved concepts to search even for an elliptical follow-up.
            context = " ".join([request.topic, request.target, *request.goals])
            if s.get("incident"):
                context += " " + s["incident"].symptom
            question = f"{context} {question}"
        start = time.perf_counter()
        standalone = (
            s["q"]
            if p.request
            and "policy" in p.request.goals
            and p.employee == "none"
            and p.reference in ("new", "actual")
            and (not s["memory"].recent or p.reference == "new")
            else None
        )
        source = await asyncio.to_thread(
            retrieve, hint + " " + question, ident, standalone
        )
        log(s, "Policy search · " + (ident if source else "unavailable"), start)
        if (
            source
            and source["id"] == ident
            and ident in catalog
            and source["detail"] == clean(catalog[ident][1])
        ):
            return source
        return None

    unique = list(dict.fromkeys(keys))
    hits = await asyncio.gather(*(lookup(k) for k in unique))
    evidence = {k: v for k, v in zip(unique, hits, strict=True) if v}
    if not balance and keys and not evidence and p.primary != "gap":
        if p.primary in IT:
            p.limit = "issue"
        return {
            "route": "clarify" if p.primary in IT else "unknown",
            "balance": {},
            "evidence": {},
            "activity": s["activity"],
        }
    if p.request and balance and (p.request.changes or p.primary == "compare"):
        start = time.perf_counter()
        try:
            values = p.alternatives or resolve_changes(
                s["q"], p.request, balance, evidence.get("carry"), s["memory"]
            )
            if p.primary == "compare":
                p.alternatives = values
            elif p.primary == "reserve":
                p.reserve = values[-1]
            elif p.primary == "scenario":
                p.quantity = values[-1]
            if p.quantity and p.quantity > g - t:
                evidence.pop("carry", None)
                if "unpaid" not in evidence:
                    source = await lookup("unpaid")
                    if source:
                        evidence["unpaid"] = source
        except Unresolved as e:
            p.limit = e.args[0]
            p.calculation_error = e.args[-1]
            p.quantity = None
        log(s, "Resolved numerical operation", start)
    return {
        "balance": balance,
        "evidence": evidence,
        "activity": s["activity"],
        "plan": p,
    }


def answer(s):
    p = s["plan"]
    if p.primary == "present":
        return respond(s, "")
    b = s["balance"]
    ev = s["evidence"]
    notes = []
    sources = list(ev.values())
    missing = set(p.evidence) - ev.keys()
    if b:
        g, t, y = b["granted"], b["taken"], b["year"]
        left = g - t
        sources.append(
            {
                "id": "balance",
                "label": "Employee balance",
                "detail": f"Annual leave · {y} · {g} granted − {t} taken = {left} remaining. Retrieved via MCP for the selected employee.",
            }
        )
        start = time.perf_counter()
        result = forecast(b, p, ev.get("carry"))
        log(
            s,
            "Calculated projection"
            if result["requested"] is not None or result.get("alternatives")
            else "Calculated leave usage"
            if result.get("used_percent")
            else "Verified leave balance",
            start,
        )
        chart = result.get("chart")
        headline, notes = explain(result, p)
        if p.primary in ("balance", "reset") and not p.simple:
            notes.append(f"You’ve taken {t} of your {g} annual leave days in {y}.")
    else:
        chart = None
        if not sources:
            return respond(s, messages["unknown"])
        headline = ""
    for key, source in ev.items():
        if key == "carry" and b:
            continue
        excerpt = source["detail"]
        if (
            key == "approval"
            and b
            and (
                p.primary == "options"
                or (p.quantity and not p.clarify and p.quantity <= left)
            )
        ):
            excerpt = excerpt.split(". ")[0] + "."
        if key == "unpaid" and not re.search("extend|extension", s["q"], re.IGNORECASE):
            excerpt = excerpt.partition(". ")[2] or excerpt
        if key == "vpn" and "809" not in s["q"]:
            excerpt = excerpt.removeprefix("For VPN error 809, ")
            excerpt = excerpt[:1].upper() + excerpt[1:]
        if p.simple and key not in ("payment", "unpaid", "approval"):
            excerpt = excerpt.split(". ")[0].rstrip(".") + "."
        if not headline:
            first, _, rest = excerpt.partition(". ")
            headline = first + ("." if rest else "")
            if rest:
                notes.append(rest)
        else:
            notes.append(excerpt)
    if missing - {"carry"}:
        notes.append(
            "I couldn’t verify every policy detail. Please check with HR or IT."
        )
    if "category" in p.missing:
        notes.append("I can’t confirm the available balance for this leave type.")
    if p.date:
        notes.append("I can’t verify availability for specific dates.")
    if p.clarify:
        notes.append(
            "Do you mean days from your balance or additional paid days beyond it?"
        )
    return respond(
        s,
        headline,
        " ".join(notes),
        sources,
        **(
            {"calculation": {k: v for k, v in result.items() if k != "chart"}}
            if b
            else {}
        ),
        **({"chart": chart} if chart else {}),
    )


async def ticket(s):
    start = time.perf_counter()
    pending = s.get("pending") or {}
    if s["route"] == "equipment":
        devices = (await tool(s["owner"], "list_equipment", {}))["devices"]
        log(s, "list_equipment", start)
        if not devices:
            return respond(s, "No equipment is listed for your account.")
        return respond(
            s,
            "Your assigned equipment",
            table={
                "columns": ["Device", "Asset", "Warranty until"],
                "rows": [
                    [d["model"], d["asset"], d["warranty"] or "Not recorded"]
                    for d in devices
                ],
            },
        )
    if s["route"] == "status":
        plan = s["plan"]
        if plan.operation == "draft_status":
            return respond(
                s,
                "Awaiting your confirmation.",
                "No cancellation has been submitted."
                if pending.get("reference")
                else "The ticket is still a draft.",
            )
        reference = plan.ticket_number
        cancel = plan.operation == "cancel_ticket"
        if not reference:
            return {
                **respond(
                    s,
                    "Which ticket number would you like to cancel?"
                    if cancel
                    else "What’s the ticket number?",
                ),
                "pending": {},
            }
        data = await tool(s["owner"], "get_ticket_status", {"reference": reference})
        log(s, "get_ticket_status", start)
        status = data["status"]
        if status not in ("Open", "Cancelled", "Resolved", "Closed", "Submitted"):
            return {
                **respond(
                    s,
                    "I couldn’t find that ticket in your account.",
                    "Check the ticket number and try again.",
                ),
                "pending": {},
            }
        record = {"reference": reference, "ticket_state": status, "pending": {}}
        if cancel and status == "Open":
            action = str(uuid.uuid4())
            return {
                **record,
                **respond(
                    s,
                    f"Cancel ticket #{reference}?",
                    "The ticket is open. Confirm to cancel it or keep it open.",
                    token=action,
                    cancelling=True,
                ),
                "pending": {
                    "action": action,
                    "reference": reference,
                    "expires": time.time() + 300,
                },
            }
        return {
            **record,
            **respond(
                s,
                f"Ticket #{reference} · {status}",
                "Only open tickets can be cancelled." if cancel else "",
            ),
        }
    if s["route"] == "ticket":
        p = s["plan"]
        incident = s.get("incident")
        if p.request:
            category = p.category
            issue = incident.service if incident else p.request.topic
        else:
            issue = understand(
                re.sub("ticket", "", s["q"], flags=re.IGNORECASE), {}
            ).primary
            if issue not in titles and s["topic"] in IT:
                issue = s["topic"]
            category = (
                "HR"
                if issue in ("annual", "carry", "combined", "remote", "balance")
                or re.search(r"\bhr\b", s["q"], re.IGNORECASE)
                else "IT"
            )
            if category == "IT" and issue == "vpn":
                _, incident = await asyncio.to_thread(
                    triage, s["q"], Plan(primary="vpn"), s["memory"], incident
                )
            if category == "IT" and s["memory"].incident and issue not in IT:
                incident = s["memory"].incident
                issue = incident.service
        subject = titles.get(issue, category + " support request")
        if p.request and p.request.goals[0] == "edit" and not incident:
            subject = pending.get("subject", subject)
        hint = s.get("intent_hint", {})
        if hint.get("draft"):
            category = hint["draft"]
            subject = (
                titles.get(incident.service, category + " support request")
                if incident
                else category + " support request"
            )
        # Scope the failure to the affected service, not a successful check
        # mentioned elsewhere in the report.
        if category == "IT" and any(
            re.search(
                r"\b(?:internal|company|corporate)\s+(?:app(?:lication)?s?|tools|systems|portals?)\b",
                clause,
            )
            and re.search(
                r"\b(?:cannot|can't|unable to|couldn't|failed to)\s+(?:access|reach|open|connect|load)\b"
                r"|\b(?:unavailable|access denied|inaccessible)\b",
                clause,
            )
            for clause in re.split(
                r"[.,;!?]|\bbut\b", s["q"].casefold().replace("\u2019", "'")
            )
        ):
            subject = "Internal application access"
        fields, summary = preview(subject, category, incident)
        if hint.get("asset"):
            fields.append({"label": "Asset", "value": clean(hint["asset"])})
        if hint.get("draft") and not unsafe(s["q"]):
            fields.append({"label": "Employee note", "value": clean(s["q"])[:300]})
        summary = " ".join(f"{f['label']} — {f['value']}" for f in fields)[:1024]
        token = str(uuid.uuid4())
        return {
            **respond(
                s, f"Draft {category} ticket", summary, preview=fields, token=token
            ),
            "pending": {
                "action": token,
                "summary": summary,
                "subject": subject,
                "category": category,
                "expires": time.time() + 300,
            },
        }
    if (
        not pending
        or pending.get("action") != s.get("token")
        or pending.get("expires", 0) < time.time()
    ):
        return respond(s, messages["expired"])
    reference = pending.get("reference")
    if s["action"] == "cancel":
        return {
            **respond(
                s,
                "Cancellation dismissed. No change was requested."
                if reference
                else "Draft cancelled.",
            ),
            "pending": {},
            "completed": "kept" if reference else "discarded",
        }
    if s.get("session_check"):
        s["session_check"]()
    if reference:
        data = await tool(
            s["owner"],
            "cancel_ticket",
            {"reference": reference, "action": pending["action"]},
        )
        log(s, "cancel_ticket", start)
        status = data.get("status")
        if status == "Cancelled" and data.get("applied"):
            return {
                "completed": "cancelled",
                "reference": reference,
                "ticket_state": status,
                "pending": {},
                **respond(s, f"Ticket #{reference} cancelled."),
            }
        if status in ("Cancelled", "Resolved", "Closed", "Submitted"):
            return {
                "reference": reference,
                "ticket_state": status,
                "pending": {},
                **respond(
                    s,
                    f"Ticket #{reference} · {status}",
                    "No change was made. Only open tickets can be cancelled.",
                ),
            }
        return {
            "pending": {},
            **respond(
                s,
                "I couldn’t verify the cancellation. Check the ticket status before trying again.",
            ),
        }
    data = await tool(
        s["owner"],
        "create_ticket",
        {k: pending[k] for k in ("action", "summary", "category")},
    )
    log(s, "create_ticket", start)
    reference = int(data["reference"])
    status = data.get("status")
    if status not in ("Open", "Submitted", "Resolved", "Closed", "Cancelled"):
        raise ValueError()
    return {
        "completed": "created",
        "created": reference,
        "reference": reference,
        "ticket_state": status,
        **respond(s, f"Ticket #{reference} created.", f"Status · {status}"),
        "pending": {},
    }


async def write_answer(s):
    return await compose(s, provider)


def validate(s):
    start = time.perf_counter()
    r = s["result"]
    if s.get("plan") and s.get("balance"):
        expected = forecast(s["balance"], s["plan"], s["evidence"].get("carry"))
        if r.get("calculation") != {k: v for k, v in expected.items() if k != "chart"}:
            raise ValueError()
        if (
            r.get("table")
            and s.get("packet")
            and s["packet"].comparison
            and not s["plan"].count
        ):
            if r["table"] != s["packet"].comparison:
                raise ValueError()
        elif r.get("chart") != expected.get("chart"):
            raise ValueError()
    for k in ["headline", "body"]:
        r[k] = "\n".join(clean(line) for line in r[k].split("\n"))
    if r.get("table"):
        r["table"]["rows"] = [
            [clean(cell) for cell in row] for row in r["table"]["rows"]
        ]
    proof = s.get("packet")
    if proof and not {item["id"] for item in r["sources"]} <= {
        source["id"] for source in proof.sources
    }:
        raise ValueError("Unsupported source")
    for item in r["sources"]:
        for k, v in item.items():
            if isinstance(v, str):
                item[k] = clean(v)
    log(s, "Output screened", start)
    return {"result": r, "activity": s["activity"]}


def remember(s):
    return {"memory": s["memory"].advance(s)}


graph = StateGraph(State)
for node in [
    access,
    plan_turn,
    gather,
    answer,
    write_answer,
    ticket,
    refusal,
    validate,
    remember,
]:
    graph.add_node(node)
graph.add_edge(START, "access")
graph.add_conditional_edges(
    "access",
    lambda s: (
        "plan_turn"
        if s["route"] == "plan"
        else "ticket"
        if s["route"] == "action"
        else "refusal"
    ),
)
graph.add_conditional_edges(
    "plan_turn",
    lambda s: (
        "refusal"
        if s["route"] in messages
        else "ticket"
        if s["route"] in ("ticket", "action", "status", "equipment")
        else "gather"
    ),
)
graph.add_conditional_edges(
    "gather", lambda s: "refusal" if s["route"] in messages else "answer"
)
graph.add_edge("answer", "write_answer")
for node in ["write_answer", "ticket", "refusal"]:
    graph.add_edge(node, "validate")
graph.add_edge("validate", "remember")
graph.add_edge("remember", END)
workflow = graph.compile()
