import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
import numpy as np, json, time; S=LAB; z=np.load(S+'/cube.npz'); cube,elig,memb,R,ON,ID,sd63,MKT,beta=[z[k] for k in('cube','elig','memb','R','ON','ID','sd63','MKT','beta')]; names=list(z['names']); start=int(z['start']); T,K=R.shape; cal=[str(c) for c in z['cal']]; syms=[str(s) for s in z['syms']]
from lab import summ,boot
def score(w): # dict or array[T,F]
    if isinstance(w,dict): v=np.array([w.get(n,0.) for n in names]); return np.nan_to_num(cube)@v
    return np.einsum('tkf,tf->tk',np.nan_to_num(cube),w)
def sim(sc,k=50,buf=1.5,tr=5,cost=3e-4,fill='open',weight='eq',s=start,e=T,every=5,phase=0,capbeta=None):
    """tr=5: five staggered weekly sleeves (research); tr=1: one weekly rebalance (what runs live)."""
    sl=[np.array([],int)]*tr; tgt=[None]*tr; wp=np.zeros(K); out=[];b=[];to=[]
    for t in range(s,e):
        i=(t-s)%tr if tr>1 else 0
        if tr>1 or (t-s+phase)%every==0 or tgt[0] is None:
            el=np.flatnonzero(elig[t]); rk=el[np.lexsort((el,-sc[t,el]))]; keep=[x for x in sl[i] if x in set(rk[:int(k*buf)])]; q=set(keep)
            for x in rk:
                if len(keep)>=k: break
                if x not in q: keep.append(x); q.add(x)
            sl[i]=np.array(keep[:k]); w=np.zeros(K)
            if weight=='eq': w[sl[i]]=1/len(sl[i])
            else: iv=1/np.maximum(.0025,sd63[t,sl[i]]); iv=np.clip(iv,.25*iv.mean(),2.5*iv.mean()); w[sl[i]]=iv/iv.sum()
            tgt[i]=w
        ac=[x for x in tgt if x is not None]; w=sum(ac)/len(ac); turn=.5*np.abs(w-wp).sum(); to.append(turn)
        g=(wp*ON[t]).sum()+(w*ID[t]).sum() if fill=='open' else (w*R[t]).sum()
        out.append(g-2*cost*turn if False else g-cost*turn); b.append(R[t,memb[t]].mean()); wp=w
    return np.array(b),np.array(out),np.array(to)
def log(name,spec,res):
    b,x,to=res; p,lo,hi=boot(x-b); open(S+'/trials.jsonl','a').write(json.dumps(dict(ts=time.time(),name=name,spec=spec,ex=(x-b).mean()*252,p=p,sh=x.mean()/x.std()*252**.5))+'\n'); print(name.ljust(26),summ(b,x,to))
V7W={'mom':1,'imom':1,'rev1':.5,'rev5':.5}
