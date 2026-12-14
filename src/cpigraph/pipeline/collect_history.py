"""Archive the All India Combined block for each CPI release month."""
import json,subprocess,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from cpigraph.pipeline.fetch_cpi import API
RAW=Path('history/raw')
WPI='https://eaindustry.nic.in/indx_download_2223/wpi_monthly_index_202611.xlsx'
def fetch(url,path):
    if not path.exists():
        tmp=path.with_suffix('.part')
        subprocess.run(['curl','-fsSL','--max-time','40','--retry','2',url,'-o',str(tmp)],check=True)
        if path.suffix=='.json':
            obj=json.loads(tmp.read_bytes())
            if not isinstance(obj.get('data'),list):
                raise ValueError(str(obj)[:180])
        tmp.replace(path)
    return path.read_bytes()

def month(key):
    series,y,m=key
    prefix=f'{series}-{y}-{m:02}'
    try:
        n=0
        for page in range(1,10):
            url=API+'?'+urlencode(dict(base_year=2024,series=series,year=y,month_code=m,limit=100,page=page,Format='JSON',sector_code=3))
            path=RAW/f'{prefix}-{page}.json'
            obj=json.loads(fetch(url,path))
            path.with_suffix('.url').write_text(url)
            rows=obj['data']
            keep=[r for r in rows if r['state']=='All India' and r['sector']=='Combined']
            n+=len(keep)
            if len(keep)<len(rows) or not rows or page>=obj.get('meta_data',{}).get('totalPages',9):
                if not n:
                    raise ValueError('Release has no matching national observations')
                print(prefix,n,flush=True)
                return
            time.sleep(.2)
        raise ValueError('No end of national block')
    except Exception as e:
        print(prefix,'ERROR',e,flush=True)
        return prefix

def collect(end, workbook):
    RAW.mkdir(exist_ok=True,parents=True)
    # A new workbook URL must never reuse the previous release's cached file.
    from tempfile import TemporaryDirectory
    import openpyxl
    with TemporaryDirectory(dir=RAW) as tmp:
        path=Path(tmp)/"wpi.xlsx"
        fetch(workbook,path)
        book=openpyxl.load_workbook(path,read_only=True)
        book.close()
        path.replace(RAW/"wpi.xlsx")
        (RAW/"wpi.url").write_text(workbook)
    months=[('Current',y,m) for y in range(2025,int(end[:4])+1) for m in range(1,13)
            if f'{y}-{m:02}'<=end]
    with ThreadPoolExecutor(6) as pool:
        errors=list(pool.map(month,months))

    if any(errors):
        raise RuntimeError(f"Retry missing months: {list(filter(None,errors))}")

def back():
    for page in (1,2):
        url=API+'?'+urlencode(dict(base_year=2024,series='Back',limit=100,page=page,Format='JSON',sector_code=3))
        path=RAW/f'historical-{page}.json'
        obj=json.loads(fetch(url,path))
        path.with_suffix('.url').write_text(url)
        print('Back series page',page,len(obj['data']))
        if page>=obj['meta_data']['totalPages']: break

if __name__=='__main__':
    import argparse
    from datetime import date
    parser=argparse.ArgumentParser()
    parser.add_argument("--through",required=True)
    parser.add_argument("--wpi-url",default=WPI)
    args=parser.parse_args()
    date.fromisoformat(args.through+"-01")
    collect(args.through,args.wpi_url)
    back()
