"""breadth_spec.md. REAL returns, SYNTHETIC planted effect."""
import numpy as np
from lab import *
from statistics import NormalDist
ND=NormalDist(); HB=21; reb=list(range(start,T,HB)); NP=400; EDGE=(0,2,5,10,20); TOP=1.755; FORMS=('one stock','long top 50','long top half','long 50 short 50','all by z','all by z, neutral'); L=T-start
def prep(t):
    el=np.flatnonzero(active(t)&(first<=t-253)); Y=R[t-252:t][:,el]; m=MKT[t-252:t]; b=((Y-Y.mean(0))*(m-m.mean())[:,None]).mean(0)/m.var(); E=Y-Y.mean(0)-np.outer(m-m.mean(),b); _,_,vt=np.linalg.svd(E/np.maximum(E.std(0),1e-6),full_matrices=False); B=np.c_[np.ones(len(el)),b,vt[:5].T]; return el,np.linalg.qr(B)[0]
PR=[prep(t) for t in reb]; nz=lambda x:(lambda r:np.array([ND.inv_cdf((q+.5)/len(x)) for q in r]))(np.argsort(np.argsort(x)))
Q={n:nz(np.arange(n)) for n in {len(e) for e,_ in PR}}
def norm(x): return Q[len(x)][np.argsort(np.argsort(x,kind='stable'),kind='stable')]
def forms(zs,one):
    """daily gross series and daily planted effect per unit k, for each form"""
    d=np.zeros((6,L)); g=np.zeros((6,L))
    for j,t in enumerate(reb):
        el,B=PR[j]; z=zs[j]; n=len(el); o=np.argsort(-z); W5=np.zeros((5,n)); W5[0,o[:50]]=1/50; W5[1,o[:n//2]]=1/(n//2); W5[2,o[:50]]=1/50; W5[2,o[-50:]]=-1/50; W5[3]=z/np.abs(z).sum(); w=z-B@(B.T@z); W5[4]=w/np.abs(w).sum(); s=slice(t,min(T,t+HB)); q=slice(t-start,min(T,t+HB)-start)
        d[1:,q]=W5@R[s][:,el].T; g[1:,q]=(W5@z)[:,None]
        if one is not None:
            p=np.flatnonzero(el==one)
            if len(p): sg=1. if z[p[0]]>0 else -1.; d[0,q]=sg*X[s,one]; g[0,q]=sg*z[p[0]]
    return d,g
mk=MKT[start:]; mc=mk-mk.mean()
def adj(d): return d-((d*mc).mean(-1)/mk.var())[...,None]*mk
nb=L//HB
def tval(y): b=y[...,:nb*HB].reshape(*y.shape[:-1],nb,HB).mean(-1); return b.mean(-1)/(b.std(-1,ddof=1)/nb**.5)
from scipy.stats import t as TD
c1,c72=TD.ppf(.95,nb-1),TD.ppf(1-.05/72,nb-1)
def report(name,a,g):
    te=a.std(-1).mean(0)*252**.5*100; print(name); print('form | '+' | '.join('%d%%/yr'%e for e in EDGE)+' | years to 80% at 5%/yr')
    for f in range(6):
        k=lambda e:e/100/TOP/252; T_=[tval(a[:,f]+k(e)*g[:,f]) for e in EDGE]; mu=5/TOP*g[:,f].mean(); print(' ',FORMS[f].ljust(18),' | '.join('%5.1f%% (%5.1f%%)'%((x>c1).mean().item()*100,(x>c72).mean().item()*100) for x in T_),'| IR %.2f, %.1f'%(mu/te[f],(2.487*te[f]/mu)**2))
if __name__=='__main__':
    print('sessions',L,'blocks',nb,'| detection at one-sided 5% (and at 5%/72), 400 paths; planted = extra return of the top tenth')
    rng=np.random.default_rng(20261225); full=np.array([i for i in range(N) if all(i in set(e) for e,_ in PR[::6])]); A=[];Gs=[]
    for p in range(NP):
        u=rng.standard_normal(N); zs=[]
        for el,_ in PR: zs.append(norm(u[el])); u=.9*u+.19**.5*rng.standard_normal(N)
        d,g=forms(zs,rng.choice(full)); A.append(adj(d)); Gs.append(g)
    report('ARM A random score',np.array(A),np.array(Gs))
    zs=[norm(comp(t-252,t-21)[el]) for t,(el,_) in zip(reb,PR)]; A=[];Gs=[]; base=None
    for p in range(NP):
        if base is None: d,g=forms(zs,None); base=adj(d); base-=base.mean(1,keepdims=True); bg=g
        one=rng.choice(full); do,go=np.zeros(L),np.zeros(L)
        for j,t in enumerate(reb):
            el=PR[j][0]; q=np.flatnonzero(el==one)
            if len(q): z=zs[j][q[0]]; sg=1. if z>0 else -1.; s=slice(t,min(T,t+HB)); r=slice(t-start,min(T,t+HB)-start); do[r]=sg*X[s,one]; go[r]=sg*z
        a=base.copy(); a[0]=adj(do); a[0]-=a[0].mean(); g=bg.copy(); g[0]=go; ix=((rng.integers(0,L,L//HB+1)[:,None]+np.arange(HB))%L).ravel()[:L]; A.append(a[:,ix]); Gs.append(g[:,ix])
    report('ARM B real momentum score, realised mean removed',np.array(A),np.array(Gs))
