import csv
import json
from decimal import Decimal as D
from cpigraph.evaluation import holdout as h
from cpigraph.evaluation.history_benchmark import CASES as dev, ROOT, RAW
from cpigraph.pipeline.build_history import cpi,wpi

def test_reference_sources():
    old={c[0].casefold() for c in dev}
    with (ROOT/"data/eval/october.csv").open() as f:
        old.update(r["question"].casefold() for r in csv.DictReader(f))
    questions={c[0].casefold() for c in h.CASES}
    assert len(questions)==14 and not questions & old
    nodes,obs,files=cpi()
    wholesale=wpi(files)
    with (ROOT/"snapshots/october/weights.csv").open() as f:
        weights={r["category_code"]:D(r["weight"]) for r in csv.DictReader(f)}
    for _,op,k,m,start,target in h.CASES[:8]:
        def value(month):
            return D(wholesale[k][2][month] if k in wholesale else obs[k,month][0])
        actual=value(m)
        if op!="index":
            base=start or ("2025-12" if op=="mom" else str(int(m[:4])-1)+m[4:])
            delta=actual-value(base)
            actual=(weights[k]*delta/D(obs["GENERAL",base][0]) if op=="contribution"
                    else 100*delta/value(base))
        assert actual.quantize(D(".0001" if op=="contribution" else ".01"))==D(str(target))
    for code,(codes,names) in h.CHAINS.items():
        for k,name in zip(codes,names,strict=True):
            assert code==k and nodes[k][1]==name
            code=nodes[k][2]
        assert code is None
    assert (h.O,"2024-11") not in obs and h.P not in weights

def test_holdout_scoring():
    case=h.CASES[6]
    codes,names=h.CHAINS[h.P]
    answer=dict(operation="index",code=h.P,end="2025-11",start="",verdict="calculated",value="84.37")
    for path in (names,">".join(codes)):
        assert h.grade(case,answer|dict(path=path))["correct"]
    assert not h.grade(case,answer|dict(path=names[:-1]))["correct"]

def test_holdout_cache(tmp_path):
    calls=[]
    class Fake:
        def generate(self,prompt,question,schema):
            calls.append(question)
            if schema==RAW:
                assert all(code in prompt for code in (h.P,h.O,h.T))
                return json.dumps(dict.fromkeys(RAW["required"],"")|dict(verdict="abstain"))
            return json.dumps(dict(operation="outside",code="",start="",end=""))
    list(h.evaluate(Fake(),1,tmp_path))
    rows=list(h.evaluate(Fake(),14,tmp_path))[-1]
    assert len(rows)==42 and len(calls)==28
    assert not any(r["correct"] for r in rows[:30])
