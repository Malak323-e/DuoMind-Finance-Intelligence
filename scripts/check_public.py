import httpx,json,time,re,hashlib
from pathlib import Path
import os,sys
root=Path(__file__).resolve().parents[1]
o=root/".validation-temp"
w=o
(o/"exports").mkdir(parents=True,exist_ok=True)
os.environ.update(DUOMIND_PROFILE="public",DUOMIND_CORPUS_MODE="frozen",DUOMIND_ALLOWED_ORIGINS="https://demo.example.org",DUOMIND_FINANCIAL_WRITING="python")
sys.path.insert(0,str(root/"backend"))
from fastapi.testclient import TestClient
from main import app
c=TestClient(app,base_url="http://testserver/api/",headers={"Origin":"https://demo.example.org"})
c.__enter__()
rows=[]
def check(url,data=None,params=None,label=None):
 t=time.monotonic()
 r=c.request('GET' if data is None else 'POST',url,json=data,params=params)
 name=label or url.rsplit('/',1)[-1]
 row=dict(url=url,code=r.status_code,ms=round(1000*(time.monotonic()-t)),bytes=len(r.content),case=name,sha256=hashlib.sha256(r.content).hexdigest())
 if 'application/json' in r.headers['content-type']:
  x=r.json()
  (w/(name+'.json')).write_bytes(r.content)
  if isinstance(x,dict):
   row['status']=x.get('status')
   row['fields']=list(x)
   if 'agent_trace' in x:row['trace']=x['agent_trace']
   if 'results' in x and 'plan' in x:row['tools']=[z.get('tool') for z in x['results']]
 elif r.is_success:
  (o/'exports'/(name.replace('-pdf','.pdf') if '-' in name else 'selection.'+name)).write_bytes(r.content)
  row['report']=r.headers.get('x-duomind-report-status')
  row['attachment']='attachment' in r.headers.get('content-disposition','')
 rows.append(row)
 print(name,row['code'],row.get('status'),row.get('report'),flush=True)
 (o/'api.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
pair=dict(bank_a='JPM',bank_b='BAC')
annual=dict(**pair,year=2025)
hist=dict(**pair,metric='total_assets',start_year=2020,end_year=2025)
single=dict(bank='JPM',year=2025)
for route in ['health','research/index/status','research/corpus','analyst/status']:
 check(route,label=route.replace('/','-'))
for key,val in {'compare-banks':annual,'history':hist,'quarterly':dict(**annual,quarter=2),'quarterly/availability':single,'quarterly/published-ratios':dict(**single,quarter=2),'quarterly/history':hist,'advanced':annual,'regulatory':annual,'quality/reconciliation':dict(bank='BAC',year=2024),'ratio-coverage':{}}.items():
 check('finance/'+key,params=val,label=key.replace('/','-'))
check('indicators/nim-cet1',params={'year':2025})
check('analyst/ask',dict(question='Total assets JPM 2025',**single,include_research=False),label='analyst')
for key,q in [('assistant','Compare les actifs de JPM et BAC en 2025'),('ambigu','Analyse cette banque'),('absence','Quel est le ROA publié de BAC au Q2 2025 ?')]:
 check('assistant/ask',dict(question=q,research_mode='documentary'),label=key)
for key in ['quarterly/search','explore','ask','agents/ask']:
 v=dict(question='What does JPM report about liquidity risk in 2025?',**single)
 if key.startswith('quarterly'):v.update(quarter=2,question='liquidity risk')
 check('research/'+key,v,label=key.replace('/','-'))
body=dict(view='snapshot',banks=['JPM','BAC'],year=2025,metrics=['total_assets','net_income'],language='fr')
check('insights/financial',body)
for fmt in ['xlsx','csv','full-pdf','global-pdf','ai-pdf']:
 check('insights/exports/'+fmt,body)
for url,data in [('assistant/ask',{'question':'x'*5000}),('research/ask',{'question':'Credit risk','year':2019}),('insights/financial',dict(body,override='not_authorized')),('research/quarterly/search',dict(question='risk',**single,quarter=5)),('analyst/ask',dict(question='Total assets',bank='INVALID'))]:
 check(url,data,label='negative-'+url.replace('/','-'))
for origin in ['https://demo.example.org','https://outside.invalid']:
 r=c.options('assistant/ask',headers={'Origin':origin,'Access-Control-Request-Method':'POST'})
 print('CORS',origin,r.status_code,r.headers.get('access-control-allow-origin'))
 assert (r.status_code,r.headers.get('access-control-allow-origin'))==((200,origin) if origin=='https://demo.example.org' else (400,None))

c.__exit__(None,None,None)
assert all(r["code"]==200 for r in rows if not r["case"].startswith("negative")),[(r["case"],r["code"]) for r in rows if r["code"]!=200]
assert len([r for r in rows if r["case"].startswith("negative") and r["code"]==422])==5
