import os; LAB=os.environ.get("LAB","runtime/lab"); RT=os.environ.get("AUTOPOIESIS_RUNTIME","runtime/autopoiesis").rstrip("/")+"/"
"""Decompose the low-turnover gain: gross selection vs cost saved. Five phases each. Also the account mix, and the BIL yield."""
from v8 import *; from concurrent.futures import ProcessPoolExecutor
r4={'mom':1,'imom':1,'rev1':.125,'rev5':.125}; ARM={'v7':(V7W,1.5),'v7b3':(V7W,3),'r4b3':(r4,3),'mom_b3':({'mom':1,'imom':1},3)}
def job(a):
    n,c=a; xs=[v8(phase=p,facs=ARM[n][0],buf=ARM[n][1],target=None,cost=c*1e-4) for p in range(5)]; return a,sum(x for x,_,_ in xs)/5,np.mean([t.sum()/len(t)*252 for *_,t in xs])
if __name__=='__main__':
    J=[(n,c) for n in ARM for c in (0,5,10,20)]
    with ProcessPoolExecutor(12) as p: Z=list(p.map(job,J))
    X={a:x for a,x,_ in Z}
    for a,x,to in Z: s=st(x,M); print(a[0].ljust(7),'cost %2d bps'%a[1],'CAGR %+.1f%% Sharpe %.2f alpha %+.1f%% t %.2f turnover %.1f'%(s['cagr']*100,s['Sh'],s['alpha']*100,s['t_alpha'],to))
    for n in ('v7b3','r4b3','mom_b3'):
        for c in (0,10):
            d=X[n,c]-X['v7',c]; p,lo,hi=boot(d.values); print(n,'minus v7 at %d bps: %+.1f%%/yr p=%.2f CI [%+.1f,%+.1f]'%(c,d.mean()*25200,p,lo*100,hi*100))
    for f,n in ((.3,'30%'),(.5,'50%'),(.7,'70%')):
        x=X['r4b3',10]; y=f*x+(1-f)*r; s=st(y,M); print('account: %s low-turnover basket + bills: CAGR %.1f%% Sharpe %.2f DD %.0f%% alpha %+.1f%% t %.2f'%(n,s['cagr']*100,s['Sh'],s['DD']*100,s['alpha']*100,s['t_alpha']))
    import json,glob
    for F in glob.glob(RT+'replay/universe-forward-1Day-adjall/BIL.json'):
        b=json.load(open(F))['bars']; q=b[-64]; print('BIL annualised over 63 sessions to',b[-1]['t'][:10],'%.2f%%'%(((b[-1]['c']/q['c'])**(252/63)-1)*100))
