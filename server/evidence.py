"""Verified answer ingredients. Each claim retains its source and semantic role."""

from arithmetic import consumption, display_percent
from context import Saved
from scenarios import comparison, days, revision

GAPS = {
    "cancel": "What would you like to cancel?",
    "ticket": "Which support request do you mean?",
    "provider": "I couldn’t interpret that request because the language service is temporarily unavailable. Please try again.",
    "record": "I couldn’t retrieve your leave record. Please try again or contact HR.",
    "weekends": "The policy does not specify which weekends count as working days. Your team schedule is needed.",
    "schedule": "I don’t have your working schedule. HR can confirm which dates count as leave.",
    "calendar": "I can’t verify specific dates without the office holiday calendar and your working schedule.",
    "access": "Does the company VPN connect, and do the internal apps time out or show a sign-in or permission error?",
    "device": "What happens when you use the device? Is there physical damage, or does a particular app or connection fail?",
    "issue": "Which service is affected, and what happens when you try to use it?",
    "baseline": "Which amount should I use as the starting point?",
    "choice": "Which two options would you like me to compare?",
    "unit": "Could you specify the amount and its unit?",
    "quantity": "How many working days of annual leave are you considering?",
    "reserve": "How many days would you like to keep?",
    "answer": "Which result should I revisit? I don’t have a recent verified answer in this conversation.",
    "draft": "There’s no active draft. What would you like the support team to investigate?",
    "category": "I can’t confirm the available balance for this leave type.",
    "invalid": "Please choose a positive duration of at most 366 working days.",
    "count": "How many points would you like?",
    "holidays": "Do you mean your remaining paid leave or public holidays?",
    "policy": "I don’t have a verified rule for that part of the question.",
}


def policy_parts(key, detail, incident, q):
    parts = [s.rstrip(".") + "." for s in detail.split(". ")]
    done = set(incident.attempts) if incident and incident.service == key else set()
    if key == "account" and incident:
        if incident.symptom == "missing authenticator":
            return [] if "it" in done else parts[1:]
        if "mfa" in done:
            return []
        if "portal" in done:
            return ["Verify with MFA."]
        if "it" in done:
            return parts[:1]
    if key == "software" and "portal" in done:
        return parts[1:]
    if key == "device" and done:
        advice = []
        if "power" not in done:
            advice.append("For a damaged laptop, power it down.")
        if "it" not in done:
            advice.append("Contact IT for a replacement.")
        return advice + parts[1:]
    if key != "vpn":
        return parts
    # The trusted guide contains two compound instructions. Split them at their
    # action boundaries so that acknowledged steps never reappear as new advice.
    if len(parts) != 3:
        return []
    first, second, safety = parts
    left, _, right = first.partition(" and reconnect")
    network, _, contact = second.partition(" and contact")
    if not right or not contact:
        return []
    actions = {
        "connection": left.removeprefix("For VPN error 809, first ")
        if "809" not in q
        else left,
        "profile": "Reconnect" + right,
        "network": network.partition(", ")[2],
        "it": "Contact" + contact,
    }
    if incident and incident.outcome == "other network works":
        done.update(("network", "connection"))
    return [
        s[:1].upper() + s[1:].rstrip(".") + "."
        for k, s in actions.items()
        if k not in done
    ] + [safety]


def packet(s):
    r = s["result"]
    p = s["plan"]
    m = s["memory"]
    req = p.request
    calc = r.get("calculation")
    evidence = s.get("evidence", {})
    result = Saved(
        facts={},
        sources=r["sources"],
        chart=r.get("chart"),
        calculation=calc,
        topic=p.primary,
    )

    def add(key, text, ids=(), required=True):
        result.facts[key] = text
        result.links[key] = list(ids)
        if required:
            result.required.append(key)

    bal = ["balance"]
    cap = bal + ["HR01-4.2"]
    if calc:
        b = s["balance"]
        n = calc["requested"]
        current = calc["current"]
        if p.primary in ("scenario", "compare"):
            result.comparison = comparison(
                b, {**calc, "chart": result.chart}, evidence.get("carry")
            )
        unresolved = calc.get("unresolved")
        if unresolved:
            if p.limit == "fractional":
                add(
                    "fractional",
                    f"The result is {unresolved} working days. I can’t verify partial-day eligibility, so I haven’t rounded or changed the proposal.",
                    bal,
                )
            else:
                add("missing", GAPS.get(p.limit, GAPS["baseline"]))
            return result
        if p.primary == "verify":
            if any(
                op in ("scenario", "minimum", "compare", "reserve")
                for op in m.completed
            ):
                add(
                    "action",
                    "The calculation was a simulation. It did not change your leave record.",
                )
            else:
                add(
                    "action",
                    "This assistant can simulate leave but cannot book it. I can’t check bookings made elsewhere.",
                )
        if n is not None:
            if calc["shortfall"]:
                add(
                    "shortfall",
                    f"Taking {days(n)} would leave a shortfall of {days(calc['shortfall'])}. Additional paid leave isn’t guaranteed.",
                    bal,
                )
            else:
                if "minimum" in calc:
                    add(
                        "minimum",
                        f"Use {days(n)} in total to avoid expiry."
                        if n
                        else "No leave is needed to avoid expiry.",
                        cap,
                    )
                    if p.previous:
                        more = calc["additional"]
                        add(
                            "additional",
                            f"That’s {more} more {'day' if more == 1 else 'days'} beyond the proposed {days(p.previous)}."
                            if more
                            else "Your proposal already covers the minimum.",
                            cap,
                        )
                if "reserve" in calc:
                    add(
                        "maximum",
                        f"You could take up to {days(n)} and keep {days(p.reserve)}.",
                        bal,
                    )
                add(
                    "projection",
                    f"Taking {days(n)} would leave {days(calc['remaining'])}.",
                    bal,
                )
        if "change" in calc:
            add("revision", revision(calc), bal)
        if "alternatives" in calc:
            for i, choice in enumerate(calc["alternatives"]):
                line = (
                    f"Using {days(choice['requested'])} would leave {days(choice['remaining'])}."
                    if choice["requested"]
                    else f"Your actual balance is {days(current)}."
                )
                if choice["shortfall"]:
                    line = f"Using {days(choice['requested'])} would exceed your paid balance by {days(choice['shortfall'])}."
                chart = choice.get("chart")
                if chart:
                    line += f" {days(chart['carry'])} could carry forward and {days(chart['expire'])} would expire."
                if (
                    req
                    and (req.target == "usage" or "usage" in req.goals)
                    and not choice["shortfall"]
                    and b["granted"]
                ):
                    stats = consumption(b, choice["requested"])
                    verb = "would be" if choice["requested"] else "is"
                    line += f" Total usage {verb} {days(stats['consumed'])} ({display_percent(stats['used_percent'])})."
                add("option_" + chr(97 + i), line, cap if chart else bal)
            add(
                "difference",
                f"The longest and shortest options differ by {days(calc['difference'])}.",
                bal,
                req.target == "difference",
            )
        chart = result.chart
        if chart:
            if p.primary == "options" and calc.get("minimum"):
                add(
                    "threshold",
                    f"To avoid losing leave, take at least {days(calc['minimum'])} by 31 December.",
                    cap,
                )
            add(
                "rollover",
                f"{days(chart['carry'])} could carry forward and {days(chart['expire'])} would expire on 31 December.",
                cap,
                p.primary != "scenario"
                or not req
                or req.target in ("expiry", "carry")
                or "carry" in req.evidence,
            )
        elif (
            "carry" in p.evidence
            and "carry" not in evidence
            and not calc.get("shortfall")
        ):
            add("gap", "I can’t verify the rollover rule or calculate expiry.")
        if "used_percent" in calc:
            prefix = "With that proposal you would have used" if n else "You’ve used"
            add(
                "usage",
                f"{prefix} {calc['consumed']} of {days(calc['entitlement'])}, or {display_percent(calc['used_percent'])} of your entitlement.",
                bal,
            )
            add(
                "ratio",
                f"The ratio of used to granted days is {calc['used_ratio']}.",
                bal,
                False,
            )
        if calc.get("usage_unavailable"):
            add("usage_gap", "I can’t calculate a valid percentage of paid leave used.")
        if calc.get("impossible"):
            add(
                "limit",
                f"You can’t keep {days(p.reserve)} from your current balance.",
                bal,
            )
        add(
            "available",
            f"You currently have {days(current)} of annual leave available.",
            bal,
            p.primary in ("verify", "options", "reset", "balance")
            or bool(calc.get("shortfall"))
            or bool(req and "balance" in req.goals),
        )
        if p.primary in ("balance", "reset", "usage", "verify"):
            add(
                "grant", f"Your annual entitlement is {days(b['granted'])}.", bal, False
            )
            add("used", f"You’ve taken {days(b['taken'])}.", bal, False)
    incident = s.get("incident")
    for name, source in evidence.items():
        if name == "carry" and calc:
            continue
        parts = policy_parts(name, source["detail"], incident, s["q"])
        if incident and incident.outcome == "resolved" and name == incident.service:
            add("resolved", "You reported that the issue is resolved.")
            continue
        if not parts and not incident:
            add("unavailable_" + name, GAPS["policy"])
        if incident and name == incident.service:
            done = set(incident.attempts)
            exhausted = (
                (
                    name == "vpn"
                    and ("network" in done or incident.outcome == "other network works")
                )
                or (name == "software" and "portal" in done)
                or (name == "account" and not parts)
                or (name == "device" and {"power", "it"} <= done)
            )
            if exhausted:
                if incident.escalation == "created":
                    add(
                        "escalate",
                        "You can follow up with IT using your existing ticket number.",
                    )
                else:
                    add("escalate", "I can prepare a support ticket for your review.")
        for index, part in enumerate(parts):
            essential = (
                index == 0
                or name in ("remote", "unpaid", "payment", "device", "account")
                or (name == "vpn" and (index == 1 or index == len(parts) - 1))
            )
            add(name + "_" + chr(97 + index), part, [source["id"]], essential)
    if incident and p.primary == "vpn" and incident.outcome != "resolved":
        if incident.outcome == "other network works":
            add(
                "diagnostic",
                "The issue may be specific to the original network. IT can investigate further.",
            )
        elif (
            "network" not in incident.attempts
            and not incident.environment
            and not incident.attempts
        ):
            add("diagnostic", "Are you connecting from home or the office?", (), False)
    if p.limit in GAPS:
        add("missing", GAPS[p.limit])
    if p.date:
        add("date", GAPS["calendar"])
    if set(p.evidence) - evidence.keys() - {"carry"}:
        add("gap", GAPS["policy"])
    return result
