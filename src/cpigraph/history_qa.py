"""Gemini selects one series and operation. SQLite supplies every observation."""
import json
import re
import sqlite3
from calendar import month_name, month_abbr
from contextlib import closing, nullcontext
from decimal import Decimal
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "history/history.sqlite"
OPS = ["index", "yoy", "mom", "change", "contribution", "oil_path", "decomposition", "weight", "outside", "clarify"]
SCHEMA = {"type":"OBJECT", "properties":{
    "operation":{"type":"STRING","enum":OPS},
    "code":{"type":"STRING"}, "start":{"type":"STRING"}, "end":{"type":"STRING"}},
    "required":["operation","code","start","end"]}
PROMPT = """Plan one All India Combined CPI or national WPI request using the catalogue.
Return only a plan. Use YYYY-MM for end, and empty start except for change
(percent change in index between two dates). Inflation defaults to yoy.
Use mom for monthly changes. contribution means one CPI category's contribution
to one month's year-on-year headline inflation in percentage points.
For crude oil affecting headline CPI only, use oil_path with code 1204010001 and the requested cutoff month. This tests hypotheses only.
An index plus its basket hierarchy is one index request. Select the named series. Its parent chain is supplied automatically.
Use decomposition for current momentum versus base effect, net and gross drivers, or division changes in contribution. Use GENERAL or one weighted division. Use weight for the official expenditure share. Item contributions are supported when scoped indices and weights exist. Use the selected geography and sector. A question requesting any other geography is outside. Use clarify for missing month/year, ambiguous series (including bare food),
or unclear intent. Use outside for geographies outside the supplied scope, CFPI, other causal claims,
forecasts or unsupported operations.
Never substitute another series or month. The catalogue supplies the latest available month. Catalogue follows.
"""

def previous(month, offset):
    y, m = map(int, month.split("-"))
    y, m = divmod(y*12+m-1-offset, 12)
    return f"{y:04}-{m+1:02}"

def normalize_dates(operation,start,end):
    # Decomposition reports the selected end month. A repeated index boundary is redundant.
    if operation == "decomposition" or (operation == "index" and start == end):
        return ""
    return start


def normalize_month_label(value, default_year=None):
    """Convert common planner month labels to the calculator's YYYY-MM format."""
    value = value.strip()
    if re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value):
        return value
    names = sorted({name for name in (*month_name[1:], *month_abbr[1:])}, key=len, reverse=True)
    match = re.fullmatch(r"(" + "|".join(names) + r")(?:[ ,]+((?:19|20)[0-9]{2}))?", value, re.I)
    if not match:
        return value
    label, year = match.groups()
    month = next(index for index in range(1, 13)
                 if label.casefold() in {month_name[index].casefold(), month_abbr[index].casefold()})
    year = year or default_year
    return f"{year}-{month:02d}" if year else value


def explain_change(con, geography, sector, code, end, details=None):
    from cpigraph.decomposition import checked_explanation
    from cpigraph.scoped import calculate, division_bridge

    is_national = (geography, sector) == ("All India", "Combined")
    scope = f"{geography} {sector}"
    try:
        if is_national:
            bridge = checked_explanation(con, end)
            net, residual, rows = bridge["net_pp"], bridge["residual_pp"], bridge["rows"]
        else:
            net, residual, rows = division_bridge(con, geography, sector, end)
    except ValueError as problem:
        before = previous(end, 1)
        try:
            old, _, old_refs = calculate(con, geography, sector, "GENERAL", before, "yoy")
            new, _, new_refs = calculate(con, geography, sector, "GENERAL", end, "yoy")
        except ValueError as missing:
            return f"CPI · {scope} · {end} · Insufficient evidence for the change", [
                f"Division check failed: {problem}", f"Headline fallback unavailable: {missing}"]
        return f"CPI · {scope} · {end} · Headline YoY change {new-old:+.4f} pp", [
            f"Division check failed: {problem}", "Recovered headline change from the two headline YoY rates.",
            *old_refs, *new_refs]

    if details is not None:
        details.update(net=float(net), residual=float(residual), divisions=[
            {"name": row["division"], "delta": float(row["delta_pp"]), "code": row["code"],
             "momentum": float(row["momentum_pp"]) if is_national else None,
             "base": float(row["base_effect_pp"]) if is_national else None}
            for row in rows])
    direction = 1 if net >= 0 else -1
    row = max(rows, key=lambda item: direction * item["delta_pp"], default=None) if code == "GENERAL" else next(
        (item for item in rows if item["code"] == code), None)
    if row is None:
        raise ValueError("Choose a weighted division")
    refs = [f"Headline YoY change {net:+.4f} pp; residual {residual:+.4f} pp."]
    if is_national:
        refs.extend([
            "Checked each division against the full precision item-derived weights.",
            f"Current momentum {row['momentum_pp']:+.4f} pp; base effect {row['base_effect_pp']:+.4f} pp.",
            f"Current MoM {row['current_mom_pct']:+.2f}%; year-ago MoM {row['year_ago_mom_pct']:+.2f}%.",
            f"Gross upward share {row['share_gross_rises_pct']}%; net share {row['share_net_pct']}%.",
        ])
    return f"CPI · {scope} · {row['division']} · {end} · {row['delta_pp']:+.4f} pp", refs


def ask(question, client, database=DB, *, graph=True, certified_path=None, publication=None,
        connection=None, details=None):
    """Execute one plan, optionally emitting structured inputs to the workspace."""
    context = nullcontext(connection) if connection is not None else closing(
        sqlite3.connect(database.as_uri()+"?mode=ro", uri=True))
    with context as con:
        catalog = {code:("cpi",name,level,parent,weight) for code,name,level,parent,weight
                   in con.execute("SELECT code,name,level,parent,weight_pct FROM category")}
        parents = (publication or {}).get("hierarchy", {}).get("parents")
        if parents is not None:
            from cpigraph.history_publication import check_hierarchy
            check_hierarchy(con, parents)
            catalog = {code: (table, name, level, parents.get(code), weight)
                       for code, (table, name, level, _, weight) in catalog.items()}
        for code,name in con.execute("SELECT DISTINCT code,name FROM wpi"):
            catalog[code] = ("wpi",name,"series",None,None)
        if re.search(r"\b(cfpi|forecast)\b",question,re.I):
            raise ValueError("Historical mode covers national indices and descriptive changes only. CFPI is unavailable.")
        menu = "\n".join(f"{k} {v[0]} {v[2]} {v[1]}" for k,v in catalog.items())
        geo="Tamil Nadu" if re.search(r"\btamil\s+nadu\b",question,re.I) else "All India"
        sectors=[word for word in ("Rural","Urban","Combined") if re.search(r"\b"+word+r"\b",question,re.I)]
        if len(sectors)>1:
            raise ValueError("Choose one sector per query")
        sector=sectors[0] if sectors else "Combined"
        plan = json.loads(client.generate(PROMPT+f"Selected scope: {geo} {sector}. Latest national CPI month: "+con.execute("SELECT max(month) FROM cpi").fetchone()[0]+"\n"+menu,question,SCHEMA))
        if (not isinstance(plan,dict) or set(plan)!=set(SCHEMA["required"])
                or not all(isinstance(v,str) for v in plan.values())):
            raise ValueError("Invalid plan. Please rephrase.")
        op,code,start,end = (plan[k] for k in ("operation","code","start","end"))
        end = plan["end"] = normalize_month_label(end)
        start = plan["start"] = normalize_month_label(start, end[:4] if re.fullmatch(r"[0-9]{4}-[0-9]{2}", end) else None)
        start=plan["start"]=normalize_dates(op,start,end)
        if op=="clarify":
            raise ValueError("Specify one measure and a month with year. For food, specify Food and beverages or the Food group.")
        if op not in OPS or op=="outside" or code not in catalog:
            raise ValueError("This request is outside the historical catalogue or supported calculations.")
        dates = [start,end] if op=="change" else [end]
        if (any(not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])",d) for d in dates)
                or (op=="change" and start>=end) or (op!="change" and start)):
            raise ValueError("Specify a valid month and year or an increasing date range.")
        if certified_path is not None and (
            (geo, sector) != ("All India", "Combined") or catalog[code][0] != "cpi"
            or op not in {"index", "yoy", "mom", "contribution"}
            or (op == "contribution" and catalog[code][2] != "division")
        ):
            raise ValueError("This operation is outside the certified CPI preview.")
        if details is not None:
            table, name, level = catalog[code][:3]
            details.update(table=table, name=name, level=level, geography=geo, sector=sector)
        if op=="oil_path" and (geo,sector)!=("All India","Combined"):
            raise ValueError("Oil pathways cover national Combined CPI only")
        if op=="oil_path":
            if code!="1204010001" or not re.search(r"\b(crude|oil|petroleum)\b",question,re.I):
                raise ValueError("Only crude petroleum to headline CPI pathways are available.")
            from cpigraph.history_paths import trace, path_verdict, transport_findings
            paths, rows = trace(con, end, graph_access=graph, publication=publication)
            refs = ["Economic transmission links are hypotheses. Final weights are October snapshot basket shares.",
                    "Monthly change correlations, 0–3 month leads. Minimum 24 pairs. No causal estimate."]
            for row in rows:
                r = row["correlation"]
                refs.append(f"{row['link']} · lag {row['lag_months']} · n={row['n_obs']} · "+
                            (row["status"] if r is None else f"r={r:.3f}, adjusted approximate interval [{row['ci_low']:.3f}, {row['ci_high']:.3f}] (exploratory)"))
            refs.extend(dict.fromkeys(f"{r['link']} · {r['source']} · {r['locator']}"
                                      for r in rows if "source" in r))
            if details is not None:
                details["links"] = rows
            findings = transport_findings(rows)
            from cpigraph.decomposition import explain
            try:
                bridge=explain(con,end)
            except ValueError:
                pass
            else:
                transport = next((r for r in bridge["rows"] if r["code"] == "07"), None)
                if transport is not None:
                    if details is not None:
                        details["transport"] = float(transport["delta_pp"])
                    findings.append(f"Transport contributed {transport['delta_pp']:+.4f} pp to the change in headline YoY inflation, including all transport prices.")
                exposure=sum(r["delta_pp"] for r in bridge["rows"] if r["code"] in ("04","07"))
                refs.append(f"Housing and transport combined: {exposure:+.4f} pp of the {bridge['net_pp']:+.4f} pp change. Includes all price movements within both divisions.")
            return f"Through {end}: " + " ".join(findings) + f" Overall: {path_verdict(rows)}. The share attributable to oil is unidentified.",paths,refs,plan
        if re.search(r"\b(cause[ds]?|causal|causation)\b",question,re.I):
            raise ValueError("A descriptive calculation cannot establish causation.")
        table,name,level,parent,weight = catalog[code]
        evidence = []
        rule = (publication or {}).get("yoy") if op == "yoy" and table == "cpi" else None
        if rule:
            from cpigraph.kpi_proposals import published_yoy
            offset, calculator = published_yoy(rule)
            evidence.append("Published YoY rule · " + rule["evidence"]["locator"])
        def index(key,month):
            row = con.execute(f"SELECT idx,file FROM {table} WHERE code=? AND month=?",(key,month)).fetchone()
            if not row or row[0] is None:
                first,last = con.execute(f"SELECT min(month),max(month) FROM {table} WHERE code=? AND idx IS NOT NULL",(key,)).fetchone()
                raise ValueError(f"Missing {key} index for {month}. Available range: {first} to {last}.")
            evidence.append(f"{key} · {month} · {row[0]} · {row[1]}")
            return Decimal(row[0])
        if op=="decomposition":
            if table != "cpi" or (code != "GENERAL" and level != "division"):
                raise ValueError("Choose headline CPI or a weighted CPI division.")
            answer, refs = explain_change(con, geo, sector, code, end, details)
            return answer, [], refs, plan
        if (geo,sector)!=("All India","Combined") or op=="weight" or op=="contribution" and level!="division":
            if table!="cpi":
                raise ValueError("WPI is available at national level only")
            from cpigraph.scoped import calculate
            value,unit,refs=calculate(con,geo,sector,code,end,op, yoy_rule=(offset, calculator) if rule else None)
            if details is not None:
                details.update(scoped_value=float(value), unit=unit)
            places=4 if op=="contribution" else 2
            return f"CPI · {geo} {sector} · {name} · {end} · {value:+.{places}f} {unit}",[name],evidence + refs,plan
        shadow_chain = certified_path(code) if certified_path is not None else None
        current = index(code,end)
        if op=="index":
            result = f"{current} index points"
        else:
            base = start if op=="change" else previous(end,offset if rule else (1 if op=="mom" else 12))
            contribution_parent = shadow_chain[1] if shadow_chain and len(shadow_chain) > 1 else parent
            if op=="contribution" and (level!="division" or contribution_parent!="GENERAL" or not weight):
                raise ValueError("Only CPI divisions have verified headline weights.")
            prior = index(code,base)
            if op=="contribution":
                from cpigraph.engine import contribution_pp
                value = contribution_pp(Decimal(weight),current,prior,index("GENERAL",base))
                result = f"{value:+.4f} percentage points of headline YoY inflation"
                evidence.append(f"Division weight {weight}% · October snapshot")
            else:
                value = calculator(current, prior) if rule else (current/prior-1)*100
                result = f"{value:+.2f}% since {base}"
        path = [name]
        if not graph and table=="cpi" and parents is None:
            path=[r[0] for r in con.execute("""WITH RECURSIVE chain(code,name,parent,depth) AS (
                SELECT code,name,parent,0 FROM category WHERE code=? UNION ALL
                SELECT c.code,c.name,c.parent,depth+1 FROM chain JOIN category c ON c.code=chain.parent)
                SELECT name FROM chain ORDER BY depth""",(code,))]
        while (graph or parents is not None) and parent and shadow_chain is None:
            path.append(catalog[parent][1])
            parent = catalog[parent][3]
        if shadow_chain is not None:
            path = [catalog[node][1] for node in shadow_chain]
        if details is not None:
            details["value"] = float(current if op == "index" else value)
            details["result"] = result
        return f"{table.upper()} · {name} · {end} · {result}",path,evidence,plan

def panel(key, publication=None):
    import streamlit as st
    from cpigraph.gemini import GeminiClient, GeminiError
    st.caption("Ask for an index, YoY inflation, monthly change, change between dates or one division’s YoY contribution. Try “Did crude oil cause headline inflation in October 2026?” Google receives the question and catalogue. One request per submission.")
    q = st.text_input("Historical question",placeholder="What was rice inflation in March 2026?",max_chars=600)
    if st.button("Ask history",type="primary"):
        if not key or not q.strip():
            st.warning("Enter a Gemini key and a question.")
            return
        try:
            answer,path,refs,plan = ask(q,GeminiClient(key), publication=publication)
        except GeminiError as exc:
            st.error(str(exc))
        except (json.JSONDecodeError,sqlite3.Error):
            st.error("Could not read the plan or history database. Check the historical build and retry.")
        except ValueError as exc:
            st.warning(str(exc))
        else:
            st.subheader(answer)
            if plan["operation"]=="oil_path":
                for route in path:
                    st.write(route)
            else:
                st.write(" → ".join(path))
            st.caption("Calculated from rounded indices. CPI base 2024 · WPI base 2022–23. Headline CPI before 2025 uses the linked series.")
            with st.expander("Calculation inputs and plan",expanded=True):
                for ref in refs:
                    st.text(ref)
                st.json(plan)
