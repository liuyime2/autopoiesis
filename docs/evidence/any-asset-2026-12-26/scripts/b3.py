"""spec.md B3: random equal-weight sets, DEV, daily, from the review's cube. REAL returns."""
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): from lab import *
g=np.random.default_rng(20261226); mk=np.array([R[t,active(t)].mean() for t in range(start,T)])
for n in (10,25,50,100,250):
    y=[]
    for _ in range(1000):
        x=np.empty(T-start); held=None
        for j,t in enumerate(range(start,T)):
            if held is None or G[t]!=G[t-1]:
                a=np.flatnonzero(active(t)); keep=[] if held is None else [h for h in held if h in set(a)]; add=g.choice(np.setdiff1d(a,keep),n-len(keep),replace=False); held=np.r_[np.array(keep,int),add].astype(int)
            x[j]=R[t,held].mean()
        y.append(x.mean()*25200)
    y=np.array(y); print(n,'random names: mean %+.1f%% sd %.1f, 5th %+.1f, 95th %+.1f, market %+.1f, beats market in %.0f%%'%(y.mean(),y.std(),*np.quantile(y,[.05,.95]),mk.mean()*25200,(y>mk.mean()*25200).mean()*100),flush=True)
