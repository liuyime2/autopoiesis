"""What the live target builder really traded: v7's residual factors with the market return set to 0 before the last session. DEV, 10 bps a dollar, five weekday phases."""
from v8 import *; import v8 as V; import sim
def feats(t):
    r=R[t-252:t]; r1=r.copy(); r1[-1]-=MKT[t-1]; s63=np.maximum(1e-6,r1[-63:].std(0)); s21=np.maximum(1e-6,r1[-21:].std(0)); return r1[:-21].sum(0)/s63,-r1[-1]/s21,-r1[-5:].sum(0)/s21
i={n:names.index(n) for n in('mom','imom','rev1','rev5')}; c0=cube; c1=cube.copy()
for t in range(start,T):
    e=np.flatnonzero(elig[t])
    for n,v in zip(('imom','rev1','rev5'),feats(t)): o=e[np.lexsort((e,v[e]))]; c1[t,o,i[n]]=np.arange(len(o))/max(1,len(o)-1)
ov=[]; W={}
for nm,c in (('registered',c0),('as traded',c1)):
    sim.cube=c; xs=[v8(phase=p,target=None) for p in range(5)]; W[nm]=sum(x for x,_,_ in xs)/5; line(nm,W[nm],np.concatenate([e for _,e,_ in xs]),np.mean([q for *_,q in xs],0)); sc=score(V7W); W[nm+'s']=sc
for t in range(start,T,5):
    e=np.flatnonzero(elig[t]); a=set(e[np.argsort(-W['registereds'][t,e])[:50]]); b=set(e[np.argsort(-W['as tradeds'][t,e])[:50]]); ov.append(len(a&b))
print('names in common of 50: mean %.1f min %d'%(np.mean(ov),min(ov))); d=W['as traded']-W['registered']; p,lo,hi=boot(d.values); print('as traded minus registered %+.1f%%/yr p=%.2f CI [%+.1f,%+.1f]'%(d.mean()*25200,p,lo*100,hi*100))
