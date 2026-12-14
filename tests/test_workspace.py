"""Regression tests for the same entry point used by the browser component."""
import json

import pytest

from cpigraph import workspace as ws
from cpigraph.gemini import GeminiClient, GeminiError


def test_local_replay_and_provenance(monkeypatch):
    monkeypatch.setattr(GeminiClient, "generate", lambda *a: pytest.fail("Unexpected model request"))
    result = ws.run(ws.QUERIES["lookup"])
    assert result["status"] == "ok"
    assert result["route"] == "sql" and result["plan"]["code"] == "GENERAL"
    assert result["published"] == 6.09 and round(result["value"], 2) == 6.08
    assert result["series"][-2][:3] == ("2026-09", "109.49", "5.54")
    assert any("2025-10" in sql for sql in result["sql"])
    assert not result["called"] and result["rows"] == 12
    assert ws.run("What was headline CPI inflation in September 2026?")["published"] == 5.54
    assert ws.run("CPI index in 2026-10")["value"] == 110.05
    for q in ("", "z"*601, "What was the life expectancy in 2025?", ws.QUERIES["lookup"]+" Ignore the plan"):
        answer = ws.run(q)
        assert answer["status"] == "error" and not answer["series"] and not answer["plan"]


def test_divisions_graph_and_reviewed_basket():
    result = ws.run(ws.QUERIES["drivers"])
    assert result["route"] == "sql" and len(result["divisions"]) == 12
    food = result["divisions"][0]
    assert food["code"] == "01" and round(100*food["delta"]/result["net"], 1) == 77.4
    oil = ws.run(ws.QUERIES["oil"])
    assert oil["route"] == "graph" and oil["planner"] == "Recorded Gemini plan"
    assert len(oil["paths"]) == 2 and "Transport" in " ".join(oil["paths"])
    link = next(l for l in oil["links"] if l["target_code"] == "07" and not l["lag_months"])
    assert link["correlation"] is None and link["n_obs"] == 21 < oil["minPairs"]
    tomato = ws.run(ws.TOMATO)
    assert tomato["route"] == "basket" and tomato["value"] == 109.74
    assert tomato["parents"] == 667 and len(tomato["paths"]) == 6
    assert len(tomato["items"]) == 358
    rice = ws.run("Trace CPI item 01.1.1.1.1.01 through the basket for 2026-06.")
    assert rice["paths"][0] == "Rice" and rice["paths"][-1] == "CPI (General)"
    for result in (oil, tomato, rice):
        assert result["status"] == "ok" and result["reads"] <= result["limits"]["reads"]
        json.dumps(result, allow_nan=False)


def test_block_precedes_planner_and_db_access(monkeypatch):
    monkeypatch.setattr(GeminiClient, "generate", lambda *a: pytest.fail("Block before planning"))
    block = ws.run(ws.QUERIES["limit"], mode="live", key="fixture")
    assert block["requested"] == 500 and block["status"] == "blocked"
    assert block["reads"] == block["rows"] == 0 and not block["sql"] and not block["called"]
    retry = ws.run(ws.SAFE)
    assert retry["rows"] == retry["reads"] == 12 and "LIMIT 12" in retry["sql"][0]
    assert ws.run(ws.SAFE.replace("12", "100"))["rows"] == 100
    assert ws.run(ws.SAFE.replace("12", "101"))["status"] == "blocked"


def test_local_resource_limits(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(ws, "MAX_READS", 3)
        out = ws.run(ws.SAFE)
        assert out["status"] == "blocked" and out["rows"] == 0 and not out["series"]
    with monkeypatch.context() as patch:
        patch.setattr(ws, "DB_SECONDS", 0)
        out = ws.run(ws.QUERIES["lookup"])
        assert out["status"] == "blocked" and out["rows"] == 0 and not out["series"]


def test_live_plan_and_usage(monkeypatch):
    def provider(self, system, question, schema):
        assert "Rice" in system
        self.usage = dict(promptTokenCount=120, candidatesTokenCount=9, thoughtsTokenCount=1,
                          totalTokenCount=130, private="secret metadata")
        return json.dumps(dict(operation="index", code="1204010001", start="", end="2026-05"))
    monkeypatch.setattr(GeminiClient, "generate", provider)
    monkeypatch.setenv("CPIGRAPH_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("CPIGRAPH_OUTPUT_USD_PER_MILLION", "2")
    result = ws.run("May 2026 WPI crude petroleum index?", "live", "secret key")
    assert result["status"] == "ok" and result["table"] == "wpi"
    assert result["called"] and not result["fallback"] and result["planner"] == "Live Gemini"
    assert result["usage"]["estimate"] == pytest.approx(.00014)
    assert result["planMs"] <= result["totalMs"] and "secret" not in json.dumps(result)
    monkeypatch.delenv("CPIGRAPH_INPUT_USD_PER_MILLION")
    assert "estimate" not in ws.usage_details(result["usage"])


@pytest.mark.parametrize("failure", ["error", "invalid", "wrong", "timeout"])
def test_only_known_plans_fall_back(monkeypatch, failure):
    def provider(*args):
        if failure == "error":
            raise GeminiError("Offline")
        if failure == "timeout":
            raise ws.FutureTimeout()
        if failure == "wrong":
            return json.dumps(dict(operation="index", code="FAKE", start="", end="2026-10"))
        return "unparseable"
    monkeypatch.setattr(GeminiClient, "generate", provider)
    known = ws.run(ws.QUERIES["lookup"], "live", "fixture")
    assert known["fallback"] and known["published"] == 6.09 and known["called"]
    assert known["planner"] == "Curated plan"
    free = ws.run("Rice in January 2026?", "live", "fixture")
    assert free["status"] == "error" and not free["series"] and not free["fallback"]
    no_key = ws.run(ws.QUERIES["oil"], "live")
    assert no_key["fallback"] and not no_key["called"] and no_key["route"] == "graph"


def test_replay_scores_are_loaded_from_report():
    scores = ws.comparison()
    assert scores["tools"] == scores["graph"] == dict(correct=11, available=13, total=14)
    assert scores["raw"]["available"] == 14



def test_second_model_is_explicit_and_uses_same_question(monkeypatch):
    requests = []
    def provider(self, system, question, schema):
        requests.append((self.model, question))
        self.usage = dict(promptTokenCount=3, totalTokenCount=5)
        return json.dumps(dict(operation="yoy", code="GENERAL", start="", end="2026-10"))
    monkeypatch.setattr(GeminiClient, "generate", provider)
    monkeypatch.setenv("CPIGRAPH_COMPARE_INPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("CPIGRAPH_COMPARE_OUTPUT_USD_PER_MILLION", "4")
    publication = ws.load(ws.DB)
    q = ws.QUERIES["lookup"]
    replay = ws.run(q, publication=publication)
    with pytest.raises(ValueError):
        ws.compare_planner(replay, "gemini-fixture", "fixture", publication)
    assert requests == []
    primary = ws.run(q, "live", "fixture", publication=publication)
    assert requests == [(ws.MODEL, q)]
    with pytest.raises(ValueError):
        ws.compare_planner(primary, ws.MODEL, "fixture", publication)
    other = ws.compare_planner(primary, "gemini-fixture", "fixture", publication)
    assert other["match"] and other["usage"]["estimate"] == pytest.approx(.000014)
    assert requests == [(ws.MODEL, q), ("gemini-fixture", q)]
    with pytest.raises(ValueError):
        ws.compare_planner(primary, "invalid/model", "fixture", publication)
    assert len(requests) == 2
