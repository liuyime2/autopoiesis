import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import numpy as np; S=LAB; z=np.load(S+'/cube.npz'); cube,elig,memb,R,names,start=z['cube'],z['elig'],z['memb'],z['R'],list(z['names']),int(z['start']); T=len(R)
def fwd(t,h): return R[t:t+h].sum(0)
h=5; D=range(start,T-h); IC=np.zeros((len(D),len(names)))
for a,t in enumerate(D):
    e=np.flatnonzero(elig[t]); y=fwd(t,h)[e]; y=y.argsort().argsort()/len(e)-.5; c=cube[t,e]-cube[t,e].mean(0); IC[a]=(c*y[:,None]).mean(0)/(c.std(0)*y.std()+1e-12)
np.save(S+'/ic.npy',IC); n=len(IC); q=n//2
print('5-day rank IC, HAC-ish t (block 5)'); 
for j,k in enumerate(names):
    b=IC[:n//21*21,j].reshape(-1,21).mean(1); print(k.ljust(9),'IC %+.4f t=%+.2f H1 %+.4f H2 %+.4f'%(IC[:,j].mean(),b.mean()/b.std(ddof=1)*len(b)**.5,IC[:q,j].mean(),IC[q:,j].mean()))
c=np.corrcoef(IC.T); print('IC corr with mom',dict(zip(names,c[0].round(2))))
