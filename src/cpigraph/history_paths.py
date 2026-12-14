"""Descriptive checks on proposed oil transmission routes, truncated by month."""
import json
from pathlib import Path
import sqlite3

import networkx as nx
from pypdf.errors import PdfReadError
from cpigraph.fuel import diagnostic, retail_fuel_evidence
from cpigraph.graph import MIN_N_FOR_B
from cpigraph.economic_evidence import draft_hypotheses, find_economic_passages, oil_hypotheses, review_hypothesis
from cpigraph.gemini import GeminiClient, GeminiError

OIL, FUEL = "1204010001", "1200000000"
LINKS = [(OIL,FUEL), (FUEL,"04"), (FUEL,"07")]
CPI_RELEASE = Path(__file__).resolve().parents[2] / "data" / "real" / "october-release.pdf"

def trace(con, end, *, graph_access=True, publication=None):
    published = publication or {}
    parents = published.get("hierarchy", {}).get("parents")
    relationships = published.get("economic")
    if relationships is None:
        relationships = [{"endpoints": edge} for edge in LINKS]
    by_edge = {tuple(record["endpoints"]): record for record in relationships}
    by_edge.update((tuple(record["endpoints"]), record) for key, record in published.items()
                   if key.startswith("economic:"))
    weights = {}
    names = {OIL: "Crude petroleum", FUEL: "WPI Fuel & Power", "GENERAL": "Headline CPI"}
    tables = {}
    for code, name, parent, weight in con.execute("SELECT code,name,parent,weight_pct FROM category"):
        names.setdefault(code, name)
        tables[code] = "cpi"
        if (parents.get(code) if parents is not None else parent) == "GENERAL" and weight:
            weights[code] = weight
    for code, name in con.execute("SELECT DISTINCT code,name FROM wpi"):
        names.setdefault(code, name)
        tables[code] = "wpi"

    terminal = {b for _, b in by_edge} & weights.keys()
    edges = [*by_edge, *((code, "GENERAL") for code in sorted(terminal))]
    if graph_access:
        graph = nx.DiGraph(edges)
        routes = list(nx.all_simple_paths(graph, OIL, "GENERAL")) if OIL in graph and "GENERAL" in graph else []
    else:
        placeholders = ",".join("(?,?)" for _ in edges)
        sql = f"""WITH RECURSIVE edge(a,b) AS (VALUES {placeholders}),
            path(code,chain) AS (SELECT ?,? UNION ALL SELECT b,chain||'>'||b
            FROM path JOIN edge ON a=code WHERE instr('>'||chain||'>','>'||b||'>')=0)
            SELECT chain FROM path WHERE code='GENERAL'"""
        routes = [chain.split(">") for chain, in con.execute(sql, [v for edge in edges for v in edge]+[OIL,OIL])]

    if not routes:
        raise ValueError("No published crude oil route reaches a weighted CPI division.")
    paths = [" → ".join(names[code] for code in route) + f" · division weight {weights[route[-2]]}%"
             for route in routes]
    traversed = {edge for route in routes for edge in zip(route[:-2], route[1:-1])}
    series = {}
    for code in {code for edge in traversed for code in edge}:
        table = tables[code]
        series[code] = dict(con.execute(
            f"SELECT month,idx FROM {table} WHERE code=? AND month<=? ORDER BY month", (code, end)))
        if code in {OIL, FUEL, "04", "07"} and end not in series[code]:
            raise ValueError("Both routes require a CPI and WPI observation for the requested cutoff.")
    rows = []
    from cpigraph.fuel import association_grade
    for (a, b), record in by_edge.items():
        if (a, b) not in traversed:
            continue
        for lag in range(4):
            check = diagnostic(series[a], series[b], lag, comparisons=max(24, 4 * len(traversed)))
            status = ("Too few pairs" if check["n_obs"] < MIN_N_FOR_B else
                      "No variation" if check["correlation"] is None else "Exploratory only")
            row = dict(grade=association_grade(check), link=names[a]+" → "+names[b],
                       source_code=a, target_code=b, status=status, **check)
            if "document" in record:
                row["source"] = record["document"]["source"]
                row["locator"] = record["document"]["locator"]
            rows.append(row)
    return paths, rows


def path_verdict(rows):
    primary = [r for r in rows if r["lag_months"] == 0]
    if not primary:
        return "HYPOTHESIS_ONLY"
    if "source_code" not in primary[0]:
        grades = [r["grade"] for r in primary]
        return "ASSOCIATION" if grades[0] == "B" and "B" in grades[1:] else "HYPOTHESIS_ONLY"
    grades = {(r["source_code"], r["target_code"]): r["grade"] for r in primary}
    return ("ASSOCIATION" if grades.get((OIL, FUEL)) == "B"
            and any(grades.get((FUEL, code)) == "B" for code in ("04", "07"))
            else "HYPOTHESIS_ONLY")


def transport_findings(rows):
    """Describe the two observed links along the transport route at the selected cutoff."""
    findings = []
    for row in rows:
        if row["lag_months"] or row["target_code"] not in (FUEL, "07"):
            continue
        count = row["n_obs"]
        if count < MIN_N_FOR_B:
            detail = f"{count} paired monthly changes; {MIN_N_FOR_B} are required to report a correlation."
        elif row["correlation"] is None:
            detail = "The paired changes have insufficient variation to calculate a correlation."
        else:
            detail = f"Same-month correlation r = {row['correlation']:.3f} across {count} paired monthly changes."
        findings.append(f"{row['link']}: {detail}")
    return findings


def render_hypothesis_drafts(st, con, cutoff, gemini_key, database=None):
    from cpigraph.history_publication import publish, snapshot_digest

    with st.expander("Draft economic hypotheses from a source"):
        mode = st.radio("Evidence source", ["Search approved excerpts", "Paste a passage"], horizontal=True)
        if mode == "Search approved excerpts":
            st.caption("Searches the saved RBI excerpt and passages extracted from the archived October MoSPI CPI release.")
            with st.form("economic_evidence_search_form"):
                topic = st.text_input("Topic", "crude oil petrol diesel", max_chars=250)
                searched = st.form_submit_button("Find evidence")
            if searched:
                st.session_state.pop("economic_drafts", None)
                st.session_state.pop("economic_evidence_search", None)
                st.session_state.pop("economic_evidence_selection", None)
                try:
                    matches = find_economic_passages(topic, CPI_RELEASE)
                except (OSError, PdfReadError):
                    st.error("The archived CPI release could not be read. You can still paste a cited passage.")
                else:
                    st.session_state["economic_evidence_search"] = (topic, matches)
            search = st.session_state.get("economic_evidence_search")
            if search is None:
                return
            searched_topic, matches = search
            if not matches:
                st.info("No matching passage in the approved collection. Try fewer terms or paste a cited passage.")
                return
            candidates = {match["id"]: match for match in matches}
            selected = st.selectbox("Matched passage", list(candidates),
                                    format_func=lambda key: candidates[key]["title"],
                                    key="economic_evidence_selection")
            evidence = candidates[selected]
            source, locator, passage = (evidence[key] for key in ("source", "locator", "passage"))
            st.caption(f"{locator} · {evidence['kind']} · Matched: {', '.join(evidence['matched_words'])}")
            st.text(passage)
            provenance = {**evidence, "mode": "approved_excerpt_search", "topic": searched_topic}
            del provenance["passage"]
        else:
            source = st.text_input("Source URL or document")
            locator = st.text_input("Section or page")
            passage = st.text_area("Source passage", max_chars=6000)
            provenance = {"mode": "user_supplied_passage"}
        digest = snapshot_digest(database) if database is not None else None
        inputs = source, locator, passage, cutoff, provenance, digest
        if not gemini_key:
            st.caption("Enter your Gemini API key under Gemini settings to draft proposals.")
        else:
            st.caption("Gemini receives the selected passage and the fuel-related series catalogue when you request drafts.")
        if st.button("Draft hypotheses", disabled=not gemini_key or not all(value.strip() for value in (source, locator, passage))):
            st.session_state.pop("economic_drafts", None)
            try:
                with st.spinner("Drafting and checking proposals…"):
                    result = draft_hypotheses(con, GeminiClient(gemini_key), passage=passage,
                                              source=source, locator=locator, cutoff=cutoff)
            except (GeminiError, ValueError, sqlite3.Error) as error:
                st.error(str(error))
            else:
                st.session_state["economic_drafts"] = (inputs, {**result, "evidence_retrieval": provenance})
                st.session_state["economic_draft_run"] = st.session_state.get("economic_draft_run", 0) + 1
        saved = st.session_state.get("economic_drafts")
        if not saved or saved[0] != inputs:
            return
        result = saved[1]
        if result["model_abstained"]:
            st.info("The model found no directed mechanism in this passage.")
        if result["rejected"]:
            st.warning(" ".join(result["rejected"]))
        reviewed = []
        for index, edge in enumerate(result["proposals"]):
            st.write(f"**{edge['source_concept']} → {edge['target_concept']}**")
            st.text(edge["quote"])
            if edge["qualification"]:
                st.text(edge["qualification"])
            run_key = f"{st.session_state['economic_draft_run']}-{index}"
            mapping_statuses = []
            for endpoint, mapping in zip(("Source", "Target"), edge["mappings"]):
                if mapping is None:
                    st.caption(f"{endpoint} series · Unmapped")
                    mapping_statuses.append("unmapped")
                    continue
                st.caption(f"{endpoint} candidate · {mapping['name']} ({mapping['scope']})")
                mapping_statuses.append(st.selectbox(
                    f"{endpoint} mapping review", ["pending", "direct match", "proxy", "unmapped"],
                    key=f"mapping-{run_key}-{endpoint}",
                ))
            decision = st.selectbox("Mechanism review", ["pending", "accepted as hypothesis", "rejected"],
                                    key=f"mechanism-{run_key}")
            reviewed_edge = review_hypothesis(con, edge, cutoff=cutoff, decision=decision,
                                              mapping_statuses=mapping_statuses)
            if check := reviewed_edge["association"]:
                detail = f"Pearson r = {check['correlation']:.3f}" if check["correlation"] is not None else "Coefficient unavailable"
                st.caption(f"{check['n_obs']} same-month pairs · {detail}")
            else:
                st.caption("Association requires an accepted hypothesis and two confirmed direct series matches.")
            st.caption("Causal effect unidentified.")
            if database is not None and check and st.button("Publish hypothesis to live oil graph", key=f"publish-{run_key}"):
                endpoints = [mapping["code"] for mapping in reviewed_edge["mappings"]]
                record = {**reviewed_edge, "endpoints": endpoints,
                          "document": {"source": result["source"], "locator": result["locator"]}}
                try:
                    publish(database, "economic:" + ":".join(endpoints), record, digest=digest)
                except (OSError, sqlite3.Error, ValueError) as error:
                    st.error(str(error))
                else:
                    st.rerun()
            reviewed.append(reviewed_edge)
        st.download_button("Export hypotheses and decisions",
                           json.dumps({**result, "proposals": reviewed}, indent=2),
                           "economic-hypotheses.json", "application/json")


def render(con, gemini_key=None, *, database=None, publication=None):
    import streamlit as st
    st.subheader("Could crude oil affect headline CPI?")
    months = [r[0] for r in con.execute("SELECT month FROM cpi WHERE code='04' ORDER BY month DESC")]
    end = st.selectbox("Use observations through",months)
    try:
        paths, rows = trace(con, end, publication=publication)
    except ValueError as exc:
        st.warning(str(exc))
        render_hypothesis_drafts(st, con, end, gemini_key, database)
        return
    st.markdown("#### What the transport pathway shows")
    for finding in transport_findings(rows):
        st.write(finding)
    from cpigraph.decomposition import explain
    try:
        bridge=explain(con,end)
    except ValueError:
        pass
    else:
        transport = next((r for r in bridge["rows"] if r["code"] == "07"), None)
        if transport is not None:
            st.write(f"Transport → headline CPI: the division contributed {transport['delta_pp']:+.4f} pp "
                     f"to the change in headline YoY inflation in {end}. This includes all transport prices.")
        amount=sum(r["delta_pp"] for r in bridge["rows"] if r["code"] in ("04","07"))
        st.write(f"Housing and transport together changed their contribution by {amount:+.4f} pp. Offsetting changes within each division prevent a causal upper bound.")
    st.caption(f"Overall route: {path_verdict(rows)}. The share attributable to crude oil is unidentified.")
    for path in paths:
        st.write(path)
    st.caption(f"Pearson correlation of monthly percentage changes. A lag of 1 compares the first series with the second one month later. At least {MIN_N_FOR_B} pairs are required to display a coefficient. Intervals are approximate, adjusted for at least 24 comparisons, and use a three-month serial-dependence adjustment. Lags describe associations only.")
    st.dataframe([{key: value for key, value in row.items() if key not in {"source_code", "target_code"}}
                  for row in rows], hide_index=True, use_container_width=True)
    st.caption("Wholesale fuel and both CPI divisions include other goods and services. Taxes, exchange rates and pricing policies could also affect these movements. Weights come from the October 2026 snapshot.")
    with st.expander("Wholesale fuel and matched CPI items"):
        retail = retail_fuel_evidence(con, end)
        if retail:
            st.dataframe(retail, hide_index=True)
            st.caption(f"Same-month changes through {end}. A coefficient requires {MIN_N_FOR_B} pairs. "
                       "The CPI LPG item also includes piped gas.")
        else:
            st.info("No matched retail fuel series are available in this snapshot.")
    with st.expander("Economic mechanisms and evidence"):
        for proposal in oil_hypotheses(rows):
            st.markdown(f"**{proposal['link']}**")
            st.write(proposal["mechanism"], proposal["limitation"])
            paired = proposal["association"]["n_obs"]
            st.caption(f"{paired} same-month pairs. Causal effect unidentified.")
            st.caption("Additional evidence needed · " + " · ".join(proposal["additional_series_needed"]))
        for section, hypothesis in (publication or {}).items():
            if section.startswith("economic:"):
                st.write(f"**{hypothesis['source_concept']} → {hypothesis['target_concept']}**")
                st.text(hypothesis["quote"])
                document = hypothesis["document"]
                st.caption(f"{document['source']} · {document['locator']} · Published hypothesis")
        st.link_button("RBI Bulletin · Domestic Oil Price Trends", proposal["document"]["source"])
    render_hypothesis_drafts(st, con, end, gemini_key, database)
