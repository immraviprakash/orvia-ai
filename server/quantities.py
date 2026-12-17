"""Ground semantic operands in the employee's own words. Never use model arithmetic."""

import re
from calendar import day_abbr, day_name, month_abbr, month_name
from dataclasses import dataclass

SMALL = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ],
        range(20),
        strict=True,
    )
)
TENS = {
    word: n * 10
    for n, word in enumerate(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
        2,
    )
}
MONTHS = {m.lower() for m in (*month_name, *month_abbr) if m}
CALENDAR = (
    MONTHS
    | {name.lower() for name in (*day_name, *day_abbr)}
    | {"today", "tomorrow", "week", "month", "weekend"}
)
UNITS = {"day", "days"}
NON_DURATION = MONTHS | {
    "rupees",
    "dollars",
    "usd",
    "inr",
    "weeks",
    "months",
    "years",
    "hours",
    "minutes",
    "points",
    "bullets",
    "bullet",
    "numbered",
    "brief",
    "steps",
    "items",
    "rows",
    "columns",
    "questions",
    "examples",
    "options",
    "sentences",
    "lines",
    "parts",
    "ways",
    "paragraphs",
    "sections",
    "answers",
    "words",
    "scenarios",
    "percent",
    "pm",
    "am",
}
PREFIX = {
    "ticket",
    "code",
    "error",
    "id",
    "employee",
    "e",
    "section",
    "question",
    "q",
    "step",
    "item",
    "part",
    "option",
    "case",
    "page",
    "policy",
    "rs",
    "inr",
    "usd",
    "reference",
    "number",
    "ref",
    "₹",
    "$",
    "£",
    "€",
    "#",
    "§",
}


@dataclass(frozen=True)
class Span:
    text: str
    value: int
    index: int


def lex(text):
    # Keep signed/fractional numerals intact, and keep punctuation that distinguishes IDs and money.
    return re.findall(
        r"[^\W\d_]+(?:['’][^\W\d_]+)?\d*|[-−+]?\d+(?:[.,/:]\d+)*|[₹$£€#§%]",
        text.casefold().replace("’", "'"),
    )


def calendar_period(text, period):
    """An extracted duration alone gives no evidence of specific dates."""
    if not period or period.casefold() not in text.casefold():
        return None
    tokens = lex(period)
    if CALENDAR.intersection(tokens) or any("/" in token for token in tokens):
        return period
    return None


# Strip structural markers before tokenisation loses their punctuation. Keep
# fractions and ratios intact and leave the original message available to the planner.
LABEL = re.compile(
    r"(?ix)(?<!\S)(?:[*_]{0,2}(?:q(?:uestion)?\s*[\x23.:]?\s*\d+\b[.):\-]?|"
    r"\(\d+\)|\d+\)(?!\d)|\d+\.(?=[*_]*\s+\S)|\d+:(?!\d)|\[\d+\])[*_]{0,2})"
)
NON_OPERAND = re.compile(
    r"(?ix)\b(?:\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\d{1,2}:\d{2}(?:\s*[ap]m)?|"
    r"\d{1,2}(?:st|nd|rd|th)\b|\d+(?:\.\d+)?\s*(?:am|pm)\b|"
    r"(?:e[ -]?|(?:hr|it)-?)\d+(?:-\d+\.\d+)?\b|"
    r"(?:ticket|case|section|policy|ref(?:erence)?|employee|error|code)\s*(?:id|no\.?|number)?\s*[\x23:.-]?\s*\d+(?:\.\d+)*)"
    r"|[§\x23]\s*\d+(?:\.\d+)*"
)


def operand_text(text):
    return NON_OPERAND.sub(" ", LABEL.sub(" ", text))


def ticket_number(text):
    """Resolve only an unambiguous ticket identifier, independent of durations."""
    text = LABEL.sub(" ", text)
    ids = re.findall(
        r"(?i)(?:#|\b(?:ticket|case|ref(?:erence)?)\s*(?:id|no\.?|number)?\s*[:#-]?)\s*(\d{1,18})\b(?![./:]\d)",
        text,
    )
    if not ids:
        ids = re.findall(
            r"(?<![\w./:#-])\d{1,18}\b(?![./:]\d|\s*(?:days?|%))",
            NON_OPERAND.sub(" ", text),
        )
    if len(ids) == 1 and int(ids[0]) > 0:
        return int(ids[0])
    return None


def extract(text):
    words = lex(operand_text(text))
    spans = []
    invalid = False
    i = 0
    while i < len(words):
        word = words[i]
        index = i
        prev = words[i - 1] if i else ""
        i += 1
        if word in SMALL:
            value = SMALL[word]
        elif word in TENS:
            value = TENS[word]
            if i < len(words) and 0 < SMALL.get(words[i], 0) < 10:
                value += SMALL[words[i]]
                i += 1
        elif word.isdecimal() and len(word) <= 4:
            value = int(word)
        elif (
            word[:1] in ("-", "−", "+")
            or word[:1].isdigit()
            or word
            in (
                "half",
                "quarter",
                "minus",
                "negative",
                "fraction",
                "hundred",
                "thousand",
                "point",
            )
        ):
            invalid = True
            continue
        else:
            continue
        after = words[i] if i < len(words) else ""
        if (
            prev in PREFIX | MONTHS
            or after in NON_DURATION
            or after == "%"
            or 1900 <= value <= 2100
        ):
            continue
        if prev in ("on", "at", "dated") and after not in UNITS:
            continue
        spans.append(Span(" ".join(words[index:i]), value, index))
    return words, spans, invalid


def literal(value):
    if not value:
        return None
    words, spans, invalid = extract(value)
    if invalid or len(spans) != 1 or spans[0].text != " ".join(words):
        return None
    return spans[0].value


def bare(text):
    if LABEL.search(text):
        return None
    words, spans, invalid = extract(text)
    if not invalid and len(spans) == 1 and " ".join(words) == spans[0].text:
        return spans[0].value
    return None


def resolve(text, proposal, previous):
    words, spans, invalid = extract(text)
    if invalid:
        return None, "invalid"
    if proposal.operation == "restore" or proposal.reference == "previous":
        if not previous or not previous.previous_days:
            return None, "which"
        return previous.previous_days, None
    if not spans:
        return None, "quantity"
    if len(spans) > 2 or len(spans) > 1 and "or" in words:
        return None, "quantity"
    operand = literal(proposal.operand)
    old = literal(proposal.previous)
    values = [x.value for x in spans]
    if operand is None and not proposal.operand and len(values) == 1:
        operand = values[0]
    if operand not in values:
        return None, "quantity"
    if len(values) == 2:
        if (
            not proposal.previous
            and proposal.operation in ("set", "add", "subtract")
            and previous
        ):
            old = previous.requested_days
        if old is None or sorted([operand, old]) != sorted(values):
            return None, "quantity"
        if (
            proposal.operation in ("add", "subtract")
            and previous
            and old != previous.requested_days
        ):
            return None, "which"
    if old is not None and old not in values:
        return None, "quantity"
    if not 1 <= operand <= 366:
        return None, "invalid"
    if proposal.operation in ("add", "subtract"):
        base = previous.requested_days if previous else old
        if base is None:
            return None, "quantity"
        operand = base + operand if proposal.operation == "add" else base - operand
    return (operand, None) if 1 <= operand <= 366 else (None, "invalid")
