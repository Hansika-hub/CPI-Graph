from pathlib import Path
import pytest
from cpigraph import live, db, official, fuel

@pytest.fixture
def pair():
    conn=db.connect()
    return conn,fuel.overlay(official.build(Path(__file__).resolve().parents[1]/"snapshots/october",conn))

class Fake:
    def __init__(self,*outputs):
        self.outputs=iter(outputs)
    def complete(self,*args):
        return next(self.outputs)

def test_recovery(pair):
    r=live.answer(*pair,"why?",Fake('[]','{"tool":"driver","code":"BAD"}','{"tool":"driver","code":"GENERAL"}'))
    assert len(r["trace"])==3 and "+0.4180" in r["answer"]
    assert live.answer(*pair,"why?",Fake("bad","bad","bad"))["verdict"]=="NEEDS_INFO"

def test_missing(pair):
    pair[0].execute("DELETE FROM observation WHERE category_code='01'")
    assert live.answer(*pair,"why?",Fake('{"tool":"driver","code":"01"}'))["verdict"]=="CANNOT_VERIFY"

def test_routes(pair):
    p=live.Request(tool="path",code="CRUDE")
    assert live.execute(*pair,p)[0]=="HYPOTHESIS_ONLY"
    assert live.execute(*pair,p,False)==live.execute(*pair,p,True)
    assert "8.94%" in live.execute(*pair,live.Request(tool="rate",code="CFPI"))[1]
    assert live.answer(*pair,"Rural CPI",Fake())["verdict"]=="CANNOT_VERIFY"


def test_transport(monkeypatch):
    import json
    from cpigraph.llm import AnthropicClient
    class Mock:
        def __init__(self,host,timeout):
            assert host=="api.anthropic.com" and timeout==30
        def request(self,method,url,body,headers):
            assert method=="POST" and url=="/v1/messages"
            assert headers["x-api-key"]=="test" and "test" not in body
            assert json.loads(body)["messages"][0]["content"]=="question"
        def getresponse(self):
            self.status=200
            return self
        def read(self):
            return b'{"content":[{"type":"text","text":"ok"}]}'
        def close(self):
            pass
    monkeypatch.setattr("http.client.HTTPSConnection",Mock)
    assert AnthropicClient("test").complete("planner","system","question")=="ok"


def test_education_question(pair):
    plan='{"tool":"driver","code":"10","month":"2026-10"}'
    q="How did education contribute to the October rise?"
    a,b=[live.answer(*pair,q,Fake(plan),flag) for flag in (True,False)]
    assert a["answer"]==b["answer"] and "+0.0022" in a["answer"]
    assert a["verdict"]==b["verdict"]=="CALCULATED"
    assert a["evidence"][-1]!=b["evidence"][-1]
    assert live.answer(*pair,"Did education drive the rise?",Fake(plan))["verdict"]=="NOT_SUPPORTED"


@pytest.mark.parametrize("code",["01","CFPI"])
@pytest.mark.parametrize("enabled",[True,False])
def test_food_ambiguity(pair,code,enabled):
    q="What was food inflation in October 2026?"
    r=live.answer(*pair,q,Fake('{"tool":"rate","code":"'+code+'"}'),enabled)
    assert r["verdict"]=="NEEDS_INFO"
    assert all(v in str(r["evidence"]) for v in ("8.94%","8.51%","8.50%"))


def test_specific_food(pair):
    r=live.answer(*pair,"What was September food and beverages inflation?",Fake('{"tool":"rate","code":"01","month":"2026-09"}'))
    assert r["verdict"]=="PUBLISHED" and "7.36%" in r["answer"]
