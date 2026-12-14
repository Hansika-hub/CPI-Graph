"""Review ontology proposals and compare CPI answers in the history dashboard."""
from hashlib import sha256
import json
import sqlite3
from zipfile import BadZipFile

import streamlit as st
from pypdf.errors import PdfReadError

from cpigraph.cpi_domain import extract_release, food_measures, release_edition
from cpigraph.domain_revisions import compare_measure, events, measure_versions, save_decision
from cpigraph.domain_sources import audit_division_sources, compare_model
from cpigraph.economic_evidence import CPI_METHODOLOGY, extract_methodology
from cpigraph.gemini import GeminiClient, GeminiError
from cpigraph.kpi_proposals import YOY_EVIDENCE, propose_yoy_rule
from cpigraph.release_reconciliation import read_release_extract, reconcile_releases
from cpigraph.ontology import build, join_coverage
from cpigraph.ontology_review import (
    certified_parents, cpi_path, fingerprint, latest, load_proposal, proposals, review_log, save_proposal, save_review,
)
from cpigraph.history_qa import ask
from cpigraph.history_publication import check_hierarchy, publish, snapshot_digest
from cpigraph.history_semantic import answer_food
from cpigraph.pipeline.verify_release import verify


def render_kpi_proposal(database):
    digest = snapshot_digest(database)
    with st.expander("Draft a KPI rule from MoSPI evidence"):
        st.text(YOY_EVIDENCE["excerpt"])
        st.link_button(YOY_EVIDENCE["locator"], YOY_EVIDENCE["source"])
        if st.button("Draft and check YoY rule"):
            st.session_state.pop("cpi_kpi_review", None)
            draft = propose_yoy_rule()
            if draft["status"] == "draft":
                try:
                    draft["release_check"] = {"status": "passed", "cases": verify()}
                except (OSError, BadZipFile, KeyError, ValueError, sqlite3.Error) as error:
                    draft["release_check"] = {"status": "failed", "reason": str(error)}
            st.session_state["cpi_kpi_draft"] = (digest, draft)

        saved = st.session_state.get("cpi_kpi_draft")
        if not isinstance(saved, tuple) or saved[0] != digest:
            return
        draft = saved[1]
        if draft["status"] != "draft":
            st.warning("The passage could not be matched to a supported CPI rule.")
            return
        st.write("Extracted from the FAQ: CPI percentage change over 12 months.")
        st.code(draft["matched_rule"]["formula"], language=None)
        st.caption("Existing scope constraints: " + " · ".join(draft["curated_constraints"]))
        check = draft["release_check"]
        decisions = ["Pending", "Reject draft"]
        if check["status"] == "passed":
            st.success(f"The matched calculator passed {len(check['cases'])} archived release checks.")
            st.dataframe(check["cases"], hide_index=True)
            decisions.insert(1, "Approve draft")
        else:
            st.warning(f"Archived release check failed. {check['reason']}")
        decision = st.selectbox("KPI rule review", decisions, key="cpi_kpi_review")
        if decision == "Approve draft" and st.button("Publish YoY rule"):
            try:
                publish(database, "yoy", draft, digest=digest)
            except (OSError, sqlite3.Error, ValueError) as error:
                st.error(str(error))
            else:
                st.rerun()
        st.download_button("Export KPI rule review", json.dumps({**draft, "review": decision}, indent=2),
                           "cpi-yoy-rule-review.json", "application/json")


class PreviewPlan:
    """Supply the same explicit plan to both paths in the historical question engine."""

    def __init__(self, code, month, operation):
        self.plan = dict(code=code, end=month, operation=operation, start="")

    def generate(self, *_):
        return json.dumps(self.plan)


def source_digest(database):
    return sha256(database.read_bytes()).hexdigest()


def title(item):
    if item["kind"] == "Hierarchy":
        return f"{item['child']} → {item['parent']}"
    if item["kind"] == "Join":
        return " → ".join(".".join(endpoint) for endpoint in (item["source"], item["target"]))
    return f"{item['table']} · {item['label']}"


def render_semantic_reviews(versions, store):
    with st.expander("Review definitions across months"):
        st.caption("Reviews apply to measure definitions. Published observations have their own sources.")
        names = {code: row["definition"]["label"] for records in versions.values() for code, row in records.items()}
        choices = sorted(names, key=lambda code: (code != "CFPI", code))
        code = st.selectbox("Measure to compare", choices, format_func=lambda code: f"{names[code]} · {code}")
        months = list(versions)
        month = st.radio("Review month", months, index=len(months) - 1, horizontal=True)
        current = versions[month].get(code)
        if current is None:
            st.warning("Source evidence is missing for this measure and month.")
            return
        try:
            previous, changes, status, review = compare_measure(versions, code, month, events(store))
        except (OSError, sqlite3.Error) as error:
            st.error(f"Cannot read semantic reviews. {error}")
            return
        st.write(f"Review status · {status.replace('_', ' ')}")
        if previous:
            st.write(f"Source YoY · {previous['month']} {previous['published_yoy']}% · {month} {current['published_yoy']}%")
            if changes:
                st.warning("Definition changed. Review the changes before approving this month.")
                st.json(changes)
            else:
                st.caption("The definition and scope match across both months.")
        if review:
            st.caption(f"{review['reviewer']} · {review['reviewed_at']} UTC")
            st.text(review["reason"])
            if status == "carried_forward":
                st.caption("Approval carried forward through consecutive months with matching definitions. This month retains its own source evidence.")
        st.json(current, expanded=False)
        with st.form(f"semantic-review-{code}-{month}"):
            reviewer = st.text_input("Semantic reviewer")
            reason = st.text_input("Semantic review reason")
            decision = st.radio("Definition decision", ["approved", "rejected"], horizontal=True)
            saved = st.form_submit_button("Save definition review")
        if saved:
            try:
                save_decision(store, current, decision, reviewer, reason)
            except (ValueError, OSError, sqlite3.Error) as error:
                st.error(str(error))
            else:
                st.rerun()


def render_release_comparison(reconciled, versions):
    with st.expander("Compare release editions and API values"):
        periods = list(reconciled)
        period = st.selectbox("Reference month", periods, index=len(periods) - 1)
        labels = {"GENERAL": "Headline CPI", **{code: row["definition"]["label"]
                  for records in versions.values() for code, row in records.items()}}
        codes = sorted(reconciled[period], key=lambda code: (code not in {"GENERAL", "CFPI"}, code != "GENERAL", code))
        code = st.selectbox("Release measure", codes, format_func=lambda value: labels.get(value, value))
        record = reconciled[period][code]
        rows = [{"Evidence": f"Release · {row['release_month']}", "Vintage": row["vintage"],
                 "Index": row["index"], "YoY (%)": row["yoy"]} for row in record["published"]]
        rows.extend({"Evidence": "Archived API", "Vintage": row["vintage"],
                     "Index": row["index"], "YoY (%)": row["yoy"]} for row in record["api"])
        if calculated := record["calculated_yoy"]:
            rows.append({"Evidence": "Calculated from archived indices", "Vintage": "unspecified",
                         "Index": None, "YoY (%)": calculated["value"]})
        st.dataframe(rows, hide_index=True)
        if record["review_status"] == "needs_review":
            st.warning("Source comparison needs review. The API does not specify a release vintage.")
        if any(row["evidence"]["kind"] == "transcribed_extract" for row in record["published"]):
            st.caption("September release evidence uses a checked extract from the official publication.")
        st.json(record, expanded=False)
        st.download_button("Download release reconciliation", json.dumps(reconciled, indent=2),
                           "cpi-release-reconciliation.json", "application/json")


def render_domain(source, database, gemini_key):
    try:
        domain = extract_release(source)
    except (OSError, PdfReadError) as error:
        st.warning(f"Cannot open the archived release. {error}")
        return
    catalogs = [domain]
    for path in sorted(source.parent.glob("*-release.pdf")):
        if path != source:
            try:
                catalogs.append(extract_release(path))
            except (OSError, PdfReadError) as error:
                st.warning(f"Could not read {path.name}. {error}")
    extract = source.with_name("2026-09-release-extract.json")
    if extract.is_file() and (2024, "2026-09") not in [release_edition(catalog) for catalog in catalogs]:
        try:
            catalogs.append(read_release_extract(extract))
        except (OSError, KeyError, ValueError) as error:
            st.warning(f"Could not read {extract.name}. {error}")
    archive = database.with_name("sources.zip")
    workbook = source.with_name("Annex_5.3.xlsx")
    pinned_audit = []
    try:
        pinned_audit = audit_division_sources(domain, food_measures(domain), archive, workbook)
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        st.warning(f"Could not compare the October sources. {error}")
    with st.expander("CPI definitions and calculation rules"):
        st.caption("Evidence from the archived October 2026 MoSPI release. Calculation rules describe the application's implementation.")
        st.caption(f"{domain['source']['file']} · SHA-256 {domain['source']['sha256'][:12]}")
        st.dataframe([
            {"Concept": row["label"], "Page": row.get("page"),
             "Evidence": row.get("excerpt", row.get("reason"))}
            for row in domain["concepts"]
        ], hide_index=True)
        st.info("CFPI and Food and beverages are separate measures. The fuel reporting date describes how prices are observed.")
        for rule in domain["rules"]:
            st.markdown(f"**{rule['measure']}** · {rule['unit']}")
            st.code(rule["formula"], language=None)
            st.caption(" · ".join(rule["constraints"]))
        st.write(CPI_METHODOLOGY["finding"])
        st.link_button(f"MoSPI methodology · {CPI_METHODOLOGY['locator']}", CPI_METHODOLOGY["source"])
        methodology = source.with_name("cpi-expert-group-report.pdf")
        domain["methodology_references"] = [CPI_METHODOLOGY]
        if methodology.is_file():
            try:
                reference = extract_methodology(methodology)
            except (OSError, PdfReadError) as error:
                st.warning(f"Could not read the methodology PDF. {error}")
            else:
                domain["methodology_references"] = [reference]
                st.caption(f"Archived methodology evidence · {reference['evidence_status']}")
                if reference["evidence_status"] == "extracted":
                    st.caption(f"PDF page {reference['page']} · {reference['excerpt']}")
        measures = food_measures(domain)
        editions = {catalog["source"]["file"]: catalog for catalog in catalogs}
        chosen = st.selectbox("Source audit release", list(editions))
        audited = editions[chosen]
        audit = pinned_audit
        try:
            if audited is not domain:
                audit = audit_division_sources(audited, food_measures(audited), archive, workbook)
        except (OSError, BadZipFile, KeyError, ValueError) as error:
            audit = []
            st.warning(f"Could not compare the archived sources. {error}")
        domain["source_review"] = pinned_audit
        domain["selected_source_review"] = {"release": chosen, "claims": audit}
        if audit:
            st.markdown("**Source comparison and review queue**")
            matched = sum(row["status"] == "matched" for row in audit)
            st.caption(f"{matched} matched · {len(audit) - matched} need review")
            queued = st.checkbox("Show only claims that need review")
            displayed = [row for row in audit if row["status"] == "needs_review"] if queued else audit
            st.dataframe([{key: row[key] for key in ("label", "status", "reason")} for row in displayed],
                         hide_index=True)
            by_id = {row["id"]: row for row in displayed}
            selected = st.selectbox("Inspect source evidence", list(by_id),
                                    format_func=lambda identifier: by_id[identifier]["label"])
            claim = by_id[selected]
            st.json(claim["sources"], expanded=False)
            claim_key = fingerprint(claim)
            comparisons = st.session_state.setdefault("cpi_claim_comparisons", {})
            if not gemini_key:
                st.caption("Enter your Gemini API key under Gemini settings to enable this comparison.")
            if st.button("Compare Gemini sources for this claim", disabled=not gemini_key):
                try:
                    comparisons[claim_key] = compare_model([claim], GeminiClient(gemini_key))
                except GeminiError as error:
                    st.error(str(error))
            if claim_key in comparisons:
                st.caption("A grounded span appears in the source. The source comparison determines whether the claim is supported.")
                st.json(comparisons[claim_key], expanded=False)
            domain["model_source_comparisons"] = {
                row["id"]: comparisons[fingerprint(row)] for row in audit if fingerprint(row) in comparisons
            }
        domain["food_measures"] = {code: measure.model_dump(mode="json") for code, measure in measures.items()}
        st.download_button("Download CPI domain catalog", json.dumps(domain, indent=2),
                           "cpi-domain.json", "application/json")
    render_kpi_proposal(database)
    with st.expander("Evaluate Gemini source selection"):
        st.caption("Runs the same four September and October source claims as the command-line evaluation. "
                   "Gemini receives the archived claim evidence.")
        if st.button("Run four Gemini cases", disabled=not gemini_key):
            from cpigraph.evaluation.evaluate_domain_sources import gemini_comparison

            st.session_state.pop("gemini_source_evaluation", None)
            try:
                with st.spinner("Evaluating four source claims…"):
                    st.session_state["gemini_source_evaluation"] = gemini_comparison(GeminiClient(gemini_key))
            except (GeminiError, OSError, PdfReadError, BadZipFile, KeyError, ValueError) as error:
                st.warning(f"Evaluation unavailable. {error}")
        if report := st.session_state.get("gemini_source_evaluation"):
            st.json(report, expanded=False)
            st.download_button("Download Gemini evaluation", json.dumps(report, indent=2),
                               "gemini-source-evaluation.json", "application/json")
    try:
        versions = measure_versions(catalogs, archive)
        reconciled = reconcile_releases(catalogs, archive)
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        st.warning(f"Could not prepare the semantic review comparison. {error}")
        return
    if versions:
        render_semantic_reviews(versions, database.with_name("ontology-reviews.db"))
    if reconciled:
        render_release_comparison(reconciled, versions)
    with st.expander("Try food measure questions"):
        st.caption("All India Combined · Archived CPI releases")
        question = st.text_input("Food measure question", placeholder="What was food inflation in October 2026?")
        if st.button("Answer food question"):
            try:
                result, sources = answer_food(question, versions, events(database.with_name("ontology-reviews.db")),
                                              reconciled, next((row for row in pinned_audit if row["id"] == "division_01_weight"), None))
            except (ValueError, sqlite3.Error) as error:
                st.info(str(error))
            else:
                st.write(result)
                if sources:
                    st.json(sources, expanded=False)


def render(database, conn, gemini_key):
    st.subheader("Ontology review and comparison")
    st.caption("Generate proposals from this edition. Preview certified CPI hierarchy links and publish a complete hierarchy to the live dashboard.")
    render_domain(database.parents[1] / "data" / "real" / "october-release.pdf", database, gemini_key)
    digest = source_digest(database)
    store = database.with_name("ontology-reviews.db")
    edition = conn.execute("SELECT max(month) FROM cpi").fetchone()[0]
    use_model = st.checkbox("Use Gemini for unresolved joins and draft labels", disabled=not gemini_key)
    if st.button("Build ontology proposal", type="primary"):
        try:
            with st.spinner("Reading the snapshot and discovering relationships…"):
                model = GeminiClient(gemini_key) if use_model else None
                artifact = build(database, edition, model=model, semantic_labels=use_model)
            if source_digest(database) != digest:
                raise ValueError("The history snapshot changed during the build. Refresh and rebuild.")
            artifact["provenance"]["snapshot_sha256"] = digest
            save_proposal(store, artifact)
        except (GeminiError, ValueError, sqlite3.Error, OSError) as error:
            st.error(str(error))

    try:
        artifact = load_proposal(store, digest)
    except (sqlite3.Error, OSError) as error:
        st.error(f"Could not load the saved proposal. {error}")
        return
    if artifact is None:
        return

    catalog = {code: (name, parent) for code, name, parent in conn.execute(
        "SELECT code, name, parent FROM category ORDER BY code"
    )}
    scope = fingerprint(artifact)
    items = {fingerprint(item): item for item in proposals(artifact)}
    events = review_log(store, artifact)
    decisions = latest(events)
    st.caption(f"Edition {edition} · Snapshot {digest[:12]} · Proposal {scope[:12]}")
    counts = join_coverage(artifact["join_candidates"])
    st.caption("Join candidate coverage · " + " · ".join(
        f"{count} {label.replace('_', ' ')}" for label, count in counts.items()
    ))
    family = st.radio("Proposal type", ["Hierarchy", "Join", "Label"], horizontal=True)
    visible = {key: item for key, item in items.items() if item["kind"] == family}
    status = st.selectbox("Review status", ["All", "Pending", "Certified", "Rejected"])
    visible = {key: item for key, item in visible.items()
               if status == "All" or decisions.get(key, {}).get("decision", "pending") == status.lower()}
    st.dataframe([
        {"Proposal": title(item), "Review": decisions.get(key, {}).get("decision", "pending"),
         "Evidence": item.get("evidence") or item.get("method") or item.get("description")}
        for key, item in visible.items()
    ], hide_index=True)

    selected = []
    if visible:
        matching = [key for key, item in visible.items()
                    if family == "Hierarchy" and item["table"] == "category" and key not in decisions
                    and item["child"] in catalog and catalog[item["child"]][1] == item["parent"]]
        if matching and st.checkbox(f"Select all {len(matching)} pending edges matching the current CPI hierarchy",
                                    key=f"batch-{scope}-{status}"):
            selected = matching
        else:
            choice = st.selectbox("Inspect a proposal", list(visible), index=None,
                                  format_func=lambda key: title(visible[key]), key=f"proposal-{scope}-{family}-{status}")
            if choice:
                selected = [choice]
                st.json(visible[choice], expanded=False)
                if choice in decisions:
                    st.json(decisions[choice], expanded=False)
    else:
        st.info("No proposals in this view.")

    if selected:
        with st.form(f"review-{scope}-{family}", clear_on_submit=False):
            reviewer = st.text_input("Reviewer name")
            reason = st.text_input("Reason for the decision")
            decision = st.radio("Decision", ["certified", "rejected"], horizontal=True)
            save = st.form_submit_button(f"Save decision for {len(selected)} proposal(s)")
        if save:
            try:
                if source_digest(database) != digest:
                    raise ValueError("The snapshot changed. Refresh and rebuild before reviewing.")
                save_review(store, artifact, selected, decision, reviewer, reason, catalog)
            except (ValueError, sqlite3.Error, OSError) as error:
                st.error(str(error))
            else:
                st.session_state["ontology_review_notice"] = f"Saved {len(selected)} decision(s)."
                st.rerun()
    if notice := st.session_state.pop("ontology_review_notice", None):
        st.success(notice)
    st.download_button("Download proposal and review log",
                       json.dumps({"proposal": artifact, "reviewable_items": items, "reviews": events}, indent=2),
                       "ontology-review.json", "application/json")

    parents = certified_parents(items, decisions, catalog)
    if st.button("Publish certified hierarchy", disabled=len(parents) != len(catalog) - 1):
        try:
            check_hierarchy(conn, parents)
            publish(database, "hierarchy", {"parents": parents, "proposal": scope, "reviews": events},
                    digest=digest)
        except (OSError, sqlite3.Error, ValueError) as error:
            st.error(str(error))
        else:
            st.rerun()
    expected = {code: parent for code, (_, parent) in catalog.items() if parent is not None}
    matching_count = sum(expected.get(code) == parent for code, parent in parents.items())
    st.subheader("Compare CPI answers")
    st.caption(f"{matching_count}/{len(expected)} parent links match the current hierarchy. "
               f"{len(parents) - matching_count} certified links differ.")
    code = st.selectbox("CPI series", list(catalog), format_func=lambda code: f"{catalog[code][0]} · {code}")
    months = [row[0] for row in conn.execute(
        "SELECT month FROM cpi WHERE code = ? AND idx IS NOT NULL ORDER BY month DESC", (code,)
    )]
    if not months:
        st.info("No monthly indices are available for this series.")
        return
    month = st.selectbox("Month", months, key="shadow-month")
    options = {"Index": "index", "Year-over-year change": "yoy", "Month-over-month change": "mom"}
    if expected.get(code) == "GENERAL":
        options["Contribution to headline YoY"] = "contribution"
    operation = options[st.selectbox("Calculation", list(options))]
    client = PreviewPlan(code, month, operation)
    paths = []
    for col, label, certified in zip(st.columns(2), ["Current CPI answer", "Certified graph preview"], [False, True]):
        col.markdown(f"**{label}**")
        try:
            if source_digest(database) != digest:
                raise ValueError("The snapshot changed. Refresh before comparing answers.")
            callback = (lambda code: cpi_path(code, parents)) if certified else None
            answer, path, evidence, _ = ask("CPI comparison", client, database, certified_path=callback)
            if source_digest(database) != digest:
                raise ValueError("The snapshot changed while comparing. Refresh and try again.")
        except (ValueError, sqlite3.Error, OSError) as error:
            col.info(str(error))
        else:
            col.write(answer)
            col.text(" → ".join(path))
            with col.expander("Calculation inputs"):
                for ref in evidence:
                    st.text(ref)
            paths.append((answer, path, evidence))
    if len(paths) == 2:
        if paths[0] == paths[1]:
            st.success("The calculation, source inputs, and hierarchy path match.")
        else:
            st.warning("The comparison differs. Inspect both paths and calculation inputs.")
