from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

from . import db
from .claims import DriverClaimArgs, check_driver_claim, compare_published_rate, resolve_measure
from .engine import contribution_breakdown, reconcile_all
from .graph import build_structural
from .importer import import_dir

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
Q = Decimal("0.01")


def _conn(args):
    conn = db.connect(args.db)
    if args.data:
        print("imported", import_dir(conn, args.data))
    return conn


def demo(conn, g):
    print("\n== 1. Reconciliation over all months ==")
    for r in reconcile_all(conn, *g):
        print(r["month"], "rebuilt", r.get("rebuilt"), "published", r.get("published"), "OK" if r["ok"] else "FAIL")
    print("\n== 2. Did FOOD drive the rise, Sep -> Oct 2026? ==")
    res = check_driver_claim(conn, DriverClaimArgs(geography=g[0], sector=g[1], base_year=g[2], category_code="FOOD",
                                                   from_month="2026-09", to_month="2026-10"))
    print(res.verdict, "-", res.reason, "(provisional data)" if res.provisional else "")
    print("headline change pp:", res.headline_change_pp.quantize(Q), "| food:", res.category_change_pp.quantize(Q))
    print("\n== 3. Ambiguity: 'food' ==")
    print([c["category_code"] for c in resolve_measure(conn, "food")])
    for c in compare_published_rate(conn, *g, "food", "2026-10", Decimal("13.73")):
        print(c["category_code"], c["yoy"].quantize(Q), "matches" if c["matches"] else "does not match")
    print("\n== 4. Failure handled: year-ago observation removed ==")
    conn.execute("DELETE FROM observation WHERE category_code='FOOD' AND ref_month='2025-10'")
    res = check_driver_claim(conn, DriverClaimArgs(geography=g[0], sector=g[1], base_year=g[2], category_code="FOOD",
                                                   from_month="2026-09", to_month="2026-10"))
    print(res.verdict, "-", res.reason)


def run_eval_cmd(a):
    import json
    from .evalset import run_eval
    from .llm import AnthropicClient, OfflineLLM
    llm = AnthropicClient() if a.live else OfflineLLM()
    data = a.data or str(FIXTURES)
    g = (a.geo, a.sector, a.base)
    Path(a.out).mkdir(exist_ok=True)
    for use_graph in (True, False):
        r = run_eval(a.set, data, g, llm, use_graph)
        name = "with_graph" if use_graph else "no_graph"
        Path(a.out, f"eval_{name}_{'live' if a.live else 'offline'}.json").write_text(json.dumps(r, indent=2, default=str))
        print(f"\n== {name} ==")
        for k, v in r["summary"].items():
            print(f"  {k}: {v}")
        for c in r["cases"]:
            if not c["verdict_ok"] or c.get("measure_ok") is False:
                print(f"  MISS {c['id']} ({c['tag']}): got {c['verdict']!r}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="cpigraph")
    p.add_argument("--db", default=":memory:")
    p.add_argument("--data", help="directory of CSVs to import")
    p.add_argument("--geo", default="Toyland"); p.add_argument("--sector", default="Combined")
    p.add_argument("--base", type=int, default=2024)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo"); sub.add_parser("reconcile"); sub.add_parser("graph")
    ev = sub.add_parser("eval"); ev.add_argument("--set", default="data/eval/claims.jsonl")
    ev.add_argument("--live", action="store_true"); ev.add_argument("--out", default="reports")
    ask = sub.add_parser("ask"); ask.add_argument("question"); ask.add_argument("--live", action="store_true", help="use the real model (needs LLM_API_KEY)")
    c = sub.add_parser("claim")
    c.add_argument("category"); c.add_argument("from_month"); c.add_argument("to_month")
    ontology = sub.add_parser("build-ontology", help="construct a versioned ontology proposal from SQLite")
    ontology.add_argument("database", type=Path)
    ontology.add_argument("--version", required=True)
    ontology.add_argument("--hierarchy", nargs=3, metavar=("TABLE", "CODE", "LEVEL"))
    ontology.add_argument("--gemini", action="store_true", help="use Gemini for unresolved join candidates")
    ontology.add_argument("--semantic-labels", action="store_true", help="draft entity descriptions with Gemini")
    a = p.parse_args(argv)
    if a.cmd == "build-ontology":
        import json
        import sqlite3
        from .gemini import GeminiClient, GeminiError
        from .ontology import build
        try:
            model = GeminiClient() if a.gemini or a.semantic_labels else None
            result = build(a.database, a.version, hierarchy_columns=a.hierarchy,
                           model=model, resolve_ambiguity=a.gemini, semantic_labels=a.semantic_labels)
        except (ValueError, GeminiError, sqlite3.Error) as error:
            p.error(str(error))
        print(json.dumps(result, indent=2))
        return
    if a.cmd == "eval":
        return run_eval_cmd(a)
    if a.cmd in ("demo", "ask") and not a.data:
        a.data = str(FIXTURES)
    if a.cmd == "demo":
        a.data = a.data or str(FIXTURES)
    conn = _conn(a)
    g = (a.geo, a.sector, a.base)
    if a.cmd == "demo":
        demo(conn, g)
    elif a.cmd == "reconcile":
        for r in reconcile_all(conn, *g):
            print(r)
    elif a.cmd == "graph":
        G = build_structural(conn, *g)
        print(G.number_of_nodes(), "nodes", G.number_of_edges(), "edges")
    elif a.cmd == "ask":
        from .agent import Investigator
        from .llm import AnthropicClient, OfflineLLM
        agent = Investigator(conn, build_structural(conn, *g), AnthropicClient() if a.live else OfflineLLM(), *g)
        res = agent.run(a.question)
        for st in res.trace:
            print(f"  [{st.stage}] {'ok' if st.ok else '--'} {st.detail}")
        print(res.answer)
    elif a.cmd == "claim":
        r = check_driver_claim(conn, DriverClaimArgs(geography=a.geo, sector=a.sector, base_year=a.base,
                                                     category_code=a.category, from_month=a.from_month, to_month=a.to_month))
        print(r.verdict, "-", r.reason)


if __name__ == "__main__":
    main()
