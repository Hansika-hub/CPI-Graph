import json
import pytest
from cpigraph.agent import Investigator, verify_text
from cpigraph.graph import CausalEdge, add_causal_edge, add_external_node, build_structural
from cpigraph.llm import OfflineLLM
from conftest import G


class Scripted(OfflineLLM):
    """Offline model whose writer returns canned outputs first, to inject failures."""
    def __init__(self, writer_outputs=(), planner_outputs=()):
        self.w, self.p = list(writer_outputs), list(planner_outputs)

    def complete(self, role, system, user):
        q = self.p if role == "planner" else self.w
        return q.pop(0) if q else super().complete(role, system, user)


def agent(conn, llm=None):
    return Investigator(conn, build_structural(conn, *G), llm or OfflineLLM(), *G)


Q = "Did food drive the rise in headline inflation from September to October 2026?"


def test_end_to_end_supported(conn):
    r = agent(conn).run(Q)
    assert r.verdict == "SUPPORTED" and not r.used_fallback
    assert any(s.stage == "check" and s.ok for s in r.trace)
    assert "provisional" in r.answer


def test_writer_is_never_invoked(conn):
    client=Scripted(writer_outputs=["invented prose"])
    r=agent(conn,client).run(Q)
    assert client.w==["invented prose"] and "invented" not in r.answer


def test_verification_withholds_invalid_rendering(conn, monkeypatch):
    monkeypatch.setattr("cpigraph.agent.render_template", lambda facts: "SUPPORTED: oil drove inflation by 999 pp.")
    result = agent(conn).run(Q)
    assert result.verdict == "CANNOT_VERIFY" and result.facts is None
    assert "999" not in result.answer
    assert any(step.stage == "check" and not step.ok for step in result.trace)


def test_guardrail_negation_sign_and_causality():
    facts={"verdict":"SUPPORTED","allowed_numbers":["0.50"]}
    for text in ("not supported", "SUPPORTED -0.50 pp", "SUPPORTED −0.50 pp",
                 "SUPPORTED: oil pushed inflation", "SUPPORTED: oil drove inflation",
                 "SUPPORTED: oil triggered inflation", "SUPPORTED: oil was the cause"):
        assert verify_text(text,facts)
    assert verify_text("another answer",{"verdict":"NOT_SUPPORTED"})
    assert not verify_text("SUPPORTED: +0.50 pp",facts)

def test_invalid_plan_json_is_retried_then_asks(conn):
    r = agent(conn, Scripted(planner_outputs=["not json"] * 3)).run(Q)
    assert r.verdict == "NEEDS_INFO" and sum(1 for s in r.trace if s.stage == "recover") == 3


def test_missing_data_cannot_verify(conn):
    conn.execute("DELETE FROM observation WHERE category_code='FOOD' AND ref_month='2025-10'")
    r = agent(conn).run(Q)
    assert r.verdict == "CANNOT_VERIFY" and "missing" in r.answer


def test_rate_check_shows_both_measures(conn):
    r = agent(conn).run("Was official food inflation 13.73% in October 2026?")
    assert "does not match" in r.answer and "matches the claim" in r.answer


def test_causal_question_is_hedged_and_never_asserts_cause(conn):
    gr = build_structural(conn, *G)
    add_external_node(gr, "CRUDE", "Crude oil (TOY)", "synthetic")
    add_causal_edge(gr, CausalEdge(source="CRUDE", target="FUEL", sign="+", lag_months=1, grade="C", evidence="hypothesis"))
    r = Investigator(conn, gr, OfflineLLM(), *G).run("Did crude oil cause the rise in October 2026?")
    assert r.verdict == "HYPOTHESIS_ONLY" and "cannot prove" in r.answer
    assert verify_text("Crude caused the rise.", r.facts)  # causal wording would be flagged


def test_causal_without_path_cannot_assess(conn):
    r = agent(conn).run("Did crude oil cause the rise in October 2026?")
    assert r.verdict == "CANNOT_ASSESS"
