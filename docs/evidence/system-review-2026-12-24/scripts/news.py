import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Read-only: Alpaca/Benzinga headlines, newest first from the DEV cutoff, throttled. Window per news_spec.md."""
import json,os,time,requests,sys
env=os.environ
H={'APCA-API-KEY-ID':env['ALPACA_API_KEY'],'APCA-API-SECRET-KEY':env['ALPACA_SECRET_KEY']}
out=sys.argv[1]; end=sys.argv[3]; start=sys.argv[2]; tok=None; n=0; s=requests.Session(); os.umask(0o077)
with open(out,'a') as f:
    while True:
        p=dict(start=start,end=end,limit=50,sort='desc',include_content='false'); 
        if tok: p['page_token']=tok
        t0=time.time()
        try: r=s.get('https://data.alpaca.markets/v1beta1/news',params=p,headers=H,timeout=30)
        except requests.RequestException: time.sleep(5); continue
        if r.status_code==429: time.sleep(20); continue
        if r.status_code!=200: print('HTTP',r.status_code,r.text[:200]); time.sleep(10); continue
        j=r.json()
        for x in j['news']: f.write(json.dumps(dict(id=x['id'],t=x['created_at'],h=x['headline'],s=(x.get('summary') or '')[:300],y=x['symbols']))+'\n')
        n+=len(j['news']); tok=j.get('next_page_token')
        if n%5000<50: print(n,j['news'][-1]['created_at'] if j['news'] else '',flush=True)
        if not tok: break
        time.sleep(max(0,2.8-(time.time()-t0)))
print('done',n)
