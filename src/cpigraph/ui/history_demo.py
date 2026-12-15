"""One workspace for guided scenarios and custom questions."""
from pathlib import Path
from hashlib import sha256
import json

import streamlit as st

from cpigraph.workspace import SCENARIOS, SAFE, TOMATO, compare_planner, comparison, run

HERE = Path(__file__).parent

def _submitted():
    submission = st.session_state["execution_workspace"].submit
    if isinstance(submission, dict):
        st.session_state["workspace_request"] = submission


@st.fragment
def render(key, publication, checks, second_model):
    # Streamlit retains a result across review-tool reruns. Recompute offline on
    # publication changes without sending a second request to the model.
    digest = sha256(json.dumps(publication, sort_keys=True).encode()).hexdigest()
    request = st.session_state.pop("workspace_request", None)
    state = st.session_state.get("workspace_response")
    if request and request.get("compare"):
        if (state and state["publication"] == digest and state["id"] == request.get("primary")
                and state["result"].get("called") and key and second_model):
            state["alternative"] = compare_planner(state["result"], second_model, key, publication)
            state["id"] = str(request.get("id"))[:64]
        request = None
    if request or not state or state["publication"] != digest:
        if not request:
            request = {"question": SCENARIOS[0][2], "mode": "replay", "id": "initial"}
        result = run(request.get("question"), request.get("mode"), key, publication=publication)
        state = dict(result=result, publication=digest, id=str(request.get("id"))[:64])
        st.session_state["workspace_response"] = state
    # Each Streamlit runtime needs its own component registration.
    workspace = st.components.v2.component(
        "cpigraph_workspace",
        html='<div id="workspace"></div>',
        css=(HERE / "workspace.css").read_text(encoding="utf-8"),
        js=(HERE / "workspace.js").read_text(encoding="utf-8"),
    )
    workspace(
        data=dict(**state, configured=bool(key), secondModel=second_model, scenarios=SCENARIOS, safe=SAFE, tomato=TOMATO,
                  checks=checks, scores=comparison()),
        key="execution_workspace", on_submit_change=_submitted,
    )
