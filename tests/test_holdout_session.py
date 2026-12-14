"""Simulate an older benchmark module left in Streamlit's process."""
from pathlib import Path
import pytest

def test_cached_context(monkeypatch,tmp_path):
    app=pytest.importorskip("streamlit.testing.v1")
    from cpigraph.evaluation import history_benchmark as bench
    from cpigraph.evaluation import holdout
    from cpigraph.gemini import GeminiClient
    import json
    monkeypatch.setenv("GEMINI_API_KEY","dummy")
    def old_context():
        return ""
    monkeypatch.setattr(bench,"context",old_context)
    monkeypatch.setattr(holdout,"context",old_context)
    ui=app.AppTest.from_file(str(Path(__file__).resolve().parents[1]/"src/cpigraph/ui/history_app.py"),default_timeout=120).run()
    assert not ui.exception and holdout.context is bench.context
    real=holdout.evaluate
    monkeypatch.setattr(holdout,"evaluate",lambda client,limit:real(client,limit,tmp_path))
    calls=[]
    def fake(self,system,question,schema):
        calls.append(question)
        return json.dumps(dict.fromkeys(schema["required"],"")|dict(operation="outside",verdict="abstain"))
    monkeypatch.setattr(GeminiClient,"generate",fake)
    next(b for b in ui.button if b.label=="Run or resume held-out evaluation").click().run()
    assert not ui.exception and len(calls)==2
    assert list(tmp_path.glob("*/01-scores.json"))
