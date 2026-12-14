"""Replay stored answers. Missing planner calls are reported separately."""
import json
from cpigraph.evaluation.history_benchmark import ROOT,CASES,execute,score,save
from cpigraph.evaluation import holdout


def replay_set(folder,cases,grader):
    rows=[]
    for i,case in enumerate(cases,1):
        class Frozen:
            def generate(self,*args):
                return json.loads((folder/f"{i:02}-plan.json").read_text())["response"]
        responses={"raw":json.loads(json.loads((folder/f"{i:02}-raw.json").read_text())["response"])}
        for arm in ("tools","graph"):
            try:
                responses[arm]=execute(case,Frozen(),arm=="graph")
            except FileNotFoundError:
                responses[arm]=None
        for arm,answer in responses.items():
            result=grader(case,answer) if answer is not None else {"correct":None}
            rows.append(dict(question=case[0],mode=arm,**result))
    return {arm:dict(correct=sum(r["correct"] is True for r in rows if r["mode"]==arm),
                     available=sum(r["correct"] is not None for r in rows if r["mode"]==arm),
                     total=len(cases)) for arm in responses}


if __name__=="__main__":
    results=dict(method="Historical provider responses rescored on current tools and coverage. Missing responses excluded.",
        development=replay_set(ROOT/"reports/history_benchmark/4503d12456505234",CASES,score),
        holdout_v1_replay=replay_set(ROOT/"reports/holdout_v1/c3ff42372e3a8011",holdout.CASES,holdout.grade))
    save(ROOT/"reports/current-replay.json",results)
    print(json.dumps(results,indent=2))