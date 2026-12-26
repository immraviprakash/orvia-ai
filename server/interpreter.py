"""Resolve untrusted structured language proposals against an authorised snapshot."""

import re

from arithmetic import candidates
from context import Memory
from planning import Plan, sections, social, understand
from providers import Suggestion
from quantities import bare, calendar_period, extract, lex, resolve, ticket_number
from semantics import Change, Observation, Presentation, Request


def immediate(q, m):
    # Only closed acts or a complete scalar can skip interpretation.
    text = q.lower().replace("’", "'").strip(" !.,?")
    greeting = social(text)
    if greeting:
        return Plan(primary=greeting)
    slot = m.pending_input
    if (
        slot
        and slot.field == "ticket_number"
        and re.fullmatch(r"#?\d{1,18}", text)
        and int(text.lstrip("#")) > 0
    ):
        return Plan(
            primary="status",
            ticket_number=int(text.lstrip("#")),
            operation="cancel_ticket" if slot.cancel_ticket else "none",
        )
    value = bare(text)
    if value is None:
        return None
    slot = m.pending_input
    if not slot or slot.field == "option":
        return Plan(primary="clarify", missing=["unit"])
    if slot.field == "ticket_number" and value > 0:
        return Plan(primary="status", ticket_number=value)
    if slot.field == "requested_days":
        return compile_plan(
            q,
            m,
            Suggestion(
                intent="scenario",
                operation=slot.operation,
                operand=text,
                reference="pending",
            ),
        )
    return None


def relationship(terms):
    if terms & {"reduce", "subtract", "fewer", "less", "decrease", "cut"}:
        return "subtract"
    if terms & {"add", "another", "increase", "more", "extra"}:
        return "add"
    return "set"


def numerical_request(q, terms, m):
    """Keep units and references intact for the same compiler used by Gemini."""
    actual = bool(terms & {"actual", "recorded", "real", "today"})
    compare = bool(terms & {"compare", "comparison", "versus", "vs", "difference"})
    usage = bool(
        terms & {"used", "consumed", "usage", "consumption", "taken"}
        and terms
        & {
            "percent",
            "percentage",
            "ratio",
            "total",
            "much",
            "portion",
            "share",
            "fraction",
            "%",
        }
    )
    candidates_here = candidates(q)
    edits = []
    ref = "actual" if actual else "new"
    view = "auto"
    relation = relationship(terms)
    if (
        m.scenario
        and not candidates_here
        and terms & {"reduce", "decrease", "subtract", "increase", "add"}
    ):
        return Plan(primary="quantity", operation=relation)
    if compare:
        if not m.scenario and not m.alternatives and not candidates_here:
            return None
        goals = ["compare"]
        if "current" in terms:
            view = "both"
        if "previous" in terms or "prior" in terms:
            ref = "previous"
        if actual or (
            m.scenario and ref == "new" and not terms & {"options", "alternatives"}
        ):
            view = "both"
        # A pronoun such as "the proposed one" isn't an explicit duration.
        for amount, (unit, _) in candidates_here.items():
            if unit == "days" and amount == "one" and not terms & {"day", "days"}:
                continue
            edits.append(
                Change(
                    amount=amount,
                    unit=unit,
                    base="available" if unit != "days" else "literal",
                    action="set",
                )
            )
        if len(edits) > 4:
            return Plan(primary="clarify", limit="choice")
        if len(edits) > 1 and not actual:
            view = "auto"
    elif usage and not candidates_here:
        goals = ["usage"]
        if (
            m.scenario
            and not actual
            and (m.projected_focus or terms & {"then", "would", "after", "projected"})
        ):
            ref, view = "active", "projected"
    elif len(candidates_here) == 1 and (
        relation != "set" or terms & {"of", "take", "taking", "use", "halve", "double"}
    ):
        amount, (unit, _) = next(iter(candidates_here.items()))
        if unit == "days" and not (usage or amount.endswith(" day")):
            return None
        if unit != "days" and re.search(
            r"\b" + re.escape(amount) + r"\s+(?:a\s+)?days?\b", " ".join(lex(q))
        ):
            return Plan(primary="invalid")
        base = "available"
        if terms & {"entitlement", "grant"}:
            base = "grant"
        elif m.scenario and not terms & {"available", "balance", "unused"}:
            base = "remaining" if terms & {"left", "remaining"} else "proposal"
        operation = "set" if unit == "days" else "portion_of"
        if "to " + amount not in " ".join(lex(q)) and relation != "set":
            operation = "decrease_by" if relation == "subtract" else "increase_by"
        if operation in ("increase_by", "decrease_by"):
            base = "proposal"
        elif unit == "days":
            base = "literal"
        edits = [Change(amount=amount, unit=unit, base=base, action=operation)]
        goals = ["simulate", "usage"] if usage else ["simulate"]
    else:
        return None
    request = Request(
        topic="annual",
        scope="self",
        goals=goals,
        changes=edits,
        reference=ref,
        view=view,
        target="usage" if usage else "remaining",
        period="",
        missing="",
        evidence=[],
        presentation=Presentation(
            form="table" if "table" in terms else "prose", count="", depth="normal"
        ),
        incident=Observation(
            symptom="", attempts=[], remove=[], outcome="", environment="", impact=""
        ),
    )
    return request


def local_proposal(q, m, pending):
    """Conservative offline interpretation for basic edits. Unknown relationships ask for clarification."""
    words, spans, bad = extract(q)
    terms = set(words)
    annual = (
        m.topic == "annual"
        or bool(terms & {"leave", "leaves", "pto", "vacation"})
        or {"time", "off"} <= terms
    )
    slot = m.pending_input
    if (
        terms
        & {"discard", "cancel", "forget", "ignore", "disregard", "reset", "restart"}
        or {"start", "over"} <= terms
    ):
        if pending and "cancel" in terms:
            return Suggestion(intent="cancel")
        if not annual and not m.scenario and not pending and "cancel" in terms:
            return Suggestion(intent="clarify")
        if not annual and not terms & {"leave", "proposal", "scenario"}:
            return None
        if "password" not in terms and "account" not in terms:
            return Suggestion(intent="reset", reset=True)
    if slot and slot.field == "option" and ("first" in terms or "second" in terms):
        return Suggestion(
            intent="clarify",
            reference="first_option" if "first" in terms else "second_option",
        )
    if "ticket" in terms:
        return None
    if terms & {
        "sick",
        "emergency",
        "unpaid",
        "mba",
        "software",
        "account",
        "vpn",
        "password",
        "laptop",
        "cricket",
        "movie",
        "public",
    }:
        return None
    if annual:
        numerical = numerical_request(q, terms, m)
        if numerical:
            return numerical
        if "actual" in terms and "balance" in terms:
            return Suggestion(intent="balance", reference="actual")
        if "options" in terms:
            return Suggestion(intent="options")
        if "salary" in terms and m.scenario:
            return Suggestion(
                intent="payment", reference="active", secondary=["unpaid"]
            )
        if "previous" in terms and m.scenario:
            return Suggestion(intent="scenario", operation="restore")
        if terms & {"keep", "retain", "keeping", "retaining", "reserve"} and spans:
            return Suggestion(intent="reserve", operand=spans[0].text)
        if (
            terms & {"avoid", "minimum", "minimise", "prevent", "waste", "least"}
            or {"more", "need"} <= terms
        ):
            return Suggestion(intent="minimum")
        if "save" in terms and "year" in terms:
            return Suggestion(intent="combined", reference="active")
    if not annual and not (
        terms & {"day", "days"} and terms & {"take", "taking", "use", "book"}
    ):
        return None
    if terms & {"real", "now", "actual"} and not spans:
        return Suggestion(intent="balance", reference="actual")
    # Relations bind the old and new numeric spans. Ambiguous conjunctions remain unresolved.
    if spans and not bad:
        if len(spans) > 2:
            return Suggestion(intent="quantity")
        operand = spans[0]
        prior = ""
        if len(spans) == 2:
            left, right = spans
            between = set(words[left.index + 1 : right.index])
            if between & {"instead", "not", "top", "rather"}:
                operand, prior = left, right.text
            elif between & {"but", "to", "with"}:
                operand, prior = right, left.text
            else:
                return Suggestion(intent="quantity")
        operation = "set"
        if m.scenario or prior:
            operation = relationship(terms)
            if (
                "to" in words[: operand.index]
                and operation != "set"
                and words[operand.index - 1] == "to"
            ):
                operation = "set"
            if (
                slot
                and slot.field == "requested_days"
                and slot.operation != "set"
                and not terms & {"instead", "to"}
            ):
                operation = slot.operation
        extra = []
        if terms & {"pay", "paying", "fee", "cost", "salary"}:
            extra.append("payment")
        if terms & {"approval", "request", "can", "more"}:
            extra.append("approval")
        return Suggestion(
            intent="scenario",
            operand=operand.text,
            previous=prior,
            operation=operation,
            secondary=extra,
        )
    if bad and terms & {"take", "taking", "use", "days", "day"}:
        return Suggestion(intent="invalid")
    if terms & {"take", "taking", "book", "use"} and "some" in terms:
        return Suggestion(intent="quantity")
    if (
        m.scenario
        and not bad
        and not terms & {"balance", "policy", "pay", "exceed", "extension", "salary"}
        and terms
        & {
            "those",
            "left",
            "afterwards",
            "roll",
            "expire",
            "expiring",
            "lose",
            "losing",
            "lapse",
            "simplify",
            "tomorrow",
            "remaining",
            "it",
            "that",
        }
    ):
        return Suggestion(
            intent="scenario",
            reference="active",
            period="tomorrow" if "tomorrow" in terms else "",
        )
    return None


def compile_plan(q, m: Memory, a: Suggestion):
    intent = a.intent
    slot = m.pending_input
    scenario = m.scenario
    terms = set(lex(q))
    if a.reference in ("first_option", "second_option"):
        if not slot or not slot.choices:
            return Plan(primary="which")
        intent = slot.choices[int(a.reference == "second_option")]
    if intent == "quantity" and a.operand:
        intent = "scenario"
    if intent in ("reset", "cancel"):
        return Plan(
            primary="reset" if intent != "cancel" else "cancel",
            reset=True,
            employee="self",
            operations=["get_leave_balance"],
        )
    if intent == "ticket":
        # Only an explicit employee request may produce a draft. A model cannot confirm.
        if not terms & {"ticket", "tickets", "case", "request", "issue"}:
            return Plan(primary="clarify")
        return Plan(primary="ticket", operations=["draft"])
    if intent == "status":
        reference = ticket_number(q) or (
            None if re.search(r"\d", q) else m.ticket_reference
        )
        return Plan(
            primary="status",
            ticket_number=reference,
            operations=["get_ticket_status"],
        )
    if intent in (
        "outside",
        "unknown",
        "blocked",
        "denied",
        "hello",
        "thanks",
        "ack",
        "closing",
        "intro",
        "holidays",
        "year",
        "invalid",
        "which",
        "clarify",
        "quantity",
    ):
        return Plan(primary=intent)
    if intent in ("sick", "emergency", "unpaid") and "balance" in a.secondary:
        return Plan(
            primary=intent,
            evidence=[intent],
            missing=["category"],
            operations=["retrieve"],
        )
    if a.reference == "previous" or a.operation == "restore":
        intent = "scenario"
    if (
        a.reference == "actual"
        and intent in ("scenario", "combined")
        and not a.operand
        and "combined" not in a.secondary
    ):
        if intent == "scenario":
            intent = "balance"
        scenario = None
    if (
        a.reference == "active"
        and not m.topic
        and not terms & {"leave", "leaves", "vacation", "pto", "off", "days"}
    ):
        return Plan(primary="which")
    policies = list(dict.fromkeys(k for k in [intent, *a.secondary] if k in sections))
    plan = Plan(
        primary=intent,
        secondary=a.secondary,
        prior=m.intent,
        style=a.style,
        simple=a.style == "simplify",
        date=calendar_period(q, a.period),
        reference=a.reference,
        operation=a.operation,
        previous=scenario.requested_days if scenario else None,
    )
    if intent == "reserve":
        n, error = resolve(q, a, None)
        if error:
            return Plan(primary=error)
        plan.reserve = n
    if intent == "options":
        policies = ["carry", "approval"]
    if intent in ("minimum", "combined", "reserve") and "carry" not in policies:
        policies.append("carry")
    if intent == "minimum":
        plan.previous = scenario.requested_days if scenario else None
    personal = intent in (
        "options",
        "minimum",
        "reserve",
        "combined",
        "balance",
        "scenario",
    ) or bool({"balance", "combined", "scenario"} & set(a.secondary))
    hypothetical = (
        intent == "scenario"
        or "scenario" in a.secondary
        or (a.operand and personal and intent not in ("minimum", "reserve", "options"))
    )
    if (
        scenario
        and (
            intent in ("combined", "carry", "payment")
            or intent == "balance"
            and a.reference == "active"
        )
        and a.reference != "actual"
    ):
        hypothetical = True
    if hypothetical and intent not in ("minimum", "reserve", "options"):
        plan.primary = "scenario"
        if a.reference == "first_option" and slot and slot.proposed_days:
            n = slot.proposed_days
        elif (
            a.operation == "restore"
            or a.reference == "previous"
            or a.operand
            or a.operation != "none"
            or extract(q)[1]
            and a.reference != "active"
        ):
            # A relative amount with no base may mean paid leave outside the allowance.
            if (
                a.operation == "add"
                and not scenario
                and not a.previous
                and terms & {"more", "extra", "additional"}
            ):
                a = a.model_copy(update={"operation": "set"})
                plan.operation = "set"
            n, error = resolve(q, a, scenario)
            if error:
                return Plan(primary=error)
        elif scenario:
            n = scenario.requested_days
        else:
            return Plan(primary="quantity")
        plan.quantity = n
        plan.hypothetical = True
        personal = True
        if (
            "payment" not in policies
            or "carry" in a.secondary
            or "combined" in a.secondary
        ):
            policies.append("carry")
        if not scenario and not a.previous and terms & {"more", "extra", "additional"}:
            plan.clarify = True
            plan.missing.append("additional")
            policies.append("approval")
    if personal:
        plan.employee = "self"
        plan.category = "annual"
        plan.operations.append("get_leave_balance")
    if plan.primary == "scenario" and plan.date:
        policies.append("approval")
    if "combined" in a.secondary:
        policies.append("carry")
    plan.evidence = list(dict.fromkeys(policies))[:5]
    if plan.evidence:
        plan.operations.append("retrieve")
    if plan.hypothetical or plan.reserve or plan.primary == "minimum":
        plan.operations.append("project")
    if not plan.operations:
        return Plan(primary="clarify")
    return Plan.model_validate(plan.model_dump())


def offline(q, m, pending):
    terms = set(lex(q))
    support = bool(
        terms & {"ticket", "tickets", "case"}
        or (
            m.intent in ("status", "ticket")
            and not terms & {"leave", "balance", "days", "scenario", "proposal"}
        )
    )
    if support and terms & {"cancel", "withdraw", "discard", "status"}:
        plan = compile_plan(q, m, Suggestion(intent="status"))
        if "status" not in terms:
            if pending and not ticket_number(q) and not terms & {"open", "submitted"}:
                return Plan(primary="cancel")
            if "draft" in terms:
                return Plan(primary="clarify", limit="draft")
            plan.operation = "cancel_ticket"
        return plan
    proposal = local_proposal(q, m, pending)
    if isinstance(proposal, (Plan, Request)):
        return proposal
    if proposal:
        return compile_plan(q, m, proposal)
    plan = understand(
        q,
        {
            "topic": m.topic if m.intent == "year" else m.intent,
            "recent": [t.intent for t in m.recent],
            "pending": pending,
        },
    )
    if plan.primary == "status":
        return compile_plan(q, m, Suggestion(intent="status"))
    return plan
