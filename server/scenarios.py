from arithmetic import consumption, display_percent
from search import calculate


def project(balance, days, policy):
    if days is not None and (type(days) != int or not 1 <= days <= 366):
        raise ValueError()
    used = days or 0
    remaining = balance["granted"] - balance["taken"] - used
    result = {"remaining": max(0, remaining), "shortfall": max(0, -remaining)}
    if remaining >= 0 and policy:
        try:
            chart = calculate({**balance, "taken": balance["taken"] + used}, policy)
        except (ValueError, KeyError):
            return result
        if used:
            chart["projected"] = True
        result["chart"] = chart
    return result


def forecast(balance, plan, policy):
    """Only verified policy metadata and refreshed records may supply business constants."""
    current = balance["granted"] - balance["taken"]
    if plan.calculation_error:
        return {
            "current": current,
            "requested": None,
            "unresolved": plan.calculation_error,
        }
    if plan.primary == "compare":
        options = [
            {"requested": n, **project(balance, n or None, policy)}
            for n in plan.alternatives
        ]
        return {
            "current": current,
            "requested": None,
            "alternatives": options,
            "difference": max(plan.alternatives) - min(plan.alternatives),
        }
    requested = plan.quantity
    extra = {}
    if plan.primary in ("options", "minimum", "reserve"):
        actual = calculate(balance, policy) if policy else None
        if actual:
            minimum = actual["expire"]
            if plan.primary == "options":
                extra["minimum"] = minimum
            elif plan.primary == "minimum":
                requested = minimum
                extra.update(
                    minimum=minimum, additional=max(0, minimum - (plan.previous or 0))
                )
            elif plan.reserve <= current:
                requested = current - plan.reserve
                extra["reserve"] = plan.reserve
            else:
                extra["impossible"] = True
    if (
        plan.primary == "scenario"
        and "compare" in plan.secondary
        and plan.previous is not None
        and requested is not None
    ):
        extra.update(previous=plan.previous, change=requested - plan.previous)
    data = project(balance, requested or None, policy)
    if requested == 0 and data.get("chart"):
        data["chart"]["projected"] = True
    if plan.primary == "usage" or (
        plan.request
        and ("usage" in plan.request.goals or plan.request.target == "usage")
    ):
        if balance["granted"] and not data["shortfall"]:
            extra.update(consumption(balance, requested or 0))
        else:
            extra["usage_unavailable"] = True
    return {"current": current, "requested": requested, **extra, **data}


def days(n):
    return f"{n} day" if n == 1 else f"{n} days"


def comparison(record, result, policy):
    """Build numeric columns only from the same record and rule as the answer."""
    choices = result.get("alternatives")
    if not choices:
        if result.get("requested") is None or result.get("unresolved"):
            return None
        choices = [{"requested": 0, **project(record, None, policy)}, result]
    labels = ["Leave metric"]
    columns = []
    for choice in choices:
        n = choice["requested"]
        labels.append(
            "Actual"
            if not n
            else "Projected"
            if len(choices) == 2 and not choices[0]["requested"]
            else f"Take {days(n)}"
        )
        column = {"Entitlement": days(record["granted"]), "Proposed leave": days(n)}
        if choice["shortfall"]:
            column["Shortfall"] = days(choice["shortfall"])
        else:
            column["Total used"] = days(record["taken"] + n)
            column["Remaining"] = days(choice["remaining"])
            if record["granted"]:
                column["Used (%)"] = display_percent(
                    consumption(record, n)["used_percent"]
                )
            if chart := choice.get("chart"):
                column["Carry forward"] = days(chart["carry"])
                column["Expire on 31 December"] = days(chart["expire"])
        columns.append(column)
    metrics = dict.fromkeys(k for col in columns for k in col)
    for col in columns:
        if "Shortfall" in metrics:
            col.setdefault("Shortfall", "0 days")
    return {
        "columns": labels,
        "rows": [
            [metric, *[col.get(metric, "—") for col in columns]] for metric in metrics
        ],
    }


def revision(result):
    delta = result["change"]
    if not delta:
        return "The proposed duration is unchanged."
    return f"That’s {abs(delta)} {'more' if delta > 0 else 'fewer'} {'day' if abs(delta) == 1 else 'days'} than your previous proposal of {days(result['previous'])}."


def explain(result, plan):
    current = result["current"]
    n = result["requested"]
    chart = result.get("chart")
    notes = []
    headline = f"You have {days(current)} left."
    if result.get("unresolved"):
        return "I need more detail to calculate that.", []
    if plan.primary == "compare":
        return "Leave options", []
    if plan.primary == "verify":
        return headline, []
    if plan.primary == "options" and chart:
        headline = f"You have {days(current)} of annual leave available."
        notes.append(f"You can carry forward {days(chart['carry'])}.")
        if chart["expire"]:
            notes.append(
                f"To avoid losing {days(chart['expire'])}, take at least {days(result['minimum'])} by 31 December. You could also take more now and carry fewer days into next year."
            )
        else:
            notes.append("Your entire balance fits within the carry-forward limit.")
    elif plan.primary in ("minimum", "reserve") and chart:
        if result.get("impossible"):
            notes.append(f"You can’t reserve {days(plan.reserve)} from this balance.")
        elif plan.primary == "minimum":
            headline = (
                f"Take {days(n)} in total to avoid expiry."
                if n
                else "You don’t need to take any days to avoid expiry."
            )
            if plan.previous:
                extra = result["additional"]
                if extra:
                    notes.append(
                        f"That’s {extra} more {'day' if extra == 1 else 'days'} beyond the {plan.previous} you’re considering."
                    )
                else:
                    notes.append(
                        "Your proposal already covers the minimum."
                        if plan.previous <= current
                        else "Your proposal exceeds the available balance."
                    )
        else:
            headline = (
                f"You can take up to {days(n)} while keeping {days(plan.reserve)}."
            )
        if n is not None:
            notes.append(
                f"From your current {days(current)}, that would leave {days(result['remaining'])}. {days(chart['carry'])} could carry forward and {days(chart['expire'])} would expire."
            )
    elif n is not None:
        headline = f"You currently have {days(current)} of paid annual leave."
        if result["shortfall"]:
            notes.append(
                f"Taking {days(n)} would leave a shortfall of {days(result['shortfall'])}. Additional paid leave isn’t guaranteed."
            )
        else:
            if plan.operation == "inspect":
                headline = f"With the proposed {days(n)}, you’d have {days(result['remaining'])} left."
            elif (
                chart
                and plan.previous == n
                and plan.prior in ("scenario", "combined", "minimum")
            ):
                headline = (
                    f"You’d still lose {days(chart['expire'])}."
                    if chart["expire"]
                    else "None of your remaining days would expire."
                )
            elif plan.previous is not None and plan.previous != n:
                headline = f"Your revised plan uses {days(n)} of your {current} available {'day' if current == 1 else 'days'}."
            elif (
                chart
                and plan.style in ("brief", "simplify")
                and plan.prior == "options"
            ):
                headline = f"You’d use {days(n)} of your {current} available {'day' if current == 1 else 'days'}."
            if plan.operation != "inspect":
                notes.append(
                    f"Taking {days(n)} would leave {days(result['remaining'])}."
                )
            if chart:
                notes.append(
                    f"{days(chart['carry'])} could carry forward and {days(chart['expire'])} would expire on 31 December."
                )
    elif chart:
        headline = f"{days(chart['expire'])} will expire on 31 December."
        notes.append(
            f"You can carry forward {chart['carry']} of your {current} remaining {'day' if current == 1 else 'days'}."
        )
    if "carry" in plan.evidence and not chart and not result["shortfall"]:
        notes.append("I can’t verify the rollover rule, so I can’t calculate expiry.")
    if "change" in result:
        notes.append(revision(result))
    return headline, notes
