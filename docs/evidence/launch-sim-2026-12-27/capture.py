# Read-only capture of the real account and market data. Sends no order.
import json, sys, time
from autopoiesis.config import AgentConfig
from autopoiesis.broker_client import make_client
out=sys.argv[1]; c=AgentConfig.from_env(); t=make_client(c)
def raw(x): return x._raw
def retry(f,n=6):
    for i in range(n):
        try: return f()
        except Exception as e:
            if i==n-1: raise
            time.sleep(10)
d={'account':raw(t.get_account()),'positions':[raw(p) for p in t.list_positions()],'open_orders':[raw(o) for o in t.list_orders(status='open',limit=500)],
   'calendar':[ {k:str(v) for k,v in raw(x).items()} for x in t.get_calendar(start='2026-12-24',end='2027-01-15')]}
for k in ('account_number','id'): d['account'].pop(k,None)
assets=retry(lambda:t.list_assets(status='active',asset_class='us_equity'))
d['assets']=[{k:a._raw.get(k) for k in('symbol','class','exchange','status','tradable','name','marginable','shortable','easy_to_borrow','fractionable')} for a in assets]
gw=lambda p,q: retry(lambda:t.data_get(p,q,api_version='v1beta1'))
d['most']=gw('/screener/stocks/most-actives',{'by':'volume','top':60}); d['movers']=gw('/screener/stocks/movers',{'top':40})
syms=set(c.symbols)|set(c.bill_symbols)|{'VTI','ITOT','QQQ','MSFT','AAPL','NVDA','TLT','GLD'}|{p['symbol'] for p in d['positions']}
acts=[x['symbol'] for x in d['most']['most_actives']]+[x['symbol'] for k in('gainers','losers') for x in d['movers'][k]]
allsy=sorted(syms|{a for a in acts if a.isalpha()})
tr=retry(lambda:t.get_latest_trades(allsy)); qu=retry(lambda:t.get_latest_quotes(allsy))
d['trade']={s:float(v._raw.get('p') if hasattr(v,'_raw') else v.p) for s,v in tr.items()}
d['quote']={s:(v._raw.get('bp'),v._raw.get('ap')) for s,v in qu.items()}
bars={}
for s in sorted(syms):
    f=retry(lambda:t.get_bars(s,'1Day','2015-07-01','2026-12-26',adjustment='all').df)
    bars[s]=[[i.isoformat(),*(float(r[k]) for k in('open','high','low','close','volume'))] for i,r in f.iterrows()]; time.sleep(.4)
d['bars']=bars
json.dump(d,open(out,'w'))
print(len(d['positions']),'positions; open orders',len(d['open_orders']),'; trades',len(d['trade']),'; bars',len(bars),'; equity',d['account']['equity'],'cash',d['account']['cash'],'last_equity',d['account']['last_equity'],'bp',d['account']['buying_power'])
print(d['calendar'][:8]); print('no price:',[s for s in syms if s not in d['trade']])
