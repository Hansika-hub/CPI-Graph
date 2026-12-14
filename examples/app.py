"""Streamlit demo: ask a CPI question, see the verified answer, the evidence and the agent's checks."""
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from cpigraph import db
from cpigraph.agent import Investigator
from cpigraph.engine import reconcile_all
from cpigraph.graph import build_structural
from cpigraph.importer import import_dir
from cpigraph.llm import OfflineLLM
from cpigraph.viz import evidence_rows, waterfall_data

ROOT = Path(__file__).resolve().parents[1]
st.set_page_config(page_title="CPI claim checker", layout="wide")
st.title("CPI claim checker")

with st.sidebar:
    st.header("Data")
    data_dir = st.text_input("Data folder", str(ROOT / "data" / "fixtures"))
    geo = st.text_input("Geography", "Toyland")
    sector = st.text_input("Sector", "Combined")
    base = st.number_input("Base year", value=2024, step=1)
    live = st.checkbox("Use live model (needs LLM_API_KEY)")
    st.header("Failure demo")
    drop = st.checkbox("Remove one observation")
    drop_code = st.text_input("Category code", "FOOD")
    drop_month = st.text_input("Month (YYYY-MM)", "2025-10")

conn = db.connect()
try:
    import_dir(conn, data_dir)
except Exception as e:  # bad folder or invalid import: show it, do not crash
    st.error(f"Import failed: {e}")
    st.stop()
if drop:
    conn.execute("DELETE FROM observation WHERE category_code=? AND ref_month=?", (drop_code, drop_month))
    st.warning(f"Test copy: removed {drop_code} at {drop_month}")
g = (geo, sector, int(base))

q = st.text_input("Question", "Did food drive the rise in headline inflation from September to October 2026?")
if st.button("Check claim") and q.strip():
    try:
        llm = OfflineLLM()
        if live:
            from cpigraph.llm import AnthropicClient
            llm = AnthropicClient()
        res = Investigator(conn, build_structural(conn, *g), llm, *g).run(q)
    except Exception as e:
        st.error(f"Could not run: {e}")
        st.stop()
    box = {"SUPPORTED": st.success, "PARTLY": st.warning, "NOT_SUPPORTED": st.error}.get(res.verdict, st.info)
    box(f"**{res.verdict or 'RESULT'}**  \n{res.answer}")
    if res.used_fallback:
        st.caption("The model's wording failed verification, so a fixed template was used.")
    f = res.facts or {}
    if f.get("intent") == "driver_claim":
        try:
            wf = waterfall_data(conn, *g, f["from_month"], f["to_month"])
            names = [f["from_month"] + " headline YoY"] + [s[1] for s in wf["steps"]] + ["residual", f["to_month"] + " headline YoY"]
            fig = go.Figure(go.Waterfall(
                x=names, measure=["absolute"] + ["relative"] * (len(wf["steps"]) + 1) + ["total"],
                y=[float(wf["start"])] + [float(s[2]) for s in wf["steps"]] + [float(wf["residual"]), float(wf["end"])],
                text=[f"{float(v):.2f}" for v in [wf["start"], *[s[2] for s in wf["steps"]], wf["residual"], wf["end"]]]))
            fig.update_layout(title="Change in headline inflation (percentage points) by division", showlegend=False)
            st.plotly_chart(fig, use_container_width=True)
            if wf["provisional"]:
                st.caption("Includes provisional data; the latest month may be revised.")
            st.subheader("Evidence behind each bar")
            st.dataframe(evidence_rows(conn, *g, f["from_month"], f["to_month"]), use_container_width=True)
        except Exception as e:
            st.info(f"No breakdown shown: {e}")
    with st.expander("Agent trace: plan, act, check, recover", expanded=True):
        for s in res.trace:
            st.write(f"**{s.stage}** {'✅' if s.ok else '⚠️'} {s.detail}")

with st.expander("Reconciliation: headline rebuilt from weights, every month"):
    st.dataframe([{k: str(v) for k, v in r.items()} for r in reconcile_all(conn, *g)], use_container_width=True)
with st.expander("Knowledge graph edges"):
    G = build_structural(conn, *g)
    st.dataframe([{"from": u, "to": v, "family": d["family"], "grade": d["grade"], "weight": str(d.get("weight") or "")}
                  for u, v, d in G.edges(data=True)], use_container_width=True)
