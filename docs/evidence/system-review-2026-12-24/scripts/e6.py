import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
from sim import *
F=len(names); h=5; IC=np.full((T,F),np.nan)   # IC[t] uses returns t..t+4, so it is known only from t+5 on
for t in range(start,T-h):
    e=np.flatnonzero(elig[t]); y=R[t:t+h].sum(0)[e]; y=y.argsort().argsort().astype(float); y-=y.mean(); c=cube[t,e]-cube[t,e].mean(0); IC[t]=(c*y[:,None]).mean(0)/(c.std(0)*y.std()+1e-12)
prior=np.array([V7W.get(n,0.) for n in names]); prior/=prior.sum(); eq=np.ones(F)/F
def adaptive(win,shrink,pool,pri):
    W=np.zeros((T,F)); mask=np.array([n in pool for n in names])
    for t in range(start,T):
        a=IC[max(start,t-win-h):t-h+1]; a=a[~np.isnan(a).any(1)]
        if len(a)<63: W[t]=pri; continue
        w=np.clip(a.mean(0),0,None)*mask; w=w/w.sum() if w.sum()>0 else pri; W[t]=(1-shrink)*w+shrink*pri
    return W
ev=start+252   # judge every arm on the same later window so that learners have had a year
def R_(n,sc,**k):
    b,x,to=sim(sc,**k); j=ev-start; log(n,{},(b[j:],x[j:],to[j:])); return x[j:]-b[j:],x[j:],b[j:]
print('window from',cal[ev]); base,xb,b=R_('fixed v7 (champion)',score(V7W)); 
R_('fixed equal, all 14',score({n:1 for n in names})); v7f=list(V7W)
D={}
for nm,W in (('learn v7 factors 252d',adaptive(252,0,v7f,prior)),('learn v7 factors 504d',adaptive(504,0,v7f,prior)),('learn v7 half-shrunk',adaptive(252,.5,v7f,prior)),('learn all 14, 252d',adaptive(252,0,names,prior)),('learn all 14, 504d',adaptive(504,0,names,prior)),('learn all 14 half-shrunk',adaptive(504,.5,names,prior))): D[nm]=R_(nm,score(W))[0]
rng=np.random.default_rng(0); r=[]
for i in range(20):
    w=rng.dirichlet(np.ones(4)); b_,x_,_=sim(score(dict(zip(v7f,w)))); d=(x_-b_)[ev-start:]; r.append(d.mean()/d.std()*252**.5)
print('random weights on the 4 v7 factors: IR mean %.2f min %.2f max %.2f (20 draws)'%(np.mean(r),min(r),max(r)))
print('learner minus champion, paired'); 
for k,d in D.items(): p,lo,hi=boot(d-base); print(k.ljust(26),'%+.1f%%/yr p=%.2f CI [%+.1f%%,%+.1f%%]'%((d-base).mean()*25200,p,lo*100,hi*100))
print('--- construction (full window)')
for n,k in (('v7',{}),('inv-vol',dict(weight='iv')),('k=25',dict(k=25)),('k=35',dict(k=35)),('k=75',dict(k=75)),('k=100',dict(k=100)),('buffer 2',dict(buf=2)),('buffer 3',dict(buf=3)),('buffer 2 + inv-vol',dict(buf=2,weight='iv'))): log(n,k,sim(score(V7W),**k))
