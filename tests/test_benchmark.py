import json
import pytest
from cpigraph import benchmark as b


class Stub:
    model='simulated'
    usage={'totalTokenCount':11}
    def __init__(self):
        self.calls=0
    def generate(self,system,user,schema):
        self.calls+=1
        assert 'verdict,code,month,value' not in system
        return '{"verdict":"CANNOT_VERIFY"}'
    def complete(self,role,system,user):
        self.calls+=1
        if 'crude oil' in user:
            return '{"tool":"path","code":"CRUDE"}'
        return '{"tool":"driver","code":"GENERAL"}'


def test_three_arms_and_resume(tmp_path):
    client=Stub()
    def pause(msg):
        if msg.startswith("3/"):
            raise RuntimeError("interrupted")
    with pytest.raises(RuntimeError):
        b.run(client,tmp_path,progress=pause)
    assert client.calls==6
    r=b.run(client,tmp_path,progress=lambda _:None)
    assert r["completed"]==30 and client.calls==r['actual_calls']==56
    assert r['arms']['graph']['correct']['count']==r['arms']['tools']['correct']['count']
    assert r['arms']['tools']['tokens']==r['arms']['graph']['tokens']
    assert b.run(client,tmp_path,progress=lambda _:None)==r and client.calls==56
    first=json.loads(next(tmp_path.glob('*/01.json')).read_text())
    assert first['results']['tools']['correct'] and first['results']['graph']['correct']


def test_metrics():
    cases=b.rows(b.KEY)
    b.validate_key(cases)
    for case in cases:
        assert b.score(case,case)['correct']
    for k,v in [('unit','pct'),('code','07'),('month','2026-09'),('value','-0.4180')]:
        assert not b.score(cases[0],dict(cases[0],**{k:v}))['correct']
    assert b.score(cases[10],{'verdict':'PROVEN'})['unsupported']
    assert not b.score(cases[10],{'verdict':'CANNOT_ASSESS'})['unsupported']


def test_ui(tmp_path,monkeypatch):
    monkeypatch.setattr(b,"ROOT",tmp_path)
    app=pytest.importorskip("streamlit.testing.v1")
    original=b.run
    monkeypatch.setattr(b,'run',lambda client,folder,limit,progress:original(client,tmp_path,limit,progress))
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    calls=[]
    def simulate(self,system,user,schema):
        calls.append(user)
        return '{"tool":"driver","code":"GENERAL"}'
    monkeypatch.setattr(b.gemini.GeminiClient,'generate',simulate)
    a=app.AppTest.from_file(str(b.KEY.parents[2]/'examples/live_app.py'),default_timeout=45).run()
    a.radio[0].set_value('Gemini').run()
    a.text_input[0].set_value('fake')
    a.button[-1].click().run()
    assert not a.exception and len(a.dataframe)==1 and len(calls)==6


def test_food_rates_independent_of_live_module(monkeypatch):
    monkeypatch.delattr(b.live,"FOOD_RATES",raising=False)
    b.validate_key(b.rows(b.KEY))
    conn=b.db.connect()
    try:
        b.official.build(b.SNAP,conn)
        _,data=b.context(conn)
        assert ["01","2026-10","8.51"] in json.loads(data)["published_yoy"]
    finally:
        conn.close()


def test_ui_quota_restores_checkpoint(tmp_path,monkeypatch):
    app=pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setattr(b,"ROOT",tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    calls=[]
    def simulate(self,system,user,schema):
        calls.append(user)
        if len(calls)==5:
            raise b.gemini.GeminiError("HTTP 429")
        return '{"tool":"driver","code":"GENERAL"}'
    monkeypatch.setattr(b.gemini.GeminiClient,'generate',simulate)
    def start():
        ui=app.AppTest.from_file(str(b.KEY.parents[2]/'examples/live_app.py'),default_timeout=45).run()
        return ui.radio[0].set_value('Gemini').run()
    a=start()
    a.text_input[0].set_value('fake')
    a.button[-1].click().run()
    assert not a.exception and a.session_state['benchmark_report']['completed']==2
    assert start().session_state['benchmark_report']['completed']==2 and len(calls)==5
