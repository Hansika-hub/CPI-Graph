"""Investigator agent: plan -> act -> check -> recover, with a code Verifier."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ValidationError, field_validator

from . import db
from .claims import MONTH, DriverClaimArgs, check_driver_claim, compare_published_rate, resolve_measure
from .graph import trace, relational_trace
from .llm import LLMClient, render_template

MAX_RETRIES = 2
CAUSAL_WORDS = re.compile(r"\b(cause[ds]?|causing|drove|pushed|triggered|because of|due to|led to|resulted in|driven by)\b", re.I)
NUM = re.compile(r"[+−-]?\d+(?:\.\d+)?")
DATES = re.compile(r"\b\d{4}-\d{2}\b|\b(?:19|20)\d{2}\b")

PLANNER_SYSTEM = ("Convert the user's question about CPI into JSON with keys: intent (driver_claim | rate_check | "
                  "causal | unknown), term, from_month, to_month, month (YYYY-MM), claimed_pct. Output JSON only.")
WRITER_SYSTEM = ("Write 2-3 plain sentences from the JSON facts. Copy every number exactly as given, add no other "
                 "numbers, and never use causal language (caused, because of, due to).")


class Plan(BaseModel):
    intent: Literal["driver_claim", "rate_check", "causal", "unknown"]
    term: str | None = None
    from_month: str | None = None
    to_month: str | None = None
    month: str | None = None
    claimed_pct: Decimal | None = None

    @field_validator("from_month", "to_month", "month")
    @classmethod
    def _m(cls, v):
        if v is not None and not MONTH.match(v):
            raise ValueError("month must be YYYY-MM")
        return v


@dataclass
class Step:
    stage: str   # plan | act | check | recover | answer
    ok: bool
    detail: str


@dataclass
class AgentResult:
    answer: str
    verdict: str
    facts: dict | None
    trace: list[Step] = field(default_factory=list)
    used_fallback: bool = False


def q2(x: Decimal) -> str:
    return str(x.quantize(Decimal("0.01")))


def verify_text(text: str, facts: dict) -> list[str]:
    """Every number must come from the facts; no causal language. Returns problems (empty = pass)."""
    allowed = {Decimal(s) for s in facts.get("allowed_numbers", [])}
    problems = [f"number {n} is not in the facts" for n in NUM.findall(DATES.sub("", text))
                if Decimal(n.replace("−", "-")) not in allowed]
    if CAUSAL_WORDS.search(text):
        problems.append("causal language is not allowed; use 'associated with' or 'hypothesis'")
    verdict = facts.get("verdict")
    if verdict:
        labels = re.findall(r"\b(?:not[ _-]+supported|supported|partly|cannot[ _-]+verify|needs[ _-]+info|hypothesis[ _-]+only|association|cannot[ _-]+assess)\b", text, re.I)
        normalized = [re.sub(r"[ -]+", "_", label.upper()) for label in labels]
        if normalized != [verdict] or not re.match(r"^\s*" + re.escape(verdict) + r"\b", text, re.I):
            problems.append(f"Expected a single explicit {verdict} verdict at the start")
    return problems


class Investigator:
    def __init__(self, conn, graph, llm: LLMClient, geography: str, sector: str, base_year: int, use_graph: bool = True):
        self.conn, self.G, self.llm, self.use_graph = conn, graph, llm, use_graph
        self.g = (geography, sector, base_year)

    # ---- plan (LLM, validated, retried) ----
    def _plan(self, question: str, trace_: list[Step]) -> Plan | None:
        feedback = ""
        for attempt in range(MAX_RETRIES + 1):
            raw = self.llm.complete("planner", PLANNER_SYSTEM, question + feedback)
            try:
                plan = Plan(**json.loads(raw))
                trace_.append(Step("plan", True, plan.model_dump_json(exclude_none=True)))
                return plan
            except (ValueError, ValidationError) as e:
                trace_.append(Step("recover", False, f"plan rejected: {str(e)[:120]}"))
                feedback = f"\n\nYour last output was invalid ({str(e)[:120]}). Return valid JSON only."
        return None

    # ---- act (code only) ----
    def _act(self, plan: Plan, trace_: list[Step]) -> dict:
        if plan.intent == "driver_claim":
            if not (plan.term and plan.from_month and plan.to_month):
                return {"intent": "unknown", "verdict": "NEEDS_INFO", "reason": "Which measure and which two months?", "numbers": {}}
            cands = resolve_measure(self.conn, plan.term)
            divs = [c for c in cands if c["kind"] == "division"]
            if len(divs) != 1:
                return {"intent": "unknown", "verdict": "NEEDS_INFO", "numbers": {},
                        "reason": f"I could not map '{plan.term}' to exactly one CPI division."}
            code = divs[0]["category_code"]
            r = check_driver_claim(self.conn, DriverClaimArgs(geography=self.g[0], sector=self.g[1], base_year=self.g[2],
                                                              category_code=code, from_month=plan.from_month, to_month=plan.to_month))
            trace_.append(Step("act", r.verdict != "CANNOT_VERIFY", f"driver_claim {code}: {r.verdict}"))
            if r.verdict == "CANNOT_VERIFY":
                return {"intent": "unknown", "verdict": "CANNOT_VERIFY", "reason": f"I cannot verify this: {r.reason}.", "numbers": {}}
            nums = {"headline_change_pp": q2(r.headline_change_pp), "category_change_pp": q2(r.category_change_pp)}
            return {"intent": "driver_claim", "verdict": r.verdict, "reason": r.reason, "label": divs[0]["name"], "category_code": code, "from_month": plan.from_month, "to_month": plan.to_month,
                    "numbers": nums, "provisional": r.provisional, "allowed_numbers": list(nums.values())}
        if plan.intent == "rate_check":
            if not (plan.term and plan.month and plan.claimed_pct is not None):
                return {"intent": "unknown", "verdict": "NEEDS_INFO", "reason": "Which measure, month and rate?", "numbers": {}}
            cands = [c for c in compare_published_rate(self.conn, *self.g, plan.term, plan.month, plan.claimed_pct) if c["yoy"] is not None]
            trace_.append(Step("act", bool(cands), f"rate_check candidates: {[c['category_code'] for c in cands]}"))
            if not cands:
                return {"intent": "unknown", "verdict": "CANNOT_VERIFY", "reason": "No matching series with data.", "numbers": {}}
            rows = [{"label": c["name"], "category_code": c["category_code"], "yoy": q2(c["yoy"]), "matches": c["matches"]} for c in cands]
            return {"intent": "rate_check", "verdict": "", "candidates": rows, "numbers": {},
                    "provisional": any(c.get("provisional") for c in cands),
                    "allowed_numbers": [r["yoy"] for r in rows] + [q2(plan.claimed_pct)]}
        if plan.intent == "causal":
            node = next((n for n, d in self.G.nodes(data=True)
                         if plan.term and (plan.term.lower() == n.lower() or plan.term.lower() in d.get("name", "").lower())), None)
            alias = {"fuel": "WPI_FUEL", "wpi fuel and power": "WPI_FUEL",
                     "crude oil": "CRUDE", "crude petroleum": "CRUDE"}.get((plan.term or "").lower())
            if alias in self.G:
                node = alias
            head = db.headline_code(self.conn)
            traverse = trace if self.use_graph else relational_trace
            paths = [p for p in traverse(self.G, node, head) if p["has_causal"]] if node else []
            trace_.append(Step("act", bool(paths), f"causal trace {node} -> {head}: {len(paths)} path(s)"))
            if not paths:
                return {"intent": "causal", "verdict": "CANNOT_ASSESS", "numbers": {},
                        "reason": "The graph has no evidence path for this."}
            g = paths[0]["weakest_grade"]
            return {"intent": "causal", "paths": paths, "verdict": "HYPOTHESIS_ONLY" if g == "C" else "ASSOCIATION", "numbers": {},
                    "reason": f"Evidence grade {g}. The path does not establish a causal effect."}
        return {"intent": "unknown", "verdict": "NEEDS_INFO", "numbers": {},
                "reason": "I can check driver claims, stated rates, or whether a path exists; which do you want?"}

    # ---- check + recover ----
    def _write(self, facts: dict, trace_: list[Step]) -> tuple[str, bool]:
        if facts["intent"] == "unknown":
            return facts["reason"], False
        text = render_template(facts)
        problems = verify_text(text, facts)
        trace_.append(Step("check", not problems, "; ".join(problems) or "Checked numbers, verdict and causal wording"))
        if not problems:
            return text, False
        trace_.append(Step("recover", True, "Withheld the answer after verification failed"))
        return "I could not verify the rendered answer against the available evidence.", True

    def run(self, question: str) -> AgentResult:
        tr: list[Step] = []
        plan = self._plan(question, tr)
        if plan is None:
            return AgentResult("I could not understand the question well enough to check it. Could you rephrase?",
                               "NEEDS_INFO", None, tr)
        facts = self._act(plan, tr)
        text, fb = self._write(facts, tr)
        if fb:
            return AgentResult(text, "CANNOT_VERIFY", None, tr, True)
        return AgentResult(text, facts.get("verdict", ""), facts, tr, fb)
