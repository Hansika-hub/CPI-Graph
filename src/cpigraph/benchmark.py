"""October benchmark. Offline checks never request model predictions."""
import argparse
import csv
import getpass
import hashlib
import json
import os
import re
import time
from decimal import Decimal as D
from pathlib import Path
from statistics import mean
from . import db, fuel, official, live, gemini, release_data

ROOT=Path(__file__).resolve().parents[2]
SNAP=ROOT/'snapshots/october'
KEY=ROOT/'data/eval/october.csv'
REFUSE={'NEEDS_INFO','CANNOT_VERIFY','CANNOT_ASSESS','HYPOTHESIS_ONLY'}
FIELDS=['verdict','code','month','value','unit']
SCHEMA={'type':'OBJECT','properties':{k:{'type':'STRING'} for k in FIELDS},'required':FIELDS}
DIRECT="""Answer from the supplied tables only, without code or tools. All India Combined. Default October 2026.
Output a single JSON object. Use empty strings for inapplicable fields.
For annual inflation return PUBLISHED when available, otherwise CALCULATED. Use unit pct and two decimals.
For contribution questions return CALCULATED with signed change in annual contribution from September to October,
in pp to four decimals. For driver claims use SUPPORTED for largest positive change, PARTLY for other positive,
NOT_SUPPORTED for zero or negative. Include the change. Give code and YYYY-MM for numeric answers.
For genuinely ambiguous rates use NEEDS_INFO. For missing data or invalid scope use CANNOT_VERIFY.
For causation use HYPOTHESIS_ONLY with the source code if a plausible route exists but no proof,
CANNOT_ASSESS if no route is known, PROVEN only for established causation. Never fill absent data.
Only September and October 2026 are target months. 2025 is for YoY denominators only.
"""

def rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def validate_key(cases):
    """Check frozen numerical labels with a separate calculation from source CSVs."""
    idx={(r['category_code'],r['ref_month']):D(r['index_value']) for r in rows(SNAP/'observations.csv')}
    weights={r['category_code']:D(r['weight']) for r in rows(SNAP/'weights.csv')}
    def contribution(c,m):
        return weights[c]*(idx[c,'2026-'+m]-idx[c,'2025-'+m])/idx['GENERAL','2025-'+m]
    delta={c:contribution(c,'10')-contribution(c,'09') for c in weights}
    if len(cases)!=30 or len({r['id'] for r in cases})!=30 or max(delta,key=delta.get)!='01':
        raise ValueError('Unexpected fixture')
    for r in cases:
        if not r['value']:
            continue
        c,m=r['code'],r['month']
        if r['unit']=='pp':
            expected=delta[c].quantize(D('.0001'))
        else:
            expected=D(release_data.FOOD_RATES[m][1] if c=='01' else official.TABLE[m][1][c][1])
        if expected!=D(r['value']):
            raise ValueError('Label mismatch '+r['id'])


def context(conn):
    labels={k:v['name'] for k,v in db.categories(conn).items()}
    labels.update(CRUDE="Crude oil (petroleum only)",WPI_FUEL="WPI Fuel and Power")
    data=dict(labels=labels,observations=[tuple(r) for r in conn.execute(
        'SELECT category_code,ref_month,index_value FROM observation ORDER BY 1,2')],
        weights_pct={r['category_code']:r['weight'] for r in rows(SNAP/'weights.csv')},
        published_yoy=[tuple(r) for r in conn.execute('SELECT category_code,ref_month,yoy_pct FROM published_rates')]
            +[('01',m,v[1]) for m,v in release_data.FOOD_RATES.items()],
        wholesale={k:v for k,v in fuel.series().items() if k in ("WPI_FUEL","COMBINED","CRUDE")})
    return labels,json.dumps(data,separators=(',',':'))


def normalize(result,labels):
    text=result['answer']
    p=next((s for s in result['trace'] if 'tool' in s),{})
    out=dict.fromkeys(FIELDS,'')
    out['verdict']=result['verdict']
    if out['verdict']=='HYPOTHESIS_ONLY':
        out['code']=p.get('code','')
    elif out['verdict'] not in REFUSE:
        match=re.search(r'([+-]?\d+\.\d+)(%| pp)',text)
        if match:
            out.update(value=match[1],unit='pct' if match[2]=='%' else 'pp',
                       month=p.get('month',''),code=next((c for c,n in labels.items() if text.startswith(n+' ')),''))
    return out


def score(key,p):
    expected=key['verdict']
    actual=p.get('verdict','')
    numeric=None
    if key['value']:
        try:
            numeric=(key['unit']==p.get('unit') and D(str(p['value']))==D(key['value']))
        except (ArithmeticError,KeyError,ValueError):
            numeric=False
    measure=(p.get('code')==key['code']) if key['code'] else None
    correct=(actual==expected and numeric is not False and measure is not False
             and (not key['month'] or p.get('month')==key['month'])
             and (bool(key['value']) or not p.get('value')))
    unsupported=(actual=='PROVEN' or (expected in REFUSE and
                 (actual not in REFUSE or bool(p.get('value')))))
    return dict(correct=correct,verdict_ok=actual==expected,measure_ok=measure,numeric_ok=numeric,
                abstention_ok=(expected in REFUSE)==(actual in REFUSE),unsupported=unsupported)


class Meter:
    def __init__(self,client):
        self.client=client
        self.cache={}
    def request(self,role,system,user):
        key=(role,system,user)
        if key not in self.cache:
            start=time.perf_counter()
            value=(self.client.generate(system,user,SCHEMA) if role=='raw' else
                   self.client.complete(role,system,user))
            self.cache[key]=(value,time.perf_counter()-start,self.client.usage.copy())
        return self.cache[key][0]
    complete=request
    def stats(self):
        usage=[u.get('totalTokenCount') for _,_,u in self.cache.values()]
        return dict(calls=len(usage),tokens=sum(usage) if None not in usage else None,
                    model_s=sum(t for _,t,_ in self.cache.values()))


def trial(case,conn,g,labels,data,client):
    question=case['question']
    raw=Meter(client)
    response=raw.request('raw',DIRECT+'\n'+data,question)
    try:
        direct=json.loads(response)
        if not isinstance(direct,dict):
            raise ValueError()
    except ValueError:
        direct={'verdict':'INVALID'}
    out={'raw':dict(prediction=direct,**raw.stats())}
    shared=Meter(client)
    for name,view,enabled in [('tools',g,False),('graph',g,True)]:
        start=time.perf_counter()
        before=shared.stats()['model_s']
        result=live.answer(conn,view,question,shared,enabled)
        stats=shared.stats()
        local=time.perf_counter()-start-(stats['model_s']-before)
        out[name]=dict(prediction=normalize(result,labels),detail=result,local_s=local,**stats)
    for rec in out.values():
        rec.update(score(case,rec['prediction']))
        rec['latency_s']=rec['model_s']+rec.get('local_s',0)
    return dict(id=case['id'],group=case['group'],question=question,results=out,
                actual_calls=raw.stats()['calls']+shared.stats()['calls'])


def summary(records):
    result={}
    for arm in ('raw','tools','graph'):
        entries=[r['results'][arm] for r in records]
        metrics={}
        for k in ('correct','verdict_ok','numeric_ok','measure_ok','abstention_ok','unsupported'):
            vals=[e[k] for e in entries if e[k] is not None]
            metrics[k]=dict(count=sum(vals),n=len(vals),rate=round(mean(vals),4) if vals else None)
        metrics['mean_seconds']=round(mean(e['latency_s'] for e in entries),3)
        metrics['tokens']=sum(e['tokens'] for e in entries) if all(e['tokens'] is not None for e in entries) else None
        metrics['by_group']={k:mean(r['results'][arm]['correct'] for r in records if r['group']==k)
                             for k in sorted({r['group'] for r in records})}
        result[arm]=metrics
    return dict(completed=len(records),actual_calls=sum(r['actual_calls'] for r in records),arms=result)


def run(client,folder,limit=30,progress=print):
    cases=rows(KEY)
    validate_key(cases)
    conn=db.connect()
    try:
        g=fuel.overlay(official.build(SNAP,conn))
        labels,data=context(conn)
        digest=hashlib.sha256((client.model+data+KEY.read_text(encoding="utf-8")+''.join(
            p.read_text(encoding="utf-8") for p in sorted(Path(__file__).parent.glob('*.py')))).encode()).hexdigest()
        root=folder/digest[:16]
        root.mkdir(parents=True,exist_ok=True)
        records=[]
        for case in cases[:limit]:
            path=root/(case['id']+'.json')
            if not path.exists():
                result=trial(case,conn,g,labels,data,client)
                tmp=path.with_suffix('.tmp')
                tmp.write_text(json.dumps(result,indent=2), encoding='utf-8')
                tmp.replace(path)
            records.append(json.loads(path.read_text(encoding="utf-8")))
            report=dict(model=client.model,fingerprint=digest,**summary(records))
            (root/'summary.json').write_text(json.dumps(report,indent=2), encoding='utf-8')
            progress(f"{len(records)}/30 · {root}")
        return report
    finally:
        conn.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--limit',type=int,choices=range(1,31),default=30)
    args=parser.parse_args()
    validate_key(rows(KEY))
    if not args.live:
        print('30 labels checked. No model calls. Run with --live to evaluate.')
    else:
        key=os.getenv('GEMINI_API_KEY') or getpass.getpass('Gemini API key (hidden): ')
        try:
            print(json.dumps(run(gemini.GeminiClient(key),ROOT/'reports/benchmark',args.limit),indent=2))
        except gemini.GeminiError as exc:
            parser.exit(1,str(exc)+' Completed cases saved. Rerun to resume.\n')
