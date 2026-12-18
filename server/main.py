import asyncio
import hashlib
import os
import secrets
import time
import uuid
from collections import deque
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from agent import messages, titles, tool, workflow
from context import Memory
from privacy import clean, unsafe
from providers import BudgetExceeded, configured, provider, selected
from search import catalog, db
from storage import MODE, PROJECT, PUBLIC, QA, hash_password, verify, visitor

if PUBLIC:
    from fastapi.staticfiles import StaticFiles

    import portfolio

KEY = configured("groq") and os.getenv("STT_PROVIDER", "groq") == "groq"


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
sessions = {}
CLIP_SECONDS = 90


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _error: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid request. Check the question and session."},
    )


@app.middleware("http")
async def protect(req: Request, next):
    if PUBLIC:
        try:
            return await portfolio.protect(
                req, next, sessions.get(req.cookies.get(cookie))
            )
        except Exception as error:  # noqa: BLE001 - never log DB errors or request content
            print("Request unavailable", type(error).__name__, flush=True)
            return JSONResponse(
                {"detail": "Service unavailable. Please retry."}, status_code=503
            )
    if req.method != "GET":
        if (
            req.headers.get("origin")
            not in (
                None,
                *[
                    f"{'https' if secure else 'http'}://{host}:{os.getenv('WEB_PORT', '3010')}"
                    for host in ("localhost", "127.0.0.1")
                ],
            )
            or req.headers.get("x-orvia") != "1"
        ):
            return Response(status_code=403)
        if int(req.headers.get("content-length", "9999999")) > (
            5000000 if req.url.path.endswith("/voice") else 10000
        ):
            return Response(status_code=413)
    res = await next(req)
    res.headers["Cache-Control"] = "no-store"
    return res


@app.get("/api/health")
def health():
    if PUBLIC:
        return {"ok": True}
    with db() as c:
        count = c.execute("select count(*) from chunks").fetchone()[0]
    if not count:
        raise HTTPException(503)
    return {
        "live": bool(KEY),
        "sections": count,
        "planner": selected() if configured(selected()) else "local",
    }


cookie = "orvia_" + PROJECT + "_" + MODE
secure = not QA if PUBLIC else os.getenv("HTTPS_ONLY", "false") == "true"
attempts = deque()
dummy = hash_password(secrets.token_urlsafe()) if MODE == "authenticated" else None


def current(req, bootstrap=False):
    row = sessions.get(req.cookies.get(cookie))
    if not row or row["ttl"] < time.time():
        raise HTTPException(401)
    if (
        not bootstrap
        and req.headers.get(
            "x-session-tag",
            None
            if (
                PUBLIC
                or MODE == "authenticated"
                or req.headers.get("origin")
                or req.headers.get("sec-fetch-site")
            )
            else row["tag"],
        )
        != row["tag"]
    ):
        raise HTTPException(401)
    if PUBLIC:
        visitor.set(row["visitor"])
    return row


class Identity(BaseModel):
    owner: str | None = None


class Login(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=256)


def profile(owner):
    with db() as c:
        return c.execute(
            "select owner,name,email,muted,appearance,read_typed from accounts where owner=%s",
            (owner,),
        ).fetchone()


def describe(row):
    if PUBLIC:
        prefs = row["prefs"].get(row["owner"], {})
        return {
            "mode": "demo",
            "portfolio": True,
            "tag": row["tag"],
            "owner": row["owner"],
            "name": row["names"][row["owner"]],
            "email": None,
            "muted": False,
            "appearance": "light",
            "readTyped": False,
            **prefs,
            "choices": [
                {"owner": key, "name": value} for key, value in row["names"].items()
            ],
            "live": bool(KEY),
            "expiry": row["ttl"],
            "clipSeconds": CLIP_SECONDS,
        }
    owner, name, email, muted, appearance, typed = profile(row["owner"])
    choices = []
    if MODE == "demo":
        with db() as c:
            choices = [
                {"owner": i, "name": n}
                for i, n in c.execute(
                    "select owner,name from accounts where password_hash is null order by owner desc"
                )
            ]
    return {
        "mode": MODE,
        "tag": row["tag"],
        "owner": owner,
        "name": name,
        "email": email,
        "muted": muted,
        "appearance": appearance,
        "readTyped": typed,
        "choices": choices,
        "live": bool(KEY),
        "expiry": row["ttl"],
        "clipSeconds": CLIP_SECONDS,
    }


def issue(req, res, owner, names=None):
    previous = sessions.get(req.cookies.get(cookie)) or {}
    if previous.get("ttl", 0) <= time.time():
        previous = {}
    for key in list(sessions):
        if key == req.cookies.get(cookie) or sessions[key]["ttl"] < time.time():
            sessions.pop(key, None)
    if PUBLIC and len(sessions) >= 96:
        raise HTTPException(429, "Demo busy. Please retry later.")
    sid = secrets.token_urlsafe()
    sessions[sid] = {
        "owner": owner,
        "tag": secrets.token_urlsafe(),
        "ttl": time.time() + 3600,
        "threads": {},
        "lock": asyncio.Lock(),
    }
    if PUBLIC:
        sessions[sid].update(
            visitor=previous.get("visitor") or secrets.token_hex(32),
            prefs=previous.get("prefs", {}),
            names=names,
            ttl=previous.get("ttl", sessions[sid]["ttl"]),
        )
        asyncio.get_running_loop().call_later(
            max(0, sessions[sid]["ttl"] - time.time()), sessions.pop, sid, None
        )
    res.set_cookie(
        cookie,
        sid,
        httponly=True,
        samesite="strict",
        secure=secure,
        max_age=3600,
        path="/api",
    )
    return describe(sessions[sid])


@app.get("/api/me")
async def me(req: Request):
    try:
        return describe(current(req, True))
    except HTTPException:
        return {"mode": "demo" if PUBLIC else MODE}


@app.post("/api/session")
async def session(identity: Identity, req: Request, res: Response):
    if PUBLIC:
        names = await asyncio.to_thread(portfolio.profiles)
        owner = identity.owner or "E102"
        if owner not in names:
            raise HTTPException(403)
        return issue(req, res, owner, names)
    if MODE != "demo":
        raise HTTPException(403)
    with db() as c:
        row = c.execute(
            "select owner from accounts where password_hash is null and (%s::text is null or owner=%s) order by owner desc limit 1",
            (identity.owner, identity.owner),
        ).fetchone()
    if not row:
        raise HTTPException(403)
    return issue(req, res, row[0])


@app.post("/api/login")
async def login(data: Login, req: Request, res: Response):
    if MODE != "authenticated":
        raise HTTPException(403)
    now = time.monotonic()
    while attempts and now - attempts[0] > 60:
        attempts.popleft()
    if len(attempts) >= 8:
        raise HTTPException(429)
    attempts.append(now)
    with db() as c:
        row = c.execute(
            "select owner,password_hash from accounts where password_hash is not null and (owner=upper(%s) or email=lower(%s))",
            (data.username.strip(), data.username.strip()),
        ).fetchone()
    if (
        not await asyncio.to_thread(verify, data.password, row[1] if row else dummy)
        or not row
    ):
        raise HTTPException(401)
    attempts.remove(now) if now in attempts else None
    return issue(req, res, row[0])


@app.post("/api/logout")
async def logout(req: Request, res: Response):
    current(req)
    sessions.pop(req.cookies[cookie], None)
    res.delete_cookie(cookie, path="/api")
    return {"ok": True}


class Preferences(BaseModel):
    muted: bool | None = None
    appearance: Literal["light", "dark", "system"] | None = None
    readTyped: bool | None = None


@app.post("/api/preferences")
async def preferences(req: Request, data: Preferences):
    actor = current(req)
    if PUBLIC:
        changes = data.model_dump(exclude_none=True)
        actor["prefs"].setdefault(actor["owner"], {}).update(changes)
        return changes
    with db() as c:
        c.execute(
            """update accounts set muted=coalesce(%s,muted),
            appearance=coalesce(%s,appearance),read_typed=coalesce(%s,read_typed)
            where owner=%s""",
            (data.muted, data.appearance, data.readTyped, actor["owner"]),
        )
    return data.model_dump(exclude_none=True)


@app.get("/api/workspace")
async def workspace(req: Request):
    actor = current(req)
    with db() as c:
        rows = c.execute(
            """with latest as (
            select thread,max(id) seq from turns where owner=%s group by thread order by seq desc limit 40)
            select latest.thread,t.answer,t.recorded,topic.title from latest
            left join lateral (
               select answer->>'title' as title from turns
               where owner=%s and thread=latest.thread and answer->>'title' <> 'Helpdesk'
               order by id limit 1
            ) topic on true
            cross join lateral (
               select id,answer,recorded from turns where owner=%s and thread=latest.thread order by id desc limit 40
            ) t order by latest.seq desc,t.id desc""",
            (actor["owner"], actor["owner"], actor["owner"]),
        )
        groups = {}
        topics = {}
        for thread, answer, stamp, title in rows:
            topics[thread] = title or "Helpdesk"
            groups.setdefault(thread, []).append((answer, stamp))
        history = []
        for thread, entries in groups.items():
            history.append(
                {
                    "id": thread,
                    "title": topics[thread],
                    "items": [
                        {
                            "requestId": a["request_id"],
                            "q": "",
                            "label": a["question"],
                            "voice": False,
                            "answer": a,
                            "recorded": stamp,
                        }
                        for a, stamp in reversed(entries)
                    ],
                }
            )
        docs = [
            {
                "id": i,
                "title": m["title"],
                "section": m["section"],
                "version": m["version"],
                "effective": m["effective"],
                "body": clean(b),
                "anchor": m["anchor"],
            }
            for i, m, b, d in c.execute(
                "select id,meta,body,digest from chunks order by id"
            )
            if catalog.get(i) == (m, b, d) and not unsafe(b + " " + m["title"])
        ]
    return {"chats": history, "docs": docs}


async def read_records(owner, name, arguments):
    try:
        return await tool(owner, name, arguments)
    except (httpx.HTTPError, TimeoutError, ExceptionGroup, ValueError):
        raise HTTPException(503, "Records temporarily unavailable.") from None


@app.get("/api/tickets")
async def tickets(req: Request, before: int = 0, query: str = "", status: str = ""):
    row = current(req)
    result = await read_records(
        row["owner"],
        "list_tickets",
        {"before": before, "query": query, "status": status},
    )
    current(req)
    return result


@app.get("/api/tickets/{reference}")
async def detail(reference: int, req: Request):
    row = current(req)
    result = await read_records(row["owner"], "ticket_detail", {"reference": reference})
    current(req)
    if not result["ticket"]:
        raise HTTPException(404)
    return result["ticket"]


@app.get("/api/equipment")
async def equipment(req: Request):
    row = current(req)
    result = await read_records(row["owner"], "list_equipment", {})
    current(req)
    return result


class Ask(BaseModel):
    section: str | None = Field(default=None, max_length=50)
    asset: str | None = Field(default=None, max_length=50)
    cancel_ref: int | None = Field(default=None, gt=0)
    edit_token: str | None = Field(default=None, max_length=64)
    draft: Literal["IT", "HR"] | None = None
    inventory: bool = False
    request_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9-]{36}$")
    thread: str = Field(pattern=r"^[a-zA-Z0-9-]{1,64}$")
    q: str = Field(max_length=1200, default="")
    action: Literal["confirm", "cancel"] | None = None
    token: str = Field(max_length=64, default="")


async def run(req, a):
    started = time.perf_counter()
    s = current(req)
    async with s["lock"]:
        if current(req) is not s:
            raise HTTPException(401)
        if not a.action and not a.q.strip():
            raise HTTPException(422)
        threads = s["threads"]
        if len(threads) >= 40 and a.thread not in threads:
            threads.pop(next(iter(threads)))
        # Match the browser's 40 most recently submitted threads.
        ctx = threads.pop(a.thread, {})
        threads[a.thread] = ctx
        a.request_id = a.request_id or str(uuid.uuid4())
        digest = hashlib.sha256(a.model_dump_json().encode()).digest()
        if a.request_id and ctx.get("request_id") == a.request_id:
            if digest != ctx["digest"]:
                raise HTTPException(409)
            return ctx["reply"]
        if a.request_id:
            with db() as c:
                previous = c.execute(
                    "select digest,answer from turns where owner=%s and thread=%s and request=%s",
                    (s["owner"], a.thread, a.request_id),
                ).fetchone()
            if previous:
                if previous[0] != digest.hex():
                    raise HTTPException(409)
                return previous[1]
        memory = ctx.get("memory", Memory()).active()
        pending = ctx.get("pending", {})
        if pending.get("expires", 0) < time.time():
            pending = {}

        if a.edit_token and (
            not pending or pending["action"] != a.edit_token or pending.get("reference")
        ):
            raise HTTPException(409)
        if a.section and a.section not in catalog:
            raise HTTPException(422)
        if a.asset:
            devices = (await read_records(s["owner"], "list_equipment", {}))["devices"]
            if not any(d["asset"] == a.asset for d in devices):
                raise HTTPException(404)
        current(req)
        try:
            out = await asyncio.wait_for(
                workflow.ainvoke(
                    {
                        "memory": memory,
                        "topic": memory.topic,
                        "pending": pending,
                        "owner": s["owner"],
                        "intent_hint": a.model_dump(
                            include={
                                "section",
                                "asset",
                                "cancel_ref",
                                "draft",
                                "inventory",
                                "edit_token",
                            }
                        ),
                        "session_check": lambda: current(req),
                        "activity": [],
                        "q": a.q,
                        "action": a.action,
                        "token": a.token,
                    }
                ),
                timeout=26,
            )
        except Exception as e:  # noqa: BLE001 - sanitize failures at the graph boundary
            print("Workflow unavailable", type(e).__name__, flush=True)
            raise HTTPException(503, messages["unavailable"]) from None
        current(req)
        route = out["route"]
        # Commit memory only after the screened turn is durable.
        active_pending = (
            out.get("pending", {})
            if route
            in (
                "ticket",
                "action",
                "status",
                "thanks",
                "hello",
                "ack",
                "closing",
                "intro",
            )
            else {}
        )
        activity = out["activity"]
        details = (
            MODE == "demo"
            and os.getenv("ORVIA_DIAGNOSTICS", "false").lower() == "true"
            and req.client.host in ("127.0.0.1", "::1", "testclient")
        )
        p = out.get("plan")
        semantic = p.request if p else None
        diagnostics = {
            "route": route,
            "steps": activity,
            "operation": semantic.goals if semantic else [route],
            "edits": [
                {"operation": edit.action, "base": edit.base, "unit": edit.unit}
                for edit in semantic.changes
            ]
            if semantic
            else [],
            "context": {
                "recent": len(memory.recent),
                "slot": bool(memory.pending_input),
                "scenario": bool(memory.scenario),
                "incident": bool(memory.incident),
            },
            "sources": [item["id"] for item in out["result"]["sources"]],
            "tools": [
                x["label"]
                for x in activity
                if x["label"]
                in (
                    "get_leave_balance",
                    "get_ticket_status",
                    "create_ticket",
                    "cancel_ticket",
                    "list_equipment",
                )
            ],
            "composition": out.get("method", "deterministic"),
            "reused": route == "present",
            "output_validated": any(x["label"] == "Output screened" for x in activity),
        }
        metrics = {
            "plans": sum(x.get("stage") == "plan" for x in activity),
            "compositions": sum(x.get("stage") == "compose" for x in activity),
            "composed": out.get("method") == "model",
            "recovery": out.get("method") == "verified_recovery",
            "gemini": sum(x.get("provider") == "gemini" for x in activity),
            "groq": sum(x.get("provider") == "groq" for x in activity),
            "errors": sum(x.get("status", "ok") != "ok" for x in activity),
            "mcp": sum(
                x["label"]
                in (
                    "get_leave_balance",
                    "create_ticket",
                    "get_ticket_status",
                    "cancel_ticket",
                    "list_equipment",
                )
                for x in activity
            ),
            "calls": sum("provider" in x for x in activity),
            "searches": sum(x["label"].startswith("Policy search") for x in activity),
            "local_recovery": any("Planner unavailable" in x["label"] for x in activity)
            and not any(x.get("status") == "ok" for x in activity),
            "fallback": any("Planner unavailable" in x["label"] for x in activity),
        }
        if not details:
            names = {
                "get_leave_balance": "Retrieved employee balance",
                "Output screened": "Checked response",
                "create_ticket": "Created ticket",
                "get_ticket_status": "Checked ticket status",
                "cancel_ticket": "Processed cancellation request",
                "list_equipment": "Retrieved assigned equipment",
            }
            activity = [
                {
                    "label": (
                        "Consulted leave policy"
                        if "HR01-" in x["label"] or "HR03-" in x["label"]
                        else "Consulted policy"
                    )
                    if x["label"].startswith("Policy search · ")
                    and "unavailable" not in x["label"]
                    else names.get(x["label"], x["label"]),
                    "ms": x["ms"],
                }
                for x in activity
            ]
        if route in ("hello", "thanks", "closing", "ack", "intro"):
            activity = []
        reply = {
            "request_id": a.request_id,
            "active_token": active_pending.get("action"),
            "metrics": metrics,
            **({"diagnostics": {**diagnostics, "counts": metrics}} if details else {}),
            **out["result"],
            "question": out["q"] if not a.action else a.action.capitalize(),
            "title": titles.get(out["route"], "Helpdesk"),
            "route": out["route"],
            "activity": activity,
            "duration": round((time.perf_counter() - started) * 1000, 1),
        }
        if a.request_id:
            keep = {
                k: v
                for k, v in reply.items()
                if k
                in {
                    "request_id",
                    "question",
                    "headline",
                    "title",
                    "body",
                    "table",
                    "sources",
                    "chart",
                    "preview",
                    "route",
                }
            }
            keep["activity"] = []
            if out["route"] in ("blocked", "denied"):
                keep["question"] = "Restricted request"
            with db() as c:
                c.execute(
                    "insert into turns(owner,thread,request,digest,answer) values(%s,%s,%s,%s,%s) on conflict do nothing",
                    (s["owner"], a.thread, a.request_id, digest.hex(), Jsonb(keep)),
                )
        ctx.update(memory=out["memory"], pending=active_pending)
        # Only the most recent completed submission can be retried by the UI.
        ctx.update(
            request_id=a.request_id,
            digest=digest,
            reply=reply if a.request_id else None,
        )
        return reply


@app.post("/api/ask")
async def ask(a: Ask, req: Request):
    return await run(req, a)


@app.post("/api/voice")
async def voice(thread: str, req: Request, review: bool = False):
    current(req)
    if not KEY:
        raise HTTPException(
            503,
            "Voice unavailable."
            if PUBLIC
            else "Set GROQ_API_KEY to enable transcription.",
        )
    mime = req.headers.get("content-type", "").split(";")[0].lower()
    if not mime.startswith("audio/"):
        raise HTTPException(415)
    ext = mime[6:]
    if ext not in ("mp4", "ogg", "webm", "wav"):
        raise HTTPException(415)
    audio = await req.body()
    if not 1 <= len(audio) <= 5000000:
        raise HTTPException(413)
    if PUBLIC:
        portfolio.validate_audio(ext, audio)
    try:
        result = await provider(
            "audio/transcriptions",
            data={
                "model": os.environ["STT_MODEL"],
                "language": "en",
                "temperature": "0",
                "response_format": "verbose_json",
                "prompt": "English workplace helpdesk. HR and IT, VPN, paid annual leave, carry-forward, reimbursement, company policy, support tickets. Employee IDs use E followed by digits. Preserve numbers exactly. Use sentence case and question marks.",
            },
            files={"file": ("question." + ext, audio, "audio/" + ext)},
        )
        # Verbose Whisper duration includes the final encoded packet.
        if float(result.get("duration", 0)) > CLIP_SECONDS + 0.5:
            raise HTTPException(413, "Clip exceeds the dictation limit.")
        transcript = clean(result["text"])
        segments = result.get("segments") or []
        if not transcript or (
            segments
            and all(
                x.get("no_speech_prob", 0) > 0.7 and x.get("avg_logprob", -2) < -0.8
                for x in segments
            )
        ):
            raise HTTPException(422, "No clear speech detected. Please try again.")
        current(req)
        if review:
            return {
                "transcript": transcript,
                "uncertain": any(x.get("avg_logprob", 0) < -0.8 for x in segments),
            }
        a = Ask(thread=thread, q=transcript)
    except BudgetExceeded:
        raise HTTPException(
            429, "Transcription unavailable. Please type your question."
        ) from None
    except (httpx.HTTPError, KeyError, ValueError, TimeoutError, TypeError):
        raise HTTPException(
            502, "Unable to transcribe audio. Try a shorter question."
        ) from None
    return await run(req, a)


if PUBLIC:
    app.mount("/", StaticFiles(directory="/site", html=True))
