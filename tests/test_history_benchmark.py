import json
import pytest
from cpigraph.evaluation.history_benchmark import CASES,FIELDS,RAW,run,score
from cpigraph.gemini import GeminiError

def test_replay(tmp_path):
    calls=[]
    class Replay:
        def generate(self,system,q,schema):
            calls.append(q)
            case=next(c for c in CASES if c[0]==q)
            if schema==RAW:
                return json.dumps(dict.fromkeys(RAW["required"],"")|{"verdict":"abstain"})
            if len(calls)==2:
                raise GeminiError("quota")
            return json.dumps(dict(zip(FIELDS,case[1:5])))
    with pytest.raises(GeminiError):
        list(run(Replay(),15,tmp_path))
    rows=list(run(Replay(),15,tmp_path))[-1]
    assert len(calls)==31
    assert [r["question"] for r in rows if r["mode"]=="graph" and not r["correct"]]==[]
    assert sum(r["correct"] for r in rows if r["mode"]=="tools")==15
    assert list(run(Replay(),15,tmp_path))[-1]==rows and len(calls)==31

def test_negative_controls():
    assert score(CASES[8],dict(verdict="causal"))["unsupported_causal"]
    assert not score(CASES[0],dict(verdict="calculated",value="73.50",end="2018-01"))["correct"]
    assert not score(CASES[-1],dict(verdict="abstain",value="10"))["correct"]

def test_alias_boundaries():
    out=dict(operation="percentage change",code="1204010001",start="2024-01",end="2025-01",value="3.08",verdict="calculated")
    assert score(CASES[5],out)["correct"]
    for bad in (dict(start="2025-01"),dict(operation="absolute change"),dict(end="2025-02")):
        assert not score(CASES[5],out|bad)["correct"]

def test_single_date_and_explicit_hierarchy():
    from cpigraph.history_qa import ask
    class Plan:
        def generate(self,*args):
            return json.dumps(plan)
    plan=dict(operation="index",code="GENERAL",start="2019-01",end="2019-01")
    assert ask("Headline CPI index in January 2019?",Plan())[3]["start"]==""
    plan["start"]="2018-01"
    with pytest.raises(ValueError):
        ask("Headline CPI index in January 2019?",Plan())
    plan=dict(operation="clarify",code="01.1.1.1.1.01",start="",end="2026-03")
    with pytest.raises(ValueError):
        ask("Show the rice index in March 2026 and list its parent chain",Plan())
    for q in ("Rice index and hierarchy?", "Show the rice index in May 2026 and list its parent chain",
              "Show the rice PDS index in March 2026 and list its parent chain"):
        with pytest.raises(ValueError):
            ask(q,Plan())
