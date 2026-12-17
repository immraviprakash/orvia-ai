"""Build employee-facing ticket fields exclusively from typed observations."""

from privacy import clean

SYMPTOMS = {
    "disconnected": "There is a connection problem.",
    "intermittent": "The service works intermittently.",
    "access denied": "Access was denied.",
    "locked out": "The employee is locked out of their account.",
    "damaged": "The employee reports damage to the device.",
    "missing authenticator": "The employee no longer has access to their authenticator.",
    "installation blocked": "The installation was blocked.",
    "slow": "The service is responding slowly.",
    "unavailable": "The service is unavailable.",
}
STEPS = {
    "connection": "Checked the internet connection",
    "profile": "Reconnected with the company VPN profile",
    "network": "Tried another trusted network",
    "mfa": "Tried multi-factor authentication",
    "portal": "Used the employee portal",
    "restart": "Restarted the device",
    "it": "Contacted IT",
    "power": "Powered down the device",
}
EFFECT = {
    "work blocked": "The employee reports work blocked by this issue.",
    "meeting affected": "The issue is affecting a meeting.",
    "deadline affected": "The issue affects a deadline.",
    "intermittent disruption": "Work is being interrupted.",
}
RESULTS = {
    "failed": "The issue persists.",
    "no change": "There was no improvement.",
    "resolved": "The employee reports that the issue is resolved.",
    "other network works": "The connection works on a different network.",
    "others connected": "Other users can connect.",
}


def preview(subject, category, incident):
    fields = []

    def add(label, value):
        if value:
            fields.append({"label": label, "value": clean(value)})

    add("Subject", subject)
    add("Department", category)
    if incident:
        issue = SYMPTOMS.get(incident.symptom, "")
        if incident.environment:
            issue += " Reported environment — " + incident.environment + "."
        if incident.others_connected:
            issue += " " + RESULTS["others connected"]
        add("Issue", issue.strip())
        checks = []
        for step in incident.attempts:
            if step in STEPS:
                outcome = incident.results.get(step)
                detail = STEPS[step]
                if outcome in ("failed", "no change"):
                    detail += " without improvement"
                checks.append(detail + ".")
        if incident.outcome not in ("others connected", "") and not (
            incident.outcome in ("failed", "no change")
            and incident.outcome in incident.results.values()
        ):
            checks.append(RESULTS[incident.outcome])
        add("Troubleshooting" if incident.attempts else "Outcome", " ".join(checks))
        add("Business impact", EFFECT.get(incident.impact))
        if incident.urgent:
            add("Priority", "Reported as urgent")
    summary = " ".join(f"{field['label']} — {field['value']}" for field in fields)
    return fields, summary
