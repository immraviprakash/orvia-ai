"""Compile read-only evidence requests from a screened turn and bounded context."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from quantities import extract
from semantics import Request

sections = {
    "annual": ("HR01-1.1", "annual leave entitlement"),
    "remote": ("HR02-2.1", "remote work from home"),
    "carry": ("HR01-4.2", "carry forward unused annual leave expiry"),
    "payment": ("HR03-1.1", "annual leave fee paid"),
    "approval": ("HR03-1.2", "annual leave additional days manager approval"),
    "unpaid": ("HR03-1.3", "unpaid leave salary extension"),
    "cash": ("HR03-1.4", "exchange unused annual leave for cash"),
    "sick": ("HR04-1.1", "sick leave"),
    "emergency": ("HR04-1.2", "emergency leave"),
    "public": ("HR04-1.3", "public holidays"),
    "attendance": ("HR05-1.1", "attendance delays"),
    "probation": ("HR05-1.2", "probation review"),
    "expense": ("HR05-1.3", "business expenses reimbursement receipts"),
    "vpn": ("IT01-3.1", "VPN troubleshooting"),
    "device": ("IT02-1.2", "damaged laptop replacement"),
    "account": ("IT03-2.3", "password reset"),
    "software": ("IT04-1.1", "software installation request"),
    "escalation": ("IT04-1.2", "escalate unresolved issues"),
}


class Plan(BaseModel):
    primary: str
    request: Request | None = None
    alternatives: list[int] = Field(default_factory=list, max_length=4)
    count: int | None = Field(default=None, ge=1, le=99)
    limit: str = ""
    calculation_error: str = ""
    style: str = "brief"
    reset: bool = False
    reserve: int | None = None
    ticket_number: int | None = None
    reference: str = "new"
    operation: str = "none"
    previous: int | None = None
    secondary: list[str] = Field(default_factory=list, max_length=5)
    quantity: int | None = Field(default=None, ge=1, le=366)
    date: str | None = None
    employee: Literal["self", "none"] = "none"
    category: str | None = None
    hypothetical: bool = False
    prior: str | None = None
    missing: list[str] = Field(default_factory=list, max_length=3)
    clarify: bool = False
    evidence: list[str] = Field(default_factory=list, max_length=5)
    operations: list[
        Literal[
            "get_leave_balance",
            "retrieve",
            "project",
            "draft",
            "confirm",
            "cancel",
            "get_ticket_status",
        ]
    ] = Field(default_factory=list, max_length=4)
    simple: bool = False


def social(text):
    # A sequence of social acts must consume the entire utterance.
    words = re.sub(r"\b(bro|buddy|dude|man|mate|orvia|sir|yaar|boss|pal)\b", "", text)
    # Consume whole social acts only. Mixed requests go through semantic planning.
    words = " ".join(re.findall(r"[\w']+", words))
    acts = []
    patterns = {
        "hello": r"hi|hey|hello|good (?:morning|afternoon|evening)|how(?:'s| is) it going|how are you(?: doing)?|what's up|whats up|sup|hi there",
        "thanks": r"(?:many )?thanks?(?: you)?(?: (?:so|very) much| a lot)?(?: for (?:your |the )?(?:help|support|assistance))?|(?:i )?(?:really )?appreciate (?:it|that|your help)|cheers|much appreciated|thx|ty",
        "closing": r"(?:this is |that's |that is )?all (?:from me|i needed|for now)|that's all|that is all|(?:good ?)?bye(?: for now)?|see you(?: later)?|take care|have a (?:good|great|nice) (?:day|evening|weekend)",
        "ack": r"all right|alright|ok(?:ay)?|that (?:helps|makes sense)|i understand(?: now)?|got it|great|cool|sure|fine|perfect|understood",
    }
    while words and len(acts) < 10:
        for kind, pattern in patterns.items():
            m = re.match("(?:" + pattern + ")(?: |$)", words)
            if m:
                words = words[m.end() :]
                acts.append(kind)
                break
        else:
            return None
    if words or not acts:
        return None
    return next(k for k in ("closing", "thanks", "hello", "ack") if k in acts)


def amount(t):
    _, spans, invalid = extract(t)
    if invalid or len(spans) > 1:
        return -1
    return spans[0].value if spans else None


def understand(q, ctx):
    """Limited offline policy router. Never gates the semantic provider."""
    t = q.lower().replace("’", "'").strip(" !.,?")

    def has(expr):
        return bool(re.search(expr, t))

    topic = ctx.get("topic")
    if re.search(r"back to (?:my )?(?:leave|vacation)", t):
        topic = next(
            (
                k
                for k in reversed(ctx.get("recent", []))
                if k in ("scenario", "balance", "annual", "combined")
            ),
            topic,
        )
    plan = Plan(primary="outside", prior=topic)

    def direct(intent):
        plan.primary = intent
        return plan

    greeting = social(t)
    if greeting:
        return direct(greeting)
    if has(
        r"\b(?:mba|tuition|maternity|paternity|bereavement|insurance|pension|overtime|scholarship|funding)\b"
    ):
        return direct("unknown")
    if has(
        r"cricket|\bipl\b|movie|sports?|football|write .*code|python script|tell .*joke"
    ):
        return direct("outside")
    if has(r"\b(cancel|discard|drop)\b") and ctx.get("pending"):
        return direct("cancel")
    if has(r"\btickets?\b") and not has("escalat"):
        if has(r"status|#\d+"):
            plan.operations = ["get_ticket_status"]
            return direct("status")
        if has("draft|create|open|raise|submit|file|log"):
            plan.operations = ["draft"]
            return direct("ticket")
        return direct("clarify")
    if has("demo employee") and re.fullmatch(
        r"i(?:'m| am) a demo employee(?:,? by the way)?", t
    ):
        return direct("intro")
    simple = has("simpler|simply|simplify|in plain|explain that|short version")
    leave = topic in (
        "annual",
        "combined",
        "balance",
        "carry",
        "scenario",
        "payment",
        "approval",
        "unpaid",
        "public",
        "holidays",
    )
    explicit = has(
        r"\b(leaves?|holiday[s]?|vacation|time off|pto|carry.?forward|encashment)\b"
    )
    if has(r"next year|last year|\b20(?!26)\d\d\b") and (explicit or leave):
        return direct("year")
    if has(r"\bholidays?\b") and not has("public|annual|paid|leave|count"):
        return direct("holidays")
    if has("vpn") and has(r"\b(?!809)\d{3,4}\b"):
        return direct("unknown")
    matches = []
    for pattern, k in [
        (r"vpn|809|virtual private network", "vpn"),
        ("work(?:ing)? from home|remote work|wfh|telecommut", "remote"),
        ("password|authenticator|mfa|log ?in|locked out", "account"),
        ("laptop|hardware|broken device|damaged device|device replacement", "device"),
        ("software|install an app", "software"),
        ("escalat", "escalation"),
        ("attendance|punctual|late to work", "attendance"),
        ("probation", "probation"),
        (
            "business expenses?|expense claim|reimburs.*(?:travel|expense|claim|receipt|business)|(?:travel|expense).*reimburs",
            "expense",
        ),
        ("sick leave", "sick"),
        ("emergency leave", "emergency"),
        ("public holidays?", "public"),
        ("encash|cash out", "cash"),
        ("unpaid|extension|extend .*leave|exceed|beyond .*balance", "unpaid"),
    ]:
        if has(pattern):
            matches.append(k)
    if matches and matches[0] in ("public", "sick", "emergency", "unpaid", "cash"):
        if matches[0] in ("sick", "emergency") and has("how many|balance|remaining"):
            plan.missing = ["category"]
        explicit = False
        leave = False
    if (
        not matches
        and not explicit
        and topic in sections
        and (simple or has(r"^it (?:still )?(?:fails|doesn't work|isn't working)$"))
    ):
        matches.append(topic)
    if has("reimburs|salary|payroll|benefits|company") and not (
        explicit or matches or leave
    ):
        return direct("unknown")
    related = (
        explicit
        or (not matches and has(r"\b(take|taking|book|use) .*days?\b"))
        or (
            leave
            and not matches
            and has(
                r"expir|carry|roll.?over|take|taking|make (?:it|that)|meant|remaining|days|tomorrow|balance|those|left|simpl|explain|pay|^it$|^them$|^what about|use|instead"
            )
        )
    )
    if not related and not matches:
        return direct(
            "which"
            if has(
                r"\b(those|remaining|afterwards|take|expire|tomorrow|meant|make that|previous employee)\b"
            )
            or simple
            else "clarify"
            if has("help|issue|what about|how many")
            else "outside"
        )
    plan.simple = simple
    if related:
        plan.category = "annual"
        date = re.search(
            r"\b(tomorrow|today|this month|next week|next month|(?:on |from )?\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)\b",
            t,
        )
        plan.date = date[0] if date else None
        financial = has(r"\bpay(?:ing)?\b|fee|deduct|cost|salary|charge")
        more = has(r"\b(extra|more|additional)\b")
        expiry = has(r"expir|carry|roll.?over|year.end|lose|laps|unused")
        actual = has(r"real|actual balance|right now|current balance|before taking")
        correction = has(r"make (?:it|that)|meant|instead")
        requested = (
            has(
                r"\b(take|taking|book|use|using|apply for|avail|request|need|want|get|make that|make it|meant|instead)\b"
            )
            or more
        )
        n = amount(t) if requested else None
        if n is not None and not 1 <= n <= 366:
            return direct("invalid")
        previous = ctx.get("scenario") if leave and not actual else None
        if (
            previous
            and n is None
            and (expiry or simple or plan.date or has("remaining|afterwards|those"))
        ):
            n = previous["quantity"]
        if previous and (correction or simple or has("remaining")):
            expiry |= previous["expiry"]
        if simple and topic == "combined":
            expiry = True
        if (
            n is None
            and requested
            and (has(r"days?\b") or correction)
            and not has("how many|policy|approval|salary|pay|left|balance|remaining")
            and not expiry
        ):
            return direct("quantity")
        personal = has(
            r"\b(my|mine|me|i|e\d+|those|them|remaining|left|balance|used|taken)\b"
        )
        if financial:
            matches.append("payment")
        if n is not None:
            plan.quantity = n
            plan.hypothetical = True
            if more:
                plan.clarify = True
                plan.missing.append("additional")
            if (
                more
                or has("can i|approval|apply|eligible|request|possible")
                or plan.date
            ):
                matches.append("approval")
        elif has("approv|eligible|request|apply for|can i take") or plan.date:
            matches.append("approval")
        if expiry:
            matches.append("carry")
        if plan.date:
            plan.missing.append("date")
        if (
            n is not None
            or (expiry and (personal or leave))
            or (
                not financial
                and (
                    has(
                        r"remaining|left|balance|used|taken|e\d+|do i (?:actually )?have|my (?:paid |annual )?leave(s| days)?$|check .*leaves?|how (?:many|much).*have"
                    )
                    or simple
                    and topic == "balance"
                )
            )
        ):
            plan.employee = "self"
        if not matches and n is None and plan.employee == "none":
            if not explicit and not simple:
                return direct("which")
            matches.append("annual")
        if simple and not matches and topic in sections:
            matches.append(topic)
    plan.evidence = list(dict.fromkeys(matches))[:5]
    if plan.employee == "self":
        plan.operations.append("get_leave_balance")
    if plan.evidence:
        plan.operations.append("retrieve")
    if plan.hypothetical:
        plan.operations.append("project")
    plan.primary = (
        "scenario"
        if plan.hypothetical
        else ("combined" if "carry" in matches else "balance")
        if plan.employee == "self"
        else plan.evidence[0]
    )
    plan.secondary = [k for k in plan.evidence if k != plan.primary]
    plan.category = next(
        (k for k in matches if k in ("sick", "emergency", "unpaid")), plan.category
    )
    return plan
