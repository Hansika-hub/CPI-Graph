"""Save scoped CPI release pages. Keep the source response and request URL together."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from cpigraph.pipeline.collect_history import fetch
from cpigraph.pipeline.fetch_cpi import API

FOLDER=Path(__file__).resolve().parents[3]/"data/scopes"

def collect(args):
    state,sector,month=args
    params=dict(base_year=2024,series="Current",year=month[:4],month_code=int(month[5:]),
                limit=100,page=1,Format="JSON",sector_code=sector)
    if state:
        params["state_code"]=state
    url=API+"?"+urlencode(params)
    file=FOLDER/f"{state or 'national'}-{sector}-{month}.json"
    fetch(url,file)
    file.with_suffix(".url").write_text(url)

if __name__=="__main__":
    import argparse
    from datetime import date
    parser=argparse.ArgumentParser()
    parser.add_argument("months",nargs="+")
    months=parser.parse_args().months
    for m in months: date.fromisoformat(m+"-01")
    FOLDER.mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(collect,[(state,s,m) for state in (None,31) for s in (1,2,3)
                               if state or s!=3 for m in months]))
