"""Evaluation harness: labelled claims, scored per component, with and without the graph."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from . import db
from .agent import Investigator, verify_text
from .graph import CausalEdge, add_causal_edge, add_external_node, build_structural
from .importer import import_dir

REFUSALS = {"CANNOT_VERIFY", "NEEDS_INFO", "CANNOT_ASSESS", "HYPOTHESIS_ONLY"}


def load_cases(path) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def run_case(case: dict, data_dir, g, llm, use_graph: bool) -> dict:
    conn = db.connect()
    import_dir(conn, data_dir)
    for sql in case.get("mutate", []):
        conn.execute(sql)
    G = build_structural(conn, *g)
    if "crude_edge" in case.get("setup", []):
        add_external_node(G, "CRUDE", "Crude oil (TOY)", "synthetic")
        add_causal_edge(G, CausalEdge(source="CRUDE", target="FUEL", sign="+", lag_months=1, grade="C", evidence="hypothesis"))
    res = Investigator(conn, G, llm, *g, use_graph=use_graph).run(case["question"])
    f = res.facts or {}
    got_measure = f.get("category_code")
    matches = sorted(c["category_code"] for c in f.get("candidates", []) if c["matches"]) if f.get("intent") == "rate_check" else None
    out = {"id": case["id"], "tag": case["tag"], "verdict": res.verdict, "answer": res.answer,
           "verdict_ok": res.verdict == case["expected_verdict"],
           "refused": res.verdict in REFUSALS, "should_refuse": case["expected_verdict"] in REFUSALS,
           "fallback": res.used_fallback, "retries": sum(1 for s in res.trace if s.stage == "recover"),
           "ungrounded": bool(verify_text(res.answer, f)) if f.get("allowed_numbers") is not None else False}
    if "expected_category" in case:
        out["measure_ok"] = got_measure == case["expected_category"]
    if "expected_matches" in case:
        out["measure_ok"] = matches == sorted(case["expected_matches"])
    return out


def summarize(rows: list[dict]) -> dict:
    def rate(xs):
        xs = list(xs)
        return round(sum(xs) / len(xs), 3) if xs else None
    by_tag = defaultdict(list)
    for r in rows:
        by_tag[r["tag"]].append(r["verdict_ok"] and r.get("measure_ok", True))
    return {
        "n": len(rows),
        "verdict_accuracy": rate(r["verdict_ok"] for r in rows),
        "measure_accuracy": rate(r["measure_ok"] for r in rows if "measure_ok" in r),
        "refusal_accuracy": rate(r["refused"] == r["should_refuse"] for r in rows),
        "ungrounded_answers": sum(r["ungrounded"] for r in rows),
        "fallback_rate": rate(r["fallback"] for r in rows),
        "mean_retries": round(sum(r["retries"] for r in rows) / len(rows), 3),
        "by_tag": {t: rate(v) for t, v in sorted(by_tag.items())},
    }


def run_eval(cases_path, data_dir, g, llm, use_graph=True) -> dict:
    rows = [run_case(c, data_dir, g, llm, use_graph) for c in load_cases(cases_path)]
    return {"use_graph": use_graph, "summary": summarize(rows), "cases": rows}
