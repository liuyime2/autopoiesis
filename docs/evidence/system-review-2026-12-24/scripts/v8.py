import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""v8 exactly as it would trade: weekly v7 names, equal weight, exposure = min(1, target / 63-day vol of the names held now)."""
from sim import *; import pandas as pd; from ff import mkt as FM,rf as FR,st
dts=pd.to_datetime(cal[start:]); M=FM.reindex(dts).fillna(0); r=FR.reindex(dts); r=r.fillna(r.mean()).values
def v8(target=.18,look=63,cost=1e-3,phase=0,weight='eq',facs=V7W,k=50,buf=1.5,cash=True):
    sc=score(facs); held=np.array([],int); w=np.zeros(K); out=[]; E=[]; to=[]
    for i,t in enumerate(range(start,T)):
        wp=w.copy()
        if (i+phase)%5==0 or i==0:
            el=np.flatnonzero(elig[t]); rk=el[np.lexsort((el,-sc[t,el]))]; ok=set(rk[:int(k*buf)]); keep=[x for x in held if x in ok]; q=set(keep)
            for x in rk:
                if len(keep)>=k: break
                if x not in q: keep.append(x); q.add(x)
            held=np.array(keep[:k]); u=np.ones(k)/k
            if weight=='iv': u=1/np.maximum(.0025,sd63[t,held]); u/=u.sum()
            e=1. if target is None else min(1.,target/max(1e-6,(R[t-look:t,held]@u).std()*252**.5)); n=np.zeros(K); n[held]=u*e
            for j in held:                                   # the live 25% band
                if wp[j]>0 and abs(wp[j]-n[j])<=.25*n[j]: n[j]=wp[j]
            w=n
        turn=np.abs(w-wp).sum(); to.append(turn/2); out.append((wp*ON[t]).sum()+(w*ID[t]).sum()-cost*turn+(1-w.sum())*r[i]*cash); E.append(w.sum()); g=(1+R[t]); w=w*g/(1+(w*R[t]).sum()+(1-w.sum())*r[i])
    return pd.Series(out,dts),np.array(E),np.array(to)
def line(n,x,E,to): s=st(x,M); print(n.ljust(30),' '.join(f'{q}={v:+.2f}' if q in('Sh','beta','t_alpha') else f'{q}={v:+6.1%}' for q,v in s.items()),'exposure mean %.0f%% min %.0f%% one-way TO/yr %.1f'%(E.mean()*100,E.min()*100,to.sum()/len(to)*252))
if __name__=='__main__':
    print('cost 10 bps on every dollar traded; phase = weekday of the rebalance'); line('market',M,np.ones(1),np.zeros(1))
    for nm,kw in (('v7 live form',dict(target=None)),('v8 = v7 + 18% vol target',{}),('v8, 15%',dict(target=.15)),('v8, 21%',dict(target=.21)),('v8, 21-day vol',dict(look=21)),('v8, no factors rev',dict(facs={'mom':1,'imom':1})),('v8, no momentum pair',dict(facs={'rev1':.5,'rev5':.5})),('v8 inv-vol names',dict(weight='iv'))):
        xs=[v8(phase=p,**kw) for p in range(5)]; line(nm+' (5-phase mean)',sum(x for x,_,_ in xs)/5,np.concatenate([e for _,e,_ in xs]),np.mean([t for *_,t in xs],0)); print('   Sharpe by phase',[round(st(x,M)['Sh'],2) for x,*_ in xs],'DD by phase',[round(st(x,M)['DD']*100) for x,*_ in xs])
