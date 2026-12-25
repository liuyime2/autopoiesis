import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Point-in-time feature cube on DEV. Every feature at row t uses data through the close of t-1."""
from lab import *
U=np.flatnonzero(mem.any(0)); K=len(U); vol=np.nan_to_num(V[:,U]); pc=P[:,U]; hi=np.where(np.isnan(H),P,H)[:,U]; lo=np.where(np.isnan(L),P,L)[:,U]; RU=R[:,U]; XU=X[:,U]; f0=first[U]
FEATS={}
def add(n): 
    def d(f): FEATS[n]=f; return f
    return d
for n,k in (('mom','mom'),('imom','imom'),('rev1','rev1'),('rev5','rev5'),('lowvol','lowvol'),('tq','tq'),('mom6','mom6')): FEATS[n]=(lambda g:(lambda t:g(t)[U]))(F[k][1])
FEATS['high52']=lambda t: pc[t-1]/np.nanmax(hi[t-252:t],0)                      # George & Hwang 2004
FEATS['maxret']=lambda t:-np.sort(RU[t-21:t],0)[-3:].mean(0)                      # Bali et al. 2011 (lottery)
def evt(t):                                                                      # event drift: residual return on the highest relative-volume day of the last 63
    a=vol[t-63:t]; m=np.median(a,0)+1; i=(a/m).argmax(0); s=XU[t-63:t]; j=np.minimum(i+1,62); r=s[i,np.arange(K)]+np.where(j>i,s[j,np.arange(K)],0); return r/np.maximum(1e-6,XU[t-63:t].std(0))
FEATS['event']=evt
FEATS['season']=lambda t:np.mean([XU[t-252*y:min(t-252*y+21,t)].sum(0) for y in (1,2) if t-252*y>=0],0)  # Heston & Sadka 2008, same calendar month
FEATS['volshock']=lambda t: np.log((vol[t-5:t].mean(0)+1)/(np.median(vol[t-63:t],0)+1))  # Gervais et al. 2001
FEATS['ltrev']=lambda t:-(cX[t-252][U]-cX[max(0,t-756)][U])                       # De Bondt & Thaler
def corr_resid(t): 
    x=RU[t-126:t]; m=MKT[t-126:t]; b=((x-x.mean(0))*(m-m.mean())[:,None]).mean(0)/m.var(); return -b
FEATS['lowbeta']=corr_resid                                                       # Frazzini & Pedersen 2014
if __name__=="__main__":
    names=list(FEATS); cube=np.full((T,K,len(names)),np.nan,np.float32); elig=np.zeros((T,K),bool); memb=np.zeros((T,K),bool)
    for t in range(start,T):
        a=active(t)[U]; memb[t]=a; e=a&(f0<=t-252); elig[t]=e; ix=np.flatnonzero(e)
        for j,n in enumerate(names):
            v=np.nan_to_num(np.asarray(FEATS[n](t),float)[ix],nan=0.,posinf=0,neginf=0); cube[t,ix,j]=rank01(v,ix)
    np.savez(S+'/cube.npz',cube=cube,elig=elig,memb=memb,U=U,names=np.array(names),ON=ON[:,U],ID=ID[:,U],R=RU,sd63=np.array([np.zeros(K) if t<63 else RU[t-63:t].std(0) for t in range(T)]),MKT=MKT,cal=np.array(cal),start=start,syms=np.array(syms)[U],beta=np.array([np.zeros(K) if t<start else -corr_resid(t) for t in range(T)]))
