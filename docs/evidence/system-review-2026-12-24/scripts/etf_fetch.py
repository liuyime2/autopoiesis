"""etf_spec.md: daily bars up to 2025-10-31, read only."""
import os,json,sys,time,requests
LAB=os.environ.get('LAB','runtime/lab'); H={'APCA-API-KEY-ID':os.environ['ALPACA_API_KEY'],'APCA-API-SECRET-KEY':os.environ['ALPACA_SECRET_KEY']}; out={}
for s in 'SPY MTUM QUAL VLUE SPMO SPHQ RPV JMOM JQUA JVAL'.split():
    b=[];tok=None
    while True:
        p=dict(timeframe='1Day',start='2013-01-01',end='2025-10-31',adjustment='all',feed='sip',limit=10000)
        if tok: p['page_token']=tok
        r=requests.get(f'https://data.alpaca.markets/v2/stocks/{s}/bars',params=p,headers=H,timeout=60)
        if r.status_code!=200: sys.exit(f'{s} HTTP {r.status_code} {r.text[:200]}')
        j=r.json(); b+=j.get('bars') or []; tok=j.get('next_page_token'); time.sleep(.4)
        if not tok: break
    out[s]=[(x['t'][:10],x['c']) for x in b]; print(s,len(b),b[0]['t'][:10] if b else '',b[-1]['t'][:10] if b else '')
os.umask(0o077); json.dump(out,open(LAB+'/etf.json','w'))
