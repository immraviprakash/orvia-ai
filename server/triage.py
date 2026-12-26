"""Check whether the reported symptom supports a service-specific guide."""

import re
from functools import lru_cache

import numpy as np

from context import Incident
from planning import Plan
from search import encode

# Competing descriptions separate a device mention from a physical fault.
# These vectors route or abstain only. Answers still need catalog evidence.
DESCRIPTIONS = {
    "damage": "Physical damage to a broken laptop, cracked screen or damaged hardware requiring replacement",
    "access": "Access to internal company apps or intranet fails even when public websites work on the internet",
    "vpn": "Company VPN network connection problems, disconnects, tunnel failure or error 809",
    "account": "Forgotten password, locked out of account or lost authenticator during sign-in",
    "unspecified": "A laptop or device has an unspecified problem or isn't working correctly",
}


def vectors(texts):
    rows = np.asarray(encode(texts))
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)


@lru_cache(maxsize=1)
def concepts():
    return vectors(list(DESCRIPTIONS.values()))


def triage(q, plan, memory, incident):
    text = q.casefold().replace("’", "'")
    request = plan.request
    # A failed login alone doesn't establish a forgotten password. Similarly
    # the damage policy doesn't describe connectivity or performance issues.
    scores = dict(zip(DESCRIPTIONS, concepts() @ vectors([text])[0], strict=True))
    winner = max(scores, key=scores.get)
    prior = memory.incident
    if plan.primary != "device" and "device" in plan.evidence:
        plan = plan.model_copy(
            update={
                "evidence": [key for key in plan.evidence if key != "device"],
                "secondary": [key for key in plan.secondary if key != "device"],
            }
        )
    vpn = bool(re.search(r"\b(vpn|809|virtual private network)\b", text))
    access = winner == "access" and scores[winner] >= 0.4
    if plan.primary == "device":
        denied = re.search(
            r"\b(?:no|not|never|\w+n't)\b[^.,;!?]{0,35}\b(?:broke\w*|damag\w*|crack\w*|physical\w*)",
            text,
        )
        if (
            winner == "damage"
            and scores[winner] >= 0.5
            and not denied
            and (not request or request.incident.symptom in ("", "damaged"))
        ):
            return plan, incident
        if winner == "account" and scores[winner] >= 0.5 and "account" in plan.evidence:
            return Plan(
                primary="account", evidence=["account"], operations=["retrieve"]
            ), None
        if not access and not vpn and scores["account"] < 0.5:
            return Plan(primary="clarify", limit="device"), None
    if (
        access
        and not vpn
        and not (prior and prior.service == "vpn" and memory.topic == "vpn")
    ):
        # No guide covers selective app access until the failing layer is known.
        event = Incident(service="support")
        if request:
            event = event.update_from(request.incident)
        return Plan(primary="clarify", limit="access"), event
    if plan.primary == "device" or (plan.limit == "issue" and vpn):
        if not vpn:
            return Plan(primary="clarify", limit="access"), None
        plan = Plan(
            primary="vpn", request=request, evidence=["vpn"], operations=["retrieve"]
        )
        if request:
            incident = Incident(service="vpn").update_from(request.incident)
    if plan.primary == "vpn":
        current = (
            incident
            if incident and incident.service == "vpn"
            else Incident(service="vpn")
        )
        if prior and prior.service == "support" and memory.topic == "support":
            current = current.model_copy(
                update={
                    "attempts": list(dict.fromkeys(prior.attempts + current.attempts))
                }
            )
        if not request:
            if prior and prior.service == "vpn" and memory.topic == "vpn":
                current = prior
            # Only past actions qualify. Never take a suggested or negated
            # troubleshooting step as an observation.
            done = list(current.attempts)
            for clause in re.split(r"[.,;!?]|\bbut\b", text):
                if re.search(r"\b(?:not|never|\w+n't)\b", clause):
                    continue
                if re.search(r"\brestarted\b", clause):
                    done.append("restart")
                if re.search(r"\breconnected\b", clause):
                    done.append("profile")
                if re.search(
                    r"\b(?:checked|verified|tested)\b.*\b(?:internet|connection|connectivity)\b",
                    clause,
                ):
                    done.append("connection")
                if re.search(
                    r"\b(?:tried|switched)\b.*\b(?:another|different)\b.*\bnetwork\b",
                    clause,
                ):
                    done.append("network")
            current = current.model_copy(update={"attempts": list(dict.fromkeys(done))})
        return plan, current
    return plan, incident
