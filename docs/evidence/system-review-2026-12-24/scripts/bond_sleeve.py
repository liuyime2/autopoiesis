"""Descriptive: what the account's unmanaged TLT adds to 40% stocks. REAL adjusted bars, 2016-01..2025-10; no choice is made on returns."""
import sys,numpy as np,pandas as pd; sys.path[:0]=['src','tools']
from datetime import date; from fetch_replay_bars import client_from_env
c=client_from_env(); P={}
for s in ('SPY','TLT','BIL'):
    b=c.get_bars(s,'1Day','2016-01-04','2025-10-31',adjustment='all',feed='sip',limit=10000); P[s]=pd.Series({pd.Timestamp(x.t).date():float(x.c) for x in b})
R=pd.DataFrame(P).dropna().pct_change().dropna(); print('sessions',len(R),R.index[0],R.index[-1])
# weights are today's account: stocks at the chosen 0.40, TLT at 0.192 or in bills; daily rebalance, before cost
for n,w in {'0.40 stocks, rest bills':(.4,0,.6),'0.40 stocks, 0.192 TLT, rest bills':(.4,.192,.408)}.items():
    for a,z in (('2016','2025'),('2016','2020'),('2021','2025')):
        r=(R*np.array(w)).sum(axis=1); r=r[[a<=str(d.year)<=z for d in r.index]]; k=(1+r).cumprod(); k0=np.r_[1,k.values]
        print('%-36s %s-%s %5.1f%%/yr vol %4.1f%% worst fall %5.1f%%'%(n,a,z,(k.iloc[-1]**(252/len(r))-1)*100,r.std()*252**.5*100,(k0/np.maximum.accumulate(k0)-1).min()*100))
t=(1+R.TLT).cumprod(); print('TLT alone: %.1f%%/yr, worst fall %.0f%%; correlation with SPY %.2f (2016-2020), %.2f (2021-2025)'%((t.iloc[-1]**(252/len(t))-1)*100,(t/t.cummax()-1).min()*100,*[R[[a<=str(d.year)<=z for d in R.index]].corr().loc['SPY','TLT'] for a,z in (('2016','2020'),('2021','2025'))]))
