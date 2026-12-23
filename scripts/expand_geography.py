#!/usr/bin/env python3
"""Create an additive, separate CPI archive for expanded geographic and sectoral coverage.
Use the original API, retain raw pages and SHA256/URL provenance. Never overwrite
original observations. Existing query engine and semantic publication stay unchanged.
"""
import argparse
import calendar
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from urllib.parse import urlencode

API = "https://api.mospi.gov.in/api/cpi/getCPIData"
SECTORS = {1: "Rural", 2: "Urban", 3: "Combined"}
HEAD = "GENERAL"

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def month_label(row):
    return f"{row['year']}-{list(calendar.month_name).index(row['month']):02}"

def code_of(row):
    if row.get("code") is None and row.get("division") == "CPI (General)":
        return HEAD
    return row.get("code")

def norm(name):
    return " ".join(name.lower().replace("&", "and").split())

class Collector:
    def __init__(self, folder):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)

    def page(self, state, sector, month, page):
        params = dict(base_year=2024, series="Current", year=month[:4], month_code=int(month[5:]),
                      limit=100, page=page, Format="JSON", sector_code=sector)
        if state is not None:
            params["state_code"] = state
        url = API + "?" + urlencode(params)
        dest = self.folder / f"expanded-{state if state is not None else 'national'}-{sector}-{month}-p{page:03}.json"
        if not dest.exists():
            # Curl uses the operator's network; API is public, optional auth handled in the existing environment.
            temp = dest.with_suffix(".part")
            subprocess.run(["curl", "--fail", "--silent", "--show-error", "--max-time", "45",
                            "--retry", "2", "--retry-delay", "3", url, "-o", str(temp)],
                           check=True, stdout=subprocess.DEVNULL)
            obj = json.loads(temp.read_bytes())
            if not isinstance(obj.get("data"), list):
                raise ValueError(f"{dest.name}: API did not return a data array")
            temp.replace(dest)
        raw = dest.read_bytes()
        obj = json.loads(raw)
        rows = obj.get("data")
        if not isinstance(rows, list):
            raise ValueError(f"{dest.name}: invalid API payload")
        meta = obj.get("meta_data") or {}
        if rows and int(meta.get("page", -1)) != page:
            raise ValueError(f"{dest.name}: mismatched page")
        for row in rows:
            if (str(row["base_year"]), row["series"], month_label(row), row["sector"]) != (
                    "2024", "Current", month, SECTORS[sector]):
                raise ValueError(f"{dest.name}: API returned wrong dimensions")
        dest.with_suffix(".url").write_text(url, encoding="utf-8")
        return dest, obj, sha(dest), url

    def scope(self, state, sector, month, expected_geo=None, full=False, required_codes=()):
        """First page suffices for headline or requested divisions; paginate if required.
        For unfiltered national requests only include the contiguous All India block."""
        pages = []
        name = expected_geo
        seen = {}
        for pn in range(1, 1001):
            path, obj, digest, url = self.page(state, sector, month, pn)
            rows = obj["data"]
            if name is None:
                names = {r["state"] for r in rows}
                if len(names) != 1:
                    if not names:
                        return name, [], "no_rows"
                    raise ValueError(f"State code {state} is not a unique scope: {sorted(names)}")
                name = next(iter(names))
                if name == "All India":
                    raise ValueError(f"State code {state} resolved to national aggregate")
            selected = []
            for r in rows:
                if r["state"] != name:
                    if state is not None:
                        raise ValueError(f"State code {state}: expected {name}, got {r['state']}")
                    continue
                code = code_of(r)
                if code in seen:
                    raise ValueError(f"{name} {sector} {month}: duplicate code {code}")
                seen[code] = True
                selected.append(r)
            if selected:
                pages.append((path, digest, url, selected))
            total = int((obj.get("meta_data") or {}).get("totalPages") or pn)
            end = not rows or pn >= total or (state is None and len(selected) < len(rows))
            done = set(required_codes) <= set(seen)
            if end or (not full and done):
                break
        if not pages:
            return name, [], "no_rows"
        if HEAD not in seen:
            raise ValueError(f"{name} {sector} {month}: no headline row")
        missing = sorted(set(required_codes) - set(seen))
        status = "missing_codes:" + ",".join(missing) if missing else "ok"
        return name, pages, status

def run_collection(collector):
    results, errors, mapping = [], [], {}
    def job(task):
        state, sector, month, geo, full, codes = task
        try:
            name, pages, status = collector.scope(state, sector, month, geo, full, codes)
            return (task, name, pages, status)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            return (task, geo, [], "error:" + str(e))

    def execute(tasks, label):
        print(f"{label}: {len(tasks)} scope/month requests (with caching and pagination)", flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            for task, name, pages, status in pool.map(job, tasks):
                print(f"  {task[2]} {SECTORS[task[1]]} {name or task[0]}: {status}; {sum(len(x[3]) for x in pages)} rows", flush=True)
                if status.startswith("error:"):
                    errors.append({"task": task, "reason": status})
                results.append((task,name,pages,status))
    # Discover actual API names from responses, avoiding reliance on the weight annex
    # state IDs, which demonstrably differ from the API IDs.
    execute([(state,3,"2026-09",None,False,(HEAD,)) for state in range(1,38)], "State/UT discovery and September Combined headlines")
    for task, name, pages, status in results:
        if pages and status == "ok":
            if name in mapping:
                raise RuntimeError(f"Duplicate API geography {name}: {mapping[name]} and {task[0]}")
            mapping[name] = task[0]
    if mapping.get("Tamil Nadu") != 31:
        raise RuntimeError(f"Known Tamil Nadu API code 31 failed verification. Discovered: {mapping}")
    # Geographic rankings/comparisons use all discovered states. Legitimate no-data
    # sectors are recorded separately, never synthesized.
    tasks = [(state,1,"2026-08",name,False,(HEAD,"01")) for name,state in sorted(mapping.items())]
    tasks += [(None,1,f"{year}-08","All India",False,(HEAD,"01")) for year in (2025,2026)]
    # Full urban national basket for food item threshold and colloquial categories.
    tasks += [(None,2,f"{year}-{month:02}","All India",True,()) for year in (2025,2026) for month in (7,8)]
    # Targeted southern history, including year-ago observations for calculable YoY.
    for geo, months in [("Tamil Nadu",range(1,11)),("Kerala",range(5,11)),("Karnataka",range(7,10))]:
        if geo not in mapping:
            errors.append({"task": geo, "reason": "API geography not discovered"})
            continue
        for year in (2025,2026):
            for month in months:
                full = geo in {"Tamil Nadu","Karnataka"} and month in (7,8,9)
                codes = (HEAD,"04.5","07.2.2") if geo == "Kerala" else (HEAD,)
                tasks.append((mapping[geo],3,f"{year}-{month:02}",geo,full,codes))
    execute(tasks, "Geographic and sectoral expansion")
    return results, mapping, errors

def install(source, destination, results):
    """Append only absent scoped keys. Keep original archive values and log changes."""
    if destination.exists():
        raise FileExistsError(f"Use a fresh expanded archive path: {destination}")
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staging = Path(scratch)/"history.sqlite"
        shutil.copy2(source, staging)
        con = sqlite3.connect(staging)
        con.execute("PRAGMA foreign_keys=ON")
        known = {r[0] for r in con.execute("SELECT code FROM category")}
        counts = defaultdict(int)
        conflicts, unknown = [], []
        with con:
            con.execute("""CREATE TABLE IF NOT EXISTS expansion_metadata(
                geography TEXT, sector TEXT, code TEXT, month TEXT, imputation TEXT,
                file TEXT REFERENCES source, PRIMARY KEY (geography,sector,code,month))""")
            for task,name,pages,status in results:
                if not pages:
                    continue
                _,sector,month,_,_,_ = task
                for path,digest,url,rows in pages:
                    con.execute("INSERT OR IGNORE INTO source VALUES (?,?,?)",(path.name,url,digest))
                    check = con.execute("SELECT url,sha256 FROM source WHERE file=?",(path.name,)).fetchone()
                    if check != (url,digest):
                        raise ValueError(f"Source filename collision: {path.name}")
                    con.execute("INSERT OR IGNORE INTO observation_vintage VALUES (?,?,?)",
                                (path.name,digest,"unspecified in source"))
                    for r in rows:
                        code = code_of(r)
                        if code not in known:
                            unknown.append((name,SECTORS[sector],month,code))
                            continue
                        if name == "All India" and sector == 3:
                            continue
                        key = (name,SECTORS[sector],code,month)
                        idx,inf = r.get("index"),r.get("inflation")
                        if idx is not None and (not Decimal(str(idx)).is_finite() or Decimal(str(idx))<=0):
                            raise ValueError(f"Invalid CPI index for {key}")
                        if inf is not None and not Decimal(str(inf)).is_finite():
                            raise ValueError(f"Invalid inflation for {key}")
                        vals = tuple(None if v is None else str(v) for v in (idx,inf))
                        old = con.execute("SELECT idx,inflation FROM scoped_index WHERE geography=? AND sector=? AND code=? AND month=?",key).fetchone()
                        if old:
                            if old != vals:
                                conflicts.append({"key":key,"original":old,"download":vals,"source":path.name})
                            counts["existing_keys_preserved"] += 1
                            continue
                        con.execute("INSERT INTO scoped_index VALUES (?,?,?,?,?,?,?)",(*key,*vals,path.name))
                        con.execute("INSERT INTO expansion_metadata VALUES (?,?,?,?,?,?)",(*key,r.get("imputation"),path.name))
                        counts["new_observations"] += 1
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk = con.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or fk:
            raise RuntimeError(f"SQLite check failed: {integrity}, {len(fk)} foreign-key violations")
        coverage = con.execute("""SELECT geography,sector,COUNT(DISTINCT month),MIN(month),MAX(month),COUNT(DISTINCT code),COUNT(*)
                                   FROM all_cpi GROUP BY geography,sector ORDER BY geography,sector""").fetchall()
        # Confirm the original semantic tables and source observations were preserved.
        con.execute("ATTACH DATABASE ? AS original",(str(source),))
        original_scoped = con.execute("SELECT COUNT(*) FROM original.scoped_index").fetchone()[0]
        unchanged_scoped = con.execute("SELECT COUNT(*) FROM (SELECT * FROM original.scoped_index INTERSECT SELECT * FROM main.scoped_index)").fetchone()[0]
        if original_scoped != unchanged_scoped:
            raise RuntimeError("Original scoped observations changed")
        for table in ["category","cpi","wpi","basket_weight","measure_rule"]:
            if con.execute(f"SELECT COUNT(*) FROM (SELECT * FROM main.{table} EXCEPT SELECT * FROM original.{table})").fetchone()[0] or con.execute(f"SELECT COUNT(*) FROM (SELECT * FROM original.{table} EXCEPT SELECT * FROM main.{table})").fetchone()[0]:
                raise RuntimeError(f"Original {table} changed")
        con.close()
        shutil.move(staging,destination)
    return dict(counts),coverage,conflicts,unknown

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, help="Reuse prior downloaded pages in a fresh output directory")
    args = parser.parse_args()
    source = args.repo.expanduser().resolve()/"history/history.sqlite"
    out = args.output_dir.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    destination = out/"expanded-history.sqlite"
    if destination.exists():
        raise SystemExit("Expanded archive already exists. Use a fresh output directory to avoid overwrites.")
    before = sha(source)
    results,mapping,errors = run_collection(Collector(args.raw_dir.expanduser().resolve() if args.raw_dir else out/"raw"))
    if sha(source) != before:
        raise RuntimeError("Original snapshot changed during collection")
    counts,coverage,conflicts,unknown = install(source,destination,results)
    # Cross-check against the existing official weights workbook without treating
    # workbook state codes as API state codes.
    import openpyxl
    workbook = openpyxl.load_workbook(args.repo.expanduser().resolve()/"data/real/Annex_5.3.xlsx", read_only=True, data_only=True)
    expected_names = sorted({str(row[1]) for row in workbook["5.3d"].iter_rows(min_row=5,values_only=True) if row[0] is not None})
    workbook.close()
    unmatched_names = [n for n in expected_names if norm(n) not in {norm(v) for v in mapping}]
    con = sqlite3.connect(destination.resolve().as_uri()+"?mode=ro", uri=True)
    keys = {
        "state_headline_september_combined": con.execute("SELECT geography FROM all_cpi WHERE sector='Combined' AND code='GENERAL' AND month='2026-09' AND geography<>'All India' AND inflation IS NOT NULL ORDER BY geography").fetchall(),
        "state_food_august_rural": con.execute("SELECT geography FROM all_cpi WHERE sector='Rural' AND code='01' AND month='2026-08' AND geography<>'All India' AND idx IS NOT NULL ORDER BY geography").fetchall(),
        "tamil_nadu_combined_headline_2026": con.execute("SELECT month FROM all_cpi WHERE geography='Tamil Nadu' AND sector='Combined' AND code='GENERAL' AND month BETWEEN '2026-01' AND '2026-10' AND idx IS NOT NULL ORDER BY month").fetchall(),
    }
    con.close()
    manifest = {"scope":"Additive geographic and sectoral expansion, base 2024 Current series through October 2026",
                "source_sha256":before,"expanded_sha256":sha(destination),"discovered_geographies":mapping,
                "expected_names_from_weight_workbook":expected_names,"unmatched_weight_workbook_names":unmatched_names,
                "coverage_checks":{k:[x[0] for x in v] for k,v in keys.items()},
                "counts":counts,"coverage":[dict(zip(["geography","sector","months","first","last","distinct_codes","rows"],c)) for c in coverage],
                "requests":[{"task":task,"geography":name,"status":status,"rows":sum(len(p[3]) for p in pages)} for task,name,pages,status in results],
                "fetch_errors":errors,"preserved_original_conflicts":conflicts,"unknown_codes_not_ingested":unknown,
                "note":"New data fetched after original snapshot; publication vintage unspecified. The original values and ontology are unchanged. Coverage is targeted and must be checked for gaps."}
    (out/"expansion_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({"discovered_states_ut":len(mapping),"unmatched_weight_workbook_names":len(unmatched_names),"coverage_checks_counts":{k:len(v) for k,v in keys.items()},"counts":counts,"fetch_errors":len(errors),"vintage_conflicts_preserved":len(conflicts),"unknown_codes":len(unknown),"database":str(destination)},indent=2))
    if errors:
        print("Some scopes failed. Inspect expansion_manifest.json before interpreting coverage.",flush=True)

if __name__=="__main__": main()
