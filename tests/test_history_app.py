from pathlib import Path
import json
import pytest


def test_history_explorer():
    app=pytest.importorskip("streamlit.testing.v1")
    ui=app.AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/cpigraph/ui/history_app.py'),default_timeout=45).run()
    assert not ui.exception
    ui.selectbox[0].set_value('01.1.1.1.1.01')
    next(s for s in ui.selectbox if s.label=="Wholesale measure").set_value('1204010001')
    ui.run()
    assert not ui.exception
    assert any('Rice' in s.value and 'GENERAL' in s.value for s in ui.markdown)
    assert any('Crude Petroleum' in s.value for s in ui.subheader)


def test_release_reconciliation_in_dashboard():
    app = pytest.importorskip("streamlit.testing.v1")
    ui = app.AppTest.from_file(str(Path(__file__).resolve().parents[1] / "src/cpigraph/ui/history_app.py"), default_timeout=45).run()
    next(control for control in ui.selectbox if control.label == "Reference month").set_value("2026-09")
    next(control for control in ui.selectbox if control.label == "Source audit release").set_value("2026-09-release.pdf")
    next(control for control in ui.text_input if control.label == "Food measure question").set_value(
        "Final CFPI inflation in September 2026"
    )
    next(control for control in ui.button if control.label == "Answer food question").click().run()
    assert not ui.exception
    assert any("20 matched · 17 need review" in line.value for line in ui.caption)
    assert any("7.74% published YoY (final)" in line.value for line in ui.markdown)
    assert any("provisional" in list(frame.value["Vintage"]) and "final" in list(frame.value["Vintage"])
               for frame in ui.dataframe if "Vintage" in frame.value)


def test_oil_evidence_search_and_hypothesis_review(monkeypatch):
    from cpigraph.economic_evidence import RBI_PASSAGE
    from cpigraph.gemini import GeminiClient

    app = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setenv("GEMINI_API_KEY", "demo-fixture")

    def draft(self, system, user, schema):
        assert json.loads(user)["passage"] == RBI_PASSAGE
        return json.dumps({"edges": [{
            "source_concept": "Global crude oil prices",
            "target_concept": "Domestic petrol and diesel pump prices",
            "source_id": "wpi:1204010001",
            "target_id": "",
            "quote": RBI_PASSAGE,
            "qualification": "Pass-through has not always been uniform.",
        }]})

    monkeypatch.setattr(GeminiClient, "generate", draft)
    ui = app.AppTest.from_file(str(Path(__file__).resolve().parents[1] / "src/cpigraph/ui/history_app.py"), default_timeout=45).run()
    next(button for button in ui.button if button.label == "Find evidence").click().run()
    assert not ui.exception
    assert next(widget for widget in ui.selectbox if widget.label == "Matched passage").value == "rbi-oil-pass-through"
    next(button for button in ui.button if button.label == "Draft hypotheses").click().run()
    next(widget for widget in ui.selectbox if widget.label == "Source mapping review").set_value("proxy")
    next(widget for widget in ui.selectbox if widget.label == "Mechanism review").set_value("accepted as hypothesis").run()
    assert not ui.exception
    assert any("Association requires" in caption.value for caption in ui.caption)
    assert any("Target series · Unmapped" in caption.value for caption in ui.caption)
