"""Bounded semantic planning. No raw provider responses, prompts or credentials in logs."""

import json
import os
import re
import time
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from arithmetic import candidates
from quantities import extract
from semantics import GUIDE, Request

Intent = Literal[
    "options",
    "balance",
    "annual",
    "scenario",
    "combined",
    "carry",
    "minimum",
    "reserve",
    "quantity",
    "invalid",
    "reset",
    "cancel",
    "payment",
    "unpaid",
    "approval",
    "public",
    "sick",
    "emergency",
    "expense",
    "vpn",
    "device",
    "account",
    "software",
    "escalation",
    "attendance",
    "probation",
    "cash",
    "remote",
    "ticket",
    "status",
    "hello",
    "thanks",
    "closing",
    "ack",
    "intro",
    "holidays",
    "year",
    "which",
    "unknown",
    "outside",
    "clarify",
    "blocked",
    "denied",
]


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: Intent
    secondary: list[Intent] = Field(default_factory=list, max_length=4)
    operation: Literal["none", "set", "add", "subtract", "restore"] = "none"
    operand: str = ""
    previous: str = ""
    reference: Literal[
        "new",
        "actual",
        "active",
        "previous",
        "pending",
        "first_option",
        "second_option",
    ] = "new"
    period: str = ""
    reset: bool = False
    style: Literal["brief", "explain", "compare", "simplify"] = "brief"


def selected():
    return os.getenv("LLM_PROVIDER", "gemini").lower()


class BudgetExceeded(ValueError):
    pass


def daily_limit(name):
    return max(0, int(os.getenv(name.upper() + "_DAILY_LIMIT", "0")))


def configured(name):
    if os.getenv("ORVIA_MODE") == "portfolio" and not daily_limit(name):
        return False
    return name in ("groq", "gemini") and bool(
        os.getenv(name.upper() + "_API_KEY", "").strip()
    )


def schema(message):
    obj = Suggestion.model_json_schema()
    obj["required"] = list(obj["properties"])
    for prop in obj["properties"].values():
        prop.pop("default", None)
    # Restrict both arguments to literal numeric spans in the screened turn.
    values = list(dict.fromkeys(s.text for s in extract(message)[1]))[:8]
    obj["properties"]["operand"]["enum"] = ["", *values]
    obj["properties"]["previous"]["enum"] = ["", *values] if len(values) > 1 else [""]
    return obj


async def provider(path, service="groq", **kwargs):
    stage = (
        kwargs.get("json", {})
        .get("response_format", {})
        .get("json_schema", {})
        .get("name")
    )
    key = os.environ[service.upper() + "_API_KEY"].strip()
    if service == "gemini":
        payload = kwargs["json"]
        model = payload["model"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", model):
            raise ValueError()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": key}
        config = {
            "temperature": 0,
            "maxOutputTokens": 1200,
            "responseMimeType": "application/json",
            "responseJsonSchema": payload["response_format"]["json_schema"]["schema"],
        }
        if model.startswith("gemini-3"):
            config["thinkingConfig"] = {"thinkingLevel": "minimal"}
        kwargs = {
            "json": {
                "systemInstruction": {
                    "parts": [{"text": payload["messages"][0]["content"]}]
                },
                "contents": [
                    {
                        "role": "user",
                        "parts": [{"text": payload["messages"][-1]["content"]}],
                    }
                ],
                "generationConfig": config,
            }
        }
    else:
        url = "https://api.groq.com/openai/v1/" + path
        headers = {"Authorization": "Bearer " + key}
    async with httpx.AsyncClient(
        timeout=20 if path.startswith("audio/") else 16 if stage == "plan" else 8
    ) as c:
        if os.getenv("ORVIA_MODE") == "portfolio":
            from psycopg import Error

            from storage import connect

            try:
                with connect() as conn:
                    allowed = conn.execute(
                        "select reserve_call(%s,%s)", (service, daily_limit(service))
                    ).fetchone()[0]
            except Error:
                allowed = False
            if not allowed:
                raise BudgetExceeded("Provider budget unavailable")
        r = await c.post(url, headers=headers, **kwargs)
        if (
            r.status_code == 429
            and path.startswith("audio/")
            and os.getenv("ORVIA_MODE") == "portfolio"
        ):
            raise BudgetExceeded("Transcription rate limited")
        r.raise_for_status()
        data = r.json()
    if service == "gemini":
        text = data["candidates"][0]["content"]["parts"][-1]["text"]
        return {"choices": [{"message": {"content": text}}]}
    return data


def structured_schema(cls, q=""):
    obj = cls.model_json_schema()
    for section in [obj, *obj.get("$defs", {}).values()]:
        if "properties" in section:
            section["required"] = list(section["properties"])
            for prop in section["properties"].values():
                prop.pop("default", None)
    if cls is Request:
        obj["$defs"]["Change"]["properties"]["amount"]["enum"] = ["", *candidates(q)]
    return obj


async def structured(
    stage, model_class, instruction, payload, call, activity, service, question=""
):
    model = os.getenv(service.upper() + "_MODEL", "")
    if not model or not configured(service):
        return None
    spec = structured_schema(model_class, question)
    if stage == "compose":
        spec["$defs"]["Point"]["properties"]["claims"]["items"]["enum"] = list(
            payload["claims"]
        )
        if payload["group_count"]:
            definition = spec["properties"]["points"]
            definition["minItems"] = definition["maxItems"] = payload["group_count"]
    start = time.perf_counter()
    status = "ok"
    result = None
    try:
        data = await call(
            "chat/completions",
            service=service,
            json={
                "model": model,
                "temperature": 0,
                "max_completion_tokens": 1200,
                **(
                    {"reasoning_effort": "low"}
                    if service == "groq" and "gpt-oss" in model
                    else {}
                ),
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": stage, "strict": True, "schema": spec},
                },
                "messages": [
                    {"role": "system", "content": instruction},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False),
                    },
                ],
            },
        )
        raw = data["choices"][0]["message"]["content"]
        obj = json.loads(raw)
        # Older adapters can still return a strictly typed single intent.
        cls = (
            Suggestion
            if model_class is Request and isinstance(obj, dict) and "intent" in obj
            else model_class
        )
        result = cls.model_validate(obj)
    except httpx.HTTPStatusError as error:
        status = str(error.response.status_code)
    except (
        httpx.HTTPError,
        TimeoutError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
    ) as error:
        status = type(error).__name__
    label = (
        (
            "Interpreted request"
            if result
            else "Planner unavailable · using alternate routing"
        )
        if stage == "plan"
        else (
            "Composed answer"
            if result
            else "Composition unavailable · using verified facts"
        )
    )
    activity.append(
        {
            "label": label,
            "stage": stage,
            "provider": service,
            "status": status,
            "model": model,
            "ms": round((time.perf_counter() - start) * 1000, 1),
        }
    )
    return result


def screened_question(q):
    return re.sub(r"(?i)\be[ -]?\d(?:[ -]?\d){1,5}\b", "[employee]", q)


async def suggest(q, context, call, activity):
    primary = selected()
    order = [primary]
    if (
        primary in ("groq", "gemini")
        and os.getenv("ENABLE_PROVIDER_FALLBACK", "false").lower() == "true"
    ):
        order.append("gemini" if primary == "groq" else "groq")
    q = screened_question(q)
    payload = {
        "context": context,
        "message": q,
        "numeric_candidates": {k: v[0] for k, v in candidates(q).items()},
    }
    for service in order:
        if not configured(service):
            continue
        result = await structured(
            "plan", Request, GUIDE, payload, call, activity, service, q
        )
        if result:
            return result
    return None
