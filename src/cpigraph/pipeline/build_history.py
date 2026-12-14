"""Compile the fixed October 2026 historical edition. Run from the project root."""
import calendar,csv,json,hashlib,sqlite3,tempfile
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
import networkx as nx
import openpyxl
from cpigraph.pipeline.collect_history import RAW,WPI
from cpigraph.fuel import RETAIL_ROUTES, diagnostic

OUT=RAW.parent
# A clean checkout reads the archived inputs directly without expanding 313 files.
import os
import zipfile
if os.getenv("CPI_HISTORY_RAW"):
    RAW=Path(os.environ["CPI_HISTORY_RAW"])
elif (OUT/"sources.zip").is_file():
    RAW=zipfile.Path(OUT/"sources.zip")
LEVELS=['division','group','class','sub_class','item']
MONTHS=sorted({p.name[8:15] for p in RAW.iterdir() if p.name.startswith("Current-") and p.name.endswith("-1.json")})
from cpigraph.history_qa import previous
from cpigraph.engine import contribution_pp, DEFAULT_TOL_INDEX, DEFAULT_TOL_PP
if not MONTHS or any(previous(b,1)!=a for a,b in zip(MONTHS,MONTHS[1:])):
    raise ValueError("Current CPI pages must cover consecutive months")
def require(ok,reason):
    if not ok: raise ValueError(reason)

def category(row):
    code=row['code']
    if code is None:
        require(row['division']=='CPI (General)','Unexpected aggregate')
        return 'GENERAL','headline','CPI (General)',None
    parts=code.split('.')
    depth={1:0,2:1,3:2,4:3,6:4}[len(parts)]
    level=LEVELS[depth]
    require(row[level] and not any(row.get(k) for k in LEVELS[depth+1:]),code)
    return code,level,row[level].strip(),'.'.join(parts[:depth]) or 'GENERAL'

def cpi():
    nodes,obs,files={}, {}, {}
    def load(p,series):
        raw=p.read_bytes()
        files[p.name]=((RAW/Path(p.name).with_suffix('.url').name).read_text(),hashlib.sha256(raw).hexdigest())
        obj=json.loads(raw)
        require(obj['meta_data']['page']==int(Path(p.name).stem.split('-')[-1]),p)
        foreign=False
        for row in obj['data']:
            if row['state']!='All India' or row['sector']!='Combined':
                foreign=True
                continue
            require(not foreign,'Unsorted national block')
            month=f"{row['year']}-{list(calendar.month_name).index(row['month']):02}"
            require(row['series']==series and str(row['base_year'])=='2024',p)
            code,kind,name,parent=category(row)
            if series=='Current':
                require(month==Path(p.name).stem[8:15],p)
            else:
                require(code=='GENERAL' and '2013-01'<=month<='2024-12',p)
            node=(kind,name,parent)
            require(nodes.setdefault(code,node)==node,(code,nodes[code],node))
            require((code,month) not in obs,(code,month))
            val=row['index']
            require(val is None or (D(val).is_finite() and D(val)>0),(code,month,val))
            obs[code,month]=(val,row['inflation'],row.get('imputation'),series,p.name)
        return foreign or obj['meta_data']['page']==obj['meta_data']['totalPages']
    for i in (1,2):load(RAW/f'historical-{i}.json','Back')
    require(len(obs)==144,'Incomplete back series')
    for month in MONTHS:
        for i in range(1,1+sum(1 for p in RAW.iterdir() if p.name.startswith(f"Current-{month}-") and p.name.endswith(".json"))):
            if load(RAW/f'Current-{month}-{i}.json','Current'): break
        else: raise ValueError(month)
        codes={c for c,m in obs if m==month}
        if month==MONTHS[0]:
            expected_codes=codes
        require(codes==expected_codes and 'GENERAL' in codes,month+' basket changed or incomplete; review classification before combining editions')
    return nodes,obs,files


def wpi(files):
    p=RAW/'wpi.xlsx'
    files[p.name]=(((RAW/'wpi.url').read_text().strip() if (RAW/'wpi.url').is_file() else WPI),hashlib.sha256(p.read_bytes()).hexdigest())
    from io import BytesIO
    book=openpyxl.load_workbook(BytesIO(p.read_bytes()),read_only=True,data_only=True)
    select={'1204010001':'Crude Petroleum','1200000000':'II FUEL & POWER','1204000000':'(D). CRUDE PETROLEUM & NATURAL GAS'}
    select.update({"1202010001":"Liquefied Petroleum Gas (LPG)","1202010002":"Petrol","1202010005":"High Speed Diesel (HSD)"})
    it=iter(book.active.values)
    months=[datetime.strptime(x,'%b-%y').strftime('%Y-%m') for x in next(it)[4:]]
    require(months and all(previous(b,1)==a for a,b in zip(months,months[1:])),'Wrong WPI vintage')
    result={}
    for i,row in enumerate(it,2):
        code=str(row[2])
        if code in select:
            require(row[1].strip()==select[code] and code not in result,code)
            result[code]=(row[1].strip(),i,dict(zip(months,map(str,row[4:]))))
    book.close()
    require(set(select)==set(result),'Missing WPI rows')
    return result

def hierarchy(nodes,weights):
    g=nx.DiGraph()
    for code,(kind,name,parent) in nodes.items():
        g.add_node(code,level=kind,name=name)
        if parent:
            require(parent in nodes,(code,parent))
            g.add_edge(code,parent,relation='part_of',**({'weight_pct':weights[code]} if code in weights else {}))
    require(nx.is_arborescence(g.reverse()) and g.out_degree('GENERAL')==0,'Invalid tree')
    return g

def build():
    nodes,obs,files=cpi()
    wholesale=wpi(files)
    with open('snapshots/october/weights.csv') as f:
        weights={r['category_code']:r['weight'] for r in csv.DictReader(f)}
    require(sum(map(D,weights.values()))==100 and set(weights)=={k for k,v in nodes.items() if v[0]=='division'},'Weights')
    g=hierarchy(nodes,weights)
    def value(c,m):return D(obs[c,m][0])
    audit=[]
    for m in MONTHS:
        h=value('GENERAL',m)
        rebuilt=sum(D(w)*value(c,m) for c,w in weights.items())/100
        row=dict(month=m,headline=str(h),rebuilt=str(rebuilt),index_error=str(rebuilt-h),residual_pp=None)
        require(abs(rebuilt-h)<=DEFAULT_TOL_INDEX,row)
        prev=previous(m,12)
        if prev in MONTHS:
            base=value('GENERAL',prev)
            contributions=sum(contribution_pp(D(w),value(c,m),value(c,prev),base) for c,w in weights.items())
            error=contributions-100*(h-base)/base
            require(abs(error)<=DEFAULT_TOL_PP,row)
            row['residual_pp']=str(error)
        audit.append(row)
    fuel=wholesale['1200000000'][2]
    routes={'crude_to_fuel':(wholesale['1204010001'][2],fuel)}
    for code in ['04','07']:
        routes['fuel_to_'+code]=(fuel,{m:obs[code,m][0] for m in MONTHS})
    for label,source,target in RETAIL_ROUTES:
        routes[label]=(wholesale[source][2],{m:obs[target,m][0] for m in MONTHS})
    checks={k:[diagnostic(x,y,i) for i in range(4)] for k,(x,y) in routes.items()}
    report=dict(scope='All India Combined',cpi_base=2024,wpi_base='2022-23',levels=Counter(v[0] for v in nodes.values()),
        cpi_rows=len(obs),missing_indices=sum(v[0] is None for v in obs.values()),wpi_rows=sum(len(v[2]) for v in wholesale.values()),
        diagnostics=checks,months=audit)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        t=Path(tmp)
        conn=sqlite3.connect(t/'history.sqlite')
        conn.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE source(file TEXT PRIMARY KEY,url TEXT,sha256 TEXT);
        CREATE TABLE category(code TEXT PRIMARY KEY,level TEXT,name TEXT,parent TEXT REFERENCES category DEFERRABLE INITIALLY DEFERRED,weight_pct TEXT);
        CREATE TABLE cpi(code TEXT REFERENCES category,month TEXT,idx TEXT,inflation TEXT,imputation TEXT,series TEXT,file TEXT REFERENCES source,PRIMARY KEY(code,month));
        CREATE TABLE wpi(code TEXT,name TEXT,sheet_row INTEGER,month TEXT,idx TEXT,file TEXT REFERENCES source,PRIMARY KEY(code,month));
        """)
        with conn:
            conn.executemany('INSERT INTO source VALUES (?,?,?)',[(p,*v) for p,v in files.items()])
            conn.executemany('INSERT INTO category VALUES (?,?,?,?,?)',[(c,*v,weights.get(c)) for c,v in nodes.items()])
            conn.executemany('INSERT INTO cpi VALUES (?,?,?,?,?,?,?)',[(*k,*v) for k,v in obs.items()])
            conn.executemany('INSERT INTO wpi VALUES (?,?,?,?,?,?)',[(c,n,i,m,v,'wpi.xlsx') for c,(n,i,x) in wholesale.items() for m,v in x.items()])
        from cpigraph.scoped import install, record_vintages
        with conn:
            install(conn)
            record_vintages(conn)
            # Audit every complete national item basket against the independent headline.
            for month in MONTHS:
                values=conn.execute("""SELECT w.pct,c.idx FROM cpi c JOIN category k USING(code)
                    LEFT JOIN basket_weight w ON w.code=c.code AND w.geography='All India' AND w.sector='Combined'
                    WHERE c.month=? AND k.level='item'""",(month,)).fetchall()
                require(values and all(w is not None for w,_ in values),"Item missing from weight annex")
                if all(idx is not None for _,idx in values):
                    require(abs(sum(D(w) for w,_ in values)-100)<D(".000001"),"Item weight total")
                    rebuilt=sum(D(w)*D(idx) for w,idx in values)/100
                    require(abs(rebuilt-value("GENERAL",month))<=DEFAULT_TOL_INDEX,f"Item reconstruction {month}")
            conn.execute("CREATE TABLE build_audit(report TEXT NOT NULL)")
            conn.execute("INSERT INTO build_audit VALUES (?)",(json.dumps(report),))
        conn.close()
        nx.write_graphml(g,t/'basket.graphml')
        (t/'audit.json').write_text(json.dumps(report,indent=2))
        for p in t.iterdir():p.replace(OUT/p.name)
    print(report['levels'],len(obs),report['missing_indices'],checks)
if __name__=='__main__':build()
