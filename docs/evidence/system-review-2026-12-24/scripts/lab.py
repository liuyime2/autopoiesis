import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Vectorised copy of research.xsection's v7 on DEV (<2025-11-01). Every score at t reads data < t."""
import json, numpy as np, sys
from numpy.lib.stride_tricks import sliding_window_view as W
S=LAB
z=np.load(S+'/dev.npz'); O,H,L,C,V=[a.astype(np.float64) for a in z['A']]; cal=[str(x) for x in z['cal']]; syms=[str(x) for x in z['syms']]
T,N=C.shape; si={s:i for i,s in enumerate(syms)}
def ffill(a):
    m=np.isnan(a); ix=np.where(~m,np.arange(T)[:,None],0); np.maximum.accumulate(ix,0,out=ix); return a[ix,np.arange(N)]
P=ffill(C); R=np.zeros((T,N)); R[1:]=np.nan_to_num(np.where(np.isnan(C[1:]),0,C[1:]/P[:-1]-1)); 
# open-to-open style decomposition: overnight (prev close->open t) and intraday (open->close t)
ON=np.zeros((T,N)); ON[1:]=np.nan_to_num(np.where(np.isnan(O[1:])|np.isnan(C[1:]),0,O[1:]/P[:-1]-1)); ID=(1+R)/(1+ON)-1
first=np.where(~np.isnan(C).all(0),(~np.isnan(C)).argmax(0),T)
M=json.load(open(RT+'replay/universe-membership-ac0531645963-2025-11-01-top500-step5.json'))
M=M.get('members',M) if isinstance(M,dict) else M
if isinstance(M,dict): items=sorted((d,m) for d,m in M.items() if d in set(cal))
else: items=sorted((x[0],x[1]) for x in M)
grid=[cal.index(d) for d,_ in items]; mem=np.zeros((len(grid),N),bool)
for g,(_,m) in enumerate(items): mem[g,[si[s] for s in m if s in si]]=True
G=np.zeros(T,int)-1
for g,t in enumerate(grid): G[t:]=g
start=next(i for i,d in enumerate(cal) if d>='2021-08-02')
def active(t): return mem[G[t]]
MKT=np.zeros(T)
for t in range(grid[0],T):
    if active(t).any(): MKT[t]=R[t,active(t)].mean()
X=R-MKT[:,None]
cumR=np.vstack([np.zeros(N),np.cumsum(np.log1p(np.clip(R,-.999,None)),0)]); cX=np.vstack([np.zeros(N),np.cumsum(X,0)]); cX2=np.vstack([np.zeros(N),np.cumsum(X**2,0)]); cR=np.vstack([np.zeros(N),np.cumsum(R,0)]); cR2=np.vstack([np.zeros(N),np.cumsum(R**2,0)])
def sd(c,c2,t,n): m=(c[t]-c[t-n])/n; return np.sqrt(np.maximum((c2[t]-c2[t-n])/n-m*m,1e-12))
def comp(a,b): return np.expm1(cumR[b]-cumR[a])
F={
 'mom':(252,lambda t:comp(t-252,t-21)),
 'imom':(252,lambda t:(cX[t-21]-cX[t-252])/np.maximum(1e-6,sd(cX,cX2,t,63))),
 'rev1':(21,lambda t:-(X[t-1])/np.maximum(1e-6,sd(cX,cX2,t,21))),
 'rev5':(21,lambda t:-(cX[t]-cX[t-5])/np.maximum(1e-6,sd(cX,cX2,t,21))),
 'lowvol':(63,lambda t:-sd(cR,cR2,t,63)),
 'tq':(252,lambda t:comp(t-252,t-21)/sd(cR,cR2,t,63)),
 'mom6':(126,lambda t:comp(t-126,t-21)),
}
V7={'mom':1,'imom':1,'rev1':.5,'rev5':.5}
order=np.argsort(syms)
def rank01(v,idx):
    o=np.lexsort((idx,v)); r=np.empty(len(v)); r[o]=np.arange(len(v)); return r/max(1,len(v)-1)
def run(fac,keep=10,buf=1.5,tr=5,lag=0,cost=3e-4,fill='close',s=None,e=T,exclude=None,weight='eq',hold=1):
    """lag: extra whole sessions between signal and holding. fill='open': new names enter at the open of t."""
    s=s or start; need=max(F[f][0] for f in fac); tw=sum(fac.values()); sl=[[] for _ in range(tr)]; wp=np.zeros(N); out=[];b=[];to=[];hist=[]
    for t in range(s,e):
        u=t-lag; a=active(t).copy()
        bi=np.flatnonzero(a)
        el=np.flatnonzero(a&(first<=u-need)&(True if exclude is None else ~exclude)); sc=np.zeros(len(el))
        for f,w in fac.items(): sc+=w*rank01(F[f][1](u)[el],el)
        rk=el[np.lexsort((el,-sc))]; k=max(1,len(bi)//keep); i=(t-s)%tr
        if (t-s)%(tr*hold)<tr or not sl[i]:
            old=sl[i]
            if buf<=1 or not len(old): sl[i]=list(rk[:k])
            else:
                bk=set(rk[:int(k*buf)]); p=[x for x in old if x in bk]; q=set(p)
                for x in rk:
                    if len(p)>=k: break
                    if x not in q: p.append(x);q.add(x)
                sl[i]=p[:k]
        ac=[x for x in sl if len(x)]; w=np.zeros(N)
        for x in ac:
            if weight=='eq': w[x]+=1/len(ac)/len(x)
            else:
                iv=1/np.maximum(.0025,sd(cR,cR2,u,63)[x]); iv=np.clip(iv,.25*iv.mean(),2.5*iv.mean()); w[x]+=iv/iv.sum()/len(ac)
        turn=.5*np.abs(w-wp).sum(); to.append(turn)
        g=(w*R[t]).sum() if fill=='close' else (wp*ON[t]).sum()+(w*ID[t]).sum()
        out.append(g-cost*turn); b.append(R[t,bi].mean()); wp=w; hist.append(w)
    return np.array(b),np.array(out),np.array(to),hist
def boot(d,block=5,n=4000,seed=20261124):
    rng=np.random.default_rng(seed); L=len(d); st=rng.integers(0,L,(n,int(np.ceil(L/block)))); ix=(st[:,:,None]+np.arange(block))%L; m=d[ix.reshape(n,-1)[:,:L]].mean(1)
    return 2*min((m<=0).mean(),(m>=0).mean()),np.quantile(m,.025)*252,np.quantile(m,.975)*252
def summ(b,x,to=None):
    d=x-b; h=len(d)//2; eq=np.cumprod(1+x); dd=(eq/np.maximum.accumulate(eq)-1).min(); p,lo,hi=boot(d); te=d.std()*252**.5
    beta=np.cov(x,b)[0,1]/b.var(); al=(x.mean()-beta*b.mean())*252
    return f"ex={d.mean()*252:+7.2%} TE={te:6.2%} IR={d.mean()*252/te:+.2f} p={p:.3f} CI=[{lo:+.1%},{hi:+.1%}] H1={d[:h].mean()*252:+.1%} H2={d[h:].mean()*252:+.1%} ret={x.mean()*252:+.1%} Sh={x.mean()/x.std()*252**.5:.2f} DD={dd:.1%} beta={beta:.2f} alpha={al:+.1%}"+(f" TO={to.mean():.1%}" if to is not None else '')
