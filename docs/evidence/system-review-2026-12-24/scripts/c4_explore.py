"""EXPLORATORY, after C4's result was seen: where does the learner's lead come from? Gross unless stated."""
import contextlib,io,numpy as np
with contextlib.redirect_stdout(io.StringIO()): import c4; from c4 import *
names=list(P); x,W=learn(5)
print('mean learned weight by period'); 
for a,b in (('1968-08','1999-12'),('2000-01','2026-10')): i=(P.index>=a)&(P.index<=b+'-31'); print('  ',a,b,dict(zip(names,np.nanmean(W[i],0).round(2)))); print('     4 sources: learner minus fixed %+.2f%%/yr [%+.2f, %+.2f] p=%.3f'%cmp(x,i&~np.isnan(x)))
c4.V=V[:,:3]
def learn3(yrs):
    n=int(252*yrs); W=np.full((len(V),3),np.nan)
    for a,b in zip(starts,starts[1:]+[len(V)]):
        if a<n: continue
        s=np.array([max(0.,(lambda e:e.mean()/e.std())(adj(V[a-n:a,j],mv[a-n:a]))) for j in range(3)]); W[a:b]=s/s.sum() if s.sum()>0 else np.ones(3)/3
    return (W*V[:,:3]).sum(1),W
x3,W3=learn3(5); f3=V[:,:3].mean(1)
def cmpf(x,f,i,n=4000,bl=21): d=adj(x[i],mv[i])-adj(f[i],mv[i]); L=len(d); g=np.random.default_rng(20261224); q=np.array([d[((g.integers(0,L,L//bl+1)[:,None]+np.arange(bl))%L).ravel()[:L]].mean() for _ in range(n)]); return d.mean()*25200,np.quantile(q,.025)*25200,np.quantile(q,.975)*25200,2*min((q<=0).mean(),(q>=0).mean())
for a,b in (('1968-08','2026-10'),('1968-08','1999-12'),('2000-01','2026-10')): i=(P.index>=a)&(P.index<=b+'-31')&~np.isnan(x3); z=adj(x3[i],mv[i]); y=adj(f3[i],mv[i]); print('without reversal',a,b,'learner alpha %+.2f%% (t %.2f), fixed %+.2f%% (t %.2f), difference %+.2f [%+.2f, %+.2f] p=%.3f'%(z.mean()*25200,z.mean()/z.std()*len(z)**.5,y.mean()*25200,y.mean()/y.std()*len(y)**.5,*cmpf(x3,f3,i)))
to=np.abs(np.diff(W3[~np.isnan(W3).any(1)],axis=0)).sum(1).sum()/2/(~np.isnan(W3).any(1)).sum()*252; print('extra one-way turnover from changing weights, 3 sources: %.2f a year'%to)
