"""Descriptive: what market exposure itself has paid, against T-bills. REAL Ken French market and T-bill returns; no strategy, no choice."""
import numpy as np,pandas as pd; from ff import mkt as M,rf as F
e=(M-F).dropna()
for a,b in (('1926','2026'),('1963-07','2026'),('2000','2026')): x=e[a:b]; print(a,b,'premium over bills %+.1f%%/yr t %.2f'%(x.mean()*25200,x.mean()/x.std()*len(x)**.5))
for beta in (.17,.4,.6,1.):
    r=beta*M+(1-beta)*F; r=r.dropna(); c=(1+r).cumprod(); cf=(1+F.reindex(r.index)).cumprod(); o=[]
    for y in (1,3,5,10): n=252*y; g=c/c.shift(n); h=cf/cf.shift(n); g,h=g.dropna(),h.dropna(); o.append('%dy: loses money %.0f%%, trails bills %.0f%%, worst %+.0f%%'%(y,(g<1).mean()*100,(g<h).mean()*100,(g.min()-1)*100))
    n=len(r); z=r['2000':]; k=(1+z).cumprod(); print('beta %.2f since 1926 CAGR %.1f%% DD %.0f%% | since 2000 CAGR %.1f%% DD %.0f%% | '%(beta,(c.iloc[-1]**(252/n)-1)*100,(c/c.cummax()-1).min()*100,(k.iloc[-1]**(252/len(z))-1)*100,(k/k.cummax()-1).min()*100)+'; '.join(o))
