from pathlib import Path
from cpigraph.evalset import run_eval
from cpigraph.llm import OfflineLLM
from conftest import FIX, G

CASES = Path(__file__).resolve().parents[1] / "data" / "eval" / "claims.jsonl"


def test_with_graph_passes_offline_set():
    r = run_eval(CASES, FIX, G, OfflineLLM(), use_graph=True)["summary"]
    assert r["verdict_accuracy"] == 1.0 and r["measure_accuracy"] == 1.0
    assert r["ungrounded_answers"] == 0 and r["refusal_accuracy"] == 1.0


def test_relational_baseline_has_identical_evidence():
    w = run_eval(CASES, FIX, G, OfflineLLM(), use_graph=True)["summary"]
    n = run_eval(CASES, FIX, G, OfflineLLM(), use_graph=False)["summary"]
    assert n["verdict_accuracy"] == w["verdict_accuracy"]
    assert n["by_tag"]["causal"] == w["by_tag"]["causal"]
