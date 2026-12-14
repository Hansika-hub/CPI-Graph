"""Interactive Streamlit demo for the ontology proposal builder."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "data" / "fixtures" / "ontology" / "blind.sqlite"
sys.path.insert(0, str(ROOT / "src"))

st.set_page_config(page_title="Ontology builder · CPI", layout="wide")
st.title("Ontology proposal builder")
st.caption("Generate a versioned structural graph from a SQLite snapshot, inspect its evidence, and review uncertain links.")

with st.sidebar:
    st.header("Input")
    source_mode = st.radio("Snapshot", ["Bundled CPI blind snapshot", "Upload SQLite snapshot"])
    upload = st.file_uploader("SQLite database", type=["sqlite", "db"]) if source_mode.startswith("Upload") else None
    version = st.text_input("Dataset version", value="cpi-2026-10")
    use_gemini = st.checkbox("Use Gemini to resolve ambiguous joins")
    semantic_labels = st.checkbox("Draft table descriptions with Gemini")
    api_key = st.text_input("Gemini API key", type="password", value=os.getenv("GEMINI_API_KEY", ""))
    run = st.button("Build proposal", type="primary", disabled=source_mode.startswith("Upload") and upload is None)

st.markdown(
    "The builder reads the snapshot in read only mode. Code hierarchy and join evidence are computed "
    "from the data. Gemini can rank ambiguous join candidates or draft table labels. Those outputs remain proposals."
)

if run:
    if not version.strip():
        st.error("Enter a dataset version.")
        st.stop()
    if (use_gemini or semantic_labels) and not api_key.strip():
        st.error("Add a Gemini API key to enable Gemini options.")
        st.stop()

    if upload is None:
        database = SAMPLE
        temporary = None
    else:
        temporary = tempfile.TemporaryDirectory(prefix="cpigraph-ontology-")
        database = Path(temporary.name) / Path(upload.name).name
        database.write_bytes(upload.getvalue())

    try:
        model = None
        if use_gemini or semantic_labels:
            os.environ["GEMINI_API_KEY"] = api_key.strip()
            from cpigraph.gemini import GeminiClient
            model = GeminiClient()
        from cpigraph.ontology import build
        result = build(
            database,
            version,
            model=model,
            resolve_ambiguity=use_gemini,
            semantic_labels=semantic_labels,
        )
        st.session_state["ontology_result"] = result
        st.session_state["ontology_filename"] = database.name
    except Exception as error:
        st.error(f"Ontology build failed: {type(error).__name__}: {error}")
    finally:
        if temporary is not None:
            temporary.cleanup()

result = st.session_state.get("ontology_result")
if result:
    st.divider()
    st.subheader(f"Proposal · {result['provenance']['dataset_version']}")
    st.caption(f"Input snapshot: {st.session_state.get('ontology_filename', result['provenance']['database'])} · Model: {result.get('model') or 'deterministic rules only'}")

    joins = pd.DataFrame(result["join_candidates"])
    hierarchies = result["hierarchies"]
    edges = result["graph"]["edges"]
    a, b, c, d = st.columns(4)
    a.metric("Tables", sum(node.get("kind") == "table" for node in result["graph"]["nodes"]))
    a.metric("Join candidates", len(joins))
    b.metric("Accepted structural joins", int((joins["decision"] == "accepted").sum()) if not joins.empty else 0)
    b.metric("Pending or unresolved", int(joins["decision"].isin(["abstained", "not_evaluated"]).sum()) if not joins.empty else 0)
    c.metric("Hierarchy proposals", sum(len(item["edges"]) for item in hierarchies))
    d.metric("Graph edges", len(edges))

    tab_joins, tab_hierarchy, tab_entities, tab_graph, tab_export = st.tabs(
        ["Join review", "Classification hierarchy", "Entity descriptions", "Graph", "Export"]
    )
    with tab_joins:
        st.write("An accepted join passed structural screening. It remains marked for certification.")
        if joins.empty:
            st.info("No join candidates were found.")
        else:
            st.dataframe(joins, hide_index=True, width="stretch")
    with tab_hierarchy:
        for hierarchy in hierarchies:
            st.markdown(f"**{hierarchy['table']} · {hierarchy['status']} · root: {hierarchy['root'] or 'unresolved'}**")
            st.caption(
                f"Code column {hierarchy['code_column']} · level column {hierarchy['level_column']} · "
                f"{len(hierarchy['edges'])} proposed edges · unparented: {len(hierarchy['unparented_codes'])}"
            )
            st.dataframe(pd.DataFrame(hierarchy["edges"]), hide_index=True, width="stretch")
        if not hierarchies:
            st.info("No table with code and level columns was detected. Specify hierarchy columns in the CLI for this dataset.")
    with tab_entities:
        ontology = result["semantic_ontology"]
        st.caption(f"Draft status: {ontology['status']}")
        if ontology["proposals"]:
            st.dataframe(pd.DataFrame(ontology["proposals"]), hide_index=True, width="stretch")
        else:
            st.info("Semantic labels were not requested, or no descriptions were returned.")
        if ontology.get("rejected_tables"):
            st.warning("Rejected or duplicated table labels: " + ", ".join(ontology["rejected_tables"]))
        if ontology.get("omitted_tables"):
            st.caption("Tables without a drafted label: " + ", ".join(ontology["omitted_tables"]))
    with tab_graph:
        node_names = {tuple(node["id"]): node.get("name", str(node["id"])) for node in result["graph"]["nodes"]}
        lines = ["digraph ontology {"]
        for edge in edges:
            source, target = tuple(edge["source"]), tuple(edge["target"])
            relation = edge.get("rel", "")
            safe_source = json.dumps(node_names.get(source, str(source)))
            safe_target = json.dumps(node_names.get(target, str(target)))
            safe_relation = json.dumps(relation)
            lines.append(f"  {safe_source} -> {safe_target} [label={safe_relation}];")
        lines.append("}")
        st.graphviz_chart("\n".join(lines), use_container_width=True)
        st.caption("Graph edges are structural proposals. Causal relationships are not inferred by this builder.")
    with tab_export:
        payload = json.dumps(result, indent=2, ensure_ascii=False)
        st.download_button("Download proposal JSON", payload, "ontology-proposal.json", "application/json")
        st.code(payload[:12000] + ("\n… truncated in preview" if len(payload) > 12000 else ""), language="json")
