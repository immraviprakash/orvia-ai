"""Admission controls for the single public worker. No request data is logged."""

import asyncio
import os
import time
from ipaddress import ip_address

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from storage import QA, connect

origin = (
    "http://app:10000" if QA else "https://" + os.environ["RENDER_EXTERNAL_HOSTNAME"]
)
slots = asyncio.Semaphore(2)
buckets = {}


def profiles():
    with connect() as c:
        names = dict(c.execute("select owner,name from accounts order by owner desc"))
        c.execute("select expire_visits()")
        return names


def consume(key, maximum):
    now = time.monotonic()
    if len(buckets) >= 4096:
        for item, (expiry, _) in list(buckets.items()):
            if expiry <= now:
                del buckets[item]
        if len(buckets) >= 4096 and key not in buckets:
            return False
    expiry, count = buckets.get(key, (0, 0))
    if now >= expiry:
        expiry, count = now + 60, 0
    if count >= maximum:
        return False
    buckets[key] = expiry, count + 1
    return True


def address(req):
    # Only enabled behind Render's edge. Do not trust a caller-prepended first hop.
    raw = req.client.host
    if not QA:
        raw = (
            req.headers.get("cf-connecting-ip")
            or req.headers.get("x-forwarded-for", raw).split(",")[-1]
        )
    try:
        return str(ip_address(raw.strip()))
    except ValueError:
        return "unknown"


def busy():
    return JSONResponse(
        {"detail": "Demo busy. Please retry shortly."},
        status_code=429,
        headers={"Retry-After": "60"},
    )


async def protect(req, call, session):
    path = req.url.path
    if path == "/api/health" and req.method == "GET":
        return await call(req)
    if req.method not in ("HEAD", "GET", "POST"):
        return JSONResponse({}, status_code=405)
    if req.method == "POST":
        if req.headers.get("origin") != origin or req.headers.get("x-orvia") != "1":
            return JSONResponse({}, status_code=403)
        size = req.headers.get("content-length", "")
        limit = 5000000 if path == "/api/voice" else 10000
        if (
            not size.isdecimal()
            or len(size) > 8
            or int(size) > limit
            or "transfer-encoding" in req.headers
            or "content-encoding" in req.headers
        ):
            return JSONResponse({}, status_code=413)
    if path.startswith("/api/"):
        ip = address(req)
        if not consume(("ip", ip), 120) or not consume("all", 360):
            return busy()
        if path == "/api/session" and not consume(("open", ip), 12):
            return busy()
        if session and not consume(("visit", session["visitor"]), 90):
            return busy()
    if path == "/api/session" and slots.locked():
        return busy()
    if path == "/api/session":
        async with slots:
            response = await call(req)
    elif path in ("/api/voice", "/api/ask"):
        if (
            not session
            or req.headers.get("x-session-tag") != session["tag"]
            or session["ttl"] <= time.time()
        ):
            return JSONResponse({}, status_code=401)
        if (
            slots.locked()
            or not consume(("work", session["visitor"]), 12)
            or not consume(("work-ip", ip), 24)
            or not consume("work", 40)
        ):
            return busy()
        async with slots:
            response = await call(req)
    else:
        response = await call(req)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
    )
    return response


def validate_audio(ext, data):
    valid = {
        "webm": data.startswith(b"\x1aE\xdf\xa3"),
        "wav": data.startswith(b"RIFF") and data[8:12] == b"WAVE",
        "ogg": data.startswith(b"OggS"),
        "mp4": data[4:8] == b"ftyp",
    }
    if len(data) < 32 or not valid.get(ext):
        raise HTTPException(415)
