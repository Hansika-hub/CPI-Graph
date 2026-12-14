"""Model router. Each role maps to a model, or to no model at all (plain code)."""
from __future__ import annotations

import json
import os
import re
from typing import Protocol

# role -> model. Roles not listed here never call a model. Override with env vars.
ROLE_MODELS = {
    "planner": os.getenv("CPIGRAPH_PLANNER_MODEL", "claude-haiku-4-5"),
    "writer": os.getenv("CPIGRAPH_WRITER_MODEL", "claude-haiku-4-5"),
}


class LLMClient(Protocol):
    def complete(self, role: str, system: str, user: str) -> str: ...


class AnthropicClient:
    """Direct Messages API client. No SDK or implicit network retries."""
    def __init__(self, api_key: str | None = None):
        self._key = api_key or os.getenv("ANTHROPIC_API_KEY") or os.environ["LLM_API_KEY"]

    def complete(self, role: str, system: str, user: str) -> str:
        from http.client import HTTPSConnection
        conn = HTTPSConnection("api.anthropic.com", timeout=30)
        body = json.dumps(dict(model=ROLE_MODELS[role], max_tokens=600, system=system,
                               messages=[dict(role="user",content=user)]))
        try:
            conn.request("POST","/v1/messages",body,{"x-api-key":self._key,
                "anthropic-version":"2023-06-01","content-type":"application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Anthropic HTTP {response.status}")
            blocks = json.loads(response.read())["content"]
            return "".join(b["text"] for b in blocks if b["type"]=="text")
        finally:
            conn.close()


MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], 1)}


class OfflineLLM:
    """Deterministic stand-in so the loop runs and tests without a key. Not a real model."""

    def complete(self, role: str, system: str, user: str) -> str:
        if role == "planner":
            return json.dumps(self._plan(user))
        facts, _ = json.JSONDecoder().raw_decode(user)  # ignore any appended feedback
        return self._write(facts)

    def _plan(self, q: str) -> dict:
        t = q.lower()
        year = re.search(r"\b(20\d{2})\b", t)
        found = sorted({MONTHS[m] for m in MONTHS if m in t})
        mm = lambda n: f"{year.group(1)}-{n:02d}" if year else None
        term = next((w for w in ("food", "fuel", "crude oil", "crude") if w in t), None)
        pct = re.search(r"(\d+(?:\.\d+)?)\s*%", t)
        if any(w in t for w in ("cause", "because", "due to")):
            return {"intent": "causal", "term": term, "to_month": mm(found[-1]) if found else None}
        if pct and found:
            return {"intent": "rate_check", "term": term, "month": mm(found[-1]), "claimed_pct": pct.group(1)}
        if len(found) >= 2 and term:
            return {"intent": "driver_claim", "term": term, "from_month": mm(found[0]), "to_month": mm(found[-1])}
        return {"intent": "unknown"}

    def _write(self, facts: dict) -> str:
        return render_template(facts)


def render_template(f: dict) -> str:
    """Deterministic fallback wording; also what the offline writer returns."""
    n = f["numbers"]
    prov = " The latest month is provisional and may be revised." if f.get("provisional") else ""
    if f["intent"] == "driver_claim":
        return (f"{f['verdict']}: headline inflation changed by {n['headline_change_pp']} pp and {f['label']} "
                f"contributed {n['category_change_pp']} pp of that change ({f['reason']}).{prov}")
    if f["intent"] == "rate_check":
        parts = [f"{c['label']} was {c['yoy']}%" + (" (matches the claim)" if c["matches"] else " (does not match the claim)")
                 for c in f["candidates"]]
        return "Measured against the data: " + "; ".join(parts) + "." + prov
    if f["intent"] == "causal":
        return (f"{f['verdict']}: {f['reason']} The graph can show a path, but CPI data alone cannot prove causation.")
    return f["reason"]
