"""Compile semantic requests into bounded read and calculation capabilities."""

import re
import time

from arithmetic import Unresolved, grounded
from context import Incident
from interpreter import compile_plan, relationship
from planning import Plan, sections
from providers import Suggestion
from quantities import calendar_period, lex, literal, ticket_number

IT = {"device", "software", "account", "vpn"}


def incident_for(r, m):
    service = (
        r.topic if r.topic in IT else (m.incident.service if m.incident else "support")
    )
    if (
        r.topic == "support"
        and "diagnose" in r.goals
        and len(set(r.evidence) & IT) == 1
    ):
        service = next(iter(set(r.evidence) & IT))
    old = m.incident
    if (
        not old
        or old.service != service
        or (old.outcome == "resolved" and r.reference == "new")
    ):
        old = Incident(service=service)
    return old.update_from(r.incident)


def build(q, m, r, pending):
    goals = set(r.goals)
    goal = r.goals[0]
    topic = r.topic
    scenario = m.scenario

    def direct(route, **kwargs):
        return Plan(
            primary=route, request=r, prior=m.intent, reference=r.reference, **kwargs
        )

    if r.presentation.cue and r.presentation.cue.casefold() not in q.casefold():
        r.presentation.form = "prose"
    if r.scope == "other_private" or "denied" in goals:
        return direct("denied")
    if "blocked" in goals:
        return direct("blocked")
    if (
        "inventory" in goals
        or topic == "equipment"
        and not goals & {"draft", "diagnose", "edit"}
    ):
        return direct("equipment")
    social = {"hello", "ack", "closing", "thanks", "intro"}
    if goals <= social:
        return direct(
            next(
                k for k in ("closing", "thanks", "hello", "ack", "intro") if k in goals
            )
        )
    if goals & social:
        r = r.model_copy(update={"goals": [k for k in r.goals if k not in social]})
        goals = set(r.goals)
        goal = r.goals[0]
    if goal in ("outside", "unknown") and len(goals) == 1:
        return direct(goal)
    if (
        r.reference in ("first_option", "second_option")
        and m.pending_input
        and m.pending_input.choices
    ):
        return compile_plan(q, m, Suggestion(intent="clarify", reference=r.reference))
    count = literal(r.presentation.count)
    if count and (
        count > 99
        or not any(literal(w) == count for w in lex(q))
        and not set(lex(r.presentation.count)) <= set(lex(q))
    ):
        return direct("clarify", limit="count")
    # Resolve the transaction target before any HR fallback. A status query
    # and a cancellation preview can read records, never write them.
    ticket_scope = (
        topic in IT | {"support", "escalation"}
        or r.ticket_target != "none"
        or (
            m.intent in ("status", "ticket")
            and r.target in ("issue", "action")
            and topic == "other"
        )
        or bool(
            set(lex(q)) & {"ticket", "tickets"}
            and goals & {"cancel", "status", "verify", "reset"}
        )
    )
    cancelling = "cancel" in goals or ("reset" in goals and ticket_scope)
    if cancelling or (
        goals & {"status", "verify"} and ticket_scope and not goals & {"draft", "edit"}
    ):
        if cancelling and not ticket_scope and topic in ("annual", "carry"):
            if scenario:
                return direct(
                    "reset",
                    reset=True,
                    employee="self",
                    operations=["get_leave_balance"],
                )
            return direct("clarify", limit="cancel")
        ref = ticket_number(q)
        explicit = ref is not None or bool(re.search(r"\d", q))
        if not explicit and (
            r.ticket_target == "draft" or pending and r.ticket_target != "submitted"
        ):
            if not pending:
                return direct("clarify", limit="draft")
            return (
                direct("cancel")
                if cancelling
                else direct("status", operation="draft_status")
            )
        if not explicit:
            ref = m.ticket_reference
        if cancelling and not ticket_scope and not ref and not explicit:
            return direct("clarify", limit="cancel")
        return direct(
            "status",
            ticket_number=ref,
            operation="cancel_ticket" if cancelling else "none",
            operations=["get_ticket_status"],
        )
    if goals & {"draft", "edit"}:
        if goal == "edit" and (not pending or pending.get("reference")):
            return direct("clarify", limit="draft")
        category = "IT" if topic in IT | {"support", "escalation"} else "HR"
        if goal == "edit":
            category = pending["category"]
        return direct("ticket", category=category, operations=["draft"])
    if goal == "status" and topic not in ("annual", "carry"):
        return direct("status", ticket_number=ticket_number(q) or m.ticket_reference)
    if (
        goal == "reset"
        and topic == "other"
        and (m.intent in ("ticket", "status") or not scenario)
    ):
        return direct("clarify", limit="cancel")
    # A request to inspect a projection is distinct from an edit. Treat
    # formatting, historical inspection and comparisons as read-only.
    leave_target = r.target in (
        "balance",
        "usage",
        "remaining",
        "proposal",
        "carry",
        "expiry",
        "shortfall",
        "difference",
    )
    if (
        r.changes
        and not goals & {"simulate", "reserve", "compare", "minimum"}
        and r.objective == "observe"
    ):
        # A grounded delta edits a proposal even if the requested output is usage.
        if leave_target and any(
            ch.action in ("increase_by", "decrease_by", "portion_of", "restore")
            for ch in r.changes
        ):
            goals.add("simulate")
        else:
            r = r.model_copy(update={"changes": []})
    if (
        leave_target
        and (r.view == "actual" or r.reference == "actual" and r.view == "auto")
        and not r.changes
    ):
        r = r.model_copy(update={"reference": "actual"})
        if "simulate" in goals:
            goals.discard("simulate")
            goals.add("balance")
    # Several metrics on a single record do not establish a second scenario.
    # Normalize before missing-slot checks and before selecting capabilities.
    if (
        "balance" in goals
        and r.objective == "observe"
        and (
            r.target in ("expiry", "carry") or "carry" in r.evidence or topic == "carry"
        )
        and not r.changes
        and not goals & {"simulate", "minimum", "reserve", "options", "reset"}
        and (
            r.reference == "actual"
            or (not scenario and not m.alternatives and r.reference == "new")
        )
        and r.view != "projected"
        and r.missing in ("", "baseline", "quantity", "choice")
        and not set(lex(q))
        & {"compare", "versus", "projected", "proposed", "taking", "take", "book"}
    ):
        goals.discard("compare")
        r = r.model_copy(
            update={"view": "actual", "reference": "actual", "missing": ""}
        )
    if r.view == "both" and leave_target:
        goals.add("compare")
    if (
        "compare" in goals
        and leave_target
        and (r.reference == "actual" or r.view == "actual")
        and scenario
    ):
        r = r.model_copy(update={"view": "both"})
    if (
        "compare" in goals
        and r.view == "both"
        and scenario
        and r.missing in ("baseline", "choice", "quantity")
    ):
        r = r.model_copy(update={"missing": ""})
    if (
        scenario
        and r.changes
        and r.missing == "baseline"
        and all(c.base == "proposal" for c in r.changes)
    ):
        r = r.model_copy(update={"missing": ""})
    projection = leave_target and (
        r.view == "projected"
        or r.view == "auto"
        and (
            r.reference
            in ("active", "previous", "original", "first_option", "second_option")
            or (
                m.projected_focus
                and m.topic == "annual"
                and r.reference in ("new", "last_answer")
                and (
                    r.reference == "last_answer"
                    or r.target in ("remaining", "usage", "expiry", "carry")
                    and r.scope == "self"
                    and m.intent in ("scenario", "present")
                )
            )
        )
    )
    if (
        projection
        and not r.changes
        and not goals
        & {"compare", "minimum", "reserve", "options", "reset", "reformat", "verify"}
    ):
        if r.reference not in ("previous", "original", "first_option", "second_option"):
            r = r.model_copy(update={"reference": "active"})
        goals.add("simulate")
        if scenario and r.missing in ("baseline", "quantity"):
            r = r.model_copy(update={"missing": ""})
    if (
        goals & {"reformat", "explain"}
        and not r.changes
        and (
            goals <= {"reformat", "explain"}
            and not projection
            or ("reformat" in goals and r.reference == "last_answer")
        )
    ):
        if m.last_answer and time.monotonic() - m.last_answer.saved_at < 300:
            return direct("present", count=count, style=r.presentation.depth)
        if "reformat" in goals or r.reference == "last_answer":
            return direct("clarify", limit="answer")
    restoring = any(c.action == "restore" for c in r.changes)
    if restoring:
        goals.add("simulate")
    if "reset" in goals and not restoring:
        return direct(
            "reset", reset=True, employee="self", operations=["get_leave_balance"]
        )
    if r.missing in ("year", "holidays"):
        return direct(r.missing)
    if r.missing == "quantity" and not r.changes and not goals & {"minimum", "options"}:
        return direct(
            "quantity", operation=relationship(set(lex(q))) if scenario else "set"
        )
    if r.missing in ("baseline", "unit", "choice", "issue") or goal == "clarify":
        return direct("clarify", limit=r.missing)
    if r.missing == "policy" and not r.evidence:
        return direct("unknown")
    keys = [k for k in r.evidence if k in sections]
    if topic in IT or "diagnose" in goals:
        service = incident_for(r, m).service
        if service not in IT:
            return direct("clarify", limit="issue")
        return direct(
            service,
            evidence=[service],
            operations=["retrieve"],
            count=count,
            style=r.presentation.depth,
        )
    if topic in ("sick", "emergency") and "balance" in goals:
        return direct(
            topic, evidence=[topic], operations=["retrieve"], missing=["category"]
        )
    if r.missing in ("weekends", "calendar", "schedule") and not r.changes:
        return direct(
            "gap",
            limit=r.missing,
            evidence=["public"] if "public" in keys else [],
            count=count,
        )
    if "verify" in goals or goal == "status":
        if topic not in ("annual", "carry") and not (scenario and m.topic == "annual"):
            return direct(
                "clarify", limit="ticket" if m.intent in ("ticket", "status") else ""
            )
        return direct("verify", employee="self", operations=["get_leave_balance"])
    if (
        r.reference in ("active", "previous", "original", "last_answer")
        and not m.recent
        and not r.changes
        and not r.period
    ):
        return direct("which")
    if (
        not goals
        & {
            "policy",
            "simulate",
            "usage",
            "compare",
            "minimum",
            "reserve",
            "balance",
            "options",
            "recommend",
            "explain",
        }
        and not keys
    ):
        return direct("clarify")
    if r.changes:
        try:
            for edit in r.changes:
                grounded(q, edit)
        except Unresolved as exc:
            return direct("clarify", limit=exc.args[0])
    # Validate operation prerequisites. A result field (e.g. expiry)
    # can be requested without a second scenario or an optimization constraint.
    # Primary revisions advance the active scenario. A secondary comparison
    # describes the delta and must not turn the edit into two unchosen options.
    compare_revision = (
        goal == "simulate"
        and "compare" in goals
        and len(r.changes) == 1
        and bool(scenario)
    )
    if compare_revision:
        goals.remove("compare")
    if "compare" in goals and r.view == "both" and not scenario and not r.changes:
        return direct("quantity")
    if (
        "compare" in goals
        and not r.changes
        and not m.alternatives
        and not (scenario and (r.view == "both" or leave_target))
    ):
        if r.target in ("carry", "expiry", "balance", "remaining", "usage"):
            goals.discard("compare")
            goals.add("balance")
        elif not scenario or r.target != "difference":
            return direct("clarify", limit="choice")
    if (
        "minimum" in goals
        and r.objective == "observe"
        and r.target in ("expiry", "carry")
        and not r.changes
    ):
        goals.discard("minimum")
        goals.add("balance")
    if (
        r.target in ("expiry", "carry")
        and r.objective == "observe"
        and not r.changes
        and "usage" in goals
        and not goals & {"options", "compare", "recommend", "explain"}
    ):
        goals.discard("usage")
        goals.add("balance")
    if goals != set(r.goals):
        r = r.model_copy(
            update={
                "goals": list(
                    dict.fromkeys([g for g in r.goals if g in goals] + sorted(goals))
                )
            }
        )
    personal = bool(
        goals
        & {"balance", "simulate", "options", "usage", "minimum", "reserve", "compare"}
        or r.changes
        or (
            r.target in ("carry", "expiry", "remaining", "proposal")
            and r.scope == "self"
        )
    )
    carry = r.target in ("carry", "expiry") or "carry" in keys or topic == "carry"
    if "policy" in goals and topic in sections and not keys:
        keys = [topic]
    if not personal:
        if not keys and topic in sections:
            keys = [topic]
        if not keys:
            return direct("unknown")
        route = keys[0]
    elif (
        carry
        and not r.changes
        and r.objective == "observe"
        and r.target != "usage"
        and not goals & {"options", "compare", "reserve", "minimum"}
        and not (
            scenario
            and r.reference in ("active", "original", "previous", "last_answer")
        )
    ):
        route = "combined"
    elif "options" in goals and not r.changes:
        route = "options"
        keys = ["carry", "approval"]
    elif "minimum" in goals:
        route = "minimum"
    elif "reserve" in goals:
        route = "reserve"
        if not r.changes:
            return direct("clarify", limit="reserve")
    elif "compare" in goals:
        route = "compare"
    elif (
        r.changes
        or "simulate" in goals
        or (
            r.reference
            in ("active", "previous", "original", "first_option", "second_option")
            and r.target
            in (
                "proposal",
                "balance",
                "remaining",
                "carry",
                "expiry",
                "shortfall",
                "usage",
            )
        )
    ):
        route = "scenario"
    elif "usage" in goals:
        route = "usage"
    elif carry:
        route = "combined"
    else:
        route = "balance"
    p = direct(
        route,
        style=r.presentation.depth,
        secondary=["compare"] if compare_revision else [],
        simple=r.presentation.depth == "simple",
        count=count,
        employee="self" if personal else "none",
        category="annual" if personal else None,
        previous=scenario.requested_days
        if scenario and r.reference != "actual"
        else None,
        date=calendar_period(q, r.period),
        limit=r.missing,
    )
    if (
        route == "compare"
        and scenario
        and not r.changes
        and r.reference == "previous"
        and scenario.previous_days
        and r.view != "both"
    ):
        p.alternatives = [scenario.previous_days, scenario.requested_days]
    elif (
        route == "compare"
        and scenario
        and not r.changes
        and (
            not m.alternatives
            or r.view == "both"
            or (leave_target and r.target != "difference" and r.reference == "active")
        )
    ):
        p.request = r.model_copy(update={"view": "both"})
    if route == "scenario" and not r.changes:
        choices = {
            "previous": scenario.previous_days if scenario else None,
            "original": scenario.original_days if scenario else None,
            "active": scenario.requested_days if scenario else None,
            "last_answer": scenario.requested_days if scenario else None,
        }
        if m.alternatives:
            choices.update(
                dict(
                    zip(("first_option", "second_option"), m.alternatives, strict=False)
                )
            )
        if choices.get(r.reference) == 0:
            return direct(
                "usage" if r.target == "usage" else "combined",
                employee="self",
                evidence=["carry"],
                operations=["get_leave_balance", "retrieve"],
            )
        p.operation = "inspect"
        p.quantity = choices.get(r.reference)
        if not p.quantity:
            return direct(
                "quantity" if r.reference == "new" else "clarify", limit="baseline"
            )
    if route in ("minimum", "reserve", "compare", "combined", "scenario") and (
        "payment" not in keys or carry or route != "scenario"
    ):
        keys.insert(0, "carry")
    if personal and ("policy" not in goals or route == "combined") and "annual" in keys:
        keys = [k for k in keys if k != "annual"]
    if p.date and personal:
        keys.append("approval")
    p.hypothetical = route in ("compare", "scenario", "reserve", "minimum")
    p.evidence = list(dict.fromkeys(keys))[:5]
    p.operations = (
        (["get_leave_balance"] if personal else [])
        + (["retrieve"] if p.evidence else [])
        + (["project"] if p.hypothetical or route == "usage" else [])
    )
    return Plan.model_validate(p.model_dump())
