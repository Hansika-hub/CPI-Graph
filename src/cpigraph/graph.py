"""Knowledge graph: exact structural edges plus graded causal hypotheses."""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

import networkx as nx
from pydantic import BaseModel, Field, model_validator

from . import db

MIN_N_FOR_B = 24  # months of data needed before a statistical edge may be grade B
GRADE_RANK = {"A": 0, "B": 1, "C": 2}  # higher = weaker


class GraphError(ValueError):
    pass


class CausalEdge(BaseModel):
    source: str
    target: str
    sign: Literal["+", "-"]
    lag_months: int = Field(ge=0)
    grade: Literal["B", "C"]  # grade A is reserved for structural (arithmetic) edges
    n_obs: int = Field(default=0, ge=0)
    evidence: str
    status: Literal["hypothesis", "approved"] = "hypothesis"

    @model_validator(mode="after")
    def _grade_needs_evidence(self):
        if self.grade == "B" and self.n_obs < MIN_N_FOR_B:
            raise ValueError(f"grade B needs n_obs >= {MIN_N_FOR_B}, got {self.n_obs}")
        if not self.evidence.strip():
            raise ValueError("every causal edge needs an evidence reference")
        return self


def grade_for(n_obs: int, tested: bool) -> str:
    """Highest grade the evidence allows."""
    return "B" if tested and n_obs >= MIN_N_FOR_B else "C"


def build_structural(conn, geography, sector, base_year) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph()
    weights = db.get_weights(conn, geography, sector, base_year)
    cats = db.categories(conn)
    for code, c in cats.items():
        G.add_node(code, name=c["name"], kind=c["kind"])
    for code, c in cats.items():
        if c["parent_code"]:
            w = weights.get(code)
            G.add_edge(code, c["parent_code"], family="structural", rel="part_of", grade="A",
                       weight=w[0] if w else None, source=w[2] if w else None)
    validate(G)
    return G


def validate(G: nx.MultiDiGraph) -> None:
    structural = nx.DiGraph([(u, v) for u, v, d in G.edges(data=True) if d["family"] == "structural"])
    if not nx.is_directed_acyclic_graph(structural):
        raise GraphError("cycle in structural hierarchy")
    for n, d in G.nodes(data=True):
        if d.get("kind") == "division" and not any(e[2]["family"] == "structural" for e in G.out_edges(n, data=True)):
            raise GraphError(f"division {n} has no parent")


def add_causal_edge(G: nx.MultiDiGraph, edge: CausalEdge) -> None:
    for n in (edge.source, edge.target):
        if n not in G:
            raise GraphError(f"unknown node {n}; add external series nodes first")
    G.add_edge(edge.source, edge.target, family="causal", rel="influences", **edge.model_dump(exclude={"source", "target"}))


def add_external_node(G: nx.MultiDiGraph, code: str, name: str, source: str) -> None:
    G.add_node(code, name=name, kind="external", source=source)


def trace(G: nx.MultiDiGraph, source: str, target: str, cutoff: int = 6) -> list[dict]:
    """All simple paths with their weakest grade, strongest evidence first."""
    out = []
    for path in nx.all_simple_edge_paths(G, source, target, cutoff=cutoff):
        edges = [G.edges[u, v, k] | {"from": u, "to": v} for u, v, k in path]
        weakest = max(edges, key=lambda e: GRADE_RANK[e["grade"]])["grade"]
        out.append({"edges": edges, "weakest_grade": weakest, "has_causal": any(e["family"] == "causal" for e in edges)})
    return sorted(out, key=lambda p: GRADE_RANK[p["weakest_grade"]])


def relational_trace(G, source, target, cutoff=6):
    """Traverse the same edge records with SQLite recursive joins."""
    import sqlite3
    from contextlib import closing
    edges=list(G.edges(keys=True,data=True))
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("CREATE TABLE edge(id INTEGER PRIMARY KEY, u TEXT, v TEXT)")
        conn.executemany("INSERT INTO edge VALUES (?,?,?)",[(i,u,v) for i,(u,v,_,_) in enumerate(edges)])
        paths=conn.execute("""WITH RECURSIVE paths(node,visited,edges,depth) AS (
            VALUES(?, '|'||?||'|','',0) UNION ALL
            SELECT v,visited||v||'|',edges||','||id,depth+1 FROM paths JOIN edge ON node=u
            WHERE depth<? AND instr(visited,'|'||v||'|')=0)
            SELECT edges FROM paths WHERE node=? AND depth>0""",(source,source,cutoff,target))
        result=[]
        for record, in paths:
            path=[]
            for i in record[1:].split(","):
                u,v,_,attrs=edges[int(i)]
                path.append(attrs|{"from":u,"to":v})
            grade=max((e["grade"] for e in path),key=GRADE_RANK.get)
            result.append(dict(edges=path,weakest_grade=grade,has_causal=any(e["family"]=="causal" for e in path)))
    return sorted(result,key=lambda p:GRADE_RANK[p["weakest_grade"]])
