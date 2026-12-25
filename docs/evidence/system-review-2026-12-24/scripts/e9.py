import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Cost-aware grid, declared before running: 4 factor mixes x 3 buffers x 2 overlays, 10 bps a dollar, five weekday phases."""
from v8 import *; from concurrent.futures import ProcessPoolExecutor
mix={'v7':V7W,'rev/2':{'mom':1,'imom':1,'rev1':.25,'rev5':.25},'rev/4':{'mom':1,'imom':1,'rev1':.125,'rev5':.125},'mom+imom':{'mom':1,'imom':1}}
def job(a):
    m,b,t=a; xs=[v8(phase=p,facs=mix[m],buf=b,target=t) for p in range(5)]; return a,sum(x for x,_,_ in xs)/5,[st(x,M)['Sh'] for x,*_ in xs],np.mean([t_.sum()/len(t_)*252 for *_,t_ in xs]),np.mean([e.mean() for _,e,_ in xs])
if __name__=='__main__':
    J=[(m,b,t) for t in (None,.18) for m in mix for b in (1.5,2,3)]
    with ProcessPoolExecutor(12) as p: Rz=list(p.map(job,J))
    n=len(M); h=n//2; X={a:x for a,x,*_ in Rz}
    for a,x,ph,to,e in Rz:
        s=st(x,M); s1,s2=st(x.iloc[:h],M.iloc[:h]),st(x.iloc[h:],M.iloc[h:]); print(f"{a[0]:9s} buf {a[1]} vt {str(a[2]):5s} cagr {s['cagr']:+.1%} Sh {s['Sh']:.2f} (min phase {min(ph):.2f}) DD {s['DD']:.0%} alpha {s['alpha']:+.1%} t {s['t_alpha']:+.2f} halves {s1['alpha']:+.1%}/{s2['alpha']:+.1%} TO {to:.1f} expo {e:.0%}"); open(S+'/trials.jsonl','a').write(json.dumps(dict(ts=time.time(),name='e9',spec=str(a),sh=s['Sh'],t=s['t_alpha']))+'\n')
    base=X[('v7',1.5,None)]
    for a in (('mom+imom',1.5,None),('rev/4',2,None),('rev/2',2,None),('rev/4',1.5,.18)): p,lo,hi=boot((X[a]-base).values); print(a,'minus v7: %+.1f%%/yr p=%.2f CI [%+.1f%%,%+.1f%%]'%((X[a]-base).mean()*25200,p,lo*100,hi*100))
    # is the best of 24 better than luck? centre every arm's alpha and see how often the best t is this high
    A=np.array([(lambda y,m:(y-np.cov(y,m)[0,1]/m.var()*m))((x-r),(M-r)).values for x in X.values()]); t0=A.mean(1)/A.std(1)*n**.5; Z=A-A.mean(1,keepdims=True); g=np.random.default_rng(3); mx=[]
    for _ in range(3000): ix=((g.integers(0,n,n//10+1)[:,None]+np.arange(10))%n).ravel()[:n]; mx.append((Z[:,ix].mean(1)/Z.std(1)*n**.5).max())
    print('best alpha t of 24 = %.2f; reality-check p = %.3f'%(t0.max(),(np.array(mx)>=t0.max()).mean()))
