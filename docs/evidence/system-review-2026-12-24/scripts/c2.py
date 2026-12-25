"""C2 of claims_spec.md: what common metrics say about agents that have no skill. REAL DEV returns, random agents."""
from sim import *; import pandas as pd; from ff import mkt as FM
dts=pd.to_datetime(cal[start:]); M=FM.reindex(dts).fillna(0).values; g=np.random.default_rng(20261224); N=T-start; W=72; st0=np.arange(0,N-W,21)
def wk(redraw):
    x=np.zeros(N); w=np.zeros(K)
    for i,t in enumerate(range(start,T)):
        c=0.
        if (i%5==0 if redraw else i%W==0): n=np.zeros(K); n[g.choice(np.flatnonzero(memb[t]),50,replace=False)]=.3/50; c=np.abs(n-w).sum()*1e-3; w=n
        r=w@R[t]; x[i]=r-c; w=w*(1+R[t])/(1+r)
    return x
def judge(x):
    o=[]
    for s in st0:
        a,m=x[s:s+W],M[s:s+W]; b=np.cov(a,m)[0,1]/m.var(ddof=1); e=a-b*m; o.append((np.prod(1+a)-1>np.prod(1+m)-1,np.prod(1+m)<1,e.mean()/(e.std(ddof=2))*W**.5,b))
    return o
for nm,re in (('random, redrawn weekly',True),('random, held',False)):
    A=np.array([q for _ in range(200) for q in judge(wk(re))],float); f=A[:,1]==1; print(nm.ljust(24),'windows %d (falling %.0f%%) | raw "ahead of the market": falling %.1f%%, rising %.1f%% | corrected t>2: %.1f%% | mean beta %.2f'%(len(A),f.mean()*100,A[f,0].mean()*100,A[~f,0].mean()*100,(A[:,2]>2).mean()*100,A[:,3].mean()))
sh=[];n=0
for _ in range(2000):
    t=g.integers(start,T-5); e=np.flatnonzero(memb[t]); a=g.choice(e,50,replace=False); ga=(np.prod(1+R[t:t+5][:,a],0)-1).sum()/50; b=g.choice(np.flatnonzero(memb[t+4]),50,replace=False); keep=np.isin(a,b); sold=(np.prod(1+R[t:t+5][:,a],0)-1)[~keep].sum()/50; sh.append((ga,sold))
sh=np.array(sh); print('handover: seller booking moves %.1f%% of A\'s |gain| to B (mean over 2,000 random handovers); opener booking moves 0%%'%(100*np.abs(sh[:,1]).sum()/np.abs(sh[:,0]).sum()))
v=[]
for _ in range(20000):
    t=g.integers(start,T-1); s=g.choice(np.flatnonzero(memb[t])); v.append((M[t-start],-R[t,s]*1e4))
v=np.array(v); print('random veto of a BUY: value per blocked trade %+.1f bps on falling days, %+.1f bps on rising days, %+.1f bps over all days'%(v[v[:,0]<0,1].mean(),v[v[:,0]>=0,1].mean(),v[:,1].mean()))
