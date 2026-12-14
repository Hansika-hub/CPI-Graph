"""CPI measure capabilities and scope-specific accounting weights."""
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from hashlib import sha256
import calendar
import json
import openpyxl
from cpigraph.engine import contribution_pp, prev_year, yoy_pct

ROOT=Path(__file__).resolve().parents[2]
WEIGHT_URL="https://www.mospi.gov.in/uploads/documents/documents/1769670019171-Annex_5.3.xlsx"
MEASURES=(("index","index points",0,False),("yoy","percent",12,False),
          ("mom","percent",1,False),("contribution","percentage points",12,True),
          ("weight","percent of scoped basket",0,True))

def install(con):
    workbook=ROOT/"data/real/Annex_5.3.xlsx"
    book=openpyxl.load_workbook(workbook,read_only=True,data_only=True)
    weights=defaultdict(D)
    for state_id,state,sector,_,item,subclass,_,klass,_,group,_,division,_,mass,_ in book["5.3d"].iter_rows(min_row=5,values_only=True):
        if state_id is None:
            continue
        sector={"1":"Rural","2":"Urban"}[sector]
        for geo in ("All India",state) if state=="Tamil Nadu" else ("All India",):
            for area in ("Combined",sector):
                for code in ("GENERAL",division,group,klass,subclass,item):
                    weights[geo,area,code]+=D(str(mass))
    divisions={name:D(str(w)) for name,_,_,w in book["5.3a"].iter_rows(min_row=7,values_only=True) if w is not None}
    for code,name in con.execute("SELECT code,name FROM category WHERE level='division'"):
        if abs(weights["All India","Combined",code]-divisions[name])>D(".000001"):
            raise ValueError(f"Item shares disagree with division annex for {code}")
    book.close()
    con.executescript("""
      CREATE TABLE measure_rule(operation TEXT PRIMARY KEY,unit TEXT,months_back INTEGER,needs_weight INTEGER);
      CREATE TABLE basket_weight(geography TEXT,sector TEXT,code TEXT,pct TEXT,source TEXT,PRIMARY KEY(geography,sector,code));
      CREATE TABLE scoped_index(geography TEXT,sector TEXT,code TEXT,month TEXT,idx TEXT,inflation TEXT,file TEXT REFERENCES source,PRIMARY KEY(geography,sector,code,month));
      CREATE TABLE observation_vintage(file TEXT PRIMARY KEY REFERENCES source,file_sha256 TEXT NOT NULL,release_status TEXT NOT NULL);
      CREATE VIEW all_cpi AS SELECT 'All India' geography,'Combined' sector,code,month,idx,inflation,file FROM cpi UNION ALL SELECT * FROM scoped_index;
    """)
    con.executemany("INSERT INTO measure_rule VALUES (?,?,?,?)",MEASURES)
    con.execute("INSERT INTO source VALUES (?,?,?)",(workbook.name,WEIGHT_URL,sha256(workbook.read_bytes()).hexdigest()))
    con.executemany("INSERT INTO basket_weight VALUES (?,?,?,?,?)",[(g,s,c,str(100*w/weights[g,s,"GENERAL"]),workbook.name) for (g,s,c),w in weights.items()])
    for p in sorted((ROOT/"data/scopes").glob("*.json")):
        state,sector,year,month=p.stem.split("-")
        scope=("Tamil Nadu" if state=="31" else "All India",{"1":"Rural","2":"Urban","3":"Combined"}[sector])
        obj=json.loads(p.read_bytes())
        kept=[]
        for r in obj["data"]:
            if (r["state"],r["sector"])!=scope:
                continue
            if (str(r["base_year"]),r["series"],r["year"],r["month"])!=("2024","Current",year,calendar.month_name[int(month)]):
                raise ValueError(f"Wrong release dimensions in {p.name}")
            code=r["code"] or "GENERAL"
            kept.append((*scope,code,year+"-"+month,r["index"],r["inflation"],p.name))
        if not any(row[2]=="GENERAL" for row in kept):
            raise ValueError(f"Missing scoped headline in {p.name}")
        con.execute("INSERT INTO source VALUES (?,?,?)",(p.name,p.with_suffix(".url").read_text(),sha256(p.read_bytes()).hexdigest()))
        con.executemany("INSERT INTO scoped_index VALUES (?,?,?,?,?,?,?)",kept)


def record_vintages(con):
    # The API pages do not guarantee a publication status. Preserve that distinction.
    con.execute("""INSERT INTO observation_vintage
        SELECT file,sha256,'unspecified in source' FROM source""")
    con.execute("UPDATE observation_vintage SET release_status='published methodology' WHERE file=?",
                ("Annex_5.3.xlsx",))


def calculate(con,geo,sector,code,month,operation, *, yoy_rule=None):
    from cpigraph.history_qa import previous
    rule=con.execute("SELECT unit,months_back,needs_weight FROM measure_rule WHERE operation=?",(operation,)).fetchone()
    if not rule:
        raise ValueError("Unsupported scoped operation")
    unit,offset,needs_weight=rule
    if yoy_rule is not None:
        offset, calculator = yoy_rule
    else:
        calculator = yoy_pct
    refs=[]
    args=(geo,sector,code)
    if needs_weight:
        row=con.execute("SELECT pct,source FROM basket_weight WHERE geography=? AND sector=? AND code=?",args).fetchone()
        if not row or code=="GENERAL" and operation=="contribution":
            raise ValueError("No eligible additive component in this basket")
        w=D(row[0])
        refs.append(f"{geo} {sector} · weight {w:.6f}% · {row[1]} sheet 5.3d")
        if operation=="weight":
            return w,unit,refs
    def idx(k,m):
        row=con.execute("SELECT idx,file FROM all_cpi WHERE geography=? AND sector=? AND code=? AND month=?",(*args[:2],k,m)).fetchone()
        if not row or row[0] is None:
            raise ValueError(f"Missing {geo} {sector} {k} observation for {m}")
        refs.append(f"{k} · {m} · {row[0]} · {row[1]}")
        return D(row[0])
    value=idx(code,month)
    if offset:
        prior=previous(month,offset)
        base=idx(code,prior)
        value=contribution_pp(w,value,base,idx("GENERAL",prior)) if needs_weight else calculator(value,base)
    return value,unit,refs


def division_bridge(con,geo,sector,end):
    from cpigraph.history_qa import previous
    start=previous(end,1)
    delta=calculate(con,geo,sector,"GENERAL",end,"yoy")[0]-calculate(con,geo,sector,"GENERAL",start,"yoy")[0]
    rows=[]
    for code,name in con.execute("SELECT code,name FROM category WHERE level='division'"):
        a=calculate(con,geo,sector,code,start,"contribution")[0]
        b=calculate(con,geo,sector,code,end,"contribution")[0]
        rows.append(dict(code=code,division=name,delta_pp=b-a))
    residual=delta-sum(r["delta_pp"] for r in rows)
    if abs(residual)>D(".04"):
        raise ValueError(f"Scoped division changes do not reconcile: {residual:+.4f} pp")
    return delta,residual,sorted(rows,key=lambda r:-r["delta_pp"])
