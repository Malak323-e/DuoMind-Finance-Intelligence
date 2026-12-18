"""DuoMind stage 54: 50 cases, separate checkpoint, existing scoring protocol."""
import argparse
import time
from datetime import datetime, timezone
import json
from pathlib import Path
from collections import Counter
from benchmark_delivery import measure, reference, save, ROOT
from evaluate_finalization import DOCUMENTARY_STRATEGIES

CASES = []
def add(group, question, banks=(), year=2025, metric=None, topic=None):
    CASES.append((group, question, banks, year, metric, topic))

for b,y,m in [('JPM',2025,'assets'),('BAC',2024,'assets'),('GS',2023,'assets'),('C',2025,'liabilities'),('MS',2024,'liabilities'),('JPM',2020,'liabilities'),('BAC',2021,'liabilities'),('GS',2022,'liabilities'),('C',2023,'assets'),('MS',2025,'assets')]:
    add('financial',f'Total {m} {b} {y}',(b,),y,'total_'+m)
for a,b,y,m in [('JPM','BAC',2025,'assets'),('GS','MS',2024,'assets'),('C','BAC',2023,'assets'),('JPM','GS',2021,'assets'),('BAC','MS',2020,'liabilities'),('C','GS',2022,'liabilities'),('JPM','C',2024,'liabilities'),('GS','BAC',2025,'liabilities'),('MS','JPM',2023,'assets'),('C','MS',2021,'assets')]:
    add('comparison',f'Compare total {m} of {a} and {b} in {y}',(a,b),y,'total_'+m)
for b,y,t in [('JPM',2025,'credit risk'),('BAC',2024,'liquidity risk'),('GS',2023,'market risk'),('C',2025,'credit risk'),('MS',2021,'liquidity risk'),('WFC',2022,'credit risk'),('GS',2024,'liquidity risk'),('C',2023,'operational risk'),('BAC',2020,'market risk'),('MS',2022,'market risk')]:
    add('documentary',f'What does {b} report about {t} in {y}?',(b,),y,None,t)
for a,b,y,t in [('JPM','BAC',2025,'credit risk'),('GS','MS',2024,'market risk'),('C','BAC',2023,'liquidity risk'),('JPM','C',2020,'credit risk'),('BAC','GS',2021,'market risk'),('MS','JPM',2022,'liquidity risk'),('C','MS',2024,'credit risk'),('GS','JPM',2023,'market risk'),('BAC','MS',2025,'liquidity risk'),('C','GS',2021,'credit risk')]:
    add('mixed',f'Compare total assets and {t} of {a} and {b} in {y}',(a,b),y,'total_assets',t)
for q in ['Que dit le rapport ?', 'Compare les deux banques', 'Total assets JPM 2030', 'Total assets BAC 2018', 'Total assets GS 2027', 'Risque de crédit BAC Q4 2025', 'Total assets MS 2031', 'Total liabilities C 2019', 'Total assets Morgan 2025', 'Compare total assets in 2025']:
    add('ambiguity',q)

RUNS = {(i,s):c for i,c in enumerate(CASES,1) for s in (DOCUMENTARY_STRATEGIES if c[0]=='documentary' else ('assistant_documentary',))}
PROTOCOL='stage54-v1'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--preflight',action='store_true')
    p.add_argument('--limit',type=int,default=80)
    p.add_argument('--output',type=Path,default=ROOT/'preuves-etape54'/'benchmark-50.json')
    args=p.parse_args()
    print('Cases:',dict(Counter(c[0] for c in CASES)), 'Runs:',len(RUNS))
    if args.preflight:
        failures=[]
        for b,y,m in sorted({(b,c[3],c[4]) for c in CASES if c[4] for b in c[2]}):
            try: reference(b,y,m); print('REFERENCE OK',b,y,m)
            except Exception as e: failures.append((b,y,m,str(e))); print('REFERENCE ERROR',failures[-1])
        print('Reference failures:',len(failures))
        raise SystemExit(bool(failures))
    dest=args.output.resolve()
    if args.limit<1 or dest.suffix!='.json' or not dest.is_relative_to((ROOT/'preuves-etape54').resolve()): p.error('Use positive limit and JSON inside preuves-etape54')
    dest.parent.mkdir(parents=True,exist_ok=True)
    rows=json.loads(dest.read_text(encoding='utf8')) if dest.exists() else []
    done=set()
    for r in rows:
        key=(r['case'],r['strategy'])
        if key in done or key not in RUNS or r.get('protocol')!=PROTOCOL or r['question']!=RUNS[key][1]: p.error('Incompatible checkpoint')
        done.add(key)
    for (i,s),c in [(k,v) for k,v in RUNS.items() if k not in done][:args.limit]:
        start=time.perf_counter()
        try: result=measure(c,s)
        except Exception as e: result={'status':'error','error':type(e).__name__,'error_detail':str(e),'success':False}
        rows.append({'protocol':PROTOCOL,'case':i,'group':c[0],'question':c[1],'strategy':s,'recorded_at_utc':datetime.now(timezone.utc).isoformat(),'ms':round(1000*(time.perf_counter()-start)),**result})
        save(rows,dest)
        print(i,s,result['status'],flush=True)
    print(f'{len(rows)}/{len(RUNS)} executions recorded')
if __name__=='__main__': main()
