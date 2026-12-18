"""Exact arithmetic over independently grounded operands, never model-produced totals."""

from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from math import gcd

from quantities import SMALL, TENS, extract, lex, literal
from search import calculate

DENOMINATORS = {
    "half": 2,
    "halves": 2,
    "third": 3,
    "quarter": 4,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
}
FACTORS = {
    "double": 2,
    "twice": 2,
    "triple": 3,
    "thrice": 3,
    "halve": Fraction(1, 2),
    "halved": Fraction(1, 2),
}


class Unresolved(ValueError):
    """A missing reference or unit requires user input."""


def candidates(q):
    words, spans, _ = extract(q)
    values = {s.text: ("days", Fraction(s.value)) for s in spans}
    for i, w in enumerate(words):
        prev = words[i - 1] if i else ""
        after = words[i + 1] if i + 1 < len(words) else ""
        if w in FACTORS:
            values[w] = ("ratio", Fraction(FACTORS[w]))
        elif w.rstrip("s") in DENOMINATORS or w in DENOMINATORS:
            d = DENOMINATORS.get(w) or DENOMINATORS[w.rstrip("s")]
            n = literal(prev)
            if n is not None:
                values.pop(prev, None)
                values[f"{prev} {w}"] = ("fraction", Fraction(n, d))
            else:
                values[w] = ("fraction", Fraction(1, d))
        elif w in ("percent", "percentage", "%") and i:
            key = next(
                (s.text for s in reversed(spans) if s.index + len(s.text.split()) == i),
                prev,
            )
            if i >= 2 and words[i - 2] in TENS and 0 < SMALL.get(prev, 0) < 10:
                key = " ".join(words[i - 2 : i])
            n = literal(key)
            if n is None and key.replace(".", "", 1).isdigit() and len(key) <= 8:
                n = Fraction(key)
            if n is not None:
                values[key] = ("percent", Fraction(n, 100))
        elif w.count("/") + w.count(":") == 1 and len(w) <= 8:
            a, b = w.replace(":", "/").split("/")
            if (
                a.isdigit()
                and b.isdigit()
                and int(b)
                and prev not in ("on", "at", "from", "until", "by", "dated")
                and len(b) < 3
                and not (":" in w and len(b) == 2 and int(b) < 60)
            ):
                values[w] = (
                    "fraction" if "/" in w else "ratio",
                    Fraction(int(a), int(b)),
                )
        elif w in ("a", "an", "another") and after == "day":
            values[f"{w} day"] = ("days", Fraction(1))
    return dict(list(values.items())[:12])


def as_text(n):
    if n.denominator == 1:
        return str(n.numerator)
    return f"{n.numerator}/{n.denominator}"


def grounded(q, change):
    if change.action == "restore":
        if change.amount or change.unit != "none":
            raise Unresolved("baseline")
        return None
    entry = candidates(q).get(" ".join(lex(change.amount)))
    if (
        not entry
        or not entry[1]
        or entry[1] > 366
        or change.unit != entry[0]
        and {entry[0], change.unit} != {"ratio", "fraction"}
    ):
        raise Unresolved("unit")
    return entry[1]


def evaluate_change(edit, operand, bases):
    if edit.action == "set" and edit.unit == "days":
        return operand
    base = bases.get(edit.base)
    if base is None:
        raise Unresolved("baseline")
    if edit.action == "restore":
        return Fraction(base)
    delta = operand if edit.unit == "days" else base * operand
    if edit.action in ("portion_of", "set"):
        if edit.unit == "days":
            raise Unresolved("unit")
        return delta
    return base + delta if edit.action == "increase_by" else base - delta


def resolve_changes(q, request, record, policy, memory):
    actual = record["granted"] - record["taken"]
    scenario = memory.scenario
    plan = scenario.requested_days if scenario else None
    if request.reference == "actual" and request.view != "both":
        plan = None
    elif request.reference in ("previous", "original") and scenario:
        plan = getattr(scenario, request.reference + "_days")
    bases = {
        "available": actual,
        "grant": record["granted"],
        "used": record["taken"],
        "projected_used": record["taken"] + plan if plan is not None else None,
        "proposal": plan,
        "remaining": max(0, actual - plan)
        if plan is not None
        else (
            actual
            if request.reference in ("new", "actual", "pending")
            or (
                not scenario
                and not memory.alternatives
                and request.reference == "active"
            )
            else None
        ),
        "original": scenario.original_days if scenario else None,
        "previous": scenario.previous_days if scenario else None,
    }
    if memory.alternatives:
        bases.update(dict(zip(("first", "second"), memory.alternatives, strict=False)))
    if policy:
        bases["minimum"] = calculate(record, policy)["expire"]
        projection = (
            calculate({**record, "taken": record["taken"] + (plan or 0)}, policy)
            if (plan or 0) <= actual
            else None
        )
        if projection:
            bases.update({k: projection[k] for k in ("carry", "expire")})
            bases["expiry"] = projection["expire"]
    results = []
    for change in request.changes:
        value = evaluate_change(change, grounded(q, change), bases)
        if value.denominator != 1:
            raise Unresolved("fractional", as_text(value))
        if not 1 <= value <= 366:
            raise Unresolved("invalid")
        results.append(int(value))
        if "compare" not in request.goals:
            bases.update(
                proposal=int(value),
                remaining=max(0, actual - int(value)),
                projected_used=record["taken"] + int(value),
            )
    if "compare" in request.goals:
        if request.view == "both":
            # An actual baseline is never interchangeable with cached alternatives.
            if not results:
                if plan is None:
                    raise Unresolved("baseline")
                results = [plan]
            results = list(dict.fromkeys([0, *results]))
            if len(results) > 4:
                raise Unresolved("choice")
        elif len(results) == 1 and not plan:
            results.insert(0, 0)
        elif len(results) == 1 and plan:
            results.insert(0, plan)
        if not results:
            results = memory.alternatives
            if not results and plan and request.target == "difference":
                results = [0, plan]
        results = list(dict.fromkeys(results))
        if len(results) < 2:
            raise Unresolved("choice")
    return results


def percent(value):
    denominator = value.denominator
    for factor in (2, 5):
        while denominator % factor == 0:
            denominator //= factor
    if denominator == 1:
        return str(Decimal(value.numerator) / Decimal(value.denominator))
    return as_text(value)


def display_percent(exact):
    value = Fraction(exact)
    rounded = (Decimal(value.numerator) / Decimal(value.denominator)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return format(rounded, "f").rstrip("0").rstrip(".") + "%"


def consumption(record, proposed):
    granted = record["granted"]
    used = record["taken"] + proposed
    if not granted or used > granted:
        raise Unresolved("baseline")
    divisor = gcd(used, granted)
    return {
        "consumed": used,
        "entitlement": granted,
        "used_percent": percent(Fraction(used * 100, granted)),
        "used_ratio": f"{used // divisor}:{granted // divisor}",
    }
