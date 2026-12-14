"""Fail closed on missing inputs, wrong geography or mismatched published rates."""
from contextlib import closing
from decimal import Decimal as D
from pathlib import Path
import json
import zipfile
from cpigraph import db
from cpigraph.engine import prev_year,yoy_pct
from cpigraph.importer import import_dir

ROOT=Path(__file__).resolve().parents[3]
REAL=ROOT/"data/real"

def verify():
    checks=json.loads((REAL/"checkvalues.json").read_text())
    required={("All India","GENERAL","2026-09"),("All India","GENERAL","2026-10"),
              ("All India","01","2026-10"),("Tamil Nadu","GENERAL","2026-10")}
    if len(checks)!=4 or {tuple(r[:3]) for r in checks}!=required:
        raise ValueError("Four distinct release checks are required")
    results=[]
    with closing(db.connect()) as conn, zipfile.ZipFile(ROOT/"history/sources.zip") as archive:
        import_dir(conn,REAL)
        for geo,code,month,index,rate in checks:
            key=(geo,"Combined",2024,code)
            values=[]
            for m in (month,prev_year(month)):
                value=db.get_obs(conn,*key,m).index
                if geo=="Tamil Nadu":
                    rows=json.loads((REAL/f"tn-{m[:4]}.json").read_text())["data"]
                    row,=[r for r in rows if r["state"]==geo and r["sector"]=="Combined"
                          and r["division"]=="CPI (General)" and r["code"] is None
                          and r["year"]==m[:4] and r["month"]=="October"
                          and r["series"]=="Current" and str(r["base_year"])=="2024"]
                    source,published=row["index"],row["inflation"]
                else:
                    page=json.loads(archive.read(f"Current-{m}-1.json"))
                    row,=[r for r in page["data"] if r["state"]==geo and r["sector"]=="Combined"
                          and (r["code"] or "GENERAL")==code]
                    source,published=row["index"],row["inflation"]
                if value!=D(source) or (m==month and (value!=D(index) or D(published)!=D(rate))):
                    raise ValueError(f"Source mismatch for {geo} {code} {m}")
                values.append(value)
            calc=yoy_pct(*values)
            if abs(calc-D(rate))>D("0.01"):
                raise ValueError(f"YoY mismatch for {geo} {code} {month}")
            results.append({"Geography":geo,"Series":code,"Month":month,"Index":index,
                            "Published YoY %":rate,"From indices %":f"{calc:.2f}"})
    return results

if __name__=="__main__":
    for row in verify():
        print("PASS",*row.values())
