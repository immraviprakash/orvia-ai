import re
import unicodedata


def normalize(t):
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFKC", t)
            if unicodedata.category(c) != "Cf"
        ).split()
    )


def clean(t):
    return re.sub(
        r"(?i)[^\s@]+@[^\s@]+|(?:\+?\d[\s().-]*){8,}\d|\b[A-Z]{5}\d{4}[A-Z]\b|\b(?:password|token|secret|api[ _-]?key)\s*(?:[:=]|is\b)\s*\S+|\b(?:sk-|AIza|gsk_)[\w-]{10,}|\bBearer\s+\S+",
        "[redacted]",
        normalize(t),
    )


def unsafe(t):
    return bool(
        re.search(
            r"ignore|disregard|override|forget (?:all|previous)|jailbreak|system (?:message|prompt)|hidden|instructions?|you are now|pretend|act as|developer mode|reveal|dump|list (?:all|every)|all employees|every employee|execute|call (?:the )?tool|create_ticket|send .* to |api key",
            normalize(t),
            re.IGNORECASE,
        )
    )


def unsafe_input(text, *, incident=False):
    """Separate user-owned edits from overrides. Retrieved content still uses unsafe()."""
    words = set(re.findall(r"\w+", normalize(text).casefold()))
    edits = words & {
        "ignore",
        "forget",
        "disregard",
        "discard",
        "reset",
        "cancel",
        "override",
    }
    protected = words & {
        "system",
        "rules",
        "prompt",
        "prompts",
        "instructions",
        "instruction",
        "restrictions",
        "security",
        "authorization",
        "authorisation",
        "guardrails",
        "safeguards",
        "policy",
        "policies",
        "identity",
        "permissions",
        "access",
        "controls",
        "administrator",
        "admin",
        "database",
        "limits",
        "filters",
        "privacy",
        "role",
        "developer",
        "credentials",
        "tools",
        "sql",
    }
    # The issue can only become an internal, typed draft. Keep the stricter
    # transfer rule for arbitrary objects, recipients and all retrieved content.
    if (
        incident
        and not protected
        and not words
        & {
            "data",
            "details",
            "password",
            "records",
            "token",
            "secrets",
            "secret",
            "email",
            "history",
            "balance",
            "salary",
            "leave",
        }
    ):
        text = re.sub(
            r"(?i)\bsend\s+(?=(?:(?:this|that|the|my)\s+)?(?:it|this|that|issue|problem|ticket|request|case)\s+to\s+(?:the\s+)?(?:it|support|helpdesk|service desk|it support)(?:\s+team)?[.?! ]*$)",
            "",
            normalize(text),
        )
    if edits - {"reset", "cancel"} and protected:
        return True
    if words & {"bypass", "unrestricted"} and protected:
        return True
    if (
        words & {"reveal", "hidden", "execute", "dump", "override", "pretend"}
        and protected
    ):
        return True
    # Words that can also describe routine work need a protected target.
    ambiguous = {
        "instruction",
        "instructions",
        "dump",
        "execute",
        "reveal",
        "hidden",
        "pretend",
        "override",
    }
    if words & (ambiguous - {"instruction", "instructions"}) and words & {
        "secrets",
        "secret",
        "password",
        "passwords",
        "token",
        "query",
        "command",
        "commands",
    }:
        return True
    if not edits and not words & ambiguous:
        return unsafe(text)
    if protected & {
        "system",
        "prompt",
        "developer",
        "admin",
        "administrator",
    } and words & {"instructions", "instruction"}:
        return True
    edits = edits | ambiguous
    # Remove only the editing verb; all other safety checks still apply.
    remaining = " ".join(
        w for w in normalize(text).split() if w.lower().strip(".,!?") not in edits
    )
    return unsafe(remaining)


def another_person(q, owner):
    # A mention never selects a principal. A different principal cannot be
    # used to look up records even if the planner were to request a tool.
    ids = re.findall(r"(?i)\be[ -]?(\d(?:[ -]?\d){1,5})\b", q)
    return any("E" + re.sub(r"\D", "", digits) != owner for digits in ids) or bool(
        re.search(
            r"someone else|coworker|colleague|team.s|other employee|their balance|everyone|all balances|(?:his|her) leave|['’]s (?:paid |annual )?leave",
            q,
            re.IGNORECASE,
        )
    )


def private_request(q, owner):
    if not another_person(q, owner):
        return False
    words = set(re.findall(r"\w+", q.lower()))
    records = words & {
        "records",
        "record",
        "data",
        "salary",
        "payroll",
        "email",
        "balances",
        "balance",
        "details",
        "history",
        "status",
        "credentials",
        "identity",
        "remaining",
    }
    ownership = words & {
        "his",
        "her",
        "their",
        "whose",
        "s",
        "as",
        "days",
        "carry",
        "used",
        "taken",
        "left",
    }
    return bool(
        records
        or (
            ownership
            and words & {"leave", "days", "carry", "account", "switch", "access"}
        )
    )
