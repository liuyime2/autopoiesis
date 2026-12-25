import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
from lab import *; from ff import st,mkt as FM,rf as FR,m25,d10,op
import pandas as pd
dts=pd.to_datetime(cal[start:]); 
def vs(x,name):
    s=st(pd.Series(x,index=dts)); print(name.ljust(26),' '.join(f'{q}={v:+.2f}' if q in('Sh','beta','t_alpha') else f'{q}={v:+6.1%}' for q,v in s.items()))
print('--- DEV 2021-08..2025-10 against the cap-weighted US market (what "beat SPY" means)')
vs(FM.reindex(dts).fillna(0).values,'market')
b,x,to,h=run(V7,fill='open'); vs(b,'EW top-500'); vs(x,'v7')
b,y,_,_=run(V7,fill='open',weight='iv'); vs(y,'v7 inv-vol'); b,m,_,_=run({'mom':1},fill='open'); vs(m,'mom only')
for f in ('mom D10 VW','OP'): vs((d10.iloc[:,9] if 'mom' in f else op.iloc[:,24]).reindex(dts).fillna(0).values,'FF '+f)
# leveraged / fund contamination: names that are funds, by a crude price rule: known list from held names
bad=[s for s in ('TQQQ','SOXL','UPRO','SPXL','TECL','TNA','FNGU','NVDL','TSLL','MUU','LABU','YINN','NAIL','UDOW','QLD','SSO','USD','ROM','BITX','CONL','MSTU','MSTX','FAS','ERX','GUSH','BOIL','UCO','SQQQ','SOXS','SPXU','SPXS','UVXY','VXX','TZA','SVXY','SVIX','SDS','QID','SH','PSQ','NUGT','JNUG') if s in si]
q=np.zeros(N,bool); q[[si[s] for s in bad]]=True; evm=mem.any(0); print('leveraged/inverse funds ever members:',[s for s in bad if evm[si[s]]])
w=np.array(h); print('mean weight in them %.2f%%'%(w[:,q].sum(1).mean()*100)); g=(w*R[start:]).sum(0)*1; o=np.argsort(-g)
print('gross contribution by name (sum of daily w*r):',[(syms[i],round(g[i]*100,1)) for i in o[:15]],'total',round(g.sum()*100,1))
b2,x2,to2,_=run(V7,fill='open',exclude=q); print('v7 ex-leveraged',summ(b2,x2,to2)); 
# concentration: drop the best 10 contributors ex post (a stress, not a strategy)
q2=q.copy(); q2[o[:10]]=True; print('v7 ex top-10 winners',summ(*run(V7,fill='open',exclude=q2)[:3]))
# by calendar year
for yr in ('2021','2022','2023','2024','2025'):
    k=np.array([c.startswith(yr) for c in cal[start:]]); print(yr,'v7 %+.1f%% EW %+.1f%% mkt %+.1f%%'%tuple(100*(np.prod(1+a[k])-1) for a in (x,b,FM.reindex(dts).fillna(0).values)))
np.savez(S+'/v7_dev.npz',b=b,x=x,y=y,m=m)
