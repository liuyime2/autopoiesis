"""C4 of claims_spec.md: fixed equal weights against weights learned from trailing results. REAL Ken French daily portfolios, gross."""
import numpy as np,pandas as pd,contextlib,io
with contextlib.redirect_stdout(io.StringIO()): from e11 import X,FM,FR
from ff import r25
P=pd.DataFrame({'momentum':X['momentum'],'profitability':X['profitability'],'value':X['value'],'reversal':r25.iloc[:,20]}).dropna(); m=(FM-FR).reindex(P.index); Y=P.sub(FR.reindex(P.index),axis=0)
def adj(y,m): return y-(np.cov(y,m)[0,1]/m.var(ddof=1))*m
mon=P.index.to_period('M'); starts=[np.flatnonzero(mon==p)[0] for p in mon.unique()]; V=Y.values; mv=m.values
def learn(yrs,shrink=0.):
    n=int(252*yrs); W=np.full(V.shape,np.nan)
    for a,b in zip(starts,starts[1:]+[len(V)]):
        if a<n: continue
        s=[]
        for j in range(4): e=adj(V[a-n:a,j],mv[a-n:a]); s.append(max(0.,e.mean()/e.std()))
        s=np.array(s); w=s/s.sum() if s.sum()>0 else np.ones(4)/4; W[a:b]=(1-shrink)*w+shrink/4
    return (W*V).sum(1),W
fx=V.mean(1); ev=(P.index>='1968-07')&(P.index<'2026-11')
def cmp(x,i,n=4000,bl=21):
    d=adj(x[i],mv[i])-adj(fx[i],mv[i]); L=len(d); g=np.random.default_rng(20261224); q=np.array([d[((g.integers(0,L,L//bl+1)[:,None]+np.arange(bl))%L).ravel()[:L]].mean() for _ in range(n)]); return d.mean()*25200,np.quantile(q,.025)*25200,np.quantile(q,.975)*25200,2*min((q<=0).mean(),(q>=0).mean())
print(P.index[ev][0].date(),P.index[ev][-1].date(),'sessions',int(ev.sum())); f=adj(fx[ev],mv[ev]); print('fixed equal quarters: alpha %+.2f%%/yr t %.2f'%(f.mean()*25200,f.mean()/f.std()*len(f)**.5))
for nm,y,s in (('PRIMARY 5-year learner',5,0),('3-year learner',3,0),('10-year learner',10,0),('5-year, half shrunk',5,.5)):
    x,W=learn(y,s); i=ev&~np.isnan(x); a=adj(x[i],mv[i]); print(nm.ljust(24),'from',P.index[i][0].date(),'alpha %+.2f%% t %.2f | minus fixed %+.2f%%/yr [%+.2f, %+.2f] p=%.3f | mean largest weight %.2f'%(a.mean()*25200,a.mean()/a.std()*len(a)**.5,*cmp(x,i),np.nanmax(W[i],1).mean()))
