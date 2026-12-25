import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Is the vol target a plateau or a lucky number? Is v7's alpha robust to who judges it?"""
from sim import *; import pandas as pd; from ff import mkt as FM,rf as FR,d10,st; import e3; from e3 import vt
dts=pd.to_datetime(cal[start:]); M=FM.reindex(dts).fillna(0); r=FR.reindex(dts); r=r.fillna(r.mean()); x=pd.Series(sim(score(V7W))[1],dts); m=d10.iloc[:,9]
print('target x lookback: Sharpe / CAGR / DD.  DEV v7 | 1963-2020 momentum decile'); 
for t in (.12,.15,.18,.21,.25):
    row=[]
    for n in (21,42,63,126):
        e3.rf=r; a=st(vt(x,t,n)[0],M); e3.rf=FR; b=st(vt(m,t,n)[0]['1963-07':'2020-06'],FM['1963-07':'2020-06']); row.append('%.2f/%.0f%%/%.0f%% | %.2f/%.0f%%/%.0f%%'%(a['Sh'],a['cagr']*100,a['DD']*100,b['Sh'],b['cagr']*100,b['DD']*100))
    print('%.0f%%'%(t*100),'   '.join(row))
print('no target: DEV %.2f/%.0f%%/%.0f%%'%tuple(v*k for v,k in zip([st(x,M)[q] for q in('Sh','cagr','DD')],(1,100,100))),'| 1963-2020 %.2f/%.0f%%/%.0f%%'%tuple(v*k for v,k in zip([st(m['1963-07':'2020-06'],FM['1963-07':'2020-06'])[q] for q in('Sh','cagr','DD')],(1,100,100))))
# paired test of the Sharpe difference, stationary-ish blocks of 21, on the long history
def dsh(a,b,rf,n=4000,bl=21):
    a=(a-rf).dropna().values; b=(b-rf).dropna().values; L=len(a); g=np.random.default_rng(1); ix=(g.integers(0,L,(n,L//bl+1))[:,:,None]+np.arange(bl))%L; ix=ix.reshape(n,-1)[:,:L]; s=lambda z:z.mean(-1)/z.std(-1)*252**.5; d=np.array([s(a[i])-s(b[i]) for i in ix]); return s(a)-s(b),np.quantile(d,.025),np.quantile(d,.975),2*min((d<=0).mean(),(d>=0).mean())
e3.rf=FR
for A,B in (('1963-07','1999-12'),('2000-01','2020-06'),('1963-07','2020-06')): v=vt(m,.18)[0]; print(A,B,'Sharpe gain from 18%% vol target %+.2f CI [%+.2f,%+.2f] p=%.3f'%dsh(v[A:B],m[A:B],FR[A:B]))
e3.rf=r; print('DEV Sharpe gain on v7 %+.2f CI [%+.2f,%+.2f] p=%.3f'%dsh(vt(x,.18)[0],x,r)); print('DEV v7 vol18 vs market Sharpe %+.2f CI [%+.2f,%+.2f] p=%.3f'%dsh(vt(x,.18)[0],M,r))
# how long must the forward test run to confirm an edge of this size?
from math import ceil
for ir in (1.0,.7,.5,.3): print('true IR',ir,'-> years for 80%% power, one-sided 5%%: %.1f'%((1.645+.842)**2/ir**2))
