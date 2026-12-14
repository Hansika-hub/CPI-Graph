"""Published rates read from the archived October release and MoSPI API rows."""
import json
import zipfile
from pathlib import Path
import re
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[2]

def release_table():
    page=PdfReader(ROOT/"data/real/october-release.pdf").pages[0].extract_text()
    header=re.search(r"(\w+), (\d{4}) \(Final\)\s+(\w+), (\d{4}) \(Provisional\)",page)
    if not header:
        raise ValueError("Unrecognized national release table")
    from datetime import datetime
    months=[datetime.strptime(f"{m} {y}","%B %Y").strftime("%Y-%m") for m,y in (header.groups()[:2],header.groups()[2:])]
    rows=re.findall(r"(\(General\)|CFPI)\s+((?:\d+\.\d+\s+){5}\d+\.\d+)",page[header.end():])
    if [r[0] for r in rows]!=["(General)","CFPI"]*2:
        raise ValueError("Unexpected national rate/index rows")
    return {month:(status,{code:(rows[i+2][1].split()[col],rows[i][1].split()[col])
            for i,code in enumerate(("GENERAL","CFPI"))}) for month,status,col in zip(months,("final","provisional"),(2,5))}

TABLE=release_table()
with zipfile.ZipFile(ROOT/"history/sources.zip") as archive:
    FOOD_RATES={}
    for month in TABLE:
        page=json.loads(archive.read(f"Current-{month}-1.json"))
        row,=[r for r in page["data"] if r["code"]=="01" and r["state"]=="All India" and r["sector"]=="Combined"]
        FOOD_RATES[month]=(row["index"],row["inflation"])
