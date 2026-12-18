"""Thread-local memory. Retain references, never reuse a past answer as evidence."""

import time
from typing import Literal

from pydantic import BaseModel, Field

from semantics import Observation


class Incident(BaseModel):
    service: str
    symptom: str = ""
    environment: str = ""
    attempts: list[str] = Field(default_factory=list)
    outcome: str = ""
    impact: str = ""
    escalation: str = ""
    urgent: bool = False
    others_connected: bool = False
    results: dict[str, str] = Field(default_factory=dict)

    def update_from(self, event: Observation):
        data = self.model_copy(deep=True)
        if "attempts" in event.remove:
            data.results.clear()
        if "outcome" in event.remove:
            data.results.clear()
        if "urgency" in event.remove:
            data.urgent = False
        if event.urgent_quote:
            data.urgent = True
        for key in set(event.remove) - {"urgency"}:
            setattr(data, key, [] if key == "attempts" else "")
        for k in ("symptom", "environment", "outcome", "impact"):
            if getattr(event, k):
                setattr(data, k, getattr(event, k))
        if event.outcome == "others connected":
            data.others_connected = True
        if "outcome" in event.remove:
            data.others_connected = False
        attempts = [
            "network" if x == "alternate_network" else x for x in event.attempts
        ]
        if attempts and not event.outcome:
            data.outcome = ""
        if event.outcome and event.outcome != "others connected":
            for step in attempts or data.attempts[-1:]:
                data.results[step] = event.outcome
        data.attempts = list(dict.fromkeys([*data.attempts, *attempts]))
        return data


class Saved(BaseModel):
    # Server-only record of the evidence used, never copied out as a prompt history.
    facts: dict[str, str]
    sources: list[dict]
    links: dict[str, list[str]] = Field(default_factory=dict)
    chart: dict | None = None
    comparison: dict | None = None
    calculation: dict | None = None
    saved_at: float = Field(default_factory=time.monotonic)
    topic: str
    required: list[str] = Field(default_factory=list)


class Slot(BaseModel):
    field: Literal["requested_days", "option", "ticket_number"] = "requested_days"
    kind: Literal["integer", "choice"] = "integer"
    unit: Literal["working_days", "choice", "reference"] = "working_days"
    choices: tuple[str, ...] = ()
    operation: Literal["set", "add", "subtract"] = "set"
    proposed_days: int | None = Field(default=None, ge=1, le=366)
    cancel_ticket: bool = False
    expires: float = Field(default_factory=lambda: time.monotonic() + 300)


class Scenario(BaseModel):
    requested_days: int = Field(ge=1, le=366)
    previous_days: int | None = None
    original_days: int | None = None


class Turn(BaseModel):
    intent: str
    requested: int | None
    policies: list[str]
    answer_type: str
    goals: list[str] = Field(default_factory=list)
    covered: list[str] = Field(default_factory=list)


class Memory(BaseModel):
    topic: str = ""
    last_answer: Saved | None = None
    incident: Incident | None = None
    completed: list[str] = Field(default_factory=list)
    alternatives: list[int] = Field(default_factory=list)
    ticket_reference: int | None = None
    ticket_status: str = ""
    projected_focus: bool = False
    intent: str = ""
    pending_input: Slot | None = None
    scenario: Scenario | None = None
    year_end: bool = False
    recent: list[Turn] = Field(default_factory=list, max_length=4)
    last_verified: dict[str, int] = Field(default_factory=dict)
    updated: float = Field(default_factory=time.monotonic)

    def active(self):
        if time.monotonic() - self.updated > 1800:
            return Memory()
        if self.pending_input and self.pending_input.expires <= time.monotonic():
            return self.model_copy(update={"pending_input": None})
        return self

    def for_planner(self):
        # Do not forward raw questions, employee records, credentials or ticket content.
        return self.model_dump(
            exclude={
                "updated": True,
                "last_verified": True,
                "last_answer": True,
                "ticket_reference": True,
                "pending_input": {"expires"},
            }
        )

    def advance(self, out):
        route = out["route"]
        if route in ("blocked", "denied", "invalid", "record_missing") or (
            out.get("plan") and out["plan"].limit == "provider"
        ):
            return self
        p = out.get("plan")
        state = self.model_copy(deep=True)
        if out.get("ticket_state"):
            state.ticket_status = out["ticket_state"]
            state.ticket_reference = out["reference"]
        if route == "action":
            if out.get("completed"):
                state.completed = (state.completed + [out["completed"]])[-6:]
                state.intent = "status" if out.get("ticket_state") else "ticket"
                state.topic = "support"
                state.updated = time.monotonic()
                state.pending_input = None
                state.recent = (
                    state.recent
                    + [
                        Turn(
                            intent=state.intent,
                            requested=None,
                            policies=[],
                            answer_type=out["completed"],
                        )
                    ]
                )[-4:]
                if state.incident and (
                    out["completed"] in ("created", "discarded")
                    and state.incident.escalation == "preview"
                    or out["completed"] == "cancelled"
                    and state.incident.escalation == "created"
                ):
                    state.incident.escalation = out["completed"]
            state.last_answer = None
            return state
        if not p:
            return state
        if p.reset:
            state.scenario = None
            state.alternatives = []
            state.year_end = False
            state.last_answer = None
        if out.get("incident"):
            state.incident = out["incident"]
        if route in ("hello", "thanks", "ack", "intro"):
            return state
        if route == "closing":
            return state
        state.updated = time.monotonic()
        state.pending_input = None
        state.intent = route
        if p.limit == "access":
            state.topic = "support"
        if route == "quantity":
            state.pending_input = Slot(
                operation=p.operation if p.operation in ("add", "subtract") else "set"
            )
        if route in ("which", "holidays") or p.clarify:
            options = {
                "which": ("balance", "carry"),
                "holidays": ("balance", "public"),
            }.get(route, ("scenario", "approval"))
            state.pending_input = Slot(
                field="option",
                kind="choice",
                unit="choice",
                choices=options,
                proposed_days=p.quantity if p.clarify else None,
            )
        if route == "status" and not p.ticket_number and p.operation != "draft_status":
            state.pending_input = Slot(
                field="ticket_number",
                unit="reference",
                cancel_ticket=p.operation == "cancel_ticket",
            )
        if route in (
            "reset",
            "compare",
            "usage",
            "verify",
            "annual",
            "scenario",
            "minimum",
            "reserve",
            "options",
            "combined",
            "carry",
            "quantity",
            "payment",
            "unpaid",
            "approval",
            "public",
            "balance",
            "year",
            "holidays",
        ):
            state.topic = "annual"
            if route == "balance" and p.reset:
                state.scenario = None
                state.year_end = False
            state.year_end = state.year_end or "carry" in p.evidence
            if route in ("balance", "reset", "combined", "verify", "usage"):
                state.projected_focus = False
            if route == "scenario" and p.quantity and not p.clarify:
                state.projected_focus = True
            if (
                p.quantity
                and route == "scenario"
                and not p.clarify
                and p.operation != "inspect"
            ) and (not state.scenario or state.scenario.requested_days != p.quantity):
                state.scenario = Scenario(
                    requested_days=p.quantity,
                    original_days=(
                        state.scenario.original_days or state.scenario.requested_days
                    )
                    if state.scenario
                    else p.quantity,
                    previous_days=state.scenario.requested_days
                    if state.scenario
                    else None,
                )
            if out.get("balance"):
                b = out["balance"]
                state.last_verified = {
                    "year": b["year"],
                    "remaining": b["granted"] - b["taken"],
                }
        elif route not in ("which", "clarify", "present"):
            state.topic = route
        if route == "ticket" and state.incident and p.category == "IT":
            state.incident.escalation = "preview"
        if route == "compare" and p.alternatives:
            state.alternatives = p.alternatives
        elif route == "scenario" and p.operation != "inspect" and p.quantity:
            state.alternatives = []
        if route not in ("present", "which", "clarify"):
            state.last_answer = out.get("packet")
        if route in (
            "scenario",
            "compare",
            "minimum",
            "reserve",
            "balance",
            "verify",
            "usage",
            "ticket",
        ):
            state.completed = (state.completed + [route])[-6:]
        state.recent = (
            state.recent
            + [
                Turn(
                    intent=route,
                    requested=p.quantity,
                    policies=[
                        x["id"]
                        for x in out["result"]["sources"]
                        if x["id"] != "balance"
                    ],
                    answer_type=p.style,
                    goals=p.request.goals if p.request else [],
                    covered=out.get("coverage", [])[:10],
                )
            ]
        )[-4:]
        return state
